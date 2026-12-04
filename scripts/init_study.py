#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Workspace Initializer (init_study.py) — L0 Pure Python Stdlib.

Initializes a quantitative research workspace in either:
  - standard mode: full layered directories (00_raw..05_delivery) + _control/
  - compact mode:  ultra-lean <=8 framework physical files for constrained sandboxes,
                   consolidating staged/mapping/aligned/bridge/quarantine tables into workspace.sqlite.

Actively consumes domain_packs/<domain>/pack.yaml configuration:
  - default_track & default_tier (when --track auto / --tier auto)
  - reference_version_lock / reference_version_lock_template
  - certified_metrics & tri_trigger_thresholds (mapped into study_spec.yaml gates)
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

_SCRIPT_DIR = Path(__file__).resolve().parent
if str(_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_DIR))

import common  # noqa: E402
import constants  # noqa: E402

KNOWN_DOMAINS = constants.KNOWN_DOMAINS


def _try_load_domain_pack_hints(domain: str) -> dict[str, Any]:
    """Load domain_packs/<domain>/pack.yaml via pure stdlib YAML if present alongside scripts/."""
    pack_yaml = _SCRIPT_DIR.parent / "domain_packs" / domain / "pack.yaml"
    if not pack_yaml.exists():
        return {}
    try:
        data = common.load_yaml(pack_yaml)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _extract_ref_lock(pack_hints: dict[str, Any]) -> dict[str, Any]:
    """Load reference_version_lock from pack.yaml (supports both legacy & template key names)."""
    for key in ("reference_version_lock", "reference_version_lock_template"):
        val = pack_hints.get(key)
        if isinstance(val, dict) and val:
            return common.normalize_json_value(val)
    return {}


def _extract_certified_metrics(pack_hints: dict[str, Any]) -> list[dict[str, Any]]:
    raw = pack_hints.get("certified_metrics")
    if not isinstance(raw, list):
        return []
    out: list[dict[str, Any]] = []
    for item in raw:
        if isinstance(item, dict) and item.get("id"):
            entry: dict[str, Any] = {"id": str(item["id"])}
            for k in ("name", "unit", "formula", "priority"):
                if item.get(k) is not None:
                    entry[k] = item[k]
            out.append(entry)
    return out


def _extract_trigger_thresholds(pack_hints: dict[str, Any]) -> dict[str, Any]:
    raw = pack_hints.get("tri_trigger_thresholds")
    if not isinstance(raw, dict):
        return {}
    return common.normalize_json_value(raw)


def _derive_gate_defaults_from_pack(pack_hints: dict[str, Any]) -> dict[str, Any]:
    """Map numeric thresholds from pack.yaml tri_trigger_thresholds into study_spec.yaml gates."""
    gates: dict[str, Any] = {
        "cross_period_jump_threshold": float(constants.DEFAULT_CROSS_PERIOD_JUMP_THRESHOLD),
        "implied_denominator_tolerance": float(constants.DEFAULT_IMPLIED_DENOMINATOR_TOLERANCE),
        "min_coverage": constants.DEFAULT_MIN_COVERAGE,
        "require_explicit_missing_semantics": True,
    }
    tri = _extract_trigger_thresholds(pack_hints)
    # Support both unified TR-U/TR-R/TR-K keys and legacy T1/T2/T3 keys
    for section_val in tri.values():
        if not isinstance(section_val, dict):
            continue
        if "cross_period_jump_multiplier_halt" in section_val:
            try:
                gates["cross_period_jump_threshold"] = float(section_val["cross_period_jump_multiplier_halt"])
            except (TypeError, ValueError):
                pass
        if "implied_denominator_divergence_halt_pct" in section_val:
            try:
                pct = float(section_val["implied_denominator_divergence_halt_pct"])
                gates["implied_denominator_tolerance"] = round(pct / 100.0 if pct > 1.0 else pct, 4)
            except (TypeError, ValueError):
                pass
        if "precision_floor" in section_val:
            try:
                gates["min_precision"] = float(section_val["precision_floor"])
            except (TypeError, ValueError):
                pass
        if "recall_floor" in section_val:
            try:
                gates["min_recall"] = float(section_val["recall_floor"])
            except (TypeError, ValueError):
                pass
    return gates


