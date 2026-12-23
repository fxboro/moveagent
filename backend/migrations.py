from sqlalchemy import Engine, text

CASE_INBOX_MIGRATION = '20261215_case_inbox_fields'
CANDIDATE_MEMORY_MIGRATION = '20261215_candidate_memory_versioned_assessments'
DEPARTMENT_COORDINATION_MIGRATION = '20261216_department_coordination'
CANDIDATE_INTELLIGENCE_MIGRATION = '20261216_candidate_intelligence'
MODEL_GATEWAY_MIGRATION = '20261217_model_gateway'
ROUTING_SPENDING_MIGRATION = '20261223_routing_spending'
UNIVERSITY_PROGRAMME_GATEWAY_MIGRATION = '20261224_university_programme_gateway'


def upgrade_routing_spending(engine: Engine):
    from .models import (
        ModelRoutingPolicy, ModelPolicyHistory, SpendingCeiling,
        ModelSpendingLedger, ModelUsage,
    )
    import json
    import os
    with engine.begin() as connection:
        connection.execute(text(
            'CREATE TABLE IF NOT EXISTS schema_migrations '
            '(id TEXT PRIMARY KEY, applied_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)'
        ))
        for model in (ModelRoutingPolicy, ModelPolicyHistory, SpendingCeiling,
                      ModelSpendingLedger, ModelUsage):
            model.__table__.create(connection, checkfirst=True)
        connection.execute(text(
            'INSERT OR IGNORE INTO spending_ceilings (id, daily_micro_usd, monthly_micro_usd, hard, updated_at) '
            'VALUES (1, NULL, NULL, 0, CURRENT_TIMESTAMP)'
        ))
        compatible_model = os.getenv('OPENAI_MODEL', 'gpt-4o')
        compatible = (
            ('compatibility-intake', 'intake', 'candidate_intelligence', compatible_model, True),
            ('compatibility-chief-plan', 'chief_plan', 'candidate_intelligence', compatible_model, True),
            ('compatibility-chief-plan-global', 'chief_plan', None, compatible_model, True),
            ('compatibility-research', 'research', 'university_placement', compatible_model, True),
            ('compatibility-verify', 'verify', 'quality_assurance', compatible_model, True),
            ('compatibility-draft', 'draft', None, compatible_model, True),
            ('compatibility-legacy', 'legacy', None, compatible_model, True),
        )
        for key, operation, department, model_name, enabled in compatible:
            exists = connection.execute(text(
                'SELECT count(*) FROM model_routing_policies '
                'WHERE operation=:operation AND ((department=:department) OR (department IS NULL AND :department IS NULL))'
            ), {'operation': operation, 'department': department}).scalar_one()
            if not exists:
                connection.execute(text(
                    'INSERT INTO model_routing_policies '
                    '(key, version, operation, department, provider, model, protocol, capabilities, '
                    'data_permissions, estimated_price, preference, enabled, active, reason, created_at) '
                    'VALUES (:key, :version, :operation, :department, :provider, :model, :protocol, '
                    ':capabilities, :data_permissions, :estimated_price, :preference, :enabled, :active, :reason, CURRENT_TIMESTAMP)'
                ), {
                    'key': key,
                    'version': 'compatibility-v1',
                    'operation': operation,
                    'department': department,
                    'provider': 'openai',
                    'model': model_name,
                    'protocol': 'openai-chat-completions',
                    'capabilities': json.dumps(['tool_calls', 'structured_output']),
                    'data_permissions': json.dumps({
                        'cloud_authorized': True,
                        'hybrid': True,
                        'local_only': False,
                    }),
                    'estimated_price': json.dumps({}),
                    'preference': 100,
                    'enabled': 1 if enabled else 0,
                    'active': 1 if enabled else 0,
                    'reason': 'Retained existing tested OpenAI-compatible route until an explicit director switch.',
                })
        connection.execute(text(
            "UPDATE model_routing_policies "
            "SET capabilities='[\"tool_calls\",\"structured_output\",\"separate_qa_context\"]' "
            "WHERE operation='verify'"
        ))
        for operation in ('local_extraction', 'economical_routine', 'standard_research',
                          'standard_planning', 'complex_review', 'visual_analysis'):
            exists = connection.execute(text(
                'SELECT count(*) FROM model_routing_policies WHERE operation=:operation'
            ), {'operation': operation}).scalar_one()
            if not exists:
                connection.execute(text(
                    'INSERT INTO model_routing_policies '
                    '(key, version, operation, department, provider, model, protocol, capabilities, '
                    'data_permissions, estimated_price, preference, enabled, active, reason, created_at) '
                    'VALUES (:key, :version, :operation, :department, :provider, :model, :protocol, '
                    ':capabilities, :data_permissions, :estimated_price, :preference, :enabled, :active, :reason, CURRENT_TIMESTAMP)'
                ), {
                    'key': f'unassigned-{operation}',
                    'version': 'policy-v1',
                    'operation': operation,
                    'department': None,
                    'provider': 'none',
                    'model': 'unassigned',
                    'protocol': 'none',
                    'capabilities': json.dumps([]),
                    'data_permissions': json.dumps({'cloud_authorized': False, 'hybrid': False, 'local_only': True}),
                    'estimated_price': json.dumps({}),
                    'preference': 100,
                    'enabled': 0,
                    'active': 0,
                    'reason': 'Planned route is unassigned and has no handler. It will not dispatch or spend.',
                })
        connection.execute(text(
            'INSERT OR IGNORE INTO schema_migrations (id) VALUES (:id)'
        ), {'id': ROUTING_SPENDING_MIGRATION})


