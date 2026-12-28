"""Explicit Dependency Graph Engine: Bernstein Parallelism Guard, Compact Handoffs & Partial Rejection Returns."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import yaml


@dataclass
class WorkflowNode:
    id: str
    objective: str
    depends_on: list[str] = field(default_factory=list)
    reads: list[str] = field(default_factory=list)
    writes: list[str] = field(default_factory=list)
    join_rule: str = "all_required"


class WorkflowGraph:
    """Declarative workflow DAG with data/side-effect conflict detection and targeted partial returns."""

    def __init__(self, nodes: list[WorkflowNode]) -> None:
        self.nodes = {n.id: n for n in nodes}

    @classmethod
    def from_yaml(cls, path: Path) -> "WorkflowGraph":
        raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        nodes = [WorkflowNode(**n) for n in raw.get("nodes", [])]
        return cls(nodes)

    def can_run_in_parallel(self, id_a: str, id_b: str) -> tuple[bool, str]:
        """Bernstein's conditions: safe parallelism requires disjoint write/read and write/write resource sets."""
        a, b = self.nodes[id_a], self.nodes[id_b]
        if id_a in b.depends_on or id_b in a.depends_on:
            return False, f"Explicit dependency edge between {id_a} and {id_b}."
        ra, wa = set(a.reads), set(a.writes)
        rb, wb = set(b.reads), set(b.writes)
        ww = wa & wb
        if ww:
            return False, f"Write-write conflict on shared resource(s): {sorted(ww)}."
        rw = (wa & rb) | (ra & wb)
        if rw:
            return False, f"Read-write conflict on shared resource(s): {sorted(rw)}."
        return True, "Safe to parallelize (disjoint data and side-effect sets)."

    def ready_nodes(self, completed: set[str]) -> list[str]:
        return [
            nid
            for nid, node in self.nodes.items()
            if nid not in completed and all(dep in completed for dep in node.depends_on)
        ]

    @staticmethod
    def emit_handoff_package(
        out_path: Path,
        objective: str,
        artifact_ref: str,
        criteria: list[str],
        known_limitations: list[str],
        requested_output: list[str],
    ) -> dict[str, Any]:
        pkg = {
            "objective": objective,
            "artifact_ref": artifact_ref,
            "criteria": criteria,
            "known_limitations": known_limitations,
            "requested_output": requested_output,
        }
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(yaml.safe_dump(pkg, sort_keys=False), encoding="utf-8")
        return pkg

    @staticmethod
    def emit_rejection_return(
        out_path: Path,
        failed_unit: str,
        reason: str,
        evidence: list[str],
        preserve_verified_units: list[str],
    ) -> dict[str, Any]:
        ret = {
            "unit": failed_unit,
            "verdict": "rejected",
            "reason": reason,
            "evidence": evidence,
            "scope": {
                "fix_only": [failed_unit],
                "preserve_locked_units": preserve_verified_units,
            },
        }
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(yaml.safe_dump(ret, sort_keys=False), encoding="utf-8")
        return ret

    def to_dict(self) -> dict[str, Any]:
        return {"nodes": [asdict(n) for n in self.nodes.values()]}
