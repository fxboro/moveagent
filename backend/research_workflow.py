"""Route-aware planning, specialist research and evidence-gated human review."""
import json
import hashlib
from datetime import datetime, timezone
from sqlalchemy import select, update, delete
from .database import SessionLocal
from .models import Candidate, ResearchRun, Evidence, SourceDocument, ToolExecution, OpportunityScore, GeneratedDossier
from .schemas import RoutePlan, ResearchProposal, VerificationReport, Dossier
from .research_tools import ResearchTools, allowed_domains, source_url
from .agent_loop import run_loop, MAX_STEPS, MAX_TOKENS, MAX_SECONDS
from .agents import fail, log
from .case_memory import (
    append_timeline,
    authorized_facts_for_stage,
    authorized_quote_sources,
    quote_match_source,
    sync_assessment_questions,
)

RESEARCH = ('search_web', 'fetch_page', 'browse_page', 'extract_document', 'save_evidence',
            'read_evidence', 'compare_requirements', 'request_human_review')


def get_run(db, cid, run_id=None):
    if run_id is not None:
        return db.scalar(
            select(ResearchRun).where(
                ResearchRun.id == run_id,
                ResearchRun.candidate_id == cid,
            )
        )
    candidate = db.get(Candidate, cid)
    if candidate and candidate.active_run_id:
        run = db.scalar(
            select(ResearchRun).where(
                ResearchRun.id == candidate.active_run_id,
                ResearchRun.candidate_id == cid,
            )
        )
        if run:
            return run
    return db.scalar(
        select(ResearchRun)
        .where(ResearchRun.candidate_id == cid)
        .order_by(ResearchRun.version.desc(), ResearchRun.id.desc())
    )


def validate_routes(plan, proposal):
    tracks = [r.track for r in plan.recommendations]
    if len(set(tracks)) != len(tracks):
        raise RuntimeError('Orchestrator returned duplicate tracks')
    proposed = {o.track for o in proposal.options}
    unavailable = set(proposal.unavailable_tracks)
    if proposed & unavailable or proposed | unavailable != set(tracks):
        raise RuntimeError('Specialist must address every recommended track, without introducing unrelated tracks')
    if len({o.id for o in proposal.options}) != len(proposal.options):
        raise RuntimeError('Specialist returned duplicate option IDs')


def evidence_records(db, run_id):
    from .assignment_scope import CURRENT_ASSIGNMENT
    from .models import DepartmentAssignment
    scope = CURRENT_ASSIGNMENT.get()
    permitted = None
    if scope is not None:
        assignment = db.get(DepartmentAssignment, scope[0])
        if run_id != assignment.assessment_id:
            raise RuntimeError('Evidence exceeds the assignment assessment boundary')
        if assignment.department_id == 'quality_assurance':
            permitted = set(json.loads(assignment.evidence_ids))
    rows = db.execute(select(Evidence, SourceDocument).join(SourceDocument, Evidence.document_id == SourceDocument.id)
                      .where(Evidence.run_id == run_id, SourceDocument.run_id == run_id)).all()
    return [{'id': e.id, 'claim': e.claim, 'excerpt': e.excerpt, 'url': d.url, 'title': d.title,
             'retrieved_at': d.retrieved_at, 'content_hash': d.content_hash, 'method': d.method}
            for e, d in rows if permitted is None or e.id in permitted]


