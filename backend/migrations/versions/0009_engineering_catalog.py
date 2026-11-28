"""Optional typed engineering evidence belongs to an immutable component version.

No backfill: legacy nominal specifications do not become reviewed evidence.
Full payload validation runs at the application repository/engine boundary.
"""
from alembic import op

revision = '0009_engineering_catalog'
down_revision = '0008_jobs'
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        ALTER TABLE component_versions ADD COLUMN engineering_contract jsonb;
        ALTER TABLE component_versions ADD CONSTRAINT ck_component_engineering_contract
            CHECK (engineering_contract IS NULL OR engineering_contract = 'null'::jsonb OR COALESCE((
                jsonb_typeof(engineering_contract) = 'object'
                AND engineering_contract ? 'schema_version'
                AND engineering_contract->>'schema_version' = '1.0.0'
            ), false));
    """)


def downgrade():
    raise RuntimeError('Use a data-preserving forward migration for catalog engineering evidence.')
