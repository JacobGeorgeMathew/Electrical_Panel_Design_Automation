"""PostgreSQL grants for the dedicated desktop application database."""

from sqlalchemy import text

from app.persistence import models
from app.persistence.desktop_profile import SetupError
from app.persistence.publication_guards import EXECUTION_FIELDS, JOB_FIELDS


INSERT_TABLES = frozenset('''
    projects questionnaire_sessions question_answers project_requirements requirement_sources
    design_documents design_document_snapshots document_stage_states stage_results jobs
    operation_batches document_operations project_revisions project_parameter_overrides
    cem_snapshots pdm_snapshots revision_output_manifests revision_output_snapshots
    revision_components cem_component_instances cem_terminal_instances cem_nets cem_conductors
    cem_net_terminals pdm_enclosures pdm_mounting_structures pdm_component_instances
    pdm_placements pdm_routes pdm_clearance_regions project_cad_instances validation_runs
    validation_results generated_artifacts revision_dependencies provenance cad_model_versions cad_assets
'''.split())
DELETE_TABLES = {'project_requirements', 'requirement_sources'}
UPDATE_TABLES = DELETE_TABLES | {'projects', 'design_documents', 'document_stage_states'}
COLUMN_UPDATES = {'jobs': EXECUTION_FIELDS, 'generated_artifacts': JOB_FIELDS}
READ_TABLES = frozenset(models.metadata.tables) | {'alembic_version'}


def verify_role(connection, name):
    safe = connection.scalar(text('''
        SELECT r.rolcanlogin
           AND NOT (r.rolsuper OR r.rolcreatedb OR r.rolcreaterole OR r.rolreplication OR r.rolbypassrls)
           AND NOT EXISTS (SELECT FROM pg_catalog.pg_auth_members WHERE member = r.oid)
           AND NOT EXISTS (SELECT FROM pg_catalog.pg_database WHERE datname = current_database() AND datdba = r.oid)
           AND NOT EXISTS (SELECT FROM pg_catalog.pg_namespace WHERE nspname = 'public' AND nspowner = r.oid)
           AND NOT EXISTS (SELECT FROM pg_catalog.pg_class c JOIN pg_catalog.pg_namespace n
                           ON n.oid = c.relnamespace WHERE n.nspname = 'public' AND c.relowner = r.oid)
           AND NOT has_database_privilege(r.oid, current_database(), 'CREATE')
           AND NOT has_schema_privilege(r.oid, 'public', 'CREATE')
        FROM pg_catalog.pg_roles r WHERE r.rolname = :name
    '''), {'name': name})
    if not safe:
        raise SetupError('RUNTIME_ROLE_UNSAFE')


def grant_runtime(connection, name):
    quote = connection.dialect.identifier_preparer.quote_identifier
    role = quote(name)
    database = quote(connection.scalar(text('SELECT current_database()')))
    connection.exec_driver_sql(f'GRANT CONNECT ON DATABASE {database} TO {role}')
    connection.exec_driver_sql(f'GRANT USAGE ON SCHEMA public TO {role}')
    for privilege, tables in (('SELECT', READ_TABLES), ('INSERT', INSERT_TABLES),
                              ('UPDATE', UPDATE_TABLES), ('DELETE', DELETE_TABLES)):
        names = ', '.join('public.' + quote(table) for table in sorted(tables))
        connection.exec_driver_sql(f'GRANT {privilege} ON TABLE {names} TO {role}')
    for table, columns in COLUMN_UPDATES.items():
        names = ', '.join(quote(column) for column in sorted(columns))
        connection.exec_driver_sql(f'GRANT UPDATE ({names}) ON TABLE public.{quote(table)} TO {role}')


def verify_grants(connection, name):
    verify_role(connection, name)
    rows = connection.execute(text('''
        SELECT c.relname,
            has_table_privilege(:name, c.oid, 'SELECT') AS can_read,
            has_any_column_privilege(:name, c.oid, 'INSERT') AS can_insert,
            has_table_privilege(:name, c.oid, 'INSERT') AS table_insert,
            has_table_privilege(:name, c.oid, 'DELETE') AS can_delete,
            has_table_privilege(:name, c.oid, 'UPDATE') AS table_update,
            has_table_privilege(:name, c.oid, 'TRUNCATE,TRIGGER,MAINTAIN')
                OR has_any_column_privilege(:name, c.oid, 'REFERENCES') AS extra,
            ARRAY(SELECT a.attname FROM pg_catalog.pg_attribute a WHERE a.attrelid = c.oid
                AND a.attnum > 0 AND NOT a.attisdropped
                AND has_column_privilege(:name, c.oid, a.attnum, 'UPDATE')) AS update_columns
        FROM pg_catalog.pg_class c JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname = 'public' AND c.relname = ANY(:tables) AND c.relkind IN ('r', 'p')
    '''), {'name': name, 'tables': sorted(READ_TABLES)}).mappings().all()
    if len(rows) != len(READ_TABLES):
        raise SetupError('RUNTIME_GRANTS_INVALID')
    for row in rows:
        table = row['relname']
        if (not row['can_read'] or row['extra']
                or row['can_insert'] != (table in INSERT_TABLES)
                or row['table_insert'] != (table in INSERT_TABLES)
                or row['can_delete'] != (table in DELETE_TABLES)
                or row['table_update'] != (table in UPDATE_TABLES)
                or (table not in UPDATE_TABLES and set(row['update_columns']) != COLUMN_UPDATES.get(table, set()))):
            raise SetupError('RUNTIME_GRANTS_INVALID')