def downgrade_routing_spending(engine: Engine):
    from .models import (
        ModelUsage, ModelSpendingLedger, SpendingCeiling,
        ModelPolicyHistory, ModelRoutingPolicy,
    )
    with engine.begin() as connection:
        active = connection.execute(text(
            "SELECT count(*) FROM department_assignments WHERE state='running'"
        )).scalar_one()
        if active:
            raise RuntimeError('Stop the local worker before rolling back routing and spending.')
        for model in (ModelUsage, ModelSpendingLedger, SpendingCeiling,
                      ModelPolicyHistory, ModelRoutingPolicy):
            model.__table__.drop(connection, checkfirst=True)
        connection.execute(text(
            'DELETE FROM schema_migrations WHERE id=:id'
        ), {'id': ROUTING_SPENDING_MIGRATION})


def upgrade_university_programme_gateway(engine: Engine):
    from .models import ModelRoutingPolicy
    import json
    import os
    with engine.begin() as connection:
        connection.execute(text(
            'CREATE TABLE IF NOT EXISTS schema_migrations '
            '(id TEXT PRIMARY KEY, applied_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)'
        ))
        ModelRoutingPolicy.__table__.create(connection, checkfirst=True)
        exists = connection.execute(text(
            'SELECT count(*) FROM model_routing_policies '
            "WHERE operation='university_programme_research' "
            "AND department='university_placement'"
        )).scalar_one()
        if not exists:
            connection.execute(text(
                'INSERT INTO model_routing_policies '
                '(key, version, operation, department, provider, model, protocol, capabilities, '
                'data_permissions, estimated_price, preference, enabled, active, reason, created_at) '
                'VALUES (:key, :version, :operation, :department, :provider, :model, :protocol, '
                ':capabilities, :data_permissions, :estimated_price, :preference, :enabled, :active, :reason, CURRENT_TIMESTAMP)'
            ), {
                'key': 'compatibility-university-programme-research',
                'version': 'compatibility-v1',
                'operation': 'university_programme_research',
                'department': 'university_placement',
                'provider': 'openai',
                'model': os.getenv('OPENAI_MODEL', 'gpt-4o'),
                'protocol': 'openai-chat-completions',
                'capabilities': json.dumps(['tool_calls', 'structured_output', 'external_tools']),
                'data_permissions': json.dumps({
                    'cloud_authorized': True, 'hybrid': True, 'local_only': False,
                }),
                'estimated_price': json.dumps({}),
                'preference': 100,
                'enabled': 1,
                'active': 1,
                'reason': 'Retains the tested compatible route; switching requires an explicit director policy edit.',
            })
        connection.execute(text(
            'INSERT OR IGNORE INTO schema_migrations (id) VALUES (:id)'
        ), {'id': UNIVERSITY_PROGRAMME_GATEWAY_MIGRATION})


