#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Stratified Rule Audit v2 (stratified_audit_v2.py) — L0 Pure Python Stdlib.

Features:
  1. Full Python regex support (including negative lookaheads `(?!...)`) — NEVER calls `re.escape`.
  2. Samples BOTH matched positives (`--n-pos` per category) AND unmatched negatives (`--n-neg`)
     so both Precision AND Recall can be estimated.
  3. `sample` mode outputs `exceptions_and_overrides.csv` (and/or sqlite table) with empty
     `human_verdict` (TP/FP/TN/FN) and `human_note` columns and marks `audit_mode = "rule_only"`.
  4. `score` mode verifies genuine human backfilling of `human_verdict` and computes exact per-category & macro P/R/F1.
"""
from __future__ import annotations

import argparse
import csv
import json
import random
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

_SCRIPT_DIR = Path(__file__).resolve().parent
if str(_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_DIR))

import common  # noqa: E402

VALID_VERDICTS = frozenset({"TP", "FP", "TN", "FN"})
NEGATIVE_BUCKET = "__NEGATIVE__"
AUDIT_COLUMNS = [
    "record_id",
    "sampled_category",
    "rule_prediction",
    "matched_terms",
    "text_snippet",
    "human_verdict",
    "human_note",
    "seed",
]


def load_regex_rules(rules_path: Path) -> dict[str, dict[str, list[tuple[str, re.Pattern[str]]]]]:
    """Load YAML or JSON regex rules WITHOUT re.escape (full regex / negative lookahead supported)."""
    data = common.load_structured_file(rules_path)
    if not isinstance(data, dict):
        raise ValueError(f"Rules file must define a mapping: {rules_path}")

    raw_map: Any = data.get("categories") or data.get("themes") or data.get("rules") or data
    compiled: dict[str, dict[str, list[tuple[str, re.Pattern[str]]]]] = {}

    if isinstance(raw_map, list):
        grouped_inc: dict[str, list[str]] = defaultdict(list)
        grouped_exc: dict[str, list[str]] = defaultdict(list)
        for item in raw_map:
            if not isinstance(item, dict):
                continue
            cat = str(item.get("category") or item.get("name") or item.get("id") or "").strip()
            if not cat:
                continue
            if item.get("pattern"):
                grouped_inc[cat].append(str(item["pattern"]))
            for p in item.get("patterns", []) or item.get("keywords", []) or []:
                grouped_inc[cat].append(str(p))
            for ep in item.get("exclude_patterns", []) or []:
                grouped_exc[cat].append(str(ep))
        for cat, pats in grouped_inc.items():
            compiled[cat] = {
                "include": [(p, _compile_regex(p, cat)) for p in pats if p],
                "exclude": [(ep, _compile_regex(ep, cat)) for ep in grouped_exc.get(cat, []) if ep],
            }
        return compiled

    if isinstance(raw_map, dict):
        for cat, val in raw_map.items():
            cat_str = str(cat).strip()
            if not cat_str:
                continue
            inc_pats: list[str] = []
            exc_pats: list[str] = []
            if isinstance(val, list):
                inc_pats = [str(p) for p in val if str(p)]
            elif isinstance(val, str):
                inc_pats = [val]
            elif isinstance(val, dict):
                for key in ("patterns", "regexes", "keywords", "include"):
                    if isinstance(val.get(key), list):
                        inc_pats.extend(str(p) for p in val[key] if str(p))
                if isinstance(val.get("pattern"), str) and val["pattern"]:
                    inc_pats.append(val["pattern"])
                for key in ("exclude_patterns", "exclude"):
                    if isinstance(val.get(key), list):
                        exc_pats.extend(str(p) for p in val[key] if str(p))
            if inc_pats:
                compiled[cat_str] = {
                    "include": [(p, _compile_regex(p, cat_str)) for p in inc_pats],
                    "exclude": [(ep, _compile_regex(ep, cat_str)) for ep in exc_pats],
                }

    if not compiled:
        raise ValueError(f"No valid regex rules found in {rules_path}")
    return compiled


def _compile_regex(pattern: str, category: str) -> re.Pattern[str]:
    try:
        return re.compile(pattern, re.IGNORECASE)
    except re.error as exc:
        raise ValueError(f"Invalid regex in category {category!r}: {pattern!r} ({exc})") from exc


def _extract_text(row: dict[str, Any], text_cols: list[str]) -> str:
    parts = [str(row.get(c, "") or "").strip() for c in text_cols]
    return " | ".join(p for p in parts if p)


def run_sample_mode(
    workspace: Path,
    input_source: str,
    rules_path: Path,
    text_col_arg: str,
    id_col: str | None,
    n_pos: int,
    n_neg: int,
    seed: int,
    audit_file: Path | None,
) -> dict[str, Any]:
    ws = workspace.resolve()
    state = common.load_state(ws)
    mode = state.get("mode") or common.workspace_mode(ws)

    cols, rows = common.load_rows(input_source, workspace=ws)
    text_cols = [c.strip() for c in text_col_arg.split(",") if c.strip()]
    missing_cols = [c for c in text_cols if c not in cols]
    if missing_cols:
        raise ValueError(f"Text column(s) {missing_cols} not found in input columns: {cols}")

    rules = load_regex_rules(rules_path)
    rule_key = common.rel_path_or_str(rules_path, ws)
    state.setdefault("rule_hashes", {})[rule_key] = common.sha256_file(rules_path)

    pos_buckets: dict[str, list[dict[str, Any]]] = defaultdict(list)
    neg_bucket: list[dict[str, Any]] = []
    category_counts: Counter[str] = Counter()

    for idx, row in enumerate(rows, start=1):
        rec_id = str(row.get(id_col)).strip() if (id_col and row.get(id_col) not in (None, "")) else f"ROW-{idx:06d}"
        text = _extract_text(row, text_cols)
        matched_any = False

        for cat, rule_set in rules.items():
            if any(ep.search(text) for _, ep in rule_set["exclude"]):
                continue
            hits: list[str] = []
            for raw_pat, pat in rule_set["include"]:
                m = pat.search(text)
                if m:
                    hits.append(f"{m.group(0)}[{raw_pat}]")
            if hits:
                matched_any = True
                category_counts[cat] += 1
                pos_buckets[cat].append(
                    {
                        "record_id": rec_id,
                        "sampled_category": cat,
                        "rule_prediction": "POS",
                        "matched_terms": "; ".join(hits[:6]),
                        "text_snippet": text[:300].replace("\n", " "),
                        "human_verdict": "",
                        "human_note": "",
                        "seed": seed,
                    }
                )

        if not matched_any:
            neg_bucket.append(
                {
                    "record_id": rec_id,
                    "sampled_category": NEGATIVE_BUCKET,
                    "rule_prediction": "NEG",
                    "matched_terms": "",
                    "text_snippet": text[:300].replace("\n", " "),
                    "human_verdict": "",
                    "human_note": "",
                    "seed": seed,
                }
            )

    rng = random.Random(seed)
    sampled_rows: list[dict[str, Any]] = []
    per_cat_sampled: dict[str, dict[str, int]] = {}

    for cat in sorted(rules.keys()):
        pool = pos_buckets.get(cat, [])
        k = min(max(n_pos, 0), len(pool))
        chosen = rng.sample(pool, k) if k > 0 else []
        sampled_rows.extend(chosen)
        per_cat_sampled[cat] = {"population_hits": len(pool), "sampled_pos": len(chosen)}

    k_neg = min(max(n_neg, 0), len(neg_bucket))
    chosen_neg = rng.sample(neg_bucket, k_neg) if k_neg > 0 else []
    sampled_rows.extend(chosen_neg)

    written_targets: list[str] = []
    if mode == "compact" or common.get_ws_db_path(ws).exists():
        conn = common.connect_ws_db(ws, init_schema=True)
        now = common.utc_now_iso()
        try:
            conn.execute("DELETE FROM exceptions_and_overrides")
            conn.executemany(
                "INSERT INTO exceptions_and_overrides "
                "(record_id, sampled_category, rule_prediction, matched_terms, text_snippet, human_verdict, human_note, seed, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [
                    (
                        r["record_id"],
                        r["sampled_category"],
                        r["rule_prediction"],
                        r["matched_terms"],
                        r["text_snippet"],
                        "",
                        "",
                        r["seed"],
                        now,
                    )
                    for r in sampled_rows
                ],
            )
            conn.commit()
        finally:
            conn.close()
        written_targets.append("sqlite://exceptions_and_overrides")

    target_csv = audit_file
    if target_csv is None and mode == "standard":
        target_csv = ws / "02_mappings" / "exceptions_and_overrides.csv"
    if target_csv is not None:
        target_csv.parent.mkdir(parents=True, exist_ok=True)
        with target_csv.open("w", encoding="utf-8-sig", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=AUDIT_COLUMNS)
            writer.writeheader()
            for r in sampled_rows:
                writer.writerow(r)
        written_targets.append(common.rel_path_or_str(target_csv, ws))

    state["audit_mode"] = "rule_only"
    state["audit_metrics"] = {
        "status": "pending_human_verdict",
        "sampled_total": len(sampled_rows),
        "sampled_pos": len(sampled_rows) - len(chosen_neg),
        "sampled_neg": len(chosen_neg),
        "seed": seed,
        "sampled_at": common.utc_now_iso(),
    }
    common.save_state(ws, state)

    return {
        "ok": True,
        "mode": "sample",
        "workspace": str(ws),
        "total_input_rows": len(rows),
        "total_unmatched_rows": len(neg_bucket),
        "per_category": per_cat_sampled,
        "sampled_neg": len(chosen_neg),
        "sampled_total": len(sampled_rows),
        "seed": seed,
        "audit_mode": "rule_only",
        "outputs": written_targets,
        "next_step": "Fill `human_verdict` with TP/FP (for POS rows) or TN/FN (for NEG rows), then run `--mode score`.",
    }


def _safe_div(num: int, den: int) -> float | None:
    if den <= 0:
        return None
    return round(num / den, 4)


def _compute_prf(tp: int, fp: int, tn: int, fn: int) -> dict[str, Any]:
    prec = _safe_div(tp, tp + fp)
    rec = _safe_div(tp, tp + fn)
    f1 = round(2 * prec * rec / (prec + rec), 4) if (prec is not None and rec is not None and (prec + rec) > 0) else None
    return {
        "TP": tp,
        "FP": fp,
        "TN": tn,
        "FN": fn,
        "precision": prec,
        "recall": rec,
        "f1": f1,
    }


def run_score_mode(
    workspace: Path,
    audit_file: Path | None,
    min_precision: float | None,
    min_recall: float | None,
    require_human: bool,
) -> tuple[dict[str, Any], int]:
    ws = workspace.resolve()
    state = common.load_state(ws)
    mode = state.get("mode") or common.workspace_mode(ws)

    source_desc: str
    if audit_file is not None:
        _, rows = common.load_rows(audit_file, workspace=ws)
        source_desc = common.rel_path_or_str(audit_file, ws)
    elif (ws / "02_mappings" / "exceptions_and_overrides.csv").exists():
        p = ws / "02_mappings" / "exceptions_and_overrides.csv"
        _, rows = common.load_rows(p, workspace=ws)
        source_desc = common.rel_path_or_str(p, ws)
    elif mode == "compact" or common.get_ws_db_path(ws).exists():
        _, rows = common.load_rows("sqlite://exceptions_and_overrides", workspace=ws)
        source_desc = "sqlite://exceptions_and_overrides"
    else:
        raise FileNotFoundError(
            "No audit file found. Run `--mode sample` first or provide `--audit-file <csv>`."
        )

    if not rows:
        state["audit_mode"] = "rule_only"
        common.save_state(ws, state)
        return (
            {
                "ok": False,
                "mode": "score",
                "audit_mode": "rule_only",
                "error": "Audit sample table is empty",
                "source": source_desc,
                "next_step": "Run stratified_audit_v2.py --mode sample on a non-empty dataset first.",
            },
            1,
        )

    total_rows = len(rows)
    filled_rows = 0
    invalid_verdicts: list[dict[str, Any]] = []
    overall_counts: Counter[str] = Counter()
    per_cat_counts: dict[str, Counter[str]] = defaultdict(Counter)

    pos_categories = sorted(
        {
            str(r.get("sampled_category", "")).strip()
            for r in rows
            if str(r.get("sampled_category", "")).strip() not in ("", NEGATIVE_BUCKET)
        }
    )

    for idx, r in enumerate(rows, start=1):
        verdict = str(r.get("human_verdict", "") or "").strip().upper()
        cat = str(r.get("sampled_category", "") or "").strip() or "UNKNOWN"
        note = str(r.get("human_note", "") or "").strip()
        if not verdict:
            continue
        if verdict not in VALID_VERDICTS:
            invalid_verdicts.append({"row": idx, "record_id": r.get("record_id"), "human_verdict": verdict})
            continue
        filled_rows += 1
        overall_counts[verdict] += 1

        if cat == NEGATIVE_BUCKET:
            if verdict == "FN":
                if len(pos_categories) == 1:
                    per_cat_counts[pos_categories[0]]["FN"] += 1
                elif note in pos_categories:
                    per_cat_counts[note]["FN"] += 1
                else:
                    per_cat_counts[NEGATIVE_BUCKET]["FN"] += 1
            else:
                per_cat_counts[NEGATIVE_BUCKET][verdict] += 1
        else:
            per_cat_counts[cat][verdict] += 1

    if invalid_verdicts:
        state["audit_mode"] = "rule_only"
        common.save_state(ws, state)
        return (
            {
                "ok": False,
                "mode": "score",
                "audit_mode": "rule_only",
                "error": "Invalid human_verdict values found (must be TP, FP, TN, or FN)",
                "invalid_verdicts": invalid_verdicts[:20],
                "next_step": "Fix invalid human_verdict cells to TP/FP/TN/FN and re-run `--mode score`.",
            },
            1,
        )

    overall_metrics = _compute_prf(
        overall_counts["TP"], overall_counts["FP"], overall_counts["TN"], overall_counts["FN"]
    )
    per_cat_metrics: dict[str, dict[str, Any]] = {}
    for cat in sorted(per_cat_counts.keys()):
        c = per_cat_counts[cat]
        per_cat_metrics[cat] = _compute_prf(c["TP"], c["FP"], c["TN"], c["FN"])

    macro_cats = [per_cat_metrics[c] for c in pos_categories if c in per_cat_metrics]
    prec_vals = [m["precision"] for m in macro_cats if m["precision"] is not None]
    rec_vals = [m["recall"] for m in macro_cats if m["recall"] is not None]
    f1_vals = [m["f1"] for m in macro_cats if m["f1"] is not None]
    macro_avg = {
        "precision": round(sum(prec_vals) / len(prec_vals), 4) if prec_vals else None,
        "recall": round(sum(rec_vals) / len(rec_vals), 4) if rec_vals else None,
        "f1": round(sum(f1_vals) / len(f1_vals), 4) if f1_vals else None,
    }

    reasons: list[str] = []
    if filled_rows == 0:
        reasons.append("HUMAN_VERDICT_EMPTY: no human verdicts filled; forced audit_mode='rule_only'")
    elif filled_rows < total_rows:
        reasons.append(
            f"HUMAN_VERDICT_INCOMPLETE: only {filled_rows}/{total_rows} rows filled; forced audit_mode='rule_only'"
        )

    threshold_failed = False
    if min_precision is not None:
        if overall_metrics["precision"] is None or overall_metrics["precision"] < min_precision:
            threshold_failed = True
            reasons.append(
                f"PRECISION_BELOW_THRESHOLD: overall precision={overall_metrics['precision']} < {min_precision}"
            )
    if min_recall is not None:
        if overall_metrics["recall"] is None or overall_metrics["recall"] < min_recall:
            threshold_failed = True
            reasons.append(
                f"RECALL_BELOW_THRESHOLD: overall recall={overall_metrics['recall']} < {min_recall}"
            )

    human_complete = filled_rows == total_rows and total_rows > 0
    audit_mode = "human_verified" if (human_complete and not threshold_failed) else "rule_only"

    state["audit_mode"] = audit_mode
    state["audit_metrics"] = {
        "source": source_desc,
        "total_rows": total_rows,
        "filled_rows": filled_rows,
        "coverage_rate": round(filled_rows / total_rows, 4),
        "overall": overall_metrics,
        "per_category": per_cat_metrics,
        "macro_avg": macro_avg,
        "audit_mode": audit_mode,
        "scored_at": common.utc_now_iso(),
    }
    common.save_state(ws, state)

    should_fail = threshold_failed or (require_human and audit_mode != "human_verified")
    report: dict[str, Any] = {
        "ok": not should_fail,
        "mode": "score",
        "source": source_desc,
        "total_rows": total_rows,
        "filled_rows": filled_rows,
        "audit_mode": audit_mode,
        "forbid_human_audit_claim": audit_mode != "human_verified",
        "overall": overall_metrics,
        "per_category": per_cat_metrics,
        "macro_avg": macro_avg,
        "warnings_or_failures": reasons,
    }
    if should_fail:
        report["next_step"] = "Complete all human_verdict annotations (TP/FP/TN/FN) and refine regex rules until P/R thresholds pass."
    return report, (1 if should_fail else 0)


def render_summary(report: dict[str, Any]) -> str:
    if report.get("mode") == "sample":
        return (
            f"[AUDIT SAMPLE OK] total_rows={report['total_input_rows']} unmatched={report['total_unmatched_rows']} "
            f"sampled={report['sampled_total']} (neg={report['sampled_neg']}) audit_mode={report['audit_mode']}\n"
            f"  outputs: {report['outputs']}\n"
            f"  next_step: {report.get('next_step', '')}"
        )
    ov = report.get("overall") or {}
    status = "PASS" if report.get("ok") else "FAIL"
    lines = [
        f"[AUDIT SCORE {status}] filled={report.get('filled_rows')}/{report.get('total_rows')} "
        f"audit_mode={report.get('audit_mode')} P={ov.get('precision')} R={ov.get('recall')} F1={ov.get('f1')}"
    ]
    for r in report.get("warnings_or_failures", []):
        lines.append(f"  - {r}")
    if report.get("next_step"):
        lines.append(f"  next_step: {report['next_step']}")
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Stratified Rule Audit v2: Full-regex pos+neg sampling and anti-pseudo-human scoring."
    )
    p.add_argument("--workspace", required=True, help="Workspace directory")
    p.add_argument("--mode", choices=("sample", "score"), required=True, help="Mode: sample or score")
    p.add_argument("--input", default=None, help="Input CSV/JSON path or sqlite://table (required in sample mode)")
    p.add_argument("--rules", default=None, help="Regex rules YAML/JSON file (required in sample mode)")
    p.add_argument("--text-col", default="text", help="Text column name (comma-separated for multiple columns)")
    p.add_argument("--id-col", default=None, help="Optional unique record ID column")
    p.add_argument("--n-pos", type=int, default=30, help="Positive sample size per category (default: 30)")
    p.add_argument("--n-neg", type=int, default=30, help="Negative/unmatched sample size for Recall (default: 30)")
    p.add_argument("--seed", type=int, default=20261104, help="Deterministic random seed (default: 20261104)")
    p.add_argument("--audit-file", default=None, help="Path to exceptions_and_overrides.csv")
    p.add_argument("--min-precision", type=float, default=None, help="Optional minimum overall precision threshold (0..1)")
    p.add_argument("--min-recall", type=float, default=None, help="Optional minimum overall recall threshold (0..1)")
    p.add_argument(
        "--require-human",
        "--strict",
        dest="require_human",
        action="store_true",
        help="Exit 1 in score mode if human_verdict is empty/incomplete or audit_mode != human_verified",
    )
    p.add_argument("--summary", action="store_true", help="Print concise summary instead of full JSON")
    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.mode == "sample":
            if not args.input or not args.rules:
                raise ValueError("--input and --rules are required when --mode sample")
            report = run_sample_mode(
                workspace=Path(args.workspace),
                input_source=args.input,
                rules_path=Path(args.rules),
                text_col_arg=args.text_col,
                id_col=args.id_col,
                n_pos=args.n_pos,
                n_neg=args.n_neg,
                seed=args.seed,
                audit_file=Path(args.audit_file) if args.audit_file else None,
            )
            code = 0
        else:
            report, code = run_score_mode(
                workspace=Path(args.workspace),
                audit_file=Path(args.audit_file) if args.audit_file else None,
                min_precision=args.min_precision,
                min_recall=args.min_recall,
                require_human=args.require_human,
            )
    except Exception as exc:
        err = common.format_error_payload(
            str(exc),
            next_step="Verify --workspace, --input/--rules (for sample mode), or run `--mode sample` before `--mode score`.",
        )
        print(json.dumps(err, ensure_ascii=False, indent=2), file=sys.stderr)
        return 1

    if args.summary:
        print(render_summary(report))
    else:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    return code


if __name__ == "__main__":
    sys.exit(main())
