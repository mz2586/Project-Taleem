"""``PlacementCurriculum`` over the Curriculum Studio read model and the shipped pack registry.

The grade order is the pack's own ``grade_keys`` (read through the pack API, never hard-coded
here), so a pack that adds or reorders grades — or stages — changes placement without a code
change. Each grade's path is the read model's cohort-filtered ``grade_path``.
"""

from __future__ import annotations

from collections.abc import Callable

from ...curriculum_studio.domain.packs import PackRegistry, default_registry
from ..domain.progression import GradePath
from .curriculum_read_model import CurriculumStudioReadModel


class PackPlacementCurriculum:
    def __init__(
        self,
        read_model: CurriculumStudioReadModel,
        registry: Callable[[], PackRegistry] = default_registry,
    ) -> None:
        self._read_model = read_model
        self._registry = registry

    def grade_order(self, pack_id: str) -> tuple[str, ...] | None:
        pack = self._registry().get(pack_id)
        return tuple(pack.grade_keys) if pack is not None else None

    def grade_path(self, grade_key: str, pack_id: str) -> GradePath:
        return self._read_model.grade_path(grade_key, pack_id)

    def published_fingerprints(self) -> list[tuple[str, str]]:
        """The read model's cheap per-lesson fingerprints (the service's pool cache key)."""
        return self._read_model.published_fingerprints()