def downgrade_university_programme_gateway(engine: Engine):
    with engine.begin() as connection:
        active = connection.execute(text(
            "SELECT count(*) FROM department_assignments WHERE state='running'"
        )).scalar_one()
        if active:
            raise RuntimeError('Stop the local worker before rolling back University Placement routing.')
        seeded = connection.execute(text(
            "SELECT id FROM model_routing_policies WHERE key='compatibility-university-programme-research'"
        )).all()
        for (policy_id,) in seeded:
            has_history = connection.execute(text(
                'SELECT count(*) FROM model_policy_history WHERE policy_id=:id'
            ), {'id': policy_id}).scalar_one()
            has_usage = connection.execute(text(
                "SELECT count(*) FROM model_spending_ledger WHERE operation='university_programme_research'"
            )).scalar_one()
            has_pin = connection.execute(text(
                "SELECT count(*) FROM model_route_pins WHERE operation='university_programme_research'"
            )).scalar_one()
            if has_history or has_usage or has_pin:
                raise RuntimeError('Disable the operation and retain its policy, ledger and checkpoint history; rollback is not data-safe.')
            connection.execute(text('DELETE FROM model_routing_policies WHERE id=:id'), {'id': policy_id})
        connection.execute(text(
            'DELETE FROM schema_migrations WHERE id=:id'
        ), {'id': UNIVERSITY_PROGRAMME_GATEWAY_MIGRATION})


def upgrade_model_gateway(engine: Engine):
    from .models import ModelRoutePin
    with engine.begin() as connection:
        ModelRoutePin.__table__.create(connection, checkfirst=True)
        connection.execute(text('INSERT OR IGNORE INTO schema_migrations (id) VALUES (:id)'),
                           {'id': MODEL_GATEWAY_MIGRATION})


def downgrade_model_gateway(engine: Engine):
    from .models import ModelRoutePin
    with engine.begin() as connection:
        if connection.execute(text(
            "SELECT count(*) FROM department_assignments WHERE state='running'"
        )).scalar_one():
            raise RuntimeError('Stop the local worker before rolling back the model gateway.')
        ModelRoutePin.__table__.drop(connection, checkfirst=True)
        connection.execute(text('DELETE FROM schema_migrations WHERE id=:id'),
                           {'id': MODEL_GATEWAY_MIGRATION})


def upgrade_candidate_intelligence(engine: Engine):
    from .models import IntakeBrief, FactProposal, IntakeRoute
    with engine.begin() as connection:
        for model in (IntakeBrief, FactProposal, IntakeRoute):
            model.__table__.create(connection, checkfirst=True)
        connection.execute(text('INSERT OR IGNORE INTO schema_migrations (id) VALUES (:id)'),
                           {'id': CANDIDATE_INTELLIGENCE_MIGRATION})


def downgrade_candidate_intelligence(engine: Engine):
    from .models import IntakeBrief, FactProposal, IntakeRoute
    with engine.begin() as connection:
        if connection.execute(text(
            "SELECT count(*) FROM department_assignments WHERE state='running'"
        )).scalar_one():
            raise RuntimeError('Stop the local worker before rolling back Candidate Intelligence.')
        for model in (IntakeRoute, FactProposal, IntakeBrief):
            model.__table__.drop(connection, checkfirst=True)
        connection.execute(text('DELETE FROM schema_migrations WHERE id=:id'),
                           {'id': CANDIDATE_INTELLIGENCE_MIGRATION})