def verify_mechanically(db, run, candidate, proposal, report):
    expected = {(o.id, i) for o in proposal.options for i in range(len(o.requirements))}
    reviews = {(r.option_id, r.requirement_index): r for r in report.reviews}
    if set(reviews) != expected or len(reviews) != len(report.reviews):
        raise RuntimeError('Verifier must review every requirement exactly once')
    evidence = {e['id']: e for e in evidence_records(db, run.id)}
    fact_sources = authorized_quote_sources(db, candidate.id, run.profile_version)
    eligible, issues = [], {}
    for option in proposal.options:
        reasons = []
        for i, req in enumerate(option.requirements):
            if reviews[option.id, i].verdict != 'supported':
                reasons.append(f'Requirement {i + 1}: {reviews[option.id, i].reason}')
            if req.candidate_fact and not quote_match_source(req.candidate_fact, candidate.raw_cv_text, fact_sources):
                reasons.append(f'Requirement {i + 1}: candidate fact is not an exact supplied CV or authorized versioned fact quote')
            if req.assessment != 'unknown' and not req.candidate_fact:
                reasons.append(f'Requirement {i + 1}: candidate assessment lacks a supplied fact')
            for eid in req.evidence_ids:
                item = evidence.get(eid)
                if not item:
                    reasons.append(f'Requirement {i + 1}: missing or cross-candidate evidence')
                    continue
                try:
                    source_url(item['url'], resolve=False)
                    age = (datetime.now(timezone.utc) - datetime.fromisoformat(item['retrieved_at'])).total_seconds()
                    if age < -60 or age > 86400:
                        reasons.append(f'Evidence {eid}: refresh source older than 24 hours')
                    run_mode = run.mode or candidate.mode
                    if item['method'] not in ('http', 'browser') or run_mode == 'demo':
                        reasons.append('Demonstration evidence cannot authorize drafting')
                    doc = db.get(SourceDocument, db.get(Evidence, eid).document_id)
                    if hashlib.sha256(doc.content.encode()).hexdigest() != item['content_hash']:
                        reasons.append(f'Evidence {eid}: stored document integrity check failed')
                    if item['excerpt'] not in doc.content:
                        reasons.append(f'Evidence {eid}: excerpt does not match stored source')
                except (ValueError, TypeError):
                    reasons.append(f'Evidence {eid}: invalid source metadata')
        issues[option.id] = list(dict.fromkeys(reasons))
        if not reasons:
            eligible.append(option.id)
    return {'eligible_option_ids': eligible, 'issues': issues, **report.model_dump(),
            'note': 'Source support is not candidate eligibility. Human review of completeness and current rules is required.'}


def _fail_run(cid, rid, exc):
    message = str(exc) if isinstance(exc, RuntimeError) else f'{type(exc).__name__}: agent service failed. Check credentials, connectivity or retry.'
    with SessionLocal() as db:
        candidate = db.get(Candidate, cid)
        run = db.get(ResearchRun, rid) if rid else None
        if run and run.candidate_id == cid:
            run.status = 'failed'
            run.error = message
            append_timeline(db, cid, 'assessment_failed', 'System', f'Assessment v{run.version} failed: {message}', assessment_id=run.id, profile_version=run.profile_version)
        if candidate and (rid is None or candidate.active_run_id in (None, rid)):
            candidate.current_status = 'failed'
            candidate.error = message
            log(db, cid, 'System', message)
        db.commit()


