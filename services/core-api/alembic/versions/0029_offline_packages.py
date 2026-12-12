"""curriculum_studio.offline_package_release: release ledger of curriculum packages

Revision ID: 0029_offline_packages
Revises: 0024_media_blob
Create Date: 2026-12-12

A downloadable curriculum package (pack, grade, subject, locale) is versioned by release number so
a device can ask for a delta since the release it holds (``GET /v1/offline/curriculum/{pack}/
{grade}/{subject}/{locale}?since=N``). A release is appended only when the package document's
hash changes; each row keeps the ``{entry key: [digest, bytes]}`` index the delta is computed from.
The newest 50 releases per package are kept. Derived from published curriculum only — no learner
ref, no child data — so the table is exempt from learner export and erasure.

The revision id ``0029_offline_packages`` was assigned for this change; it follows
``0024_media_blob``, the head of this branch when it was written. If other revisions land first,
re-point ``down_revision`` at the new head (the table depends on nothing else).

Reversible: ``downgrade`` drops the table. Release numbering then restarts at 1, so devices simply
receive a full (non-delta) plan once; installed content is verified by hash either way.
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0029_offline_packages"
down_revision: str | None = "0024_media_blob"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UPGRADE_STATEMENTS: tuple[str, ...] = (
    """
    CREATE TABLE curriculum_studio.offline_package_release (
        package_id   text        NOT NULL,
        release_no   integer     NOT NULL CHECK (release_no > 0),
        content_hash text        NOT NULL,
        entries      jsonb       NOT NULL,
        created_at   timestamptz NOT NULL DEFAULT now(),
        PRIMARY KEY (package_id, release_no)
    )
    """,
    "COMMENT ON TABLE curriculum_studio.offline_package_release IS "
    "'Release ledger of downloadable curriculum packages (delta updates). No child data.'",
)

DOWNGRADE_STATEMENTS: tuple[str, ...] = (
    "DROP TABLE IF EXISTS curriculum_studio.offline_package_release",
)


def upgrade() -> None:
    for statement in UPGRADE_STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE_STATEMENTS:
        op.execute(statement)
