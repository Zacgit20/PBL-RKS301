"""add courier shipping fields to orders

Revision ID: d5e8f2a19c04
Revises: c4f1d8a92e03
Create Date: 2026-12-25 21:15:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = "d5e8f2a19c04"
down_revision = "c4f1d8a92e03"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("orders", sa.Column("courier_name", sa.String(length=50), nullable=True))
    op.add_column("orders", sa.Column("tracking_number", sa.String(length=100), nullable=True))
    op.add_column("orders", sa.Column("shipping_note", sa.String(length=500), nullable=True))
    op.add_column("orders", sa.Column("shipping_updated_at", sa.DateTime(), nullable=True))
    op.add_column("orders", sa.Column("shipped_at", sa.DateTime(), nullable=True))
    op.add_column("orders", sa.Column("delivered_at", sa.DateTime(), nullable=True))


def downgrade():
    op.drop_column("orders", "delivered_at")
    op.drop_column("orders", "shipped_at")
    op.drop_column("orders", "shipping_updated_at")
    op.drop_column("orders", "shipping_note")
    op.drop_column("orders", "tracking_number")
    op.drop_column("orders", "courier_name")
