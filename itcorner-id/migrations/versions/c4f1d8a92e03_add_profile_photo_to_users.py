"""add profile_photo to users

Revision ID: c4f1d8a92e03
Revises: b2e4c9a18f02
Create Date: 2026-12-25 00:06:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'c4f1d8a92e03'
down_revision = 'b2e4c9a18f02'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('users', sa.Column('profile_photo', sa.String(length=255), nullable=True))


def downgrade():
    op.drop_column('users', 'profile_photo')