def upgrade_department_coordination(engine: Engine):
    from .models import AssignmentEvent, DepartmentAssignment, DispatchControl
    with engine.begin() as connection:
        for model in (DepartmentAssignment, AssignmentEvent, DispatchControl):
            model.__table__.create(connection, checkfirst=True)
        connection.execute(text(
            'INSERT OR IGNORE INTO dispatch_control (id, paused) VALUES (1, 0)'
        ))
        connection.execute(text(
            'INSERT OR IGNORE INTO schema_migrations (id) VALUES (:id)'
        ), {'id': DEPARTMENT_COORDINATION_MIGRATION})


def downgrade_department_coordination(engine: Engine):
    from .models import AssignmentEvent, DepartmentAssignment, DispatchControl
    with engine.begin() as connection:
        active = connection.execute(text(
            "SELECT count(*) FROM department_assignments WHERE state='running'"
        )).scalar_one()
        if active:
            raise RuntimeError('Stop the local worker before rolling back coordination.')
        for model in (AssignmentEvent, DepartmentAssignment, DispatchControl):
            model.__table__.drop(connection, checkfirst=True)
        connection.execute(text('DELETE FROM schema_migrations WHERE id=:id'),
                           {'id': DEPARTMENT_COORDINATION_MIGRATION})


def _columns(connection, table):
    return {row[1] for row in connection.execute(text(f'PRAGMA table_info({table})'))}


def _tables(connection):
    return {
        row[0]
        for row in connection.execute(
            text("SELECT name FROM sqlite_master WHERE type='table'")
        )
    }


def _has_unique_candidate_id(connection):
    indexes = connection.execute(text('PRAGMA index_list(research_runs)')).all()
    for row in indexes:
        idx_name, is_unique = row[1], row[2]
        if is_unique:
            cols = [c[2] for c in connection.execute(text(f'PRAGMA index_info("{idx_name}")')).all()]
            if cols == ['candidate_id']:
                return True
    return False


def upgrade_case_inbox(engine: Engine):
    with engine.begin() as connection:
        connection.execute(text(
            'CREATE TABLE IF NOT EXISTS schema_migrations '
            '(id TEXT PRIMARY KEY, applied_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)'
        ))
        columns = _columns(connection, 'candidates')
        if 'responsible_role' not in columns:
            connection.execute(text('ALTER TABLE candidates ADD COLUMN responsible_role VARCHAR'))
        if 'due_at' not in columns:
            connection.execute(text('ALTER TABLE candidates ADD COLUMN due_at VARCHAR'))
        connection.execute(text(
            'INSERT OR IGNORE INTO schema_migrations (id) VALUES (:id)'
        ), {'id': CASE_INBOX_MIGRATION})


def downgrade_case_inbox(engine: Engine):
    with engine.begin() as connection:
        columns = _columns(connection, 'candidates')
        if 'due_at' in columns:
            connection.execute(text('ALTER TABLE candidates DROP COLUMN due_at'))
        if 'responsible_role' in columns:
            connection.execute(text('ALTER TABLE candidates DROP COLUMN responsible_role'))
        connection.execute(text(
            'CREATE TABLE IF NOT EXISTS schema_migrations '
            '(id TEXT PRIMARY KEY, applied_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)'
        ))
        connection.execute(text(
            'DELETE FROM schema_migrations WHERE id = :id'
        ), {'id': CASE_INBOX_MIGRATION})


