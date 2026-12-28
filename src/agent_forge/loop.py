"""Evidence-Driven Loop Controller & Idempotent External-Action Reconciliation."""

from __future__ import annotations

import datetime as dt
import hashlib
import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Callable, Literal

TerminalState = Literal["SUCCESS", "BLOCKED", "BUDGET_EXHAUSTED", "STALLED"]


@dataclass
class ApprovalPacket:
    exact_action: str
    artifact_sha: str
    supporting_evidence: list[str]
    remaining_uncertainty: list[str]
    rollback_plan: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class EvidenceLoop:
    """Bounded corrective loop distinguishing environment failures from application failures and stalls."""

    def __init__(self, max_attempts: int = 8, stall_limit: int = 3) -> None:
        self.max_attempts = max_attempts
        self.stall_limit = stall_limit
        self.attempts = 0
        self.consecutive_code_failures = 0

    def step(self, envelope_status: str) -> TerminalState | None:
        self.attempts += 1
        if envelope_status == "pass":
            self.consecutive_code_failures = 0
            return "SUCCESS"
        if envelope_status == "policy_block":
            return "BLOCKED"
        if envelope_status == "environment_failure":
            # Environment failure does NOT count as a code-defect strike!
            return "BUDGET_EXHAUSTED" if self.attempts >= self.max_attempts else None
        if envelope_status == "application_failure":
            self.consecutive_code_failures += 1
            if self.consecutive_code_failures >= self.stall_limit:
                return "STALLED"
            return "BUDGET_EXHAUSTED" if self.attempts >= self.max_attempts else None
        raise ValueError(f"Unknown envelope_status: {envelope_status}")


class ExternalActionLedger:
    """Idempotent reconciliation protocol: Planned -> Submitted -> Outcome_Unknown -> Confirmed."""

    def __init__(self, path: Path) -> None:
        self.path = path

    def _load(self) -> dict[str, dict[str, Any]]:
        if not self.path.is_file():
            return {}
        return json.loads(self.path.read_text(encoding="utf-8"))

    def _save(self, data: dict[str, dict[str, Any]]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")

    @staticmethod
    def make_idempotency_key(run_id: str, step: str, payload: dict[str, Any]) -> str:
        raw = json.dumps({"run_id": run_id, "step": step, "payload": payload}, sort_keys=True)
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]

    def execute_with_reconciliation(
        self,
        run_id: str,
        step: str,
        payload: dict[str, Any],
        submit_fn: Callable[[str, dict[str, Any]], str],
        reconcile_fn: Callable[[str], str | None],
    ) -> dict[str, Any]:
        key = self.make_idempotency_key(run_id, step, payload)
        ledger = self._load()
        entry = ledger.get(key)

        if entry and entry["state"] == "Confirmed":
            return entry

        if entry and entry["state"] == "Outcome_Unknown":
            observed_id = reconcile_fn(key)
            if observed_id:
                entry["state"] = "Confirmed"
                entry["resource_id"] = observed_id
                entry["reconciled_utc"] = dt.datetime.now(dt.timezone.utc).isoformat()
                ledger[key] = entry
                self._save(ledger)
                return entry

        ledger[key] = {"idempotency_key": key, "step": step, "state": "Submitted", "resource_id": None}
        self._save(ledger)
        try:
            res_id = submit_fn(key, payload)
            ledger[key]["state"] = "Confirmed"
            ledger[key]["resource_id"] = res_id
            self._save(ledger)
            return ledger[key]
        except TimeoutError:
            ledger[key]["state"] = "Outcome_Unknown"
            self._save(ledger)
            return ledger[key]
