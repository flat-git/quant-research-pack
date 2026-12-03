#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
S2 Mathematical Conservation Bridge (conservation_bridge.py) — L0 Pure Python Stdlib.

Executes three hard mathematical conservation gates (inspired by dbt-audit-helper):
  1. Anti-Fan-Out Cardinality Assertion (1:1 or N:1 PK uniqueness / no M:N inflation)
  2. Row Conservation Bridge:
       N_raw == N_aligned + N_quarantined + N_dedup + N_masked - N_splits
  3. Exact Decimal Value / Amount Conservation Bridge (default tolerance 0.01):
       sum(V_raw) == sum(V_aligned) + delta_fx_unit_deflator + delta_commodity_pass_through
                     + v_coupon_subsidy_rebate + v_volume_rebate_accrual
                     + v_reversals_masked + v_excluded

Any failed gate persists structured diagnostics and exits with code 1.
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


def run_conservation_bridge(
    workspace: Path,
    raw_source: str,
    aligned_source: str,
    spec_path: Path,
    out_path: Path | None = None,
) -> dict[str, Any]:
    ws = workspace.resolve()
    state = common.load_state(ws)
    mode = state.get("mode") or common.workspace_mode(ws)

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
                # Fact table had unique keys; N:1 dimension enrichment must not multiply fact keys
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

    # Optional dimension-table uniqueness assertion for N:1 joins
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
    # N_raw == N_aligned + N_quarantined + N_dedup + N_masked - N_splits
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

    # ------------------------------------------------------------------
    # Gate 3: Exact Decimal Value / Amount Conservation Bridge
    # ------------------------------------------------------------------
    val_col_raw = spec.get("value_col_raw") or spec.get("value_col")
    val_col_aligned = spec.get("value_col_aligned") or val_col_raw
    allow_blank = bool(spec.get("allow_blank_as_zero", False))

    gate3: dict[str, Any]
    if val_col_raw and val_col_aligned:
        tolerance = common.to_decimal(spec.get("value_tolerance", "0.01"))
        sum_raw, raw_val_errs = _sum_decimal_col(raw_rows, str(val_col_raw), "raw", allow_blank_as_zero=allow_blank)
        sum_aligned, aligned_val_errs = _sum_decimal_col(
            aligned_rows, str(val_col_aligned), "aligned", allow_blank_as_zero=allow_blank
        )
        val_parse_errs = raw_val_errs + aligned_val_errs

        val_adj_raw = spec.get("value_adjustments") if isinstance(spec.get("value_adjustments"), dict) else {}
        # Support canonical bridge terms (plus any explicit custom terms)
        canonical_keys = (
            "delta_fx_unit_deflator",
            "delta_fx",
            "delta_unit_deflator",
            "delta_commodity_pass_through",
            "v_coupon_subsidy_rebate",
            "v_volume_rebate_accrual",
            "v_reversals_masked",
            "v_excluded",
        )
        adj_breakdown: dict[str, str] = {}
        adj_total = Decimal("0")
        seen_keys: set[str] = set()
        for k in canonical_keys:
            if k in val_adj_raw:
                d_val = common.to_decimal(val_adj_raw[k])
                adj_breakdown[k] = str(d_val)
                adj_total += d_val
                seen_keys.add(k)
            elif k in spec:
                d_val = common.to_decimal(spec[k])
                adj_breakdown[k] = str(d_val)
                adj_total += d_val
                seen_keys.add(k)
        for k, v in val_adj_raw.items():
            if k not in seen_keys:
                d_val = common.to_decimal(v)
                adj_breakdown[str(k)] = str(d_val)
                adj_total += d_val

        reconciled_value = sum_aligned + adj_total
        val_residual = sum_raw - reconciled_value
        gate3_passed = (len(val_parse_errs) == 0) and (abs(val_residual) <= tolerance)
        if val_parse_errs:
            violations.append(
                {
                    "code": "VALUE_DECIMAL_PARSE_ERROR",
                    "message": f"Encountered {len(val_parse_errs)} non-decimal cell(s)",
                    "samples": val_parse_errs[:10],
                }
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
    report: dict[str, Any] = {
        "ok": overall_passed,
        "passed": overall_passed,
        "bridge_id": bridge_id,
        "timestamp": now,
        "raw_source": raw_source,
        "aligned_source": aligned_source,
        "spec_path": str(spec_path),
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

    # Persist to SQLite in compact mode (or whenever workspace.sqlite exists)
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

    # Persist JSON file in standard mode or when --out explicitly specified
    target_json = out_path
    if target_json is None and mode == "standard":
        target_json = ws / "03_aligned" / "reconciliation_bridge.json"
    if target_json is not None:
        target_json.parent.mkdir(parents=True, exist_ok=True)
        target_json.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        report["output_file"] = str(target_json)

    # Update state.json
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


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="S2 Mathematical Conservation Bridge: Anti-Fan-Out + Row Conservation + Exact Decimal Value Bridge."
    )
    p.add_argument("--workspace", required=True, help="Workspace directory")
    p.add_argument("--raw", required=True, help="Raw dataset path (CSV/JSON) or sqlite://table_name")
    p.add_argument("--aligned", required=True, help="Aligned dataset path (CSV/JSON) or sqlite://table_name")
    p.add_argument("--spec", required=True, help="Bridge specification JSON or YAML file")
    p.add_argument("--out", default=None, help="Optional output path for reconciliation_bridge.json")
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
        )
    except Exception as exc:
        print(json.dumps({"ok": False, "passed": False, "error": str(exc)}, ensure_ascii=False, indent=2), file=sys.stderr)
        return 1

    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
