"""Autonomy ladder L0-L4 with explicit promotion and automatic demotion.

L0 observe only      — no orders.
L1 paper manual      — paper orders require explicit approval per trade.
L2 paper autonomous  — paper orders auto-execute; live disabled.
L3 live tiny         — live orders at 0.25x risk, one position at a time.
L4 live scaled       — live orders at full risk.

Promotion always requires ``confirmed=True`` (a human action) and a complete
metrics snapshot. Demotion is automatic and never requires confirmation.
"""
from __future__ import annotations

from typing import Any

from ..contracts import Strict
from ..memory.ledger import Ledger

LEVEL_NAMES = {
    0: "L0_observe",
    1: "L1_paper_manual",
    2: "L2_paper_autonomous",
    3: "L3_live_tiny",
    4: "L4_live_scaled",
}

RISK_SCALE = {0: 0.0, 1: 1.0, 2: 1.0, 3: 0.25, 4: 1.0}


class PromotionMetrics(Strict):
    paper_trades: int = 0
    samples: int = 0
    edge_lcb: float = 0.0
    max_drawdown_pct: float = 0.0
    recon_failures: int = 0
    data_stale: bool = False
    testnet_signed_off: bool = False
    separate_trade_key: bool = False
    model_changed: bool = False
    live_trades: int = 0
    live_days: int = 0


class AutonomyController:
    def __init__(self, ledger: Ledger, *, max_drawdown_limit_pct: float = 6.0):
        self.ledger = ledger
        self.max_drawdown_limit_pct = max_drawdown_limit_pct
        self.level, self._meta = ledger.get_autonomy_level()

    @property
    def name(self) -> str:
        return LEVEL_NAMES.get(self.level, "UNKNOWN")

    @property
    def risk_scale(self) -> float:
        return RISK_SCALE[self.level]

    @property
    def live_enabled(self) -> bool:
        return self.level >= 3

    @property
    def can_auto_enter(self) -> bool:
        return self.level >= 2

    @property
    def requires_approval(self) -> bool:
        return self.level == 1

    def evaluate_promotion(
        self, to_level: int, m: PromotionMetrics, *, confirmed: bool
    ) -> tuple[bool, list[str]]:
        reasons: list[str] = []
        if to_level <= self.level:
            return False, ["not_a_promotion"]
        if to_level > 4:
            return False, ["unknown_level"]
        if not confirmed:
            reasons.append("explicit_confirmation_required")
        if to_level >= 2:
            if m.paper_trades < 50:
                reasons.append("paper_trades<50")
            if m.samples < 30:
                reasons.append("samples<30")
            if m.edge_lcb <= 0:
                reasons.append("edge_lcb<=0")
            if m.recon_failures > 0:
                reasons.append("reconciliation_failures")
            if m.data_stale:
                reasons.append("stale_data")
            if m.max_drawdown_pct > self.max_drawdown_limit_pct:
                reasons.append("drawdown_breach")
            if m.model_changed:
                reasons.append("model_changed_shadow_first")
        if to_level >= 3:
            if not m.testnet_signed_off:
                reasons.append("testnet_not_signed_off")
            if not m.separate_trade_key:
                reasons.append("trade_key_not_separate")
        if to_level >= 4:
            if m.live_trades < 50:
                reasons.append("live_trades<50")
            if m.live_days < 30:
                reasons.append("live_days<30")
        if reasons:
            return False, reasons
        return True, []

    def promote(self, to_level: int, m: PromotionMetrics, *, confirmed: bool) -> tuple[bool, list[str]]:
        ok, reasons = self.evaluate_promotion(to_level, m, confirmed=confirmed)
        if not ok:
            return False, reasons
        old = self.level
        self.level = to_level
        self._meta = {"promoted_from": old, "metrics": m.model_dump()}
        self.ledger.set_autonomy_level(self.level, self._meta)
        self.ledger.add_audit("autonomy_promote", {"from": old, "to": to_level})
        return True, []

    def demote(self, reason: str) -> int:
        old = self.level
        if old == 0:
            return 0
        self.level = old - 1
        self._meta = {"demoted_from": old, "reason": reason}
        self.ledger.set_autonomy_level(self.level, self._meta)
        self.ledger.add_audit(
            "autonomy_demote", {"from": old, "to": self.level, "reason": reason}
        )
        return self.level

    def on_model_change(self, new_spec: str) -> None:
        """A new model/provider must run in shadow (paper) before live again."""
        if self.level >= 3:
            old = self.level
            self.level = 2
            self._meta = {"demoted_from": old, "reason": f"model_change:{new_spec}"}
            self.ledger.set_autonomy_level(self.level, self._meta)
            self.ledger.add_audit(
                "autonomy_demote",
                {"from": old, "to": self.level, "reason": "model_change", "model": new_spec},
            )

    def to_dict(self) -> dict[str, Any]:
        return {
            "level": self.level,
            "name": self.name,
            "risk_scale": self.risk_scale,
            "live_enabled": self.live_enabled,
            "can_auto_enter": self.can_auto_enter,
            "requires_approval": self.requires_approval,
        }
