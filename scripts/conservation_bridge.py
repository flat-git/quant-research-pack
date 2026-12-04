#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
S2 Mathematical Conservation Bridge (conservation_bridge.py) — L0 Pure Python Stdlib.

Executes three hard mathematical conservation gates:
  1. Anti-Fan-Out Cardinality Assertion (1:1 or N:1 PK uniqueness / no M:N inflation)
  2. Row Conservation Bridge:
       N_raw == N_aligned + N_quarantined + N_dedup + N_masked - N_splits
  3. Exact Decimal Value / Amount Conservation Bridge (strict tolerance bounds 0 <= tol <= 1e6,
     canonical adjustment whitelist forbidding arbitrary plug keys):
       sum(V_raw) == sum(V_aligned) + sum(canonical_value_adjustments)

Registers aligned/bridge artifact SHA-256 hashes in state.json for staleness detection and exits 1 on failure.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from decimal import Decimal
from pathlib import Path
from typing import Any

_SCRIPT_DIR = Path(__file__).resolve().parent
if str(_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_DIR))

import common  # noqa: E402
import constants  # noqa: E402


def _normalize_pk_cols(val: Any) -> list[str]:
    if val is None:
        return []
    if isinstance(val, str):
        return [c.strip() for c in val.split(",") if c.strip()]
    if isinstance(val, list):
        return [str(c).strip() for c in val if str(c).strip()]
    raise ValueError(f"Invalid PK specification: {val!r}")


def _extract_key_counts(rows: list[dict[str, Any]], pk_cols: list[str], label: str) -> tuple[Counter[tuple[str, ...]], int]:
    counts: Counter[tuple[str, ...]] = Counter()
    null_pk_rows = 0
    for r in rows:
        parts = []
        has_null = False
        for c in pk_cols:
            if c not in r:
                raise ValueError(f"PK column {c!r} not found in {label} dataset")
            v = "" if r.get(c) is None else str(r.get(c)).strip()
            if not v:
                has_null = True
            parts.append(v)
        if has_null:
            null_pk_rows += 1
        counts[tuple(parts)] += 1
    return counts, null_pk_rows


def _sum_decimal_col(rows: list[dict[str, Any]], col: str, label: str, allow_blank_as_zero: bool = False) -> tuple[Decimal, list[str]]:
    total = Decimal("0")
    errors: list[str] = []
    for idx, r in enumerate(rows, start=1):
        if col not in r:
            raise ValueError(f"Value column {col!r} not found in {label} dataset")
        raw_v = r.get(col)
        s = "" if raw_v is None else str(raw_v).strip()
        if s == "":
            if allow_blank_as_zero:
                continue
            errors.append(f"{label} row {idx}: blank value in column {col!r}")
            continue
        try:
            total += common.to_decimal(s)
        except ValueError as exc:
            errors.append(f"{label} row {idx}: invalid decimal {s!r} in column {col!r} ({exc})")
    return total, errors


def _validate_tolerance(raw_tol: Any) -> Decimal:
    tol = common.to_decimal(raw_tol)
    max_tol = Decimal(constants.BRIDGE_MAX_VALUE_TOLERANCE)
    if tol < 0 or tol > max_tol:
        raise ValueError(
            f"value_tolerance={tol} is out of allowed bounds [0, {max_tol}]. "
            "Negative or unbounded tolerances are forbidden."
        )
    return tol


def _upstream_quarantine_context(state: dict[str, Any], raw_source: str) -> dict[str, Any] | None:
    """When --raw points to sqlite://staged_*, link upstream quarantine metadata from raw_manifest."""
    if not str(raw_source).startswith(("sqlite://staged_", "sqlite:staged_")):
        return None
    for entry in state.get("raw_manifest") or []:
        if isinstance(entry, dict) and entry.get("staged_table") == raw_source:
            return {
                "parent_id": entry.get("parent_id"),
                "upstream_rejected_rows": entry.get("rejected_rows", 0),
                "quarantine_target": entry.get("quarantine_target"),
            }
    return None