def process_research_candidate(cid, run_id=None, expected_profile_version=None, stop_after_research=False):
    rid = run_id
    try:
        with SessionLocal() as db:
            candidate = db.get(Candidate, cid)
            run = get_run(db, cid, run_id)
            if not candidate or not run:
                return
            rid = run.id
            if candidate.active_run_id not in (None, rid):
                return
            if expected_profile_version is not None and (candidate.profile_version != expected_profile_version or run.profile_version != expected_profile_version):
                return
            if run.is_outdated or run.profile_version != candidate.profile_version:
                return
            changed = db.execute(
                update(Candidate)
                .where(Candidate.id == cid, Candidate.current_status == 'queued')
                .values(current_status='researching', active_run_id=rid)
            )
            if changed.rowcount != 1:
                db.rollback()
                return
            run.status = 'researching'
            run.error = None
            profile_version = run.profile_version
            execution_mode = run.mode or candidate.mode
            run.mode = execution_mode
            base_profile = {
                'name': candidate.name,
                'cv': candidate.raw_cv_text,
                'german_level': candidate.language_level,
                'profile_version': profile_version,
            }
            plan_facts = authorized_facts_for_stage(db, cid, 'plan', profile_version)
            fact_sources = authorized_quote_sources(db, cid, profile_version)
            saved_plan = RoutePlan.model_validate_json(run.plan) if run.plan else None
            log(db, cid, 'Orchestrator', f'Assessment v{run.version} (profile v{profile_version}): planning candidate-specific routes and combinations; requirements remain conditional.')
            append_timeline(db, cid, 'assessment_started', 'Orchestrator', f'Assessment v{run.version} started for profile v{profile_version}.', assessment_id=rid, profile_version=profile_version)
            db.commit()
        tools = ResearchTools(rid, base_profile, fact_sources=fact_sources)
        if execution_mode == 'demo':
            # Explicitly illustrative. Demo must never masquerade as source verification.
            plan = saved_plan or RoutePlan.model_validate({
                'scores': dict(direct_work_score=60, masters_placement_score=70, bachelors_placement_score=40,
                    ausbildung_placement_score=55, strategic_monetization_flag='DEMO: illustrative scores, not candidate assessment.'),
                'recommendations': [dict(track=t, rationale='DEMO: illustrates an orchestrator-directed research track.',
                    priority='primary' if i == 0 else 'alternative', prerequisites_to_check=['Obtain official requirements and verify candidate documents'])
                    for i, t in enumerate(['masters', 'ausbildung', 'opportunity_card', 'blue_card'])],
                'combination_strategy': 'DEMO: compare education, vocational training and conditional migration alternatives. These are not verified recommendations.',
                'missing_profile_information': ['Verified qualifications', 'Employment offer, funding and current official requirements']})
            proposal = ResearchProposal(options=[], unavailable_tracks=[r.track for r in plan.recommendations],
                                        limitations=['Demo does not browse or fabricate evidence. Configure live mode for candidate-specific research.'])
            report = VerificationReport(reviews=[], limitations=proposal.limitations)
        else:
            plan = saved_plan or run_loop(rid, 'plan', 'Act as orchestrator. Recommend only tracks justified for research by the profile: masters, bachelors, ausbildung, skilled_work, opportunity_card, blue_card. Distinguish educational and immigration tracks. Separate verified documents, self-reported candidate statements and unknowns. Combine tracks only conditionally, explaining sequencing, alternatives, prerequisites and missing facts. Scores are indicative, never probabilities. Do not decide legal eligibility.',
                            {**base_profile, 'authorized_facts': plan_facts}, RoutePlan, tools, ('request_human_review',))
            with SessionLocal() as db:
                candidate, run = db.get(Candidate, cid), db.get(ResearchRun, rid)
                if candidate.active_run_id != rid:
                    return
                run.plan, run.stage = plan.model_dump_json(), 'research'
                from .research_reuse import reusable_options
                carried = reusable_options(db, run, plan)
                retained = {o.track for o in carried.options}
                focused_plan = plan.model_copy(update={
                    'recommendations': [r for r in plan.recommendations if r.track not in retained]})
                research_facts = authorized_facts_for_stage(
                    db, cid, 'research', profile_version, tracks=[r.track for r in focused_plan.recommendations]
                )
                log(db, cid, 'Academic & placement specialist', 'Researching the orchestrator’s recommended tracks: ' + ', '.join(r.track for r in plan.recommendations))
                db.commit()
            if focused_plan.recommendations:
                fresh = run_loop(rid, 'research', 'Follow the supplied orchestrator plan. Research concrete degree programmes for academic tracks; vocational occupations/providers and training requirements for ausbildung; employment and qualification recognition for skilled_work; official migration requirements for opportunity_card or blue_card. Address EVERY recommended track with options or unavailable_tracks, and no other tracks. Use tools to retrieve sources and save exact supporting evidence for each material requirement. Check language, qualifications, recognition, application conditions, funding/fees, offer and salary conditions where applicable. Partial coverage must be explicit in unresolved_questions and limitations. Never claim all eligibility criteria are satisfied. Candidate facts must be exact quotes from the supplied CV or authorized versioned facts. Separate verified documents from self-reported statements. Mark missing facts unknown. Return zero options when evidence is unavailable. Respect remaining_option_limit across all tracks.',
                    {'profile': {**base_profile, 'authorized_facts': research_facts}, 'orchestrator_plan': focused_plan.model_dump(),
                     'remaining_option_limit': 10 - len(carried.options), 'official_domains': allowed_domains()}, ResearchProposal, tools, RESEARCH)
                validate_routes(focused_plan, fresh)
            else:
                fresh = ResearchProposal(options=[], unavailable_tracks=[], limitations=[])
            proposal = ResearchProposal(
                options=[*carried.options, *fresh.options], unavailable_tracks=fresh.unavailable_tracks,
                limitations=list(dict.fromkeys([*carried.limitations, *fresh.limitations])))
            validate_routes(plan, proposal)
            with SessionLocal() as db:
                candidate, run = db.get(Candidate, cid), db.get(ResearchRun, rid)
                if candidate.active_run_id != rid:
                    return
                run.proposals, run.stage, run.status = proposal.model_dump_json(), 'verify', 'verifying'
                from .intelligence import record_route_dependencies
                record_route_dependencies(db, candidate, run, proposal)
                candidate.current_status = 'verifying'
                sources = evidence_records(db, rid)
                verify_facts = authorized_facts_for_stage(db, cid, 'verify', profile_version)
                db.commit()
            if stop_after_research:
                return
            report = run_loop(rid, 'verify', 'Independently verify every option requirement exactly once. Check that the supplied source excerpts actually support the entire claim and apply to the stated programme/authority/track, not merely a related topic. Mark unsupported or contradictory claims explicitly. Identify missing requirements and limitations. Source support never proves candidate eligibility. Do not rubber-stamp specialist conclusions.',
                {'profile': {**base_profile, 'authorized_facts': verify_facts}, 'proposal': proposal.model_dump(), 'evidence': sources}, VerificationReport, tools,
                ('read_evidence', 'compare_requirements', 'request_human_review'))
        validate_routes(plan, proposal)
        if stop_after_research:
            with SessionLocal() as db:
                run = db.get(ResearchRun, rid)
                run.plan, run.proposals = plan.model_dump_json(), proposal.model_dump_json()
                run.stage, run.status = 'verify', 'verifying'
                db.get(Candidate, cid).current_status = 'verifying'
                db.commit()
            return
        finish_verification(cid, rid, plan, proposal, report)
    except Exception as exc:
        _fail_run(cid, rid, exc)


