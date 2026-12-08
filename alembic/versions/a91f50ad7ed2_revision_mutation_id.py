"""revision mutation id

Revision ID: a91f50ad7ed2
Revises: 0d0659b4e4e2
Create Date: 2026-12-08 22:51:23.073607

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'a91f50ad7ed2'
down_revision: Union[str, Sequence[str], None] = '0d0659b4e4e2'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    with op.batch_alter_table("revision") as batch_op:
        batch_op.add_column(sa.Column("mutation_id", sa.String(length=64), nullable=True))
        batch_op.create_index(
            "ix_revision_mutation_id", ["mutation_id"], unique=False
        )
        batch_op.create_unique_constraint(
            "uq_revision_batch_mutation", ["batch_id", "mutation_id"]
        )


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table("revision") as batch_op:
        batch_op.drop_constraint("uq_revision_batch_mutation", type_="unique")
        batch_op.drop_index("ix_revision_mutation_id")
        batch_op.drop_column("mutation_id")
