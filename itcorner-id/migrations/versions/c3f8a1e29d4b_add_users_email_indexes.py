"""add users email indexes

Revision ID: c3f8a1e29d4b
Revises: bfd7665194ec
Create Date: 2026-12-04 20:05:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = "c3f8a1e29d4b"
down_revision = "bfd7665194ec"
branch_labels = None
depends_on = None


def _get_users_index_names(bind):
    inspector = sa.inspect(bind)
    return {idx["name"] for idx in inspector.get_indexes("users")}


def upgrade():
    bind = op.get_bind()
    existing_indexes = _get_users_index_names(bind)

    if "idx_users_email" not in existing_indexes:
        op.create_index("idx_users_email", "users", ["email"], unique=False)

    if "uq_users_email_lower" not in existing_indexes:
        duplicates = bind.execute(
            sa.text(
                "SELECT LOWER(email) AS normalized_email, COUNT(*) AS cnt "
                "FROM users GROUP BY LOWER(email) HAVING COUNT(*) > 1"
            )
        ).fetchall()
        if duplicates:
            dup_list = ", ".join(str(row[0]) for row in duplicates)
            raise RuntimeError(
                "Tidak dapat membuat uq_users_email_lower karena terdapat email "
                f"duplikat (case-insensitive): {dup_list}"
            )

        op.create_index(
            "uq_users_email_lower",
            "users",
            [sa.text("lower(email)")],
            unique=True,
        )


def downgrade():
    bind = op.get_bind()
    existing_indexes = _get_users_index_names(bind)

    if "uq_users_email_lower" in existing_indexes:
        op.drop_index("uq_users_email_lower", table_name="users")

    if "idx_users_email" in existing_indexes:
        op.drop_index("idx_users_email", table_name="users")
