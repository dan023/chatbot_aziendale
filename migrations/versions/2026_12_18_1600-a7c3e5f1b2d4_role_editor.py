"""Ruolo editor (FR-AUTH-004)

Revision ID: a7c3e5f1b2d4
Revises: ce63c6196803
Create Date: 2026-12-18 16:00:00
"""

from alembic import op

revision = "a7c3e5f1b2d4"
down_revision = "ce63c6196803"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_constraint(op.f("ck_users_role"), "users", type_="check")
    op.create_check_constraint(
        op.f("ck_users_role"), "users", "role IN ('user', 'editor', 'admin')"
    )


def downgrade() -> None:
    # gli editor tornano utenti normali, altrimenti il vecchio vincolo fallirebbe
    op.execute("UPDATE users SET role = 'user' WHERE role = 'editor'")
    op.drop_constraint(op.f("ck_users_role"), "users", type_="check")
    op.create_check_constraint(op.f("ck_users_role"), "users", "role IN ('user', 'admin')")
