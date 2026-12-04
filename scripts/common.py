#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
L0 Pure Python 3.9+ Standard Library Foundation Facade (common.py).

Re-exports all public symbols from modularized stdlib primitives:
  - `constants.py`: centralized thresholds, trigger codes (TR-U/TR-R/TR-K), evidence & approval registries
  - `yaml_lite.py`: pure-stdlib YAML 1.2 subset parser/serializer (`prefer_pyyaml=False` default)
  - `units.py`: strict `to_decimal()` & `Qty(Decimal, unit, dim)` dimensional guard
  - `io_utils.py`: incremental encoding detection, 10MB CSV safety, SQLite/control-plane IO

Also hosts L0 entity clustering (OpenRefine Fingerprint / N-Gram) and zero-lookahead ASOF JOIN.
"""
from __future__ import annotations

import bisect
import datetime as dt
import difflib
import math
import re
import sys
import unicodedata
from collections import defaultdict
from decimal import Decimal
from pathlib import Path
from typing import Any, Iterable, Sequence

_SCRIPT_DIR = Path(__file__).resolve().parent
if str(_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_DIR))

from constants import (  # noqa: E402, F401
    ALL_GATE_NAMES,
    BRIDGE_CANONICAL_VALUE_ADJUSTMENTS,
    BRIDGE_DEFAULT_VALUE_TOLERANCE,
    BRIDGE_MAX_VALUE_TOLERANCE,
    CAPSULE_DEFAULT_MAX_BYTES,
    CONCLUSION_STATUSES,
    CSV_FIELD_SIZE_LIMIT,
    DEFAULT_CROSS_PERIOD_JUMP_THRESHOLD,
    DEFAULT_IMPLIED_DENOMINATOR_TOLERANCE,
    DEFAULT_ISOLATION_LEVEL,
    DEFAULT_MIN_COVERAGE,
    EDA_ENCODING_SCAN_LINES,
    EDA_MULTILINE_QUOTE_MAX_LINES,
    ENCODING_SAMPLE_BYTES,
    ENTITY_CONFLICT_WINDOW,
    EVIDENCE_GRADES,
    EVIDENCE_RANK,
    EXPLICIT_NA_TOKENS,
    EXPLICIT_YEAR_MAX,
    EXPLICIT_YEAR_MIN,
    ISOLATION_LEVELS,
    KNOWN_DOMAINS,
    MAX_PII_VIOLATIONS,
    OPERATING_LEVEL_MIN_EVIDENCE,
    OPERATING_LEVEL_RANK,
    PACK_VERSION,
    RELAY_MANIFEST_NAME,
    RUBBER_STAMP_PHRASES,
    SCHEMA_VERSION,
    TRIGGER_DESCRIPTIONS,
    TRIGGER_KILL,
    TRIGGER_REDLINE,
    TRIGGER_T2_LEGACY,
    TRIGGER_UNCERTAINTY,
)
from io_utils import (  # noqa: E402, F401
    WORKSPACE_SCHEMA_SQL,
    allowed_conclusions_for_grade,
    can_claim_holds,
    connect_ws_db,
    control_dir,
    detect_delimiter,
    detect_encoding,
    format_error_payload,
    get_ws_db_path,
    is_rubber_stamp_approval,
    load_raw_manifest,
    load_rows,
    load_spec,
    load_state,
    rel_path_or_str,
    sanitize_sql_ident,
    save_spec,
    save_state,
    sha256_bytes,
    sha256_file,
    sha256_json,
    utc_now_iso,
    weakest_grade,
    workspace_mode,
    write_table_to_sqlite,
)
from units import (  # noqa: E402, F401
    UNIT_CONVERSIONS,
    Qty,
    UnitMismatchError,
    register_unit_conversion,
    to_decimal,
)
from yaml_lite import (  # noqa: E402, F401
    YamlParseError,
    dump_yaml,
    dumps_yaml,
    load_structured_file,
    load_yaml,
    loads_yaml,
    normalize_json_value,
    parse_yaml_stdlib,
)

# ---------------------------------------------------------------------------
# OpenRefine Fingerprint / N-Gram Fingerprint Clustering
# ---------------------------------------------------------------------------

_PUNCT_SPACE_RE = re.compile(r"[^\w\u4e00-\u9fff]+", re.UNICODE)


def _strip_latin_accents(text: str) -> str:
    nfkd = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in nfkd if not unicodedata.combining(ch))


def openrefine_fingerprint(text: str) -> str:
    """OpenRefine Key Collision Fingerprint (Latin + CJK aware)."""
    s = unicodedata.normalize("NFKC", str(text or "")).strip().lower()
    s = _strip_latin_accents(s)
    s = _PUNCT_SPACE_RE.sub(" ", s).strip()
    if not s:
        return ""
    tokens = sorted(set(t for t in s.split() if t))
    return " ".join(tokens)


def ngram_fingerprint(text: str, n: int = 2) -> str:
    """OpenRefine N-Gram Fingerprint (ideal for Chinese/compound entity names)."""
    if n < 1:
        raise ValueError("n must be >= 1")
    s = unicodedata.normalize("NFKC", str(text or "")).strip().lower()
    s = _strip_latin_accents(s)
    s = _PUNCT_SPACE_RE.sub("", s)
    if not s:
        return ""
    if len(s) <= n:
        return s
    grams = sorted(set(s[i : i + n] for i in range(len(s) - n + 1)))
    return "".join(grams)


def cluster_entities(
    values: Iterable[str],
    method: str = "fingerprint",
    n: int = 2,
    fuzzy_threshold: float | None = None,
) -> dict[str, list[str]]:
    """Cluster raw entity strings by OpenRefine Fingerprint or N-Gram Fingerprint (+ optional difflib merge)."""
    key_fn = openrefine_fingerprint if method == "fingerprint" else (lambda s: ngram_fingerprint(s, n=n))
    clusters: dict[str, list[str]] = defaultdict(list)
    seen_per_key: dict[str, set[str]] = defaultdict(set)
    for raw in values:
        s = str(raw).strip()
        if not s:
            continue
        k = key_fn(s)
        if not k:
            continue
        if s not in seen_per_key[k]:
            seen_per_key[k].add(s)
            clusters[k].append(s)

    if fuzzy_threshold is not None and 0.0 < fuzzy_threshold <= 1.0:
        keys = sorted(clusters.keys())
        merged: dict[str, list[str]] = {}
        canon_keys: list[str] = []
        for k in keys:
            matched_canon: str | None = None
            for ck in canon_keys:
                if difflib.SequenceMatcher(None, k, ck).ratio() >= fuzzy_threshold:
                    matched_canon = ck
                    break
            if matched_canon is None:
                canon_keys.append(k)
                merged[k] = list(clusters[k])
            else:
                for item in clusters[k]:
                    if item not in merged[matched_canon]:
                        merged[matched_canon].append(item)
        return merged

    return dict(clusters)


# ---------------------------------------------------------------------------
# Zero-Lookahead Point-in-Time ASOF JOIN (pure stdlib bisect)
# ---------------------------------------------------------------------------


def _parse_sortable_key(val: Any) -> float | None:
    """Convert ISO date/datetime or numeric value into a comparable float timestamp/number."""
    if val is None:
        return None
    if isinstance(val, (int, float)) and not isinstance(val, bool):
        return float(val) if math.isfinite(float(val)) else None
    if isinstance(val, Decimal):
        return float(val)
    if isinstance(val, dt.datetime):
        return val.timestamp()
    if isinstance(val, dt.date):
        return dt.datetime(val.year, val.month, val.day, tzinfo=dt.timezone.utc).timestamp()
    s = str(val).strip()
    if not s:
        return None
    s_iso = s.replace("Z", "+00:00").replace("/", "-")
    for fmt in (None, "%Y-%m-%d", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m"):
        try:
            if fmt is None:
                parsed = dt.datetime.fromisoformat(s_iso)
            else:
                parsed = dt.datetime.strptime(s_iso, fmt)
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=dt.timezone.utc)
            return parsed.timestamp()
        except ValueError:
            continue
    try:
        return float(to_decimal(s))
    except ValueError:
        return None


def asof_join_bisect(
    left_rows: Sequence[dict[str, Any]],
    right_rows: Sequence[dict[str, Any]],
    left_on: str,
    right_on: str,
    by: str | Sequence[str] | None = None,
    direction: str = "backward",
    tolerance: float | dt.timedelta | None = None,
    suffix: str = "_right",
) -> list[dict[str, Any]]:
    """Zero-lookahead point-in-time ASOF JOIN using stdlib bisect_right / bisect_left."""
    if direction not in ("backward", "forward", "nearest"):
        raise ValueError(f"Unsupported direction: {direction!r}")
    tol_val: float | None = None
    if isinstance(tolerance, dt.timedelta):
        tol_val = tolerance.total_seconds()
    elif tolerance is not None:
        tol_val = float(tolerance)

    by_cols: list[str] = []
    if isinstance(by, str):
        by_cols = [by]
    elif by is not None:
        by_cols = list(by)

    def _group_key(row: dict[str, Any]) -> tuple[Any, ...]:
        return tuple(row.get(c) for c in by_cols)

    grouped_keys: dict[tuple[Any, ...], list[float]] = defaultdict(list)
    grouped_rows: dict[tuple[Any, ...], list[dict[str, Any]]] = defaultdict(list)
    temp_groups: dict[tuple[Any, ...], list[tuple[float, int, dict[str, Any]]]] = defaultdict(list)
    for idx, r in enumerate(right_rows):
        rk = _parse_sortable_key(r.get(right_on))
        if rk is None:
            continue
        temp_groups[_group_key(r)].append((rk, idx, r))
    for g_key, items in temp_groups.items():
        items.sort(key=lambda t: (t[0], t[1]))
        grouped_keys[g_key] = [t[0] for t in items]
        grouped_rows[g_key] = [t[2] for t in items]

    right_cols = list(dict.fromkeys(k for r in right_rows for k in r.keys()))
    out: list[dict[str, Any]] = []

    for l_row in left_rows:
        merged = dict(l_row)
        lk = _parse_sortable_key(l_row.get(left_on))
        g_key = _group_key(l_row)
        r_keys = grouped_keys.get(g_key)
        matched_right: dict[str, Any] | None = None

        if lk is not None and r_keys:
            r_list = grouped_rows[g_key]
            if direction == "backward":
                pos = bisect.bisect_right(r_keys, lk) - 1
                if pos >= 0 and (tol_val is None or (lk - r_keys[pos]) <= tol_val):
                    matched_right = r_list[pos]
            elif direction == "forward":
                pos = bisect.bisect_left(r_keys, lk)
                if pos < len(r_keys) and (tol_val is None or (r_keys[pos] - lk) <= tol_val):
                    matched_right = r_list[pos]
            else:
                pos = bisect.bisect_left(r_keys, lk)
                cands: list[tuple[float, dict[str, Any]]] = []
                if pos > 0:
                    cands.append((abs(lk - r_keys[pos - 1]), r_list[pos - 1]))
                if pos < len(r_keys):
                    cands.append((abs(r_keys[pos] - lk), r_list[pos]))
                if cands:
                    cands.sort(key=lambda x: x[0])
                    if tol_val is None or cands[0][0] <= tol_val:
                        matched_right = cands[0][1]

        for rc in right_cols:
            if rc in by_cols:
                continue
            target_col = f"{rc}{suffix}" if rc in merged else rc
            merged[target_col] = matched_right.get(rc) if matched_right is not None else None
        out.append(merged)

    return out