def verify_research_candidate(cid, rid):
    with SessionLocal() as db:
        candidate, run = db.get(Candidate, cid), db.get(ResearchRun, rid)
        plan = RoutePlan.model_validate_json(run.plan)
        proposal = ResearchProposal.model_validate_json(run.proposals)
        profile = {
            'name': candidate.name, 'cv': candidate.raw_cv_text,
            'german_level': candidate.language_level, 'profile_version': run.profile_version,
            'authorized_facts': authorized_facts_for_stage(db, cid, 'verify', run.profile_version),
        }
        sources = evidence_records(db, rid)
        tools = ResearchTools(rid, profile, fact_sources=authorized_quote_sources(db, cid, run.profile_version))
        execution_mode = run.mode or candidate.mode
    if execution_mode == 'demo':
        report = VerificationReport(reviews=[], limitations=proposal.limitations)
    else:
        report = run_loop(
            rid, 'verify',
            'Independently verify every option requirement exactly once. Check exact source support, applicability, freshness, contradictions and missing facts. Source support never proves eligibility. Request director review; never approve.',
            {'profile': profile, 'proposal': proposal.model_dump(), 'evidence': sources},
            VerificationReport, tools, ('read_evidence', 'compare_requirements', 'request_human_review'),
        )
    finish_verification(cid, rid, plan, proposal, report)