def upgrade_candidate_memory(engine: Engine):
    raw = engine.raw_connection()
    try:
        raw.execute('PRAGMA foreign_keys=OFF')
        cursor = raw.cursor()
        cursor.execute('BEGIN')
        cursor.execute(
            'CREATE TABLE IF NOT EXISTS schema_migrations '
            '(id TEXT PRIMARY KEY, applied_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)'
        )
        tables = {
            row[0]
            for row in cursor.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        }
        if 'candidates' in tables:
            cand_cols = {row[1] for row in cursor.execute('PRAGMA table_info(candidates)').fetchall()}
            if 'profile_version' not in cand_cols:
                cursor.execute('ALTER TABLE candidates ADD COLUMN profile_version INTEGER NOT NULL DEFAULT 1')
            if 'active_run_id' not in cand_cols:
                cursor.execute('ALTER TABLE candidates ADD COLUMN active_run_id INTEGER')

        if 'generated_dossiers' in tables:
            dos_cols = {row[1] for row in cursor.execute('PRAGMA table_info(generated_dossiers)').fetchall()}
            if 'run_id' not in dos_cols:
                cursor.execute('ALTER TABLE generated_dossiers ADD COLUMN run_id INTEGER REFERENCES research_runs(id)')

        if 'research_runs' in tables:
            run_cols = {row[1] for row in cursor.execute('PRAGMA table_info(research_runs)').fetchall()}
            indexes = cursor.execute('PRAGMA index_list(research_runs)').fetchall()
            has_unique = False
            for row in indexes:
                if row[2]:
                    idx_cols = [c[2] for c in cursor.execute(f'PRAGMA index_info("{row[1]}")').fetchall()]
                    if idx_cols == ['candidate_id']:
                        has_unique = True
                        break
            required_cols = {
                'version', 'profile_version', 'status', 'mode', 'error',
                'is_outdated', 'outdated_reason', 'superseded_by_run_id', 'approved_profile_version',
            }
            if has_unique or not (required_cols <= run_cols):
                cursor.execute('''
                    CREATE TABLE research_runs_v2 (
                        id INTEGER PRIMARY KEY,
                        candidate_id INTEGER NOT NULL REFERENCES candidates(id),
                        version INTEGER NOT NULL DEFAULT 1,
                        profile_version INTEGER NOT NULL DEFAULT 1,
                        status VARCHAR NOT NULL DEFAULT 'queued',
                        mode VARCHAR,
                        error TEXT,
                        is_outdated BOOLEAN NOT NULL DEFAULT 0,
                        outdated_reason TEXT,
                        superseded_by_run_id INTEGER,
                        approved_profile_version INTEGER,
                        stage VARCHAR NOT NULL DEFAULT 'plan',
                        plan TEXT,
                        proposals TEXT,
                        verification TEXT,
                        approved_ids TEXT,
                        review_note TEXT,
                        steps INTEGER NOT NULL DEFAULT 0,
                        tokens INTEGER NOT NULL DEFAULT 0,
                        elapsed_seconds INTEGER NOT NULL DEFAULT 0,
                        created_at VARCHAR
                    )
                ''')
                version_expr = 'r.version' if 'version' in run_cols else '1'
                pv_expr = 'r.profile_version' if 'profile_version' in run_cols else '1'
                status_expr = 'r.status' if 'status' in run_cols else "COALESCE(c.current_status, 'queued')"
                mode_expr = 'r.mode' if 'mode' in run_cols else 'c.mode'
                error_expr = 'r.error' if 'error' in run_cols else 'c.error'
                outdated_expr = 'r.is_outdated' if 'is_outdated' in run_cols else '0'
                outdated_reason_expr = 'r.outdated_reason' if 'outdated_reason' in run_cols else 'NULL'
                superseded_expr = 'r.superseded_by_run_id' if 'superseded_by_run_id' in run_cols else 'NULL'
                approved_pv_expr = 'r.approved_profile_version' if 'approved_profile_version' in run_cols else 'NULL'
                cursor.execute(f'''
                    INSERT INTO research_runs_v2 (
                        id, candidate_id, version, profile_version, status, mode, error,
                        is_outdated, outdated_reason, superseded_by_run_id, approved_profile_version,
                        stage, plan, proposals, verification, approved_ids, review_note,
                        steps, tokens, elapsed_seconds, created_at
                    )
                    SELECT
                        r.id, r.candidate_id, {version_expr}, {pv_expr}, {status_expr}, {mode_expr}, {error_expr},
                        {outdated_expr}, {outdated_reason_expr}, {superseded_expr}, {approved_pv_expr},
                        r.stage, r.plan, r.proposals, r.verification, r.approved_ids, r.review_note,
                        r.steps, r.tokens, r.elapsed_seconds, r.created_at
                    FROM research_runs r
                    LEFT JOIN candidates c ON c.id = r.candidate_id
                ''')
                cursor.execute('DROP TABLE research_runs')
                cursor.execute('ALTER TABLE research_runs_v2 RENAME TO research_runs')
                cursor.execute('CREATE INDEX IF NOT EXISTS ix_research_runs_candidate_id ON research_runs(candidate_id)')

            if 'candidates' in tables:
                cursor.execute('''
                    UPDATE candidates
                    SET active_run_id = (
                        SELECT r.id FROM research_runs r
                        WHERE r.candidate_id = candidates.id
                        ORDER BY r.version DESC, r.id DESC
                        LIMIT 1
                    )
                    WHERE active_run_id IS NULL
                      AND EXISTS (SELECT 1 FROM research_runs r WHERE r.candidate_id = candidates.id)
                ''')
            if 'generated_dossiers' in tables:
                cursor.execute('''
                    UPDATE generated_dossiers
                    SET run_id = (
                        SELECT c.active_run_id FROM candidates c
                        WHERE c.id = generated_dossiers.candidate_id
                    )
                    WHERE run_id IS NULL
                      AND EXISTS (
                        SELECT 1 FROM candidates c
                        WHERE c.id = generated_dossiers.candidate_id AND c.active_run_id IS NOT NULL
                      )
                ''')

        cursor.execute('''
            CREATE TABLE IF NOT EXISTS candidate_facts (
                id INTEGER PRIMARY KEY,
                candidate_id INTEGER NOT NULL REFERENCES candidates(id),
                category VARCHAR NOT NULL,
                label VARCHAR NOT NULL,
                value TEXT,
                origin VARCHAR NOT NULL,
                recorded_date VARCHAR NOT NULL,
                verification_state VARCHAR NOT NULL DEFAULT 'unknown',
                source_quote TEXT,
                version INTEGER NOT NULL DEFAULT 1,
                supersedes_id INTEGER REFERENCES candidate_facts(id),
                superseded_by_id INTEGER REFERENCES candidate_facts(id),
                profile_version INTEGER NOT NULL DEFAULT 1,
                created_at VARCHAR NOT NULL
            )
        ''')
        cursor.execute('CREATE INDEX IF NOT EXISTS ix_candidate_facts_candidate_id ON candidate_facts(candidate_id)')

        cursor.execute('''
            CREATE TABLE IF NOT EXISTS case_timeline (
                id INTEGER PRIMARY KEY,
                candidate_id INTEGER NOT NULL REFERENCES candidates(id),
                assessment_id INTEGER REFERENCES research_runs(id),
                profile_version INTEGER NOT NULL DEFAULT 1,
                event_type VARCHAR NOT NULL,
                actor VARCHAR NOT NULL,
                summary TEXT NOT NULL,
                details TEXT,
                created_at VARCHAR NOT NULL
            )
        ''')
        cursor.execute('CREATE INDEX IF NOT EXISTS ix_case_timeline_candidate_id ON case_timeline(candidate_id)')

        cursor.execute('''
            CREATE TABLE IF NOT EXISTS case_questions (
                id INTEGER PRIMARY KEY,
                candidate_id INTEGER NOT NULL REFERENCES candidates(id),
                assessment_id INTEGER REFERENCES research_runs(id),
                category VARCHAR NOT NULL DEFAULT 'education',
                question TEXT NOT NULL,
                status VARCHAR NOT NULL DEFAULT 'open',
                answer_text TEXT,
                linked_fact_id INTEGER REFERENCES candidate_facts(id),
                answered_at VARCHAR,
                created_at VARCHAR NOT NULL
            )
        ''')
        cursor.execute('CREATE INDEX IF NOT EXISTS ix_case_questions_candidate_id ON case_questions(candidate_id)')

        cursor.execute(
            'INSERT OR IGNORE INTO schema_migrations (id) VALUES (?)',
            (CANDIDATE_MEMORY_MIGRATION,),
        )
        raw.commit()
        raw.execute('PRAGMA foreign_keys=ON')
    except Exception:
        raw.rollback()
        raw.execute('PRAGMA foreign_keys=ON')
        raise
    finally:
        raw.close()


