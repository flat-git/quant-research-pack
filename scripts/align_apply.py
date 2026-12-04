#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
S2 Declarative Alignment & Bridge-Spec Generator (align_apply.py) — L0 Pure Python Stdlib.

Applies externalized, replayable alignment rules (`align_rules.json` / `.yaml`) to a staged or raw table:
  1. Primary-key deduplication (keep='first' | 'last') -> tracks `n_dedup` and exact Decimal value excluded
  2. Refund / reversal masking (amount < 0 and/or status match) -> tracks `n_masked` and `v_reversals_masked`
  3. Explicit row exclusion filters -> tracks excluded count (into `n_masked`) and `v_excluded`
  4. Entity crosswalk mapping (inline mapping dict or external CSV/JSON/YAML file)
  5. Optional net-amount derivation (subtracting coupon/subsidy/rebate column) -> tracks `v_coupon_subsidy_rebate`

Outputs aligned rows to `03_aligned/` CSV or `sqlite://aligned_*` and automatically emits an exact
`bridge_spec.json` ready for `conservation_bridge.py` (residual = 0.00).
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from decimal import Decimal
from pathlib import Path
from typing import Any

_SCRIPT_DIR = Path(__file__).resolve().parent
if str(_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_DIR))

import common  # noqa: E402
import constants  # noqa: E402


def _normalize_pk(val: Any) -> list[str]:
    if val is None:
        return []
    if isinstance(val, str):
        return [c.strip() for c in val.split(",") if c.strip()]
    if isinstance(val, list):
        return [str(c).strip() for c in val if str(c).strip()]
    raise ValueError(f"Invalid pk specification in align rules: {val!r}")


def _row_decimal(row: dict[str, Any], col: str | None) -> Decimal:
    if not col:
        return Decimal("0")
    raw = row.get(col)
    s = "" if raw is None else str(raw).strip()
    if not s:
        return Decimal("0")
    return common.to_decimal(s)


def _match_filter(row: dict[str, Any], flt: dict[str, Any]) -> bool:
    col = str(flt.get("column", "")).strip()
    if not col:
        return False
    op = str(flt.get("op", "==")).strip().lower()
    raw_val = row.get(col)
    s_val = "" if raw_val is None else str(raw_val).strip()

    if op in ("in", "not_in"):
        targets = flt.get("values")
        if targets is None:
            targets = flt.get("value")
        target_set = {str(x).strip().lower() for x in (targets if isinstance(targets, (list, tuple, set)) else [targets])}
        hit = s_val.lower() in target_set
        return hit if op == "in" else not hit
    if op == "==":
        return s_val.lower() == str(flt.get("value", "")).strip().lower()
    if op == "!=":
        return s_val.lower() != str(flt.get("value", "")).strip().lower()
    if op == "contains":
        return str(flt.get("value", "")).strip().lower() in s_val.lower()
    if op == "regex":
        return bool(re.search(str(flt.get("value", "")), s_val, re.IGNORECASE))
    if op in ("<", "<=", ">", ">="):
        if not s_val:
            return False
        lhs = common.to_decimal(s_val)
        rhs = common.to_decimal(flt.get("value", 0))
        if op == "<":
            return lhs < rhs
        if op == "<=":
            return lhs <= rhs
        if op == ">":
            return lhs > rhs
        return lhs >= rhs
    raise ValueError(f"Unsupported exclude_filter operator: {op!r}")


def _load_crosswalk_specs(raw_cw: Any, ws: Path) -> list[dict[str, Any]]:
    if not raw_cw:
        return []
    specs = raw_cw if isinstance(raw_cw, list) else [raw_cw]
    loaded: list[dict[str, Any]] = []
    for spec in specs:
        if not isinstance(spec, dict):
            continue
        col = str(spec.get("column") or spec.get("source_column") or "").strip()
        if not col:
            continue
        target_col = str(spec.get("target_column") or col).strip()
        mapping: dict[str, str] = {}
        if isinstance(spec.get("mapping"), dict):
            for k, v in spec["mapping"].items():
                mapping[str(k).strip().lower()] = str(v).strip()
        if spec.get("file"):
            cw_file = str(spec["file"])
            src_c = str(spec.get("source_col") or "source_entity")
            tgt_c = str(spec.get("target_col") or "canonical_entity")
            _, cw_rows = common.load_rows(cw_file, workspace=ws)
            for r in cw_rows:
                sk = str(r.get(src_c, "") or "").strip()
                tv = str(r.get(tgt_c, "") or "").strip()
                if sk:
                    mapping[sk.lower()] = tv
        loaded.append({"column": col, "target_column": target_col, "mapping": mapping})
    return loaded


