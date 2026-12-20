"""add midtrans fields to payments

Revision ID: b2e4c9a18f02
Revises: a1c9e7d3f201
Create Date: 2026-12-19 16:20:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'b2e4c9a18f02'
down_revision = 'a1c9e7d3f201'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('payments', sa.Column('snap_token', sa.String(length=255), nullable=True))
    op.add_column('payments', sa.Column('snap_redirect_url', sa.String(length=500), nullable=True))
    op.add_column('payments', sa.Column('midtrans_transaction_id', sa.String(length=100), nullable=True))
    op.add_column('payments', sa.Column('midtrans_transaction_status', sa.String(length=50), nullable=True))
    op.add_column('payments', sa.Column('midtrans_payment_type', sa.String(length=50), nullable=True))
    op.add_column('payments', sa.Column('midtrans_fraud_status', sa.String(length=30), nullable=True))
    op.add_column('payments', sa.Column('midtrans_notified_at', sa.DateTime(), nullable=True))
    op.add_column(
        'payments',
        sa.Column(
            'stock_restored_by_gateway',
            sa.Boolean(),
            server_default=sa.false(),
            nullable=False
        )
    )
    op.create_index(
        op.f('ix_payments_midtrans_transaction_id'),
        'payments',
        ['midtrans_transaction_id'],
        unique=False
    )


def downgrade():
    op.drop_index(op.f('ix_payments_midtrans_transaction_id'), table_name='payments')
    op.drop_column('payments', 'stock_restored_by_gateway')
    op.drop_column('payments', 'midtrans_notified_at')
    op.drop_column('payments', 'midtrans_fraud_status')
    op.drop_column('payments', 'midtrans_payment_type')
    op.drop_column('payments', 'midtrans_transaction_status')
    op.drop_column('payments', 'midtrans_transaction_id')
    op.drop_column('payments', 'snap_redirect_url')
    op.drop_column('payments', 'snap_token')
