"""add order cancellation requests table

Revision ID: a1c9e7d3f201
Revises: d4a9b2f17c8e
Create Date: 2026-12-19 13:45:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'a1c9e7d3f201'
down_revision = 'd4a9b2f17c8e'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'order_cancellation_requests',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('order_id', sa.String(length=50), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('reason_category', sa.String(length=100), nullable=False),
        sa.Column('reason_detail', sa.String(length=500), nullable=True),
        sa.Column('previous_order_status', sa.String(length=30), nullable=False),
        sa.Column('status', sa.String(length=30), nullable=False),
        sa.Column(
            'stock_restored',
            sa.Boolean(),
            server_default=sa.false(),
            nullable=False
        ),
        sa.Column('admin_decision_note', sa.String(length=500), nullable=True),
        sa.Column('reviewed_by', sa.Integer(), nullable=True),
        sa.Column('reviewed_at', sa.DateTime(), nullable=True),
        sa.Column(
            'created_at',
            sa.DateTime(),
            server_default=sa.text('now()'),
            nullable=False
        ),
        sa.ForeignKeyConstraint(['order_id'], ['orders.id']),
        sa.ForeignKeyConstraint(['reviewed_by'], ['users.id']),
        sa.ForeignKeyConstraint(['user_id'], ['users.id']),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index(
        op.f('ix_order_cancellation_requests_order_id'),
        'order_cancellation_requests',
        ['order_id'],
        unique=False
    )
    op.create_index(
        op.f('ix_order_cancellation_requests_status'),
        'order_cancellation_requests',
        ['status'],
        unique=False
    )
    op.create_index(
        op.f('ix_order_cancellation_requests_user_id'),
        'order_cancellation_requests',
        ['user_id'],
        unique=False
    )
    op.create_index(
        'uq_order_cancellation_pending_order_id',
        'order_cancellation_requests',
        ['order_id'],
        unique=True,
        postgresql_where=sa.text("status = 'Menunggu Persetujuan'")
    )


def downgrade():
    op.drop_index(
        'uq_order_cancellation_pending_order_id',
        table_name='order_cancellation_requests'
    )
    op.drop_index(
        op.f('ix_order_cancellation_requests_user_id'),
        table_name='order_cancellation_requests'
    )
    op.drop_index(
        op.f('ix_order_cancellation_requests_status'),
        table_name='order_cancellation_requests'
    )
    op.drop_index(
        op.f('ix_order_cancellation_requests_order_id'),
        table_name='order_cancellation_requests'
    )
    op.drop_table('order_cancellation_requests')
