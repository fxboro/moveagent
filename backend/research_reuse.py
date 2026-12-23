"""Carry forward only independent, still-fresh research into a new assessment."""
import hashlib
import json
from datetime import datetime, timezone
from sqlalchemy import select
from .models import AgentCheckpoint, Evidence, IntakeRoute, ResearchRun, SourceDocument
from .schemas import ResearchProposal
from .case_memory import append_timeline
from .research_tools import source_url


def reusable_options(db, run, plan):
    checkpoint = db.scalar(select(AgentCheckpoint).where(
        AgentCheckpoint.run_id == run.id, AgentCheckpoint.stage == 'carry_research'))
    if checkpoint:
        return ResearchProposal.model_validate_json(checkpoint.result)
    previous = db.scalar(select(ResearchRun).where(
        ResearchRun.candidate_id == run.candidate_id,
        ResearchRun.superseded_by_run_id == run.id))
    empty = ResearchProposal(options=[], unavailable_tracks=[], limitations=[])
    if not previous or previous.mode != run.mode or previous.profile_version >= run.profile_version or not previous.proposals:
        return empty
    requested = {r.track for r in plan.recommendations}
    old_routes = list(db.scalars(select(IntakeRoute).where(
        IntakeRoute.assessment_id == previous.id, IntakeRoute.candidate_id == run.candidate_id,
        IntakeRoute.state != 'needs_refresh')))
    permitted = {r.track for r in old_routes} & requested
    proposal = ResearchProposal.model_validate_json(previous.proposals)
    documents, evidence, candidates, candidate_evidence_ids = {}, {}, {}, {}
    for track in permitted:
        options = [o for o in proposal.options if o.track == track]
        if not options:
            continue
        valid = True
        track_evidence_ids = set()
        for option in options:
            for requirement in option.requirements:
                track_evidence_ids.update(requirement.evidence_ids)
            if option.programme:
                for name in (
                    'institution', 'degree', 'intake', 'application_channel',
                    'subject_requirements', 'credit_requirements', 'credit_equivalence',
                    'language_requirements', 'fees', 'deadlines',
                ):
                    value = getattr(option.programme, name)
                    for claim in value if isinstance(value, list) else [value]:
                        track_evidence_ids.update(claim.evidence_ids)
                track_evidence_ids.update(citation.evidence_id for citation in option.programme.citations)
        for eid in track_evidence_ids:
            item = db.get(Evidence, eid)
            document = db.get(SourceDocument, item.document_id) if item else None
            if not item or not document or item.run_id != previous.id or document.run_id != previous.id:
                valid = False
                continue
            try:
                source_url(document.url, resolve=False)
                age = (datetime.now(timezone.utc) - datetime.fromisoformat(document.retrieved_at)).total_seconds()
                if (not -60 <= age <= 86400 or document.method not in ('http', 'browser')
                        or hashlib.sha256(document.content.encode()).hexdigest() != document.content_hash
                        or item.excerpt not in document.content):
                    valid = False
            except (ValueError, TypeError):
                valid = False
            documents[document.id], evidence[item.id] = document, item
        if valid:
            candidates[track] = options
            candidate_evidence_ids[track] = track_evidence_ids
    if not candidates:
        return empty
    mapping, doc_mapping, carried = {}, {}, []
    for track, options in candidates.items():
        for eid in candidate_evidence_ids[track]:
            if eid in mapping:
                continue
            item = evidence[eid]
            if item.document_id not in doc_mapping:
                source = documents[item.document_id]
                clone = SourceDocument(
                    run_id=run.id, url=source.url, title=source.title, content=source.content,
                    content_hash=source.content_hash, retrieved_at=source.retrieved_at, method=source.method)
                db.add(clone)
                db.flush()
                doc_mapping[item.document_id] = clone.id
            clone = Evidence(run_id=run.id, document_id=doc_mapping[item.document_id],
                             claim=item.claim, excerpt=item.excerpt, created_at=item.created_at)
            db.add(clone)
            db.flush()
            mapping[eid] = clone.id
        for option in options:
            copied = option.model_copy(deep=True)
            for requirement in copied.requirements:
                ids = []
                for eid in requirement.evidence_ids:
                    if eid not in mapping:
                        item = evidence[eid]
                        if item.document_id not in doc_mapping:
                            source = documents[item.document_id]
                            clone = SourceDocument(
                                run_id=run.id, url=source.url, title=source.title, content=source.content,
                                content_hash=source.content_hash, retrieved_at=source.retrieved_at, method=source.method)
                            db.add(clone)
                            db.flush()
                            doc_mapping[item.document_id] = clone.id
                        clone = Evidence(run_id=run.id, document_id=doc_mapping[item.document_id],
                                         claim=item.claim, excerpt=item.excerpt, created_at=item.created_at)
                        db.add(clone)
                        db.flush()
                        mapping[eid] = clone.id
                    ids.append(mapping[eid])
                requirement.evidence_ids = ids
            if copied.programme:
                for name in (
                    'institution', 'degree', 'intake', 'application_channel',
                    'subject_requirements', 'credit_requirements', 'credit_equivalence',
                    'language_requirements', 'fees', 'deadlines',
                ):
                    value = getattr(copied.programme, name)
                    claims = value if isinstance(value, list) else [value]
                    for claim in claims:
                        claim.evidence_ids = [mapping[eid] for eid in claim.evidence_ids]
                copied.programme.citations = [
                    citation.model_copy(update={'evidence_id': mapping[citation.evidence_id]})
                    for citation in copied.programme.citations
                ]
            carried.append(copied)
        route = db.scalar(select(IntakeRoute).where(IntakeRoute.assessment_id == run.id, IntakeRoute.track == track))
        route.reused_from_assessment_id = previous.id
    append_timeline(
        db, run.candidate_id, 'independent_research_reused', 'Chief of Staff',
        'Retained independent research for: ' + ', '.join(sorted(candidates)) + '. Source dates unchanged; fresh QA and director approval still required.',
        assessment_id=run.id, profile_version=run.profile_version,
        details={'from_assessment_id': previous.id, 'evidence_id_map': mapping,
                 'document_id_map': doc_mapping, 'tracks': sorted(candidates)},
    )
    result = ResearchProposal(options=carried, unavailable_tracks=[],
                              limitations=['Independent research reused with original source dates; approval and QA are not inherited.'])
    db.add(AgentCheckpoint(run_id=run.id, stage='carry_research', messages='[]', result=result.model_dump_json()))
    return result
