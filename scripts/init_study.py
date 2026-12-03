#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Workspace Initializer (init_study.py) — L0 Pure Python Stdlib.

Initializes a quantitative research workspace in either:
  - standard mode: full layered directories (00_raw..05_delivery) + _control/
  - compact mode:  ultra-lean <=8 framework physical files for weak sandboxes (Doubao/Coze <=20 files),
                   consolidating staged/mapping/aligned/bridge/quarantine tables into workspace.sqlite.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path
from typing import Any

_SCRIPT_DIR = Path(__file__).resolve().parent
if str(_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_DIR))

import common  # noqa: E402

KNOWN_DOMAINS = (
    "public_opinion",
    "china_appliance_market_access",
    "competitive_benchmarking",
    "strategy_management",
    "esg_sustainability",
    "innovation_management",
)


def _try_load_domain_pack_hints(domain: str) -> dict[str, Any]:
    """Optionally inspect domain_packs/<domain>/pack.yaml if present alongside scripts/."""
    pack_yaml = _SCRIPT_DIR.parent / "domain_packs" / domain / "pack.yaml"
    if not pack_yaml.exists():
        return {}
    try:
        data = common.load_yaml(pack_yaml)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _normalize_json_value(obj: Any) -> Any:
    """Recursively convert date/datetime scalars (from optional PyYAML) to ISO strings for JSON parity."""
    if isinstance(obj, (dt.datetime, dt.date)):
        return obj.isoformat()
    if isinstance(obj, dict):
        return {str(k): _normalize_json_value(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_normalize_json_value(v) for v in obj]
    return obj


def _extract_ref_lock(pack_hints: dict[str, Any]) -> dict[str, Any]:
    """Load reference_version_lock from pack.yaml (supports both legacy & template key names)."""
    for key in ("reference_version_lock", "reference_version_lock_template"):
        val = pack_hints.get(key)
        if isinstance(val, dict) and val:
            return _normalize_json_value(val)
    return {}


def build_default_spec(
    study_id: str,
    domain: str,
    mode: str,
    track: str,
    tier: str,
    urgency: str,
    title: str,
    pack_hints: dict[str, Any],
) -> dict[str, Any]:
    fast_track = urgency == "crisis" or tier == "T1"
    ref_lock = _extract_ref_lock(pack_hints)
    return {
        "schema_version": "1.2",
        "study_id": study_id,
        "title": title or f"{domain} Quantitative Study",
        "domain": domain,
        "mode": mode,
        "track": track,
        "tier": tier,
        "urgency": urgency,
        "fast_track": fast_track,
        "created_at": common.utc_now_iso(),
        "decision_question": "TBD — define concrete decision question in S0 Decision-Grill",
        "audience": "TBD",
        "decision_use": "TBD",
        "acquisition_scope": {
            "allowed_categories": ["primary_dataset", "official_filing", "regulatory_standard", "supplementary_table"],
            "allowed_domains": [],
            "allowed_path_prefixes": ["00_raw/"],
        },
        "reference_version_lock": ref_lock,
        "metrics": [],
        "hard_rules": [],
        "gates": {
            "cross_period_jump_threshold": 3.0,
            "implied_denominator_tolerance": 0.05,
            "min_coverage": 0.85,
            "require_explicit_missing_semantics": True,
        },
        "approval": {
            "status": "draft",
            "statement": "",
            "approved_at": None,
        },
    }


def build_default_state(
    study_id: str,
    domain: str,
    mode: str,
    track: str,
    tier: str,
    urgency: str,
    pack_hints: dict[str, Any],
) -> dict[str, Any]:
    fast_track = urgency == "crisis" or tier == "T1"
    ref_lock = _extract_ref_lock(pack_hints)
    return {
        "schema_version": "1.2",
        "study_id": study_id,
        "domain": domain,
        "mode": mode,
        "track": track,
        "tier": tier,
        "urgency": urgency,
        "fast_track": fast_track,
        "current_stage": "S0",
        "created_at": common.utc_now_iso(),
        "updated_at": common.utc_now_iso(),
        "spec_approved": False,
        "spec_sha256": None,
        "approval_record": None,
        "reference_version_lock": ref_lock,
        "n_eff": None,
        "stat_tier": None,
        "audit_mode": "unverified",
        "audit_metrics": None,
        "raw_manifest": [],
        "acquisitions": [],
        "input_hashes": {},
        "script_hashes": {},
        "rule_hashes": {},
        "artifacts": {},
        "gate_results": {},
        "last_audit": None,
        "stale": False,
        "stale_reasons": [],
    }


def init_workspace(
    workspace: Path,
    mode: str,
    track: str,
    tier: str,
    domain: str,
    urgency: str = "normal",
    title: str = "",
    force: bool = False,
) -> dict[str, Any]:
    ws = workspace.resolve()
    state_path = ws / "_control" / "state.json"
    if state_path.exists() and not force:
        raise FileExistsError(
            f"Workspace already initialized at {ws} ({state_path} exists). Pass --force to reinitialize."
        )

    study_id = ws.name or f"study_{domain}"
    pack_hints = _try_load_domain_pack_hints(domain)

    # Create directory layout strictly according to mode
    if mode == "standard":
        dirs = [
            ws / "_control",
            ws / "00_raw",
            ws / "01_staged",
            ws / "02_mappings",
            ws / "03_aligned",
            ws / "04_analysis" / "scripts",
            ws / "04_analysis" / "tables",
            ws / "05_delivery" / "figures",
            ws / "05_delivery" / "archive",
        ]
    else:
        # Compact Mode: strictly minimal directories + single workspace.sqlite
        dirs = [
            ws / "_control",
            ws / "00_raw",
            ws / "04_analysis",
            ws / "05_delivery",
        ]

    for d in dirs:
        d.mkdir(parents=True, exist_ok=True)

    created_files: list[str] = []

    # 1. _control/study_spec.yaml
    spec = build_default_spec(study_id, domain, mode, track, tier, urgency, title, pack_hints)
    spec_path = common.save_spec(ws, spec)
    created_files.append(str(spec_path.relative_to(ws)))

    # 2. _control/state.json
    state = build_default_state(study_id, domain, mode, track, tier, urgency, pack_hints)
    st_path = common.save_state(ws, state)
    created_files.append(str(st_path.relative_to(ws)))

    # 3. _control/abandoned_and_decisions.md
    decisions_path = ws / "_control" / "abandoned_and_decisions.md"
    decisions_md = (
        f"# Abandoned Hypotheses & Decision Ledger — {study_id}\n\n"
        f"- **Domain**: `{domain}` | **Mode**: `{mode}` | **Track**: `{track}` | **Tier**: `{tier}` | **Urgency**: `{urgency}`\n"
        f"- **Initialized**: `{common.utc_now_iso()}`\n\n"
        f"## 1. Substantive Approvals & Spec Freezes\n\n"
        f"| Timestamp (UTC) | Approver | Spec SHA-256 (short) | Statement |\n"
        f"| :--- | :--- | :--- | :--- |\n\n"
        f"## 2. Abandoned Branches & Accountability Waivers\n\n"
        f"*(Record every dropped variable, rejected hypothesis, or Trigger-3 executive waiver here.)*\n"
    )
    decisions_path.write_text(decisions_md, encoding="utf-8")
    created_files.append(str(decisions_path.relative_to(ws)))

    # 4. Mode-specific artifacts
    if mode == "standard" and tier in ("T2", "T3"):
        board_path = ws / "_control" / "board.jsonl"
        init_event = {
            "seq": 1,
            "timestamp": common.utc_now_iso(),
            "role": "coordinator",
            "stage": "S0",
            "event": "workspace_initialized",
            "summary": f"Initialized {study_id} ({domain}, track={track}, tier={tier}, urgency={urgency})",
        }
        board_path.write_text(json.dumps(init_event, ensure_ascii=False) + "\n", encoding="utf-8")
        created_files.append(str(board_path.relative_to(ws)))

    if mode == "compact":
        conn = common.connect_ws_db(ws, init_schema=True)
        conn.close()
        created_files.append("workspace.sqlite")

    # Count actual physical files currently inside workspace
    physical_files = sorted(str(p.relative_to(ws)) for p in ws.rglob("*") if p.is_file())
    if mode == "compact" and len(physical_files) > 8:
        raise RuntimeError(
            f"Compact mode physical file budget violated during init: {len(physical_files)} > 8 ({physical_files})"
        )

    return {
        "ok": True,
        "workspace": str(ws),
        "study_id": study_id,
        "mode": mode,
        "track": track,
        "tier": tier,
        "domain": domain,
        "domain_known": domain in KNOWN_DOMAINS,
        "urgency": urgency,
        "fast_track": spec["fast_track"],
        "created_files": created_files,
        "physical_file_count": len(physical_files),
    }


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Initialize a Universal Quantitative Research Pack workspace (L0 Pure Stdlib)."
    )
    p.add_argument("--workspace", required=True, help="Target workspace directory path")
    p.add_argument(
        "--mode",
        choices=("standard", "compact"),
        default="standard",
        help="Storage mode: standard (full dirs) or compact (workspace.sqlite, <=8 framework files)",
    )
    p.add_argument(
        "--track",
        choices=("A", "B", "hybrid"),
        default="A",
        help="Research track: A (Data-Rich), B (Assumption-Rich bypass), or hybrid",
    )
    p.add_argument(
        "--tier",
        choices=("T1", "T2", "T3"),
        default="T2",
        help="Governance tier: T1 (fast-track), T2 (standard), or T3 (full multi-agent)",
    )
    p.add_argument(
        "--domain",
        required=True,
        help=f"Domain pack name (known: {', '.join(KNOWN_DOMAINS)}, or custom)",
    )
    p.add_argument(
        "--urgency",
        choices=("normal", "crisis"),
        default="normal",
        help="Urgency mode; crisis enables 2-Gate Fast-Track while preserving T2 hard stops",
    )
    p.add_argument("--title", default="", help="Optional human-readable study title")
    p.add_argument("--force", action="store_true", help="Allow overwriting an already initialized workspace")
    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        result = init_workspace(
            workspace=Path(args.workspace),
            mode=args.mode,
            track=args.track,
            tier=args.tier,
            domain=args.domain,
            urgency=args.urgency,
            title=args.title,
            force=args.force,
        )
    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False, indent=2), file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
