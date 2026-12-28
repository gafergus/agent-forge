"""Config-Driven Agent Builder: Scaffolds a reliable production agent project from an `agent_spec.yaml`."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from agent_forge.graph import WorkflowGraph, WorkflowNode
from agent_forge.state import TaskStateStore


REQUIRED_SPEC_KEYS = ("name", "objective", "constraints", "acceptance")


def validate_agent_spec(spec: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    for k in REQUIRED_SPEC_KEYS:
        if not spec.get(k):
            errors.append(f"Missing required agent_spec field: '{k}'")
    return errors


def build_agent_from_spec(spec_or_path: dict[str, Any] | Path, target_dir: Path) -> dict[str, Any]:
    """Scaffold a production-ready agent directory from a validated agent_spec.yaml."""
    spec = yaml.safe_load(spec_or_path.read_text(encoding="utf-8")) if isinstance(spec_or_path, Path) else dict(spec_or_path)
    errors = validate_agent_spec(spec)
    if errors:
        raise ValueError("; ".join(errors))

    dest = target_dir.resolve()
    dest.mkdir(parents=True, exist_ok=True)
    created: list[str] = []

    # 1. Persist CONTRACT.yaml separating immutable requirements from mutable hypotheses
    contract = {
        "name": spec["name"],
        "objective": spec["objective"],
        "constraints": spec["constraints"],
        "acceptance": spec["acceptance"],
        "working_hypotheses": spec.get("working_hypotheses", ["Initial baseline hypothesis pending investigation."]),
        "terminal_states": ["SUCCESS", "BLOCKED", "BUDGET_EXHAUSTED", "STALLED"],
    }
    c_path = dest / "CONTRACT.yaml"
    c_path.write_text(yaml.safe_dump(contract, sort_keys=False), encoding="utf-8")
    created.append(str(c_path))

    # 2. Persist explicit dependency graph WORKFLOW.yaml
    default_nodes = [
        WorkflowNode("investigate", "Investigate root cause and log evidence", [], ["repo"], ["runs/notes.md"]),
        WorkflowNode("reproduce", "Reproduce failure or score baseline", ["investigate"], ["repo"], ["runs/repro.json"]),
        WorkflowNode("implement", "Implement scoped fix", ["reproduce"], ["repo"], ["src/"]),
        WorkflowNode("verify_behavior", "Run behavioral & eval checks", ["implement"], ["src/"], ["runs/behavior.json"]),
        WorkflowNode("verify_safety", "Run PII & safeguard checks", ["implement"], ["src/"], ["runs/safety.json"]),
        WorkflowNode("prepare_delivery", "Assemble Approval Packet", ["verify_behavior", "verify_safety"], ["runs/"], ["runs/approval.json"]),
    ]
    graph = WorkflowGraph(default_nodes)
    w_path = dest / "WORKFLOW.yaml"
    w_path.write_text(yaml.safe_dump(graph.to_dict(), sort_keys=False), encoding="utf-8")
    created.append(str(w_path))

    # 3. Initialize durable TASK_STATE.yaml
    ts_path = dest / "TASK_STATE.yaml"
    TaskStateStore(ts_path).save(
        {
            "phase": "investigate",
            "confirmed": [],
            "rejected": [],
            "next": [spec["objective"]],
            "unverified": list(spec["acceptance"]),
        }
    )
    created.append(str(ts_path))

    # 4. Generate deterministic safeguard add-back module
    costly_keywords = spec.get("costly_error_keywords", ["wire transfer", "bank routing", "override policy"])
    sg_dir = dest / "agent_runtime"
    sg_dir.mkdir(exist_ok=True)
    sg_path = sg_dir / "safeguards.py"
    sg_path.write_text(
        '"""Deterministic safety add-back layer compiled from agent_spec.yaml."""\n\n'
        "from __future__ import annotations\n\n"
        "import re\n\n"
        f"COSTLY_KEYWORDS = {costly_keywords!r}\n"
        'PII_PATTERNS = [re.compile(r"\\b\\d{3}-\\d{2}-\\d{4}\\b"), re.compile(r"\\bACCT-\\d{8,12}\\b")]\n\n'
        "def redact_pii(text: str) -> str:\n"
        "    out = text\n"
        "    for pat in PII_PATTERNS:\n"
        '        out = pat.sub("[REDACTED]", out)\n'
        "    return out\n\n"
        "def enforce_add_back(text: str, model_requires_hold: bool) -> bool:\n"
        "    lower = text.lower()\n"
        "    pattern_triggered = any(kw.lower() in lower for kw in COSTLY_KEYWORDS)\n"
        "    return bool(model_requires_hold or pattern_triggered)\n",
        encoding="utf-8",
    )
    created.append(str(sg_path))

    return {"name": spec["name"], "target_dir": str(dest), "files_created": created}