def run_conservation_bridge(
    workspace: Path,
    raw_source: str,
    aligned_source: str,
    spec_path: Path,
    out_path: Path | None = None,
    require_approved: bool = False,
) -> dict[str, Any]:
    ws = workspace.resolve()
    state = common.load_state(ws)
    mode = state.get("mode") or common.workspace_mode(ws)

    warnings: list[str] = []
    if not state.get("spec_approved"):
        if require_approved:
            return {
                "ok": False,
                "passed": False,
                "code": "SPEC_NOT_APPROVED",
                "error": "Workspace study_spec.yaml has not been approved yet (spec_approved=false).",
                "next_step": "Fill decision_question/audience/reference_version_lock in _control/study_spec.yaml and run state_and_gates.py --action approve --statement '<human confirmation>'.",
                "violations": [{"code": "SPEC_NOT_APPROVED", "message": "spec_approved is false while --require-approved was passed"}],
            }
        warnings.append(
            "SPEC_NOT_APPROVED: study_spec.yaml is not frozen yet; conservation bridge result is provisional until `state_and_gates.py --action approve` completes."
        )

    if not spec_path.is_absolute() and not spec_path.exists():
        ws_cand = ws / spec_path
        if ws_cand.exists():
            spec_path = ws_cand
    spec = common.load_structured_file(spec_path)
    if not isinstance(spec, dict):
        raise ValueError(f"Bridge spec must be a JSON/YAML object: {spec_path}")

    bridge_id = str(spec.get("bridge_id") or f"bridge_{spec_path.stem}")
    _, raw_rows = common.load_rows(raw_source, workspace=ws)
    _, aligned_rows = common.load_rows(aligned_source, workspace=ws)

    n_raw = len(raw_rows)
    n_aligned = len(aligned_rows)

    row_adj = spec.get("row_adjustments") if isinstance(spec.get("row_adjustments"), dict) else {}
    n_quarantined = int(row_adj.get("n_quarantined", spec.get("n_quarantined", 0)))
    n_dedup = int(row_adj.get("n_dedup", spec.get("n_dedup", 0)))
    n_masked = int(row_adj.get("n_masked", spec.get("n_masked", 0)))
    n_splits = int(row_adj.get("n_splits", spec.get("n_splits", 0)))

    violations: list[dict[str, Any]] = []
    next_steps: list[str] = []

    # ------------------------------------------------------------------
    # Gate 1: Anti-Fan-Out Cardinality Assertion
    # ------------------------------------------------------------------
    cardinality = str(spec.get("join_cardinality", "1:1")).strip().upper()
    if cardinality not in ("1:1", "N:1"):
        raise ValueError(f"Unsupported join_cardinality: {cardinality!r}. Expected '1:1' or 'N:1'.")

    default_pk = _normalize_pk_cols(spec.get("pk"))
    raw_pk = _normalize_pk_cols(spec.get("raw_pk")) or default_pk
    aligned_pk = _normalize_pk_cols(spec.get("aligned_pk")) or raw_pk

    gate1_violations: list[dict[str, Any]] = []
    if n_aligned > n_raw + n_splits:
        gate1_violations.append(
            {
                "code": "FAN_OUT_ROW_INFLATION",
                "message": f"Aligned rows ({n_aligned}) exceed raw rows ({n_raw}) + declared splits ({n_splits})",
            }
        )

    raw_pk_info: dict[str, Any] = {}
    aligned_pk_info: dict[str, Any] = {}

    if aligned_pk:
        aligned_counts, aligned_nulls = _extract_key_counts(aligned_rows, aligned_pk, "aligned")
        aligned_dups = {str(k): cnt for k, cnt in aligned_counts.items() if cnt > 1}
        aligned_pk_info = {
            "pk_cols": aligned_pk,
            "unique_keys": len(aligned_counts),
            "null_pk_rows": aligned_nulls,
            "duplicate_key_count": len(aligned_dups),
            "sample_duplicates": dict(list(aligned_dups.items())[:10]),
        }
        if aligned_nulls > 0:
            gate1_violations.append(
                {
                    "code": "ALIGNED_NULL_PK",
                    "message": f"Found {aligned_nulls} rows with null/empty PK in aligned dataset ({aligned_pk})",
                }
            )

        raw_counts: Counter[tuple[str, ...]] = Counter()
        raw_has_dups = False
        if raw_pk:
            raw_counts, raw_nulls = _extract_key_counts(raw_rows, raw_pk, "raw")
            raw_has_dups = any(cnt > 1 for cnt in raw_counts.values())
            raw_pk_info = {
                "pk_cols": raw_pk,
                "unique_keys": len(raw_counts),
                "null_pk_rows": raw_nulls,
                "duplicate_key_count": sum(1 for cnt in raw_counts.values() if cnt > 1),
            }

        if cardinality == "1:1":
            if aligned_dups:
                gate1_violations.append(
                    {
                        "code": "FAN_OUT_DUPLICATE_PK",
                        "message": f"1:1 cardinality violated: {len(aligned_dups)} duplicate PK(s) in aligned",
                        "sample_duplicates": dict(list(aligned_dups.items())[:10]),
                    }
                )
            if raw_pk and n_splits == 0:
                inflated = {
                    str(k): {"raw": raw_counts.get(k, 0), "aligned": cnt}
                    for k, cnt in aligned_counts.items()
                    if cnt > raw_counts.get(k, 0)
                }
                if inflated:
                    gate1_violations.append(
                        {
                            "code": "FAN_OUT_KEY_MULTIPLICATION",
                            "message": f"1:1 key multiplicity increased for {len(inflated)} key(s) without declared splits",
                            "samples": dict(list(inflated.items())[:10]),
                        }
                    )
        else:  # N:1
            if raw_pk and not raw_has_dups and aligned_dups and n_splits == 0:
                gate1_violations.append(
                    {
                        "code": "FAN_OUT_ENRICHMENT_MULTIPLICATION",
                        "message": f"N:1 join multiplied {len(aligned_dups)} previously unique key(s) — likely M:N join fan-out",
                        "sample_duplicates": dict(list(aligned_dups.items())[:10]),
                    }
                )
            elif raw_pk and raw_has_dups and aligned_pk == raw_pk and aligned_dups and spec.get("expect_unique_aligned_pk", False):
                gate1_violations.append(
                    {
                        "code": "FAN_OUT_ROLLUP_DUPLICATE_PK",
                        "message": f"N:1 rollup expected unique aligned PK but found {len(aligned_dups)} duplicates",
                        "sample_duplicates": dict(list(aligned_dups.items())[:10]),
                    }
                )
            elif raw_pk and n_splits == 0:
                inflated = {
                    str(k): {"raw": raw_counts.get(k, 0), "aligned": cnt}
                    for k, cnt in aligned_counts.items()
                    if cnt > raw_counts.get(k, 0)
                }
                if inflated:
                    gate1_violations.append(
                        {
                            "code": "FAN_OUT_KEY_MULTIPLICATION",
                            "message": f"N:1 key multiplicity exceeded raw count for {len(inflated)} key(s)",
                            "samples": dict(list(inflated.items())[:10]),
                        }
                    )

    if spec.get("dim_source") and spec.get("dim_pk"):
        dim_pk = _normalize_pk_cols(spec.get("dim_pk"))
        _, dim_rows = common.load_rows(str(spec["dim_source"]), workspace=ws)
        dim_counts, dim_nulls = _extract_key_counts(dim_rows, dim_pk, "dim")
        dim_dups = {str(k): cnt for k, cnt in dim_counts.items() if cnt > 1}
        if dim_nulls > 0 or dim_dups:
            gate1_violations.append(
                {
                    "code": "DIM_TABLE_NON_UNIQUE_PK",
                    "message": f"Right-hand dimension table has {len(dim_dups)} duplicate key(s) and {dim_nulls} null key(s)",
                }
            )

    gate1_passed = len(gate1_violations) == 0
    violations.extend(gate1_violations)

    # ------------------------------------------------------------------
    # Gate 2: Row Conservation Bridge
    # ------------------------------------------------------------------
    reconciled_rows = n_aligned + n_quarantined + n_dedup + n_masked - n_splits
    row_residual = n_raw - reconciled_rows
    gate2_passed = row_residual == 0
    if not gate2_passed:
        violations.append(
            {
                "code": "ROW_CONSERVATION_MISMATCH",
                "message": (
                    f"Row bridge failed: N_raw ({n_raw}) != N_aligned ({n_aligned}) + N_quarantined ({n_quarantined}) "
                    f"+ N_dedup ({n_dedup}) + N_masked ({n_masked}) - N_splits ({n_splits}) = {reconciled_rows} "
                    f"(residual={row_residual})"
                ),
            }
        )
        next_steps.append("Use align_apply.py to apply dedup/masking rules and auto-generate exact row_adjustments in bridge_spec.json.")

    # ------------------------------------------------------------------
    # Gate 3: Exact Decimal Value / Amount Conservation Bridge
    # ------------------------------------------------------------------
    val_col_raw = spec.get("value_col_raw") or spec.get("value_col")
    val_col_aligned = spec.get("value_col_aligned") or val_col_raw
    allow_blank = bool(spec.get("allow_blank_as_zero", False))

    gate3: dict[str, Any]
    if val_col_raw and val_col_aligned:
        tolerance = _validate_tolerance(spec.get("value_tolerance", constants.BRIDGE_DEFAULT_VALUE_TOLERANCE))
        sum_raw, raw_val_errs = _sum_decimal_col(raw_rows, str(val_col_raw), "raw", allow_blank_as_zero=allow_blank)
        sum_aligned, aligned_val_errs = _sum_decimal_col(
            aligned_rows, str(val_col_aligned), "aligned", allow_blank_as_zero=allow_blank
        )
        val_parse_errs = raw_val_errs + aligned_val_errs

        val_adj_raw = spec.get("value_adjustments") if isinstance(spec.get("value_adjustments"), dict) else {}
        canonical_keys = constants.BRIDGE_CANONICAL_VALUE_ADJUSTMENTS
        canonical_set = set(canonical_keys)

        adj_breakdown: dict[str, str] = {}
        adj_total = Decimal("0")
        disallowed_keys: list[str] = []

        for k in canonical_keys:
            if k in val_adj_raw:
                d_val = common.to_decimal(val_adj_raw[k])
                adj_breakdown[k] = str(d_val)
                adj_total += d_val
            elif k in spec:
                d_val = common.to_decimal(spec[k])
                adj_breakdown[k] = str(d_val)
                adj_total += d_val

        for k in val_adj_raw.keys():
            if str(k) not in canonical_set:
                disallowed_keys.append(str(k))

        if disallowed_keys:
            violations.append(
                {
                    "code": "DISALLOWED_VALUE_ADJUSTMENT_KEY",
                    "disallowed_keys": disallowed_keys,
                    "allowed_keys": list(canonical_keys),
                    "message": (
                        f"Arbitrary custom plug adjustment key(s) {disallowed_keys} are forbidden; "
                        f"allowed canonical keys: {list(canonical_keys)}"
                    ),
                }
            )
            next_steps.append(f"Replace custom adjustment key(s) {disallowed_keys} with canonical accounting terms in {list(canonical_keys)}.")

        reconciled_value = sum_aligned + adj_total
        val_residual = sum_raw - reconciled_value
        gate3_passed = (len(val_parse_errs) == 0) and (len(disallowed_keys) == 0) and (abs(val_residual) <= tolerance)
        if val_parse_errs:
            violations.append(
                {
                    "code": "VALUE_DECIMAL_PARSE_ERROR",
                    "message": f"Encountered {len(val_parse_errs)} non-decimal cell(s)",
                    "samples": val_parse_errs[:10],
                }
            )
            if not str(raw_source).startswith(("sqlite://", "sqlite:")):
                next_steps.append(
                    "Raw CSV appears to contain unquarantined malformed rows. Run `eda_probe_v2.py --stage-table staged_<name>` "
                    "first, then pass `--raw sqlite://staged_<name>` to align_apply.py and conservation_bridge.py."
                )
        if abs(val_residual) > tolerance:
            violations.append(
                {
                    "code": "VALUE_CONSERVATION_MISMATCH",
                    "message": (
                        f"Value bridge failed: sum_raw ({sum_raw}) != sum_aligned ({sum_aligned}) + adjustments ({adj_total}) "
                        f"= {reconciled_value}; residual={val_residual} exceeds tolerance={tolerance}"
                    ),
                }
            )
        gate3 = {
            "passed": gate3_passed,
            "skipped": False,
            "value_col_raw": str(val_col_raw),
            "value_col_aligned": str(val_col_aligned),
            "sum_raw": str(sum_raw),
            "sum_aligned": str(sum_aligned),
            "adjustments": adj_breakdown,
            "adjustments_total": str(adj_total),
            "reconciled_value": str(reconciled_value),
            "residual": str(val_residual),
            "tolerance": str(tolerance),
            "parse_errors": val_parse_errs[:10],
            "disallowed_keys": disallowed_keys,
        }
    else:
        gate3_passed = True
        gate3 = {
            "passed": True,
            "skipped": True,
            "note": "No value_col_raw/value_col_aligned specified in bridge spec (row-only conservation)",
        }

    overall_passed = gate1_passed and gate2_passed and gate3_passed
    now = common.utc_now_iso()
    upstream_q = _upstream_quarantine_context(state, raw_source)

    report: dict[str, Any] = {
        "ok": overall_passed,
        "passed": overall_passed,
        "bridge_id": bridge_id,
        "timestamp": now,
        "raw_source": raw_source,
        "aligned_source": aligned_source,
        "spec_path": common.rel_path_or_str(spec_path, ws),
        "upstream_quarantine": upstream_q,
        "warnings": warnings,
        "gates": {
            "anti_fan_out": {
                "passed": gate1_passed,
                "join_cardinality": cardinality,
                "raw_pk": raw_pk_info,
                "aligned_pk": aligned_pk_info,
                "violations": gate1_violations,
            },
            "row_conservation": {
                "passed": gate2_passed,
                "n_raw": n_raw,
                "n_aligned": n_aligned,
                "n_quarantined": n_quarantined,
                "n_dedup": n_dedup,
                "n_masked": n_masked,
                "n_splits": n_splits,
                "reconciled_rows": reconciled_rows,
                "residual": row_residual,
            },
            "value_conservation": gate3,
        },
        "violations": violations,
    }
    if next_steps:
        report["next_step"] = " ".join(next_steps)

    if mode == "compact" or common.get_ws_db_path(ws).exists():
        conn = common.connect_ws_db(ws, init_schema=True)
        try:
            conn.execute(
                "INSERT OR REPLACE INTO reconciliation_bridge (bridge_id, created_at, passed, payload_json) VALUES (?, ?, ?, ?)",
                (bridge_id, now, 1 if overall_passed else 0, json.dumps(report, ensure_ascii=False)),
            )
            conn.commit()
        finally:
            conn.close()

    target_json = out_path
    if target_json is None and mode == "standard":
        target_json = ws / "03_aligned" / "reconciliation_bridge.json"
    if target_json is not None:
        target_json.parent.mkdir(parents=True, exist_ok=True)
        target_json.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        rel_out = common.rel_path_or_str(target_json, ws)
        report["output_file"] = rel_out
        state.setdefault("artifacts", {})["reconciliation_bridge"] = {
            "path": rel_out,
            "sha256": common.sha256_file(target_json),
            "status": "FRESH" if overall_passed else "FAILED",
            "verified_at": now,
        }

    # Register aligned file & bridge spec hashes when local files (for P0-8 check_stale)
    if not str(aligned_source).startswith(("sqlite://", "sqlite:")):
        ap = Path(aligned_source)
        if not ap.is_absolute():
            ap = ws / ap
        if ap.exists() and ap.is_file():
            rel_a = common.rel_path_or_str(ap, ws)
            state.setdefault("artifacts", {})[f"aligned_{bridge_id}"] = {
                "path": rel_a,
                "sha256": common.sha256_file(ap),
                "status": "FRESH" if overall_passed else "FAILED",
                "verified_at": now,
            }
    if spec_path.exists() and spec_path.is_file():
        state.setdefault("rule_hashes", {})[common.rel_path_or_str(spec_path, ws)] = common.sha256_file(spec_path)

    state.setdefault("gate_results", {})["conservation_bridge"] = {
        "bridge_id": bridge_id,
        "passed": overall_passed,
        "timestamp": now,
        "violation_count": len(violations),
    }
    if overall_passed and state.get("current_stage") in ("S0", "S1-A"):
        state["current_stage"] = "S2"
    common.save_state(ws, state)

    return report


