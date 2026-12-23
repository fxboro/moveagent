"""Code-owned role registry. Model output cannot change capabilities or enable roles."""
from .research_workflow import RESEARCH
from .intelligence import INTAKE_TOOLS


def _role(key, name, mission, inputs, output, measure, handler=None, tools=()):
    return {
        'id': key, 'name': name, 'mission': mission, 'inputs': inputs,
        'allowed_tools': list(tools), 'output_contract': output,
        'human_decision_boundary': 'Director alone approves drafting and final decisions; no eligibility, submission, messaging or permission changes.',
        'success_measure': measure, 'enabled': handler is not None,
        'implementation': 'operational' if handler else 'planned',
        'handler': handler, 'accountable_to': 'Managing director via Chief of Staff',
    }


DEPARTMENTS = (
    _role('candidate_intelligence', 'Candidate Intelligence',
          'Prepare a documented candidate intake brief.', ['Authorized case facts and documents'],
          'Versioned intake brief, proposed facts and route-scoped questions; Chief selects justified assignments',
          'Material unknowns explicitly recorded without blocking independent routes',
          handler='intake', tools=INTAKE_TOOLS),
    _role('university_placement', 'University Placement',
          'Research bachelor’s and master’s programmes plus existing mixed-placement routes through the declared shared gateway operation.',
          ['Current assessment, versioned facts, Chief of Staff route plan'],
          'Programme-level ResearchProposal with source-backed requirements, intake-specific options, gaps and next actions; at most ten total options',
          'Every recommended track addressed with sourced options or explicit unavailability; QA and director approval remain mandatory',
          handler='research', tools=RESEARCH),
    _role('ausbildung_placement', 'Ausbildung Placement',
          'Research vocational occupations and evidenced training positions.', ['Authorized training goals and qualifications'],
          'Conditional training options and source references', 'Open vacancies distinguished from occupation guidance'),
    _role('employment_placement', 'Employment Placement',
          'Research relevant role families and evidenced vacancies.', ['Authorized skills and career goals'],
          'Conditional vacancy shortlist and unknowns', 'No invented offers, salary or sponsorship'),
    _role('immigration_recognition', 'Immigration & Recognition',
          'Research recognition and conditional migration dependencies.', ['Authorized qualifications and route dependencies'],
          'Sourced dependency assessment for human interpretation', 'Material prerequisites linked to current official sources'),
    _role('documentation', 'Documentation',
          'Prepare director-approved documents; existing dossier builder remains on its legacy approval path.',
          ['Director-approved options only'], 'Versioned draft package',
          'No unapproved option or private internal note in exports'),
    _role('client_relations', 'Client Relations',
          'Prepare questions and follow-up drafts without sending.', ['Approved case questions'],
          'Draft-only contact and follow-up record', 'No untracked unanswered request'),
    _role('quality_assurance', 'Quality Assurance',
          'Independently verify proposed claims and request a director decision.',
          ['ResearchProposal, assessment-scoped evidence, authorized versioned facts'],
          'VerificationReport and director decision request; never approval',
          'Every requirement reviewed exactly once with mechanical provenance and freshness checks',
          handler='verify', tools=('read_evidence', 'compare_requirements', 'request_human_review')),
    _role('business_development', 'Business Development',
          'Develop approved de-identified business topics in a non-candidate workspace.',
          ['Approved de-identified business topics only'], 'Human-reviewed business draft',
          'Zero access to candidate facts, CVs or assessment evidence'),
)
REGISTRY = {role['id']: role for role in DEPARTMENTS}