def downgrade_candidate_memory(engine: Engine):
    raw = engine.raw_connection()
    try:
        raw.execute('PRAGMA foreign_keys=OFF')
        cursor = raw.cursor()
        cursor.execute('BEGIN')
        cursor.execute('DROP TABLE IF EXISTS case_questions')
        cursor.execute('DROP TABLE IF EXISTS case_timeline')
        cursor.execute('DROP TABLE IF EXISTS candidate_facts')

        tables = {
            row[0]
            for row in cursor.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        }
        if 'generated_dossiers' in tables:
            dos_cols = {row[1] for row in cursor.execute('PRAGMA table_info(generated_dossiers)').fetchall()}
            if 'run_id' in dos_cols:
                cursor.execute('ALTER TABLE generated_dossiers DROP COLUMN run_id')

        if 'research_runs' in tables:
            keep_ids = {
                row[0]
                for row in cursor.execute('''
                    SELECT id FROM research_runs r
                    WHERE id = (
                        SELECT r2.id FROM research_runs r2
                        WHERE r2.candidate_id = r.candidate_id
                        ORDER BY r2.id DESC
                        LIMIT 1
                    )
                ''').fetchall()
            }
            for child in ('agent_checkpoints', 'tool_executions', 'evidence', 'source_documents'):
                if child in tables:
                    if keep_ids:
                        placeholders = ','.join('?' for _ in keep_ids)
                        cursor.execute(f'DELETE FROM {child} WHERE run_id NOT IN ({placeholders})', tuple(keep_ids))
                    else:
                        cursor.execute(f'DELETE FROM {child}')
            cursor.execute('''
                CREATE TABLE research_runs_v1 (
                    id INTEGER PRIMARY KEY,
                    candidate_id INTEGER NOT NULL UNIQUE REFERENCES candidates(id),
                    stage VARCHAR NOT NULL DEFAULT 'plan',
                    plan TEXT,
                    proposals TEXT,
                    verification TEXT,
                    approved_ids TEXT,
                    review_note TEXT,
                    steps INTEGER NOT NULL DEFAULT 0,
                    tokens INTEGER NOT NULL DEFAULT 0,
                    elapsed_seconds INTEGER NOT NULL DEFAULT 0,
                    created_at VARCHAR
                )
            ''')
            if keep_ids:
                placeholders = ','.join('?' for _ in keep_ids)
                cursor.execute(f'''
                    INSERT INTO research_runs_v1 (
                        id, candidate_id, stage, plan, proposals, verification,
                        approved_ids, review_note, steps, tokens, elapsed_seconds, created_at
                    )
                    SELECT
                        id, candidate_id, stage, plan, proposals, verification,
                        approved_ids, review_note, steps, tokens, elapsed_seconds, created_at
                    FROM research_runs
                    WHERE id IN ({placeholders})
                ''', tuple(keep_ids))
            cursor.execute('DROP TABLE research_runs')
            cursor.execute('ALTER TABLE research_runs_v1 RENAME TO research_runs')

        if 'candidates' in tables:
            cand_cols = {row[1] for row in cursor.execute('PRAGMA table_info(candidates)').fetchall()}
            if 'active_run_id' in cand_cols:
                cursor.execute('ALTER TABLE candidates DROP COLUMN active_run_id')
            if 'profile_version' in cand_cols:
                cursor.execute('ALTER TABLE candidates DROP COLUMN profile_version')

        cursor.execute(
            'CREATE TABLE IF NOT EXISTS schema_migrations '
            '(id TEXT PRIMARY KEY, applied_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)'
        )
        cursor.execute(
            'DELETE FROM schema_migrations WHERE id = ?',
            (CANDIDATE_MEMORY_MIGRATION,),
        )
        raw.commit()
        raw.execute('PRAGMA foreign_keys=ON')
    except Exception:
        raw.rollback()
        raw.execute('PRAGMA foreign_keys=ON')
        raise
    finally:
        raw.close()