def finish_verification(cid, rid, plan, proposal, report):
    with SessionLocal() as db:
        candidate, run = db.get(Candidate, cid), db.get(ResearchRun, rid)
        verification = verify_mechanically(db, run, candidate, proposal, report)
        run.plan, run.proposals, run.verification = plan.model_dump_json(), proposal.model_dump_json(), json.dumps(verification)
        run.stage = 'review'
        final_status = 'awaiting_approval' if verification['eligible_option_ids'] else 'needs_review'
        run.status = final_status
        calls = list(db.scalars(select(ToolExecution).where(ToolExecution.run_id == rid).order_by(ToolExecution.id)))
        tool_questions = [
            json.loads(c.arguments).get('question', '')
            for c in calls
            if c.name == 'request_human_review' and c.result and not json.loads(c.result).get('error')
        ]
        from .models import IntakeBrief
        if not db.scalar(select(IntakeBrief.id).where(IntakeBrief.assessment_id == rid)):
            sync_assessment_questions(db, cid, rid, [*plan.missing_profile_information, *tool_questions])
        if candidate.profile_version != run.profile_version:
            run.is_outdated = True
            run.outdated_reason = 'Candidate facts changed while this assessment was running. Request reassessment.'
        if candidate.active_run_id == rid:
            existing_score = db.scalar(select(OpportunityScore).where(OpportunityScore.candidate_id == cid))
            s = plan.scores
            if existing_score:
                existing_score.direct_work = s.direct_work_score
                existing_score.masters_score = s.masters_placement_score
                existing_score.bachelors_score = s.bachelors_placement_score
                existing_score.ausbildung_score = s.ausbildung_placement_score
                existing_score.monetization_strategy = s.strategic_monetization_flag
            else:
                db.add(OpportunityScore(candidate_id=cid, direct_work=s.direct_work_score, masters_score=s.masters_placement_score,
                    bachelors_score=s.bachelors_placement_score, ausbildung_score=s.ausbildung_placement_score, monetization_strategy=s.strategic_monetization_flag))
            candidate.current_status = final_status
            log(db, cid, 'Evidence verifier', f"Assessment v{run.version}: {len(verification['eligible_option_ids'])} options passed source checks. Human approval is required; eligibility remains undetermined.")
        append_timeline(db, cid, 'assessment_ready', 'Evidence verifier', f"Assessment v{run.version} finished ({final_status.replace('_', ' ')}): {len(verification['eligible_option_ids'])} source-supported option(s).", assessment_id=rid, profile_version=run.profile_version)
        db.commit()


def eligible_now(db, run, candidate):
    if not run.proposals or not run.verification:
        return []
    proposal = ResearchProposal.model_validate_json(run.proposals)
    saved = json.loads(run.verification)
    report = VerificationReport.model_validate({k: saved[k] for k in ('reviews', 'limitations')})
    return verify_mechanically(db, run, candidate, proposal, report)['eligible_option_ids']


