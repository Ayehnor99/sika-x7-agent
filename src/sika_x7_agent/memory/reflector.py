"""Reflector: turn proven pattern stats into candidate lessons.

Lessons NEVER alter risk limits; they are text guidance attached to a
fingerprint and gated by sample count and edge LCB. Promotion of a lesson to
"active" requires explicit review; irrelevant/decayed lessons expire.
"""
from __future__ import annotations

from ..contracts import LessonOut
from ..memory.ledger import Ledger
from ..memory.stats import edge_lcb


class Reflector:
    def __init__(self, ledger: Ledger, *, min_samples: int = 30, min_abs_edge: float = 0.05):
        self.ledger = ledger
        self.min_samples = min_samples
        self.min_abs_edge = min_abs_edge

    def reflect(self) -> list[LessonOut]:
        stats = self.ledger.get_pattern_stats()
        existing = {lesson.fingerprint: lesson for lesson in self.ledger.list_lessons()}
        created: list[LessonOut] = []
        for fp, stat in stats.items():
            if stat.n < self.min_samples:
                continue
            edge = edge_lcb(stat)
            if abs(edge) < self.min_abs_edge:
                continue
            direction = "favourable" if edge > 0 else "negative"
            text = (
                f"Pattern {fp}: {direction} edge_lcb={edge:+.3f}R over {stat.n} samples "
                f"(win rate {stat.wins / stat.n:.0%})."
            )
            prev = existing.get(fp)
            if prev is not None and prev.status in ("candidate", "active"):
                continue
            created.append(
                self.ledger.add_lesson(
                    fingerprint=fp,
                    text=text[:240],
                    samples=stat.n,
                    edge_lcb=edge,
                    status="candidate",
                )
            )
        return created

    def expire_untrusted(self) -> int:
        """Mark active lessons whose pattern has decayed below trust."""
        expired = 0
        for lesson in self.ledger.list_lessons(status="active"):
            stat = self.ledger.get_pattern_stat(lesson.fingerprint)
            if stat is None or stat.n < self.min_samples or edge_lcb(stat) <= 0:
                self.ledger.update_lesson_status(lesson.id, "expired")
                expired += 1
        return expired