def _resolve_track_and_tier(track_arg: str, tier_arg: str, pack_hints: dict[str, Any]) -> tuple[str, str]:
    if track_arg == "auto":
        pk_track = str(pack_hints.get("default_track") or "A").strip()
        resolved_track = pk_track if pk_track in ("A", "B", "hybrid") else "A"
    else:
        resolved_track = track_arg

    if tier_arg == "auto":
        pk_tier = str(pack_hints.get("default_tier") or "T2").strip().upper()
        resolved_tier = pk_tier if pk_tier in ("T1", "T2", "T3") else "T2"
    else:
        resolved_tier = tier_arg

    return resolved_track, resolved_tier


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
    certified_metrics = _extract_certified_metrics(pack_hints)
    tri_thresholds = _extract_trigger_thresholds(pack_hints)
    gates_cfg = _derive_gate_defaults_from_pack(pack_hints)

    spec: dict[str, Any] = {
        "schema_version": constants.SCHEMA_VERSION,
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
        "certified_metrics": certified_metrics,
        "tri_trigger_thresholds": tri_thresholds,
        "metrics": [],
        "hard_rules": [],
        "gates": gates_cfg,
        "approval": {
            "status": "draft",
            "statement": "",
            "approved_at": None,
        },
    }
    return spec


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
        "schema_version": constants.SCHEMA_VERSION,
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
        "domain_pack_loaded": bool(pack_hints),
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
    resolved_track, resolved_tier = _resolve_track_and_tier(track, tier, pack_hints)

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
        dirs = [
            ws / "_control",
            ws / "00_raw",
            ws / "04_analysis",
            ws / "05_delivery",
        ]

    for d in dirs:
        d.mkdir(parents=True, exist_ok=True)

    created_files: list[str] = []

    spec = build_default_spec(study_id, domain, mode, resolved_track, resolved_tier, urgency, title, pack_hints)
    spec_path = common.save_spec(ws, spec)
    created_files.append(common.rel_path_or_str(spec_path, ws))

    state = build_default_state(study_id, domain, mode, resolved_track, resolved_tier, urgency, pack_hints)
    st_path = common.save_state(ws, state)
    created_files.append(common.rel_path_or_str(st_path, ws))

    decisions_path = ws / "_control" / "abandoned_and_decisions.md"
    decisions_md = (
        f"# Abandoned Hypotheses & Decision Ledger — {study_id}\n\n"
        f"- **Domain**: `{domain}` | **Mode**: `{mode}` | **Track**: `{resolved_track}` | **Tier**: `{resolved_tier}` | **Urgency**: `{urgency}`\n"
        f"- **Initialized**: `{common.utc_now_iso()}`\n\n"
        f"## 1. Substantive Approvals & Spec Freezes\n\n"
        f"| Timestamp (UTC) | Approver | Spec SHA-256 (short) | Statement |\n"
        f"| :--- | :--- | :--- | :--- |\n\n"
        f"## 2. Abandoned Branches & Accountability Waivers\n\n"
        f"*(Record every dropped variable, rejected hypothesis, or TR-K executive waiver here.)*\n"
    )
    decisions_path.write_text(decisions_md, encoding="utf-8")
    created_files.append(common.rel_path_or_str(decisions_path, ws))

    if mode == "standard" and resolved_tier in ("T2", "T3"):
        board_path = ws / "_control" / "board.jsonl"
        init_event = {
            "seq": 1,
            "timestamp": common.utc_now_iso(),
            "role": "coordinator",
            "stage": "S0",
            "event": "workspace_initialized",
            "summary": f"Initialized {study_id} ({domain}, track={resolved_track}, tier={resolved_tier}, urgency={urgency})",
        }
        board_path.write_text(json.dumps(init_event, ensure_ascii=False) + "\n", encoding="utf-8")
        created_files.append(common.rel_path_or_str(board_path, ws))

    if mode == "compact":
        conn = common.connect_ws_db(ws, init_schema=True)
        conn.close()
        created_files.append("workspace.sqlite")

    physical_files = sorted(common.rel_path_or_str(p, ws) for p in ws.rglob("*") if p.is_file())
    if mode == "compact" and len(physical_files) > 8:
        raise RuntimeError(
            f"Compact mode physical file budget violated during init: {len(physical_files)} > 8 ({physical_files})"
        )

    return {
        "ok": True,
        "workspace": str(ws),
        "study_id": study_id,
        "mode": mode,
        "track": resolved_track,
        "tier": resolved_tier,
        "domain": domain,
        "domain_known": domain in KNOWN_DOMAINS,
        "domain_pack_loaded": bool(pack_hints),
        "certified_metrics_loaded": len(spec.get("certified_metrics") or []),
        "reference_version_lock_keys": list((spec.get("reference_version_lock") or {}).keys()),
        "urgency": urgency,
        "fast_track": spec["fast_track"],
        "created_files": created_files,
        "physical_file_count": len(physical_files),
        "next_step": "Run eda_probe_v2.py on raw data (or fill decision_question/audience/reference_version_lock in _control/study_spec.yaml before running state_and_gates.py --action approve).",
    }


def render_summary(res: dict[str, Any]) -> str:
    return (
        f"[INIT OK] study={res['study_id']} domain={res['domain']} mode={res['mode']} "
        f"track={res['track']} tier={res['tier']} files={res['physical_file_count']} "
        f"pack_loaded={res['domain_pack_loaded']} certified_metrics={res['certified_metrics_loaded']}\n"
        f"  next_step: {res['next_step']}"
    )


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
        choices=("auto", "A", "B", "hybrid"),
        default="auto",
        help="Research track: auto (from domain pack default_track), A (Data-Rich), B (Assumption-Rich), or hybrid",
    )
    p.add_argument(
        "--tier",
        choices=("auto", "T1", "T2", "T3"),
        default="auto",
        help="Governance tier: auto (from domain pack default_tier), T1, T2, or T3",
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
        help="Urgency mode; crisis enables 2-Gate Fast-Track while preserving TR-R redline halts",
    )
    p.add_argument("--title", default="", help="Optional human-readable study title")
    p.add_argument("--force", action="store_true", help="Allow overwriting an already initialized workspace")
    p.add_argument("--summary", action="store_true", help="Print concise summary instead of full JSON")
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
        err = common.format_error_payload(
            str(exc),
            next_step="Pass a new --workspace directory or add --force to reinitialize an existing workspace.",
        )
        print(json.dumps(err, ensure_ascii=False, indent=2), file=sys.stderr)
        return 1

    if args.summary:
        print(render_summary(result))
    else:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
