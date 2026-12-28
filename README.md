# `agent-forge` — Config-Driven Production Agent Builder & Reliability Runtime

[![Python 3.10+](https://img.shields.io/badge/python-3.10+-blue.svg)](https://www.python.org/downloads/)
[![Install with uv](https://img.shields.io/badge/install-uv_%7C_uvx-5c2d91.svg)](#install-with-uv)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)

> **Takes a validated `agent_spec.yaml` (emitted by `sci-agent` or authored directly) and builds/runs a production agent with 4-way state separation, explicit dependency graphs, evidence loops, partial rejection returns, and idempotent reconciliation recovery.**

---

## Install with `uv`

```bash
# Option A: Clone and sync locally (reproducible via uv.lock)
git clone https://github.com/gafergus/agent-forge.git
cd agent-forge
uv sync
uv run pytest -v

# Option B: Install globally as a CLI tool
uv tool install git+https://github.com/gafergus/agent-forge.git

# Option C: Add as a dependency (e.g., inside sci-agent)
uv add git+https://github.com/gafergus/agent-forge.git
```

---

## Core Reliability Components

- **4-Way State Separation (`agent_forge.state`):** Bounded `Context` projection, version-locked `TASK_STATE.yaml` (preserving **rejected hypotheses + evidence**), SQLite FTS5 `MemoryStore` with `scope`, `provenance`, and `expires_at` TTL, and SHA-256 hash-chained `EventHistory` with typed Tool Failure Envelopes (`pass | application_failure | environment_failure | policy_block`).
- **Explicit Dependency Graphs (`agent_forge.graph`):** Declarative `WORKFLOW.yaml`, **Bernstein Parallelism Guard** (blocks concurrent execution on shared read/write resources), compact `HANDOFF_PACKAGE.yaml`, and targeted `REJECTION_RETURN.yaml` (locks passing units while returning only the failing unit).
- **Evidence Loops & Idempotent Reconciliation (`agent_forge.loop`):** Explicit terminal states (`SUCCESS | BLOCKED | BUDGET_EXHAUSTED | STALLED`), `environment_failure` isolation, Tier-2 `ApprovalPacket`, and `ExternalActionLedger` (`Planned -> Submitted -> Outcome_Unknown -> Confirmed`) to eliminate duplicate side effects after timeouts.
- **Config-Driven Scaffolder (`agent_forge.builder`):** `agent-forge build --spec agent_spec.yaml --target ./my-agent` generates `CONTRACT.yaml`, `WORKFLOW.yaml`, `TASK_STATE.yaml`, and a deterministic PII + safety add-back module.

---

## License

MIT License. Copyright (c) 2026 Glen Ferguson.