def apply_alignment(
    workspace: Path,
    input_source: str,
    rules_path: Path,
    out_table: str | None = None,
    out_csv: Path | None = None,
    out_bridge_spec: Path | None = None,
) -> dict[str, Any]:
    ws = workspace.resolve()
    state = common.load_state(ws)
    mode = state.get("mode") or common.workspace_mode(ws)

    rules = common.load_structured_file(rules_path)
    if not isinstance(rules, dict):
        raise ValueError(f"Alignment rules must be a JSON/YAML object: {rules_path}")

    cols, raw_rows = common.load_rows(input_source, workspace=ws)
    if not cols and not raw_rows:
        raise ValueError(f"Input source has no columns or rows: {input_source}")

    pk_cols = _normalize_pk(rules.get("pk") or rules.get("pk_columns"))
    val_col = rules.get("value_col") or rules.get("value_col_raw")
    val_col_aligned = rules.get("value_col_aligned") or val_col
    cardinality = str(rules.get("join_cardinality", "1:1")).strip().upper()
    tolerance = str(rules.get("value_tolerance", constants.BRIDGE_DEFAULT_VALUE_TOLERANCE))
    bridge_id = str(rules.get("bridge_id") or f"bridge_{rules_path.stem}")

    # Validate configured columns exist
    for c in pk_cols:
        if c not in cols:
            raise ValueError(f"PK column {c!r} not found in input columns: {cols}")
    if val_col and val_col not in cols:
        raise ValueError(f"Value column {val_col!r} not found in input columns: {cols}")

    working: list[dict[str, Any]] = [dict(r) for r in raw_rows]
    n_raw = len(working)

    # 1. Explicit exclusion filters
    exclude_filters = rules.get("exclude_filters") or rules.get("exclusions") or []
    n_excluded_filter = 0
    v_excluded = Decimal("0")
    if exclude_filters:
        kept: list[dict[str, Any]] = []
        for r in working:
            if any(_match_filter(r, f) for f in exclude_filters if isinstance(f, dict)):
                n_excluded_filter += 1
                v_excluded += _row_decimal(r, val_col)
            else:
                kept.append(r)
        working = kept

    # 2. Refund / reversal masking
    rev_cfg = rules.get("mask_reversals")
    if rev_cfg is None and rules.get("mask_negative_reversals") is True:
        rev_cfg = {"enabled": True, "lt_zero": True}
    elif rev_cfg is True:
        rev_cfg = {"enabled": True, "lt_zero": True}

    n_reversals_masked = 0
    v_reversals_masked = Decimal("0")
    if isinstance(rev_cfg, dict) and rev_cfg.get("enabled", True):
        rev_col = str(rev_cfg.get("column") or val_col or "").strip()
        lt_zero = bool(rev_cfg.get("lt_zero", True))
        status_col = str(rev_cfg.get("status_col") or "").strip()
        status_vals = {str(x).strip().lower() for x in (rev_cfg.get("status_values") or []) if str(x).strip()}
        kept = []
        for r in working:
            is_rev = False
            if lt_zero and rev_col and rev_col in r:
                raw_v = str(r.get(rev_col, "") or "").strip()
                if raw_v:
                    try:
                        if common.to_decimal(raw_v) < 0:
                            is_rev = True
                    except ValueError:
                        pass
            if not is_rev and status_col and status_vals:
                st_v = str(r.get(status_col, "") or "").strip().lower()
                if st_v in status_vals:
                    is_rev = True
            if is_rev:
                n_reversals_masked += 1
                v_reversals_masked += _row_decimal(r, val_col)
            else:
                kept.append(r)
        working = kept

    # 3. Primary-key deduplication
    dedup_cfg = rules.get("dedup")
    if dedup_cfg is True:
        dedup_cfg = {"enabled": True, "keep": "first"}
    n_dedup = 0
    v_dedup_excluded = Decimal("0")
    if isinstance(dedup_cfg, dict) and dedup_cfg.get("enabled", True):
        dedup_keys = _normalize_pk(dedup_cfg.get("keys")) or pk_cols
        if not dedup_keys:
            raise ValueError("dedup is enabled in align rules but no `pk` or `dedup.keys` column is specified")
        keep = str(dedup_cfg.get("keep", "first")).strip().lower()
        if keep not in ("first", "last"):
            raise ValueError(f"Unsupported dedup.keep={keep!r}; expected 'first' or 'last'")
        if keep == "first":
            seen: set[tuple[str, ...]] = set()
            kept = []
            for r in working:
                k = tuple(str(r.get(c, "") or "").strip() for c in dedup_keys)
                if k in seen:
                    n_dedup += 1
                    v_dedup_excluded += _row_decimal(r, val_col)
                else:
                    seen.add(k)
                    kept.append(r)
            working = kept
        else:
            seen_rev: set[tuple[str, ...]] = set()
            kept_rev: list[dict[str, Any]] = []
            for r in reversed(working):
                k = tuple(str(r.get(c, "") or "").strip() for c in dedup_keys)
                if k in seen_rev:
                    n_dedup += 1
                    v_dedup_excluded += _row_decimal(r, val_col)
                else:
                    seen_rev.add(k)
                    kept_rev.append(r)
            working = list(reversed(kept_rev))
        v_excluded += v_dedup_excluded

    # 4. Crosswalk entity canonicalization (preserves cardinality & values)
    cw_specs = _load_crosswalk_specs(rules.get("crosswalk"), ws)
    out_cols = list(cols)
    cw_stats: list[dict[str, Any]] = []
    for cw in cw_specs:
        src_c = cw["column"]
        tgt_c = cw["target_column"]
        mp = cw["mapping"]
        if tgt_c not in out_cols:
            out_cols.append(tgt_c)
        mapped_cnt = 0
        for r in working:
            orig = str(r.get(src_c, "") or "").strip()
            repl = mp.get(orig.lower())
            if repl is not None:
                r[tgt_c] = repl
                mapped_cnt += 1
            else:
                r[tgt_c] = orig
        cw_stats.append({"column": src_c, "target_column": tgt_c, "mapped_rows": mapped_cnt})

    # 5. Optional coupon/subsidy/rebate deduction to form net aligned value column
    v_coupon_subsidy = Decimal("0")
    deduct_cols_raw = (
        rules.get("coupon_subsidy_cols")
        or ([rules["coupon_col"]] if rules.get("coupon_col") else [])
        or ([rules["rebate_col"]] if rules.get("rebate_col") else [])
        or ([rules["subsidy_col"]] if rules.get("subsidy_col") else [])
    )
    deduct_cols = [str(c).strip() for c in deduct_cols_raw if str(c).strip()]
    if val_col and (deduct_cols or (val_col_aligned and val_col_aligned != val_col)):
        if val_col_aligned and val_col_aligned not in out_cols:
            out_cols.append(str(val_col_aligned))
        for r in working:
            gross = _row_decimal(r, val_col)
            ded = Decimal("0")
            for dc in deduct_cols:
                ded += _row_decimal(r, dc)
            v_coupon_subsidy += ded
            r[str(val_col_aligned)] = str(gross - ded)

    # Persist aligned output
    aligned_ref: str
    if out_table or (out_csv is None and mode == "compact"):
        raw_tbl = out_table or f"aligned_{rules_path.stem}"
        tbl_name = common.sanitize_sql_ident(raw_tbl)
        conn = common.connect_ws_db(ws, init_schema=True)
        try:
            common.write_table_to_sqlite(conn, tbl_name, out_cols, working, overwrite=True)
        finally:
            conn.close()
        aligned_ref = f"sqlite://{tbl_name}"
    else:
        target_csv = out_csv or (ws / "03_aligned" / f"{rules_path.stem}_aligned.csv")
        target_csv = target_csv if target_csv.is_absolute() else (ws / target_csv)
        target_csv.parent.mkdir(parents=True, exist_ok=True)
        with target_csv.open("w", encoding="utf-8", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=out_cols, extrasaction="ignore")
            w.writeheader()
            for r in working:
                w.writerow({c: ("" if r.get(c) is None else r.get(c)) for c in out_cols})
        aligned_ref = common.rel_path_or_str(target_csv, ws)
        state.setdefault("artifacts", {})[f"aligned_{rules_path.stem}"] = {
            "path": aligned_ref,
            "sha256": common.sha256_file(target_csv),
            "status": "FRESH",
            "generated_at": common.utc_now_iso(),
        }

    # Build exact bridge_spec.json for conservation_bridge.py
    n_masked_total = n_reversals_masked + n_excluded_filter
    val_adj: dict[str, str] = {}
    if v_reversals_masked != 0:
        val_adj["v_reversals_masked"] = str(v_reversals_masked)
    if v_excluded != 0:
        val_adj["v_excluded"] = str(v_excluded)
    if v_coupon_subsidy != 0:
        val_adj["v_coupon_subsidy_rebate"] = str(v_coupon_subsidy)

    # Include any explicit canonical constant adjustments declared in rules
    extra_val_adj = rules.get("value_adjustments") if isinstance(rules.get("value_adjustments"), dict) else {}
    for k, v in extra_val_adj.items():
        if k in constants.BRIDGE_CANONICAL_VALUE_ADJUSTMENTS:
            existing = common.to_decimal(val_adj.get(k, "0"))
            total_k = existing + common.to_decimal(v)
            if total_k != 0:
                val_adj[k] = str(total_k)

    bridge_spec: dict[str, Any] = {
        "bridge_id": bridge_id,
        "join_cardinality": cardinality,
        "pk": pk_cols,
        "row_adjustments": {
            "n_quarantined": 0,
            "n_dedup": n_dedup,
            "n_masked": n_masked_total,
            "n_splits": 0,
        },
    }
    if val_col:
        bridge_spec["value_col_raw"] = str(val_col)
        bridge_spec["value_col_aligned"] = str(val_col_aligned or val_col)
        bridge_spec["value_tolerance"] = tolerance
        bridge_spec["value_adjustments"] = val_adj

    bridge_spec_ref: str | None = None
    target_spec = out_bridge_spec
    if target_spec is None and mode == "standard":
        target_spec = ws / "02_mappings" / f"{bridge_id}_spec.json"
    if target_spec is not None:
        target_spec = target_spec if target_spec.is_absolute() else (ws / target_spec)
        target_spec.parent.mkdir(parents=True, exist_ok=True)
        target_spec.write_text(json.dumps(bridge_spec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        bridge_spec_ref = common.rel_path_or_str(target_spec, ws)
        state.setdefault("artifacts", {})[f"bridge_spec_{bridge_id}"] = {
            "path": bridge_spec_ref,
            "sha256": common.sha256_file(target_spec),
            "status": "FRESH",
            "generated_at": common.utc_now_iso(),
        }

    # Register rules hash for staleness tracking
    state.setdefault("rule_hashes", {})[common.rel_path_or_str(rules_path, ws)] = common.sha256_file(rules_path)
    common.save_state(ws, state)

    return {
        "ok": True,
        "workspace": str(ws),
        "input_source": input_source,
        "rules_path": common.rel_path_or_str(rules_path, ws),
        "aligned_output": aligned_ref,
        "bridge_spec_path": bridge_spec_ref,
        "counts": {
            "n_raw": n_raw,
            "n_aligned": len(working),
            "n_dedup": n_dedup,
            "n_reversals_masked": n_reversals_masked,
            "n_excluded_by_filter": n_excluded_filter,
            "n_masked_total": n_masked_total,
        },
        "value_adjustments": val_adj,
        "crosswalk_stats": cw_stats,
        "bridge_spec": bridge_spec,
        "next_step": (
            f"Run conservation_bridge.py --workspace {ws} --raw {input_source} "
            f"--aligned {aligned_ref} --spec {bridge_spec_ref or '<bridge_spec.json>'}"
        ),
    }


def render_summary(res: dict[str, Any]) -> str:
    c = res["counts"]
    lines = [
        f"[ALIGN OK] raw={c['n_raw']} -> aligned={c['n_aligned']} "
        f"(dedup={c['n_dedup']}, reversals={c['n_reversals_masked']}, excluded={c['n_excluded_by_filter']})",
        f"  aligned_output: {res['aligned_output']}",
    ]
    if res.get("bridge_spec_path"):
        lines.append(f"  bridge_spec: {res['bridge_spec_path']}")
    if res.get("value_adjustments"):
        lines.append(f"  value_adjustments: {res['value_adjustments']}")
    lines.append(f"  next_step: {res['next_step']}")
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="S2 Declarative Alignment & Bridge-Spec Generator (dedup, reversal mask, filter, crosswalk)."
    )
    p.add_argument("--workspace", required=True, help="Workspace directory")
    p.add_argument("--input", required=True, help="Input staged/raw CSV/JSON path or sqlite://table")
    p.add_argument("--rules", required=True, help="Declarative alignment rules JSON/YAML file")
    p.add_argument("--out-table", default=None, help="Output SQLite table name in workspace.sqlite")
    p.add_argument("--out-csv", default=None, help="Output aligned CSV path (default: 03_aligned/<rules>_aligned.csv in standard mode)")
    p.add_argument("--out-bridge-spec", default=None, help="Output path for auto-generated bridge_spec.json")
    p.add_argument("--summary", action="store_true", help="Print concise summary instead of full JSON")
    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        res = apply_alignment(
            workspace=Path(args.workspace),
            input_source=args.input,
            rules_path=Path(args.rules),
            out_table=args.out_table,
            out_csv=Path(args.out_csv) if args.out_csv else None,
            out_bridge_spec=Path(args.out_bridge_spec) if args.out_bridge_spec else None,
        )
    except Exception as exc:
        err = common.format_error_payload(
            str(exc),
            next_step="Check --input (use sqlite://staged_<name> from eda_probe_v2 --stage-table if raw CSV has bad rows) and column names in --rules.",
        )
        print(json.dumps(err, ensure_ascii=False, indent=2), file=sys.stderr)
        return 1

    if args.summary:
        print(render_summary(res))
    else:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