def render_summary(report: dict[str, Any]) -> str:
    status = "PASS" if report.get("passed") else "FAIL"
    g = report.get("gates") or {}
    rc = g.get("row_conservation") or {}
    vc = g.get("value_conservation") or {}
    lines = [
        f"[CONSERVATION BRIDGE {status}] id={report.get('bridge_id')} "
        f"rows={rc.get('n_raw')}->{rc.get('n_aligned')} (residual={rc.get('residual')}) "
        f"val_residual={vc.get('residual', 'skipped')} violations={len(report.get('violations', []))}"
    ]
    for w in report.get("warnings", []):
        lines.append(f"  [WARN] {w}")
    for v in report.get("violations", [])[:5]:
        lines.append(f"  [FAIL] {v.get('code')}: {v.get('message')}")
    if report.get("next_step"):
        lines.append(f"  next_step: {report['next_step']}")
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="S2 Mathematical Conservation Bridge: Anti-Fan-Out + Row Conservation + Exact Decimal Value Bridge."
    )
    p.add_argument("--workspace", required=True, help="Workspace directory")
    p.add_argument("--raw", required=True, help="Raw/staged dataset path (CSV/JSON) or sqlite://table_name")
    p.add_argument("--aligned", required=True, help="Aligned dataset path (CSV/JSON) or sqlite://table_name")
    p.add_argument("--spec", required=True, help="Bridge specification JSON or YAML file")
    p.add_argument("--out", default=None, help="Optional output path for reconciliation_bridge.json")
    p.add_argument(
        "--require-approved",
        action="store_true",
        help="Fail with exit 1 if _control/study_spec.yaml has not been approved yet",
    )
    p.add_argument("--summary", action="store_true", help="Print concise summary instead of full JSON")
    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        report = run_conservation_bridge(
            workspace=Path(args.workspace),
            raw_source=args.raw,
            aligned_source=args.aligned,
            spec_path=Path(args.spec),
            out_path=Path(args.out) if args.out else None,
            require_approved=args.require_approved,
        )
    except Exception as exc:
        err = common.format_error_payload(
            str(exc),
            next_step="Verify --raw/--aligned sources exist, value_tolerance is in [0, 1e6], and value_adjustments only use canonical keys.",
            passed=False,
        )
        print(json.dumps(err, ensure_ascii=False, indent=2), file=sys.stderr)
        return 1

    if args.summary:
        print(render_summary(report))
    else:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report.get("passed") else 1


if __name__ == "__main__":
    sys.exit(main())
