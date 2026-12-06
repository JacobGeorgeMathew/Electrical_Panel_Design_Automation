"""Bind a desktop profile to one dedicated database without privileged settings."""

from alembic import op

revision = '0010_desktop_profile'
down_revision = '0009_engineering_catalog'
branch_labels = None
depends_on = None


def upgrade():
    op.execute('''
        CREATE TABLE desktop_profile_binding (
            singleton boolean PRIMARY KEY DEFAULT true,
            profile_id uuid NOT NULL,
            ready_schema text,
            CONSTRAINT ck_desktop_profile_singleton CHECK (singleton)
        )
    ''')


def downgrade():
    raise RuntimeError('Use a data-preserving forward migration for desktop profiles.')
