#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Read-Only EDA Probe v2 (eda_probe_v2.py) — L0 Pure Python Stdlib.

Features:
  - Strictly read-only on all raw inputs (never modifies source files)
  - Auto encoding detection (UTF-8-SIG / UTF-8 / GB18030) + line-level quarantine
  - Bad-row quarantine (DuckDB store_rejects style: encoding error / ragged columns / CSV error
    -> workspace.sqlite:quarantine_rejects in compact mode or 00_raw/quarantine_rejects.csv in standard mode)
  - Chunked Ingest tracking (parent_id + part_sha256[] + merged_sha256)
  - Per-column stats: non-null rate, missing semantics, unique count, min/median/mean/max/std/skewness
  - Head/tail partial-period detection (is_partial_period)
  - Effective sample size N_eff & automatic statistical tier (<15 Low-N M-Audit, 15..29 Non-Parametric, >=30 Full Track A)
"""
from __future__ import annotations

import argparse
import calendar
import csv
import datetime as dt
import hashlib
import io
import json
import math
import re
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

_SCRIPT_DIR = Path(__file__).resolve().parent
if str(_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_DIR))

import common  # noqa: E402

EXPLICIT_NA_TOKENS: frozenset[str] = frozenset(
    {
        "na",
        "n/a",
        "null",
        "none",
        "nan",
        "nil",
        "-",
        "--",
        "未知",
        "暂无",
        "无",
        "不适用",
        "未披露",
        "缺失",
        "not_found",
        "explicitly_absent",
    }
)

_DATE_PATTERNS = (
    (re.compile(r"^(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})(?:[T\s].*)?$"), True),
    (re.compile(r"^(\d{4})年(\d{1,2})月(\d{1,2})日?$"), True),
    (re.compile(r"^(\d{4})[-/.](\d{1,2})$"), False),
    (re.compile(r"^(\d{4})年(\d{1,2})月$"), False),
)


def _try_parse_date(val: str) -> tuple[dt.date, bool] | None:
    """Return (date, has_day) if val matches a supported date format."""
    s = val.strip()
    if not s or len(s) > 32:
        return None
    for pat, has_day in _DATE_PATTERNS:
        m = pat.match(s)
        if m:
            try:
                y = int(m.group(1))
                mo = int(m.group(2))
                d = int(m.group(3)) if has_day else 1
                if 1900 <= y <= 2100:
                    return dt.date(y, mo, d), has_day
            except ValueError:
                return None
    return None


def _try_parse_float(val: str) -> float | None:
    s = val.strip().replace(",", "")
    if not s:
        return None
    is_pct = s.endswith("%")
    if is_pct:
        s = s[:-1].strip()
    try:
        v = float(s)
        if not math.isfinite(v):
            return None
        return v
    except ValueError:
        return None


def _sample_skewness(vals: list[float], mean_v: float, std_v: float) -> float | None:
    n = len(vals)
    if n < 3 or std_v <= 0.0:
        return None
    m3 = sum(((x - mean_v) / std_v) ** 3 for x in vals)
    # Adjusted Fisher-Pearson standardized moment coefficient
    factor = n / ((n - 1) * (n - 2))
    return round(factor * m3, 4)


def _count_unescaped_quotes(text: str) -> int:
    return text.count('"')


def _read_csv_with_quarantine(
    path: Path,
    encoding: str,
    delimiter: str,
    expected_header: list[str] | None,
) -> tuple[list[str], list[dict[str, str]], list[dict[str, Any]], str, str]:
    """Read a CSV/TSV file strictly read-only, quarantining corrupt/ragged lines without crashing."""
    chosen_enc = common.detect_encoding(path) if encoding == "auto" else encoding
    # If auto fell back to latin-1 because of isolated bad bytes in an otherwise UTF-8/GB18030 file,
    # check whether utf-8 or gb18030 decodes >95% of lines cleanly so bad lines get quarantined!
    raw_bytes = path.read_bytes()
    raw_lines = raw_bytes.splitlines()

    if encoding == "auto":
        if raw_bytes.startswith(b"\xef\xbb\xbf"):
            chosen_enc = "utf-8-sig"
        else:
            # Test utf-8 and gb18030 line pass rate
            best_enc = "utf-8"
            best_ok = -1
            for cand in ("utf-8", "gb18030"):
                ok_cnt = 0
                for b_ln in raw_lines[:200]:
                    try:
                        b_ln.decode(cand)
                        ok_cnt += 1
                    except UnicodeDecodeError:
                        pass
                if ok_cnt > best_ok:
                    best_ok = ok_cnt
                    best_enc = cand
            chosen_enc = best_enc

    rejects: list[dict[str, Any]] = []
    decoded_lines: list[tuple[int, str]] = []

    for idx, b_ln in enumerate(raw_lines, start=1):
        enc_for_line = chosen_enc if idx == 1 else ("utf-8" if chosen_enc == "utf-8-sig" else chosen_enc)
        try:
            text_ln = b_ln.decode(enc_for_line)
        except UnicodeDecodeError as exc:
            rejects.append(
                {
                    "source_file": path.name,
                    "line_no": idx,
                    "reason": f"encoding_error ({chosen_enc}): {exc.reason}",
                    "raw_content": b_ln.decode("latin-1", errors="replace")[:500],
                }
            )
            continue
        if idx == 1 and text_ln.startswith("\ufeff"):
            text_ln = text_ln.lstrip("\ufeff")
        if not text_ln.strip():
            continue
        decoded_lines.append((idx, text_ln))

    if not decoded_lines:
        return expected_header or [], [], rejects, chosen_enc, ","

    chosen_delim = delimiter
    if chosen_delim == "auto":
        if path.suffix.lower() == ".tsv":
            chosen_delim = "\t"
        else:
            sample = "\n".join(ln for _, ln in decoded_lines[:10])
            chosen_delim = common.detect_delimiter(sample)

    # Parse logical CSV records (supporting multiline quoted fields while catching bad lines)
    header: list[str] | None = list(expected_header) if expected_header else None
    valid_rows: list[dict[str, str]] = []

    buf_lines: list[str] = []
    buf_start_no = 0
    quote_parity = 0

    def _flush_record(rec_text: str, start_line: int) -> None:
        nonlocal header
        try:
            parsed_rows = list(csv.reader(io.StringIO(rec_text), delimiter=chosen_delim))
        except csv.Error as exc:
            rejects.append(
                {
                    "source_file": path.name,
                    "line_no": start_line,
                    "reason": f"csv_parse_error: {exc}",
                    "raw_content": rec_text[:500],
                }
            )
            return
        if not parsed_rows:
            return
        row = parsed_rows[0]
        if header is None:
            header = [c.strip() for c in row]
            return
        # Skip repeated header row on chunked continuation parts
        if expected_header is not None and not valid_rows and [c.strip() for c in row] == header:
            return
        if len(row) != len(header):
            rejects.append(
                {
                    "source_file": path.name,
                    "line_no": start_line,
                    "reason": f"column_count_mismatch: expected {len(header)}, got {len(row)}",
                    "raw_content": rec_text[:500],
                }
            )
            return
        valid_rows.append(dict(zip(header, row)))

    for ln_no, txt in decoded_lines:
        if not buf_lines:
            buf_start_no = ln_no
        buf_lines.append(txt)
        quote_parity = (quote_parity + _count_unescaped_quotes(txt)) % 2
        if quote_parity == 0:
            _flush_record("\n".join(buf_lines), buf_start_no)
            buf_lines = []
        elif len(buf_lines) >= 20:
            # Guard against unclosed stray quote swallowing the whole file
            rejects.append(
                {
                    "source_file": path.name,
                    "line_no": buf_start_no,
                    "reason": "csv_parse_error: unclosed_quote_exceeded_20_lines",
                    "raw_content": buf_lines[0][:500],
                }
            )
            buf_lines = []
            quote_parity = 0

    if buf_lines:
        rejects.append(
            {
                "source_file": path.name,
                "line_no": buf_start_no,
                "reason": "csv_parse_error: unclosed_quote_at_eof",
                "raw_content": buf_lines[0][:500],
            }
        )

    return header or [], valid_rows, rejects, chosen_enc, chosen_delim


def _detect_partial_period(rows: list[dict[str, str]], date_col: str | None, columns: list[str]) -> dict[str, Any]:
    """Detect incomplete head/tail calendar months in the date column."""
    target_col = date_col
    if not target_col:
        # Auto-detect date column from first 50 rows
        for col in columns:
            hits = 0
            checked = 0
            for r in rows[:50]:
                v = str(r.get(col, "")).strip()
                if not v:
                    continue
                checked += 1
                if _try_parse_date(v) is not None:
                    hits += 1
            if checked > 0 and (hits / checked) >= 0.7:
                target_col = col
                break

    if not target_col or target_col not in columns:
        return {"date_col": target_col, "detected": False, "is_partial_period": False, "note": "No date column detected"}

    parsed_dates: list[tuple[dt.date, bool]] = []
    for r in rows:
        p = _try_parse_date(str(r.get(target_col, "")))
        if p is not None:
            parsed_dates.append(p)

    if not parsed_dates:
        return {"date_col": target_col, "detected": False, "is_partial_period": False, "note": "No parseable dates"}

    daily_dates = [d for d, has_day in parsed_dates if has_day]
    all_dates = [d for d, _ in parsed_dates]
    min_d = min(all_dates)
    max_d = max(all_dates)

    ym_counts: Counter[tuple[int, int]] = Counter((d.year, d.month) for d in all_dates)
    sorted_yms = sorted(ym_counts.keys())
    first_ym = sorted_yms[0]
    last_ym = sorted_yms[-1]

    first_partial = False
    last_partial = False
    warnings: list[str] = []

    if daily_dates:
        min_daily = min(daily_dates)
        max_daily = max(daily_dates)
        if min_daily.day > 3:
            first_partial = True
            warnings.append(
                f"首月 {min_daily.year}-{min_daily.month:02d} 起始于 {min_daily.isoformat()}（非月初），疑似首月残月"
            )
        last_month_days = calendar.monthrange(max_daily.year, max_daily.month)[1]
        if max_daily.day < last_month_days - 3:
            last_partial = True
            warnings.append(
                f"尾月 {max_daily.year}-{max_daily.month:02d} 截止于 {max_daily.isoformat()}（该月共 {last_month_days} 天），疑似尾月残月"
            )

    # Also check sharp volume drop on boundary months when >= 3 months exist
    if len(sorted_yms) >= 3:
        interior_counts = [ym_counts[ym] for ym in sorted_yms[1:-1]]
        med_interior = statistics.median(interior_counts) if interior_counts else 0
        if med_interior >= 5:
            if not first_partial and ym_counts[first_ym] < 0.5 * med_interior:
                first_partial = True
                warnings.append(
                    f"首月 {first_ym[0]}-{first_ym[1]:02d} 行数 ({ym_counts[first_ym]}) 低于中间月中位数 ({med_interior}) 的 50%"
                )
            if not last_partial and ym_counts[last_ym] < 0.5 * med_interior:
                last_partial = True
                warnings.append(
                    f"尾月 {last_ym[0]}-{last_ym[1]:02d} 行数 ({ym_counts[last_ym]}) 低于中间月中位数 ({med_interior}) 的 50%"
                )

    return {
        "date_col": target_col,
        "detected": True,
        "min_date": min_d.isoformat(),
        "max_date": max_d.isoformat(),
        "months_covered": len(sorted_yms),
        "first_period_partial": first_partial,
        "last_period_partial": last_partial,
        "is_partial_period": first_partial or last_partial,
        "warnings": warnings,
    }


def _classify_stat_tier(n_eff: int) -> dict[str, Any]:
    if n_eff < 15:
        return {
            "stat_tier": "Low-N M-Audit",
            "n_eff_band": "<15",
            "disabled_methods": ["split_sample", "permutation_test", "dowhy", "high_dim_sca"],
            "recommended_methods": ["m_audit_accounting_bridge", "deterministic_dual_sensitivity"],
            "required_label": "non_causal_descriptive",
        }
    if n_eff < 30:
        return {
            "stat_tier": "Non-Parametric",
            "n_eff_band": "15..29",
            "disabled_methods": ["split_sample", "asymptotic_causal", "dowhy"],
            "recommended_methods": ["bootstrap_ci", "mann_whitney_u", "spearman_rank", "dual_definition_bridge"],
            "required_label": "small_sample_non_parametric",
        }
    return {
        "stat_tier": "Full Track A",
        "n_eff_band": ">=30",
        "disabled_methods": [],
        "recommended_methods": ["null_model_baseline", "sca_robustness", "stratified_audit", "causal_or_panel"],
        "required_label": "standard_track_a",
    }


def _profile_columns(columns: list[str], rows: list[dict[str, str]]) -> dict[str, Any]:
    total = len(rows)
    profiles: dict[str, Any] = {}
    for col in columns:
        blank_cnt = 0
        explicit_na_cnt = 0
        explicit_na_seen: Counter[str] = Counter()
        non_null_vals: list[str] = []
        numeric_vals: list[float] = []
        zero_cnt = 0

        for r in rows:
            raw = r.get(col, "")
            s = "" if raw is None else str(raw).strip()
            if s == "":
                blank_cnt += 1
                continue
            if s.lower() in EXPLICIT_NA_TOKENS:
                explicit_na_cnt += 1
                explicit_na_seen[s] += 1
                continue
            non_null_vals.append(s)
            f = _try_parse_float(s)
            if f is not None:
                numeric_vals.append(f)
                if f == 0.0:
                    zero_cnt += 1

        non_null_cnt = len(non_null_vals)
        null_cnt = blank_cnt + explicit_na_cnt
        non_null_rate = round(non_null_cnt / total, 4) if total > 0 else 0.0
        unique_cnt = len(set(non_null_vals))

        col_info: dict[str, Any] = {
            "non_null_count": non_null_cnt,
            "null_count": null_cnt,
            "blank_count": blank_cnt,
            "explicit_na_count": explicit_na_cnt,
            "explicit_na_tokens": dict(explicit_na_seen.most_common(5)),
            "non_null_rate": non_null_rate,
            "unique_count": unique_cnt,
            "missing_semantics": (
                "explicit_na_and_blank_mixed"
                if (blank_cnt > 0 and explicit_na_cnt > 0)
                else ("explicit_na_present" if explicit_na_cnt > 0 else ("blank_present" if blank_cnt > 0 else "complete"))
            ),
        }

        if non_null_cnt > 0 and (len(numeric_vals) / non_null_cnt) >= 0.7:
            mean_v = statistics.fmean(numeric_vals)
            med_v = statistics.median(numeric_vals)
            std_v = statistics.stdev(numeric_vals) if len(numeric_vals) >= 2 else 0.0
            col_info["inferred_type"] = "numeric"
            col_info["zero_count"] = zero_cnt
            col_info["numeric_stats"] = {
                "count": len(numeric_vals),
                "min": round(min(numeric_vals), 6),
                "median": round(med_v, 6),
                "mean": round(mean_v, 6),
                "max": round(max(numeric_vals), 6),
                "std": round(std_v, 6),
                "skewness": _sample_skewness(numeric_vals, mean_v, std_v),
            }
            if zero_cnt > 0 and null_cnt > 0:
                col_info["missing_semantics_warning"] = (
                    "Both numeric 0 and missing/NA values exist — verify not_found != 0 before aggregation"
                )
        else:
            col_info["inferred_type"] = "categorical_or_text"
            top_vals = Counter(non_null_vals).most_common(5)
            col_info["top_values"] = [{"value": k[:80], "count": v} for k, v in top_vals]

        profiles[col] = col_info
    return profiles


def _persist_quarantine(workspace: Path, mode: str, rejects: list[dict[str, Any]]) -> str | None:
    if not rejects:
        return None
    now = common.utc_now_iso()
    db_path = common.get_ws_db_path(workspace)
    if mode == "compact" or db_path.exists():
        conn = common.connect_ws_db(workspace, init_schema=True)
        try:
            conn.executemany(
                "INSERT INTO quarantine_rejects (source_file, line_no, reason, raw_content, created_at) VALUES (?, ?, ?, ?, ?)",
                [(r["source_file"], r["line_no"], r["reason"], r["raw_content"], now) for r in rejects],
            )
            conn.commit()
        finally:
            conn.close()
        return "sqlite://quarantine_rejects"

    q_path = workspace / "00_raw" / "quarantine_rejects.csv"
    q_path.parent.mkdir(parents=True, exist_ok=True)
    write_header = not q_path.exists()
    with q_path.open("a", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=["source_file", "line_no", "reason", "raw_content", "created_at"])
        if write_header:
            writer.writeheader()
        for r in rejects:
            writer.writerow({**r, "created_at": now})
    return str(q_path.relative_to(workspace))


def probe_inputs(
    workspace: Path,
    input_paths: list[Path],
    chunk_parent: str | None = None,
    date_col: str | None = None,
    entity_col: str | None = None,
    encoding: str = "auto",
    delimiter: str = "auto",
    stage_table: str | None = None,
) -> dict[str, Any]:
    ws = workspace.resolve()
    state = common.load_state(ws)
    mode = state.get("mode") or common.workspace_mode(ws)

    resolved_inputs: list[Path] = []
    for raw_p in input_paths:
        p = raw_p if raw_p.is_absolute() else (ws / raw_p if (ws / raw_p).exists() else raw_p.resolve())
        p = p.resolve()
        if not p.exists() or not p.is_file():
            raise FileNotFoundError(f"Input file not found: {raw_p}")
        resolved_inputs.append(p)

    # Compute individual & merged SHA-256 strictly read-only
    part_hashes: list[dict[str, Any]] = []
    merged_hasher = hashlib.sha256()
    for idx, p in enumerate(resolved_inputs):
        f_sha = common.sha256_file(p)
        f_size = p.stat().st_size
        part_hashes.append({"part_index": idx + 1, "file": p.name, "path": str(p), "sha256": f_sha, "size_bytes": f_size})
        merged_hasher.update(f"{idx}:{f_sha}\n".encode("utf-8"))
        # Register input hash for staleness checking
        try:
            rel_key = str(p.relative_to(ws))
        except ValueError:
            rel_key = str(p)
        state.setdefault("input_hashes", {})[rel_key] = f_sha

    merged_sha = merged_hasher.hexdigest()
    parent_id = chunk_parent or (resolved_inputs[0].stem if len(resolved_inputs) == 1 else f"chunked_{resolved_inputs[0].stem}")

    header: list[str] | None = None
    all_rows: list[dict[str, str]] = []
    all_rejects: list[dict[str, Any]] = []
    part_encodings: list[str] = []

    for p in resolved_inputs:
        hdr, rows, rejects, enc_used, _ = _read_csv_with_quarantine(p, encoding, delimiter, header)
        if header is None:
            header = hdr
        all_rows.extend(rows)
        all_rejects.extend(rejects)
        part_encodings.append(enc_used)

    header = header or []
    quarantine_target = _persist_quarantine(ws, mode, all_rejects)

    if stage_table and header:
        tbl_name = common.sanitize_sql_ident(stage_table if stage_table.startswith("staged_") else f"staged_{stage_table}")
        conn = common.connect_ws_db(ws, init_schema=True)
        try:
            n_written = common.write_table_to_sqlite(conn, tbl_name, header, all_rows, overwrite=True)
            conn.execute(
                "INSERT OR REPLACE INTO staged_meta (table_name, source_path, row_count, sha256, created_at) VALUES (?, ?, ?, ?, ?)",
                (tbl_name, parent_id, n_written, merged_sha, common.utc_now_iso()),
            )
            conn.commit()
        finally:
            conn.close()

    col_profiles = _profile_columns(header, all_rows)
    partial_period = _detect_partial_period(all_rows, date_col, header)

    # Effective sample size N_eff
    n_rows = len(all_rows)
    n_entities: int | None = None
    if entity_col:
        if entity_col not in header:
            raise ValueError(f"--entity-col {entity_col!r} not found in columns: {header}")
        ent_set = {str(r.get(entity_col, "")).strip() for r in all_rows if str(r.get(entity_col, "")).strip()}
        n_entities = len(ent_set)
        n_eff = n_entities
        n_eff_basis = f"unique({entity_col})"
    else:
        n_eff = n_rows
        n_eff_basis = "valid_rows"

    tier_info = _classify_stat_tier(n_eff)

    manifest_entry = {
        "parent_id": parent_id,
        "chunked": len(resolved_inputs) > 1 or bool(chunk_parent),
        "part_count": len(resolved_inputs),
        "part_sha256": [p["sha256"] for p in part_hashes],
        "parts": part_hashes,
        "merged_sha256": merged_sha,
        "encodings": part_encodings,
        "valid_rows": n_rows,
        "rejected_rows": len(all_rejects),
        "quarantine_target": quarantine_target,
        "probed_at": common.utc_now_iso(),
    }

    # Update raw_manifest in state.json (replace existing entry with same parent_id if re-probed)
    raw_manifest = [m for m in state.get("raw_manifest", []) if m.get("parent_id") != parent_id]
    raw_manifest.append(manifest_entry)
    state["raw_manifest"] = raw_manifest
    state["n_eff"] = n_eff
    state["stat_tier"] = tier_info["stat_tier"]
    if state.get("current_stage") == "S0":
        state["current_stage"] = "S1-A"

    profile_card: dict[str, Any] = {
        "ok": True,
        "workspace": str(ws),
        "mode": mode,
        "parent_id": parent_id,
        "manifest": manifest_entry,
        "row_summary": {
            "valid_rows": n_rows,
            "rejected_rows": len(all_rejects),
            "quarantine_target": quarantine_target,
            "column_count": len(header),
            "columns": header,
        },
        "sample_size_and_tier": {
            "n_rows": n_rows,
            "n_entities": n_entities,
            "n_eff": n_eff,
            "n_eff_basis": n_eff_basis,
            **tier_info,
        },
        "partial_period": partial_period,
        "columns": col_profiles,
    }

    state["eda_summary"] = {
        "parent_id": parent_id,
        "valid_rows": n_rows,
        "rejected_rows": len(all_rejects),
        "quarantine_target": quarantine_target,
        "n_eff": n_eff,
        "stat_tier": tier_info["stat_tier"],
        "is_partial_period": partial_period["is_partial_period"],
        "probed_at": manifest_entry["probed_at"],
    }
    common.save_state(ws, state)

    # In Standard Mode, also write 00_raw/raw_manifest.json
    if mode == "standard":
        rm_path = ws / "00_raw" / "raw_manifest.json"
        rm_path.parent.mkdir(parents=True, exist_ok=True)
        rm_path.write_text(json.dumps(raw_manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    return profile_card


def render_markdown_card(card: dict[str, Any]) -> str:
    rs = card["row_summary"]
    st = card["sample_size_and_tier"]
    pp = card["partial_period"]
    lines = [
        f"# EDA Read-Only Fact Card — `{card['parent_id']}`",
        "",
        f"- **Valid Rows**: `{rs['valid_rows']}` | **Quarantined Rows**: `{rs['rejected_rows']}` ({rs['quarantine_target'] or 'none'})",
        f"- **Effective Sample Size (`N_eff`)**: `{st['n_eff']}` ({st['n_eff_basis']}) -> **Stat Tier**: `{st['stat_tier']}`",
        f"- **Merged SHA-256**: `{card['manifest']['merged_sha256'][:16]}...` ({card['manifest']['part_count']} file(s))",
        f"- **Partial Period (`is_partial_period`)**: `{pp['is_partial_period']}`",
    ]
    for w in pp.get("warnings", []):
        lines.append(f"  - [WARN] {w}")
    lines.extend(
        [
            "",
            "| Column | Type | Non-Null Rate | Unique | Missing Semantics | Numeric Summary (min / med / mean / max / skew) |",
            "| :--- | :--- | :---: | :---: | :--- | :--- |",
        ]
    )
    for col, info in card["columns"].items():
        ns = info.get("numeric_stats")
        num_str = (
            f"{ns['min']} / {ns['median']} / {ns['mean']} / {ns['max']} / skew={ns['skewness']}"
            if ns
            else "-"
        )
        lines.append(
            f"| `{col}` | {info['inferred_type']} | {info['non_null_rate']:.1%} | {info['unique_count']} | {info['missing_semantics']} | {num_str} |"
        )
    return "\n".join(lines) + "\n"


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Read-Only EDA Probe v2 with encoding auto-detect, bad-row quarantine, chunked ingest & N_eff tiering."
    )
    p.add_argument("--workspace", required=True, help="Workspace directory")
    p.add_argument("--input", nargs="+", required=True, help="One or more raw CSV/TSV input paths (read-only)")
    p.add_argument("--chunk-parent", default=None, help="Logical parent dataset ID for chunked ingest")
    p.add_argument("--date-col", default=None, help="Optional date column name for partial-period detection")
    p.add_argument("--entity-col", default=None, help="Optional entity column name for N_eff calculation")
    p.add_argument("--encoding", default="auto", help="Input encoding: auto (UTF-8/UTF-8-SIG/GB18030) or explicit")
    p.add_argument("--delimiter", default="auto", help="CSV delimiter: auto, ',', '\\t', ';', '|'")
    p.add_argument("--stage-table", default=None, help="Optional: also stage clean rows into workspace.sqlite staged_<name>")
    p.add_argument("--format", choices=("json", "markdown"), default="json", help="Stdout format (default: json)")
    p.add_argument("--out", default=None, help="Optional path to write full profile card JSON")
    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        card = probe_inputs(
            workspace=Path(args.workspace),
            input_paths=[Path(x) for x in args.input],
            chunk_parent=args.chunk_parent,
            date_col=args.date_col,
            entity_col=args.entity_col,
            encoding=args.encoding,
            delimiter=args.delimiter,
            stage_table=args.stage_table,
        )
    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False, indent=2), file=sys.stderr)
        return 1

    if args.out:
        out_p = Path(args.out)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(json.dumps(card, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    if args.format == "markdown":
        print(render_markdown_card(card))
    else:
        print(json.dumps(card, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
