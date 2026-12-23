"""Fence every coordinated database transaction, including tool receipts and checkpoints."""
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timedelta, timezone
from sqlalchemy import event, text
from .database import SessionLocal

CURRENT_ASSIGNMENT = ContextVar('moveagent_assignment', default=None)
CURRENT_SPENDING_METADATA = ContextVar('moveagent_spending_metadata', default=False)
LEASE_SECONDS = 120


class StaleAssignment(RuntimeError):
    pass


def lease_deadline():
    return (datetime.now(timezone.utc) + timedelta(seconds=LEASE_SECONDS)).isoformat()


@contextmanager
def assignment_scope(assignment_id, token):
    marker = CURRENT_ASSIGNMENT.set((assignment_id, token))
    try:
        yield
    finally:
        CURRENT_ASSIGNMENT.reset(marker)


@event.listens_for(SessionLocal, 'after_begin')
def fence_assignment(session, transaction, connection):
    if CURRENT_SPENDING_METADATA.get():
        return
    scope = CURRENT_ASSIGNMENT.get()
    if scope is None:
        return
    # SQLite serializes validation and writes against profile changes and lease claims.
    connection.exec_driver_sql('BEGIN IMMEDIATE')
    assignment_id, token = scope
    row = connection.execute(text('''
        SELECT a.*, c.active_run_id, c.profile_version AS current_profile_version,
               r.is_outdated, r.profile_version AS run_profile_version,
               r.candidate_id AS run_candidate_id,
               d.lease_token AS worker_token, d.lease_until AS worker_until
        FROM department_assignments a
        JOIN candidates c ON c.id = a.candidate_id
        JOIN research_runs r ON r.id = a.assessment_id
        JOIN dispatch_control d ON d.id = 1
        WHERE a.id = :id
    '''), {'id': assignment_id}).mappings().first()
    current_time = datetime.now(timezone.utc).isoformat()
    if (not row or row['state'] != 'running' or row['lease_token'] != token
            or not row['lease_until'] or row['lease_until'] <= current_time
            or row['worker_token'] != token or not row['worker_until'] or row['worker_until'] <= current_time
            or row['active_run_id'] != row['assessment_id'] or row['is_outdated']
            or row['run_candidate_id'] != row['candidate_id']
            or row['current_profile_version'] != row['profile_version']
            or row['run_profile_version'] != row['profile_version']):
        raise StaleAssignment('Assignment lease or assessment/profile is stale; reassess before continuing.')
    deadline = lease_deadline()
    connection.execute(text('UPDATE department_assignments SET lease_until=:deadline WHERE id=:id'),
                       {'deadline': deadline, 'id': assignment_id})
    connection.execute(text('UPDATE dispatch_control SET lease_until=:deadline WHERE id=1'),
                       {'deadline': deadline})
