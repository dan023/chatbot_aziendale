"""baseline

Revision ID: ed7f8ac7b570
Revises:
Create Date: 2026-12-14 10:59:23.308931

"""

from collections.abc import Sequence

# revision identifiers, used by Alembic.
revision: str = "ed7f8ac7b570"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    pass


def downgrade() -> None:
    """Downgrade schema."""
    pass