def draft_research_candidate(cid, run_id=None, expected_profile_version=None):
    rid = run_id
    try:
        with SessionLocal() as db:
            candidate = db.get(Candidate, cid)
            run = get_run(db, cid, run_id)
            if not candidate or not run:
                return
            rid = run.id
            if candidate.active_run_id not in (None, rid):
                return
            if run.is_outdated or run.profile_version != candidate.profile_version:
                return
            if expected_profile_version is not None and (candidate.profile_version != expected_profile_version or run.profile_version != expected_profile_version):
                return
            if run.approved_profile_version is not None and run.approved_profile_version != candidate.profile_version:
                return
            changed = db.execute(
                update(Candidate)
                .where(
                    Candidate.id == cid,
                    Candidate.current_status == 'approved',
                    Candidate.profile_version == run.profile_version,
                )
                .values(current_status='drafting', active_run_id=rid)
            )
            if changed.rowcount != 1:
                db.rollback()
                return
            run.status = 'drafting'
            ids = json.loads(run.approved_ids or '[]')
            if not ids or not set(ids) <= set(eligible_now(db, run, candidate)):
                raise RuntimeError('Approved options no longer pass source checks; refresh research and review again')
            options = [o for o in json.loads(run.proposals)['options'] if o['id'] in ids]
            draft_facts = authorized_facts_for_stage(
                db, cid, 'draft', run.profile_version, tracks=[o['track'] for o in options]
            )
            fact_sources = authorized_quote_sources(db, cid, run.profile_version)
            profile = {
                'name': candidate.name,
                'cv': candidate.raw_cv_text,
                'german_level': candidate.language_level,
                'profile_version': run.profile_version,
                'authorized_facts': draft_facts,
            }
            payload = {'profile': profile, 'approved_options': options, 'evidence': evidence_records(db, rid), 'human_review_note': run.review_note}
            db.commit()
        dossier = run_loop(rid, 'draft', 'Draft only for the human-approved options. Adapt motivation letter, cover letter and enquiry email to the approved academic, vocational, employment or migration research tracks. For a route where a letter is not appropriate, provide an explicitly labelled preparation note instead. Use supplied candidate facts and cited sources only. Distinguish verified documents from self-reported statements. Preserve unresolved questions, include source URLs, and use placeholders for missing information. Do not imply admission, recognition, job offer, visa approval or guaranteed eligibility. Do not send anything.',
                           payload, Dossier, ResearchTools(rid, profile, fact_sources=fact_sources), ('read_evidence',))
        with SessionLocal() as db:
            candidate, run = db.get(Candidate, cid), db.get(ResearchRun, rid)
            if (
                not candidate
                or not run
                or candidate.active_run_id != rid
                or candidate.profile_version != run.profile_version
                or run.is_outdated
            ):
                if candidate and run:
                    append_timeline(
                        db,
                        cid,
                        'stale_draft_blocked',
                        'System',
                        f'Blocked stale draft release from assessment v{run.version}; active assessment or profile version changed.',
                        assessment_id=rid,
                        profile_version=candidate.profile_version,
                    )
                    db.commit()
                return
            db.execute(delete(GeneratedDossier).where(GeneratedDossier.candidate_id == cid, GeneratedDossier.run_id == rid))
            for kind, content in dossier.model_dump().items():
                db.add(GeneratedDossier(candidate_id=cid, run_id=rid, document_type=kind, content=content, is_approved_by_human=True))
            candidate.current_status = 'completed'
            run.status = 'completed'
            run.stage = 'completed'
            log(db, cid, 'Dossier specialist', f'Assessment v{run.version}: route-specific drafts ready. No applications or messages sent.')
            append_timeline(db, cid, 'drafts_completed', 'Dossier specialist', f'Assessment v{run.version} drafts completed for approved options.', assessment_id=rid, profile_version=run.profile_version)
            db.commit()
    except Exception as exc:
        _fail_run(cid, rid, exc)


def research_detail(db, cid, run_id=None):
    run = get_run(db, cid, run_id)
    if not run:
        return None
    candidate = db.get(Candidate, cid)
    calls = list(db.scalars(select(ToolExecution).where(ToolExecution.run_id == run.id).order_by(ToolExecution.id)))
    verification = json.loads(run.verification) if run.verification else None
    if verification is not None:
        verification['eligible_option_ids'] = eligible_now(db, run, candidate)
    return {
        'assessment_id': run.id,
        'version': run.version,
        'profile_version': run.profile_version,
        'status': run.status,
        'mode': run.mode or (candidate.mode if candidate else 'demo'),
        'is_active': candidate is not None and candidate.active_run_id == run.id,
        'is_outdated': bool(run.is_outdated),
        'outdated_reason': run.outdated_reason,
        'superseded_by_run_id': run.superseded_by_run_id,
        'approved_profile_version': run.approved_profile_version,
        'created_at': run.created_at,
        'stage': run.stage,
        'plan': json.loads(run.plan) if run.plan else None,
        'proposal': json.loads(run.proposals) if run.proposals else None,
        'verification': verification,
        'approved_ids': json.loads(run.approved_ids or '[]'),
        'review_note': run.review_note,
        'evidence': evidence_records(db, run.id),
        'questions': [json.loads(c.arguments).get('question', '') for c in calls if c.name == 'request_human_review' and c.result and not json.loads(c.result).get('error')],
        'tools': [{'name': c.name, 'stage': c.stage, 'created_at': c.created_at,
                   'status': 'pending' if not c.result else 'error' if json.loads(c.result).get('error') else 'completed'} for c in calls],
        'budget': {'steps': run.steps, 'max_steps': MAX_STEPS, 'tokens': run.tokens, 'max_tokens': MAX_TOKENS,
                   'elapsed_seconds': run.elapsed_seconds, 'max_seconds': MAX_SECONDS},
    }
