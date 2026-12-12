"""curriculum_studio.media_blob: bytes of registered lesson assets

Revision ID: 0024_media_blob
Revises: 0023_ai_usage_reservations
Create Date: 2026-12-12

The media registry (``media_asset``, alembic 0001) had no way to register an asset and no place to
keep its bytes, so no reviewed diagram or Urdu recording could reach a lesson. This table is the
default object store for lesson assets, keyed by the content-addressed ``storage_key``
(``media/<kind>/<sha256>.<ext>``), until FD-02 names an object-storage service. Lesson assets only,
never child data, so it is exempt from learner export and erasure.

Reversible: ``downgrade`` drops the table (registry rows keep their metadata; their bytes would have
to be re-uploaded).
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0024_media_blob"
down_revision: str | None = "0023_ai_usage_reservations"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UPGRADE_STATEMENTS: tuple[str, ...] = (
    """
    CREATE TABLE curriculum_studio.media_blob (
        storage_key text PRIMARY KEY,
        data        bytea NOT NULL,
        created_at  timestamptz NOT NULL DEFAULT now()
    )
    """,
    "COMMENT ON TABLE curriculum_studio.media_blob IS "
    "'Bytes of registered lesson assets (diagrams, recorded audio). No child data.'",
)

DOWNGRADE_STATEMENTS: tuple[str, ...] = ("DROP TABLE IF EXISTS curriculum_studio.media_blob",)


def upgrade() -> None:
    for statement in UPGRADE_STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE_STATEMENTS:
        op.execute(statement)
