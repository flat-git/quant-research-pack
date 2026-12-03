#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Factsheet Verifier v2 (verify_factsheet_v2.py) — L0 Pure Python Stdlib.

Permanently seals ALL 4 legacy verify_factsheet.py loopholes + dual-layer entity conflict verification:
  1. Zero number-bag / zero combinatorial explosion / zero Pass-1 report-table self-whitelisting /
     NEVER strips inline backticks (`99.9%` is scanned strictly!).
     Every substantive quantitative number in report.md MUST match an explicit value in
     factsheet.json["metrics"] (or authoritative factsheet.json["tables"] / authorized_constants).
     If --template is supplied, also verifies every metric came from a compiled placeholder.
  2. Unresolved placeholder check: zero `{{ ... }}` left in report.md.
  3. Primary-key existence check: every ID matching factsheet["pk_patterns"] must exist in pk_index.
  4. Dual-layer deterministic entity attribute conflict scan: checks ±window (default ±20 chars) around
     every entity name/alias in entity_registry for explicit or auto-derived mutually exclusive terms
     (e.g. preventing "刘峻光 -> 厨电/湖北市场" hallucination).
  5. Pseudo-human audit claim interception: blocks affirmative human-audit claims when state.json
     audit_mode != "human_verified".
  6. Upstream STALE asset verification: checks state.json staleness and live upstream SHA-256 hashes.

Writes structured audit_report.json and ALWAYS exits with code 1 whenever passed == False!
"""
from __future__ import annotations

import argparse
import errno
import json
import re
import sys
from pathlib import Path
from typing import Any

_SCRIPT_DIR = Path(__file__).resolve().parent
if str(_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_DIR))

import common  # noqa: E402
import compile_report  # noqa: E402
import state_and_gates  # noqa: E402

_PLACEHOLDER_RE = re.compile(r"\{\{[^{}]*\}\}")
_NUM_TOKEN_RE = re.compile(r"(?<![A-Za-z0-9_])[-+]?\d[\d,]*(?:\.\d+)?%?")

# Strictly non-metric structural/reference contexts exempted from metric-number audit
_EXEMPT_PATTERNS: tuple[re.Pattern[str], ...] = (
    # HTML comments
    re.compile(r"<!--.*?-->"),
    # URLs & Markdown link destinations ](...)
    re.compile(r"\]\([^)]+\)"),
    re.compile(r"https?://\S+"),
    re.compile(r"file://\S+"),
    # National / International standard identifiers (GB 12021.2-2025, GB/T 1234-2020, ISO 14064-1:2018, CISPR 14-1:2020, IEC, ISSA, IFRS, GRI)
    re.compile(
        r"\b(?:GB/T|GB|ISO|IEC|CISPR|ISSA|GRI|ASTM|EN|DIN|UL)\s*\d+(?:[.\-]\d+)*(?:[:\-]\d{4})?\b",
        re.IGNORECASE,
    ),
    re.compile(r"\bIFRS\s*S?\d+\b", re.IGNORECASE),
    # Dates & date ranges: 2026-06-01, 2026/06/01, 2026.06, 2026年6月1日, 2025-2026, 2026Q1, FY2025
    re.compile(r"\b(?:19|20)\d{2}[-/.](?:0?[1-9]|1[0-2])(?:[-/.](?:0?[1-9]|[12]\d|3[01]))?\b"),
    re.compile(r"(?:19|20)\d{2}\s*年(?:\s*(?:0?[1-9]|1[0-2])\s*月(?:\s*(?:0?[1-9]|[12]\d|3[01])\s*日?)?)?"),
    re.compile(r"\b(?:19|20)\d{2}\s*[–—\-~至到]\s*(?:19|20)\d{2}\b"),
    re.compile(r"\b(?:19|20)\d{2}\s*[QH][1-4]\b", re.IGNORECASE),
    re.compile(r"\bFY\s*(?:19|20)\d{2}\b", re.IGNORECASE),
    re.compile(r"\b[QH][1-4]\b"),
    # Clock times HH:MM(:SS)
    re.compile(r"\b(?:[01]?\d|2[0-3]):[0-5]\d(?::[0-5]\d)?\b"),
    # Framework & governance identifiers (NOT quantitative findings)
    re.compile(r"\b(?:S[0-5]|T[1-3]|E[0-6]|L[0-2]|ST-[1-6]|MF-[1-7]|P(?:10|25|50|75|90|95|99))\b"),
    re.compile(r"\b(?:Step|Phase|Gate|Tier|Track|Scope|Layer|Level|CR)\s*\d+\b", re.IGNORECASE),
    re.compile(r"\bv\d+(?:\.\d+)+\b", re.IGNORECASE),
    re.compile(r"\b2-Gate\b", re.IGNORECASE),
    # SHA-256 hex snippets (at least 7 hex chars containing both letters and digits)
    re.compile(r"\b(?=[0-9a-f]*[a-f])(?=[0-9a-f]*\d)[0-9a-f]{7,64}\b", re.IGNORECASE),
)

_QUANT_UNIT_AFTER_RE = re.compile(
    r"^\s*(?:%|％|倍|x|X|位|人|家|款|项|次|条|台|个|件|单|篇|批|组|类|种|年|月|天|日|周|小时|分|秒|"
    r"元|万元|亿元|千元|万|亿|千|度|kWh|MWh|GWh|Wh|kg|g|t|吨|L|mL|m3|W|kW|MW|ppm|bps|kgCO2e|tCO2e|MtCO2e|GHz|MHz|MB|GB|KB)"
)
_QUANT_OP_BEFORE_RE = re.compile(r"(?:[=<>≤≥±约达为占至超逾]|N\s*=)\s*$")

# Affirmative pseudo-human audit patterns
_HUMAN_AUDIT_CLAIM_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"人工(?:语义)?(?:逐条|全量|抽样|交叉|独立)?(?:复核|核验|审核|校验|标注|判定|审查)"),
    re.compile(r"经人工(?:确认|复核|核验|审查|抽检)"),
    re.compile(r"人工抽检(?:准确率|精确率|召回率|通过率|一致率|达|为|完成)"),
    re.compile(r"human[- ]?(?:verified|annotated|audited|reviewed)\b", re.IGNORECASE),
    re.compile(r"manual(?:ly)?\s+(?:verified|audited|reviewed|checked)\b", re.IGNORECASE),
)

_NEGATION_PREFIX_RE = re.compile(
    r"(?:未|尚未|没有|无|非|并非|不构成|禁止|不得|未经|无须|无需)"
    r"(?:进行|完成|开展|执行|经过|做|实施|宣称|通过|开展过|进行过)?$"
    r"|(?:not|no|without|never)\s+(?:yet\s+)?(?:performed\s+|conducted\s+)?$"
    r"|non[- ]$",
    re.IGNORECASE,
)


def _canonicalize_num_token(raw_tok: str) -> str:
    """Normalize a numeric token string while preserving `%` suffix distinction."""
    is_pct = raw_tok.endswith("%")
    body = raw_tok.rstrip("%").replace(",", "").lstrip("+")
    if "." in body:
        body = body.rstrip("0").rstrip(".")
    if body == "-0":
        body = "0"
    return f"{body}%" if is_pct else body


def _add_authorized_number(auth_set: set[str], val: Any, fmt: str | None = None, scale: str = "") -> None:
    """Add strictly explicit authorized forms of a single declared metric value (NO combinatorial pool!)."""
    if val is None or isinstance(val, bool):
        return
    if isinstance(val, str):
        for m in _NUM_TOKEN_RE.finditer(val):
            auth_set.add(_canonicalize_num_token(m.group(0)))
        return
    try:
        d = common.to_decimal(val)
    except ValueError:
        return
    f = float(d)
    # Exact raw value
    auth_set.add(_canonicalize_num_token(str(d)))
    auth_set.add(_canonicalize_num_token(f"{f:.6f}"))

    fmt_l = str(fmt or "").strip().lower()
    if fmt_l:
        try:
            formatted = compile_report.format_metric_value({"value": d, "format": fmt_l, "scale": scale})
            for m in _NUM_TOKEN_RE.finditer(formatted):
                auth_set.add(_canonicalize_num_token(m.group(0)))
        except Exception:
            pass

    # If explicitly a pct scale or ratio in (0, 1], authorize exact rounded percentage strings WITH `%`
    if scale == "pct":
        for dec in (0, 1, 2):
            auth_set.add(_canonicalize_num_token(f"{f:.{dec}f}%"))
    elif fmt_l.startswith("pct") or fmt_l.startswith("sign_pct") or (0.0 < abs(f) <= 1.0):
        pct_v = f * 100.0
        for dec in (0, 1, 2):
            auth_set.add(_canonicalize_num_token(f"{pct_v:.{dec}f}%"))

    # If cny_wan format explicitly declared
    if fmt_l == "cny_wan":
        auth_set.add(_canonicalize_num_token(f"{f / 10000.0:.2f}"))


def build_authorized_number_set(
    factsheet: dict[str, Any],
    workspace: Path,
    template_bindings: list[dict[str, Any]] | None = None,
) -> set[str]:
    """Build exact authorized numeric token set strictly from factsheet metrics + ground-truth tables."""
    auth: set[str] = set()

    # 1. Declared metrics
    metrics = factsheet.get("metrics") or {}
    if isinstance(metrics, dict):
        for _, entry in metrics.items():
            if isinstance(entry, dict):
                if entry.get("display") is not None:
                    for m in _NUM_TOKEN_RE.finditer(str(entry["display"])):
                        auth.add(_canonicalize_num_token(m.group(0)))
                _add_authorized_number(
                    auth,
                    entry.get("value"),
                    fmt=entry.get("format"),
                    scale=str(entry.get("scale", "")).strip().lower(),
                )
            else:
                _add_authorized_number(auth, entry)

    # 2. Rendered template bindings (exact strings produced by compile_report from template formatters)
    for b in template_bindings or []:
        if b.get("kind") == "metric" and b.get("rendered") is not None:
            for m in _NUM_TOKEN_RE.finditer(str(b["rendered"])):
                auth.add(_canonicalize_num_token(m.group(0)))

    # 3. Authoritative ground-truth tables registered in factsheet["tables"] (NEVER report.md tables!)
    tables = factsheet.get("tables") or {}
    if isinstance(tables, dict):
        for _, tbl_entry in tables.items():
            if not isinstance(tbl_entry, dict):
                continue
            try:
                _, rows = compile_report.load_table_spec(tbl_entry, workspace)
            except Exception:
                continue
            for r in rows:
                for cell in r:
                    for m in _NUM_TOKEN_RE.finditer(str(cell)):
                        auth.add(_canonicalize_num_token(m.group(0)))

    # 4. Explicit authorized domain constants (if explicitly listed by study)
    for const_v in factsheet.get("authorized_constants") or []:
        _add_authorized_number(auth, const_v)

    return auth


def _collect_registered_entity_spans(factsheet: dict[str, Any]) -> list[str]:
    """Collect literal registered entity names/attr strings containing digits (e.g. BCD-500W)."""
    spans: set[str] = set()
    reg = factsheet.get("entity_registry") or {}
    if not isinstance(reg, dict):
        return []
    for info in reg.values():
        if not isinstance(info, dict):
            continue
        for k in ("canonical_name", "name"):
            v = str(info.get(k) or "").strip()
            if v and any(ch.isdigit() for ch in v):
                spans.add(v)
        for al in info.get("aliases") or []:
            v = str(al or "").strip()
            if v and any(ch.isdigit() for ch in v):
                spans.add(v)
        attrs = info.get("attrs") if isinstance(info.get("attrs"), dict) else {}
        for av in attrs.values():
            v = str(av or "").strip()
            if v and any(ch.isdigit() for ch in v):
                spans.add(v)
    return sorted(spans, key=len, reverse=True)


def _mask_exempt_spans(
    line: str,
    pk_regexes: list[re.Pattern[str]],
    is_heading: bool,
    entity_spans: list[str] | None = None,
) -> str:
    """Replace strictly non-metric spans with spaces of equal length (preserving inline backticks!)."""
    chars = list(line)

    def _blank(start: int, end: int) -> None:
        for idx in range(start, end):
            chars[idx] = " "

    # Leading Markdown heading section number: `## 1.2 Title`
    if is_heading:
        m_hd = re.match(r"^\s*#{1,6}\s+\d+(?:\.\d+)*\.?(?=\s)", line)
        if m_hd:
            _blank(m_hd.start(), m_hd.end())
    else:
        # Leading ordered list marker: `1. Item`
        m_ol = re.match(r"^\s*\d+\.\s+", line)
        if m_ol:
            _blank(m_ol.start(), m_ol.end())

    for pat in _EXEMPT_PATTERNS:
        for m in pat.finditer(line):
            _blank(m.start(), m.end())

    # Exempt exact registered entity identifiers/attributes (e.g. model code BCD-500W)
    for esp in entity_spans or []:
        for m in re.finditer(re.escape(esp), line):
            _blank(m.start(), m.end())

    # Exempt PK tokens from numeric metric audit (they are audited separately by Check 3!)
    for pk_pat in pk_regexes:
        for m in pk_pat.finditer(line):
            _blank(m.start(), m.end())

    return "".join(chars)


def _is_substantive_number(raw_tok: str, full_line: str, start: int, end: int, in_table: bool, in_backticks: bool) -> bool:
    """Decide whether a matched numeric token is a substantive quantitative figure that must be verified."""
    if raw_tok.endswith("%") or "." in raw_tok or "," in raw_tok or in_table or in_backticks:
        return True
    try:
        int_v = abs(int(raw_tok.lstrip("+-")))
    except ValueError:
        return True
    # Pure 4-digit calendar year 1990..2035 standalone in prose (not in table/backticks)
    if 1990 <= int_v <= 2035:
        after = full_line[end : end + 6]
        if not _QUANT_UNIT_AFTER_RE.match(after):
            return False
    # Check if followed by quantitative unit or preceded by comparison/assignment operator
    after_slice = full_line[end : end + 12]
    before_slice = full_line[max(0, start - 6) : start]
    if _QUANT_UNIT_AFTER_RE.match(after_slice) or _QUANT_OP_BEFORE_RE.search(before_slice):
        return True
    # Any integer >= 10 in prose is substantive
    if int_v >= 10:
        return True
    return False


def _index_backtick_ranges(line: str) -> list[tuple[int, int]]:
    return [(m.start(), m.end()) for m in re.finditer(r"`[^`]+`", line)]


def _in_ranges(pos: int, ranges: list[tuple[int, int]]) -> bool:
    return any(s <= pos < e for s, e in ranges)


# ---------------------------------------------------------------------------
# Check 1: Zero Number-Bag / Template Binding / Inline-Code Metric Audit
# ---------------------------------------------------------------------------


def check_metrics_and_numbers(
    report_text: str,
    factsheet: dict[str, Any],
    workspace: Path,
    pk_regexes: list[re.Pattern[str]],
    template_path: Path | None = None,
) -> dict[str, Any]:
    violations: list[dict[str, Any]] = []
    template_bindings: list[dict[str, Any]] = []
    entity_spans = _collect_registered_entity_spans(factsheet)

    if template_path is not None:
        tpl_text = template_path.read_text(encoding="utf-8-sig")
        charts_map = compile_report._load_charts_map(factsheet, None)
        compiled_expected, template_bindings, tpl_errors = compile_report.compile_markdown(
            tpl_text, factsheet, workspace, charts_map
        )
        for err in tpl_errors:
            # Chart specs may be supplied separately via compile_report --charts-json
            if err.startswith("Undefined chart placeholder:"):
                continue
            violations.append({"code": "TEMPLATE_COMPILE_ERROR", "message": err})

        # Verify every compiled metric binding actually appears in report.md
        for b in template_bindings:
            if b["kind"] == "metric":
                rendered = str(b["rendered"])
                if rendered not in report_text:
                    violations.append(
                        {
                            "code": "TEMPLATE_METRIC_TAMPERED_OR_MISSING",
                            "placeholder": b["placeholder"],
                            "expected_rendered": rendered,
                            "message": f"Compiled value {rendered!r} for {{{{ {b['placeholder']} }}}} not found in report.md",
                        }
                    )

        # Verify template itself does not hardcode unbound quantitative numbers outside {{ ... }}
        tpl_no_comments = re.sub(r"<!--.*?-->", "", tpl_text, flags=re.DOTALL)
        tpl_no_ph = _PLACEHOLDER_RE.sub(" ", tpl_no_comments)
        auth_for_tpl = build_authorized_number_set(factsheet, workspace, template_bindings)
        in_fence = False
        for ln_no, raw_ln in enumerate(tpl_no_ph.splitlines(), start=1):
            s = raw_ln.strip()
            if s.startswith("```"):
                in_fence = not in_fence
                continue
            if in_fence or not s:
                continue
            is_h = s.startswith("#")
            in_tbl = s.startswith("|") and s.endswith("|")
            bt_ranges = _index_backtick_ranges(raw_ln)
            masked = _mask_exempt_spans(raw_ln, pk_regexes, is_h, entity_spans=entity_spans)
            for m in _NUM_TOKEN_RE.finditer(masked):
                tok = m.group(0)
                if not _is_substantive_number(tok, raw_ln, m.start(), m.end(), in_tbl, _in_ranges(m.start(), bt_ranges)):
                    continue
                if _canonicalize_num_token(tok) not in auth_for_tpl:
                    violations.append(
                        {
                            "code": "UNBOUND_TEMPLATE_NUMBER",
                            "line": ln_no,
                            "token": tok,
                            "context": s[:140],
                            "message": f"Template hardcodes unbound number {tok!r} outside {{{{ metric.<id> }}}}",
                        }
                    )

    auth_set = build_authorized_number_set(factsheet, workspace, template_bindings)

    checked_count = 0
    matched_count = 0
    in_fence = False
    in_html_comment = False

    for ln_no, raw_ln in enumerate(report_text.splitlines(), start=1):
        s = raw_ln.strip()
        if in_html_comment:
            if "-->" in s:
                in_html_comment = False
            continue
        if s.startswith("<!--") and "-->" not in s:
            in_html_comment = True
            continue
        if s.startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence or not s:
            continue

        is_heading = s.startswith("#")
        in_table = s.startswith("|") and s.endswith("|")
        bt_ranges = _index_backtick_ranges(raw_ln)

        # CRITICAL: Do NOT strip inline backticks! Scan `99.9%` strictly!
        masked = _mask_exempt_spans(raw_ln, pk_regexes, is_heading, entity_spans=entity_spans)
        for m in _NUM_TOKEN_RE.finditer(masked):
            tok = m.group(0)
            in_bt = _in_ranges(m.start(), bt_ranges)
            if not _is_substantive_number(tok, raw_ln, m.start(), m.end(), in_table, in_bt):
                continue
            checked_count += 1
            norm = _canonicalize_num_token(tok)
            if norm in auth_set:
                matched_count += 1
            else:
                violations.append(
                    {
                        "code": "UNBOUND_METRIC_NUMBER",
                        "line": ln_no,
                        "token": tok,
                        "in_backticks": in_bt,
                        "in_table": in_table,
                        "context": s[:160],
                        "message": f"Number {tok!r} at L{ln_no} is not registered in factsheet.json metrics/tables",
                    }
                )

    return {
        "passed": len(violations) == 0,
        "checked_tokens": checked_count,
        "matched_tokens": matched_count,
        "authorized_pool_size": len(auth_set),
        "violations": violations,
    }


# ---------------------------------------------------------------------------
# Check 2: Unresolved Placeholders
# ---------------------------------------------------------------------------


def check_unresolved_placeholders(report_text: str) -> dict[str, Any]:
    violations: list[dict[str, Any]] = []
    for ln_no, line in enumerate(report_text.splitlines(), start=1):
        for m in _PLACEHOLDER_RE.finditer(line):
            violations.append(
                {
                    "code": "UNRESOLVED_PLACEHOLDER",
                    "line": ln_no,
                    "placeholder": m.group(0),
                    "context": line.strip()[:140],
                }
            )
    return {"passed": len(violations) == 0, "violations": violations}


# ---------------------------------------------------------------------------
# Check 3: Primary Key Existence Check
# ---------------------------------------------------------------------------


def check_pk_existence(report_text: str, factsheet: dict[str, Any], pk_regexes: list[re.Pattern[str]]) -> dict[str, Any]:
    pk_index = {str(x).strip() for x in (factsheet.get("pk_index") or []) if str(x).strip()}
    violations: list[dict[str, Any]] = []
    checked_pks: list[str] = []

    if not pk_regexes:
        return {"passed": True, "checked_pks": 0, "pk_index_size": len(pk_index), "violations": []}

    for ln_no, line in enumerate(report_text.splitlines(), start=1):
        for pat in pk_regexes:
            for m in pat.finditer(line):
                pk_val = m.group(0).strip()
                checked_pks.append(pk_val)
                if pk_val not in pk_index:
                    violations.append(
                        {
                            "code": "INVALID_PK_REFERENCE",
                            "line": ln_no,
                            "pk": pk_val,
                            "context": line.strip()[:140],
                            "message": f"Referenced primary key {pk_val!r} at L{ln_no} does not exist in factsheet.pk_index",
                        }
                    )

    return {
        "passed": len(violations) == 0,
        "checked_pks": len(checked_pks),
        "pk_index_size": len(pk_index),
        "violations": violations,
    }


# ---------------------------------------------------------------------------
# Check 4: Dual-Layer Deterministic Entity Attribute Conflict Scan (±20 chars)
# ---------------------------------------------------------------------------


def _split_attr_terms(val: Any) -> set[str]:
    terms: set[str] = set()
    if isinstance(val, list):
        for item in val:
            terms.update(_split_attr_terms(item))
        return terms
    s = str(val or "").strip()
    if not s:
        return terms
    terms.add(s)
    for part in re.split(r"[/、,，;；|]+", s):
        p = part.strip()
        if len(p) >= 2:
            terms.add(p)
    return terms


_CLAUSE_SEP_RE = re.compile(r"[与和跟及、，；。·↔]|(?i:\bvs\.?\b|\band\b)")


def _following_paren_span(line: str, mention_end: int) -> tuple[int, int] | None:
    """If a mention is immediately followed by (...) or （...）, return (open_idx, close_idx)."""
    n = len(line)
    idx = mention_end
    while idx < n and line[idx] in (" ", "\t"):
        idx += 1
    if idx >= n or line[idx] not in ("(", "（"):
        return None
    open_ch = line[idx]
    close_ch = ")" if open_ch == "(" else "）"
    close_idx = line.find(close_ch, idx + 1)
    if close_idx == -1:
        return None
    return idx, close_idx


def _span_distance(a_start: int, a_end: int, b_start: int, b_end: int) -> int:
    if b_start >= a_end:
        return b_start - a_end
    if a_start >= b_end:
        return a_start - b_end
    return 0


def check_entity_attribute_conflicts(
    report_text: str,
    factsheet: dict[str, Any],
    window: int = 20,
) -> dict[str, Any]:
    registry = factsheet.get("entity_registry") or {}
    if not isinstance(registry, dict) or not registry:
        return {"passed": True, "checked_entities": 0, "window": window, "violations": []}

    # Build normalized entity profiles
    ent_profiles: dict[str, dict[str, Any]] = {}
    exclusive_attr_keys = {"unit", "division", "region", "department", "business_unit", "segment", "market", "province"}

    for eid, info in registry.items():
        if not isinstance(info, dict):
            continue
        names: list[str] = []
        for nk in ("canonical_name", "name"):
            if info.get(nk):
                nm_s = str(info[nk]).strip()
                if nm_s and nm_s not in names:
                    names.append(nm_s)
        for al in info.get("aliases") or []:
            s = str(al).strip()
            if s and s not in names:
                names.append(s)
        if not names:
            names.append(str(eid))

        allowed: set[str] = set(names)
        allowed.update(_split_attr_terms(info.get("allowed_attrs") or []))
        attrs = info.get("attrs") if isinstance(info.get("attrs"), dict) else {}
        own_exclusive_pool: set[str] = set()
        for ak, av in attrs.items():
            terms = _split_attr_terms(av)
            allowed.update(terms)
            if str(ak).strip().lower() in exclusive_attr_keys:
                own_exclusive_pool.update(terms)
        # Also include explicit allowed_attrs in pool for cross-entity exclusive inference
        own_exclusive_pool.update(_split_attr_terms(info.get("allowed_attrs") or []))

        explicit_conflicts = _split_attr_terms(info.get("exclusive_conflict_terms") or [])
        ent_profiles[str(eid)] = {
            "names": sorted(names, key=len, reverse=True),
            "allowed": allowed,
            "own_exclusive_pool": own_exclusive_pool,
            "explicit_conflicts": explicit_conflicts,
        }

    # Derive conflict_terms per entity:
    # (a) auto-derived cross-entity terms exclude exact matches AND substrings of any own allowed term
    # (b) explicit exclusive_conflict_terms preserve priority (minus exact own allowed terms)
    all_conflict_candidates: set[str] = set()
    for eid, prof in ent_profiles.items():
        derived: set[str] = set()
        for other_id, other_prof in ent_profiles.items():
            if other_id == eid:
                continue
            for t in other_prof["own_exclusive_pool"]:
                if len(t) < 2 or t in prof["allowed"]:
                    continue
                if any(t in own for own in prof["allowed"]):
                    continue
                derived.add(t)
        derived.update(prof["explicit_conflicts"])
        derived -= prof["allowed"]
        prof["conflict_terms"] = sorted(derived, key=len, reverse=True)
        all_conflict_candidates.update(derived)

    # Build owner map for all candidate conflict terms (including substring ownership, e.g. 视听 in 视听中国区市场)
    term_owners: dict[str, set[str]] = {}
    for t in all_conflict_candidates:
        for eid, prof in ent_profiles.items():
            if t in prof["allowed"] or any(t in own for own in prof["allowed"]):
                term_owners.setdefault(t, set()).add(eid)

    # Map all surface names to entity IDs (for owner-attribution disambiguation)
    all_name_mentions: list[tuple[str, str]] = []
    for eid, prof in ent_profiles.items():
        for nm in prof["names"]:
            if len(nm) >= 2:
                all_name_mentions.append((nm, eid))

    violations: list[dict[str, Any]] = []
    lines = report_text.splitlines()

    for ln_no, line in enumerate(lines, start=1):
        if not line.strip():
            continue
        # Pre-index all entity mentions and any immediately-following (...) / （...） scopes on this line
        line_mentions: list[tuple[int, int, str, str, tuple[int, int] | None]] = []
        for nm, eid in all_name_mentions:
            for m in re.finditer(re.escape(nm), line):
                p_span = _following_paren_span(line, m.end())
                line_mentions.append((m.start(), m.end(), eid, nm, p_span))

        for start, end, eid, nm, own_paren in line_mentions:
            prof = ent_profiles[eid]
            w_start = max(0, start - window)
            w_end = min(len(line), end + window)
            win_text = line[w_start:w_end]

            for cterm in prof["conflict_terms"]:
                for cm in re.finditer(re.escape(cterm), win_text):
                    c_abs_start = w_start + cm.start()
                    c_abs_end = w_start + cm.end()

                    # If cterm is directly inside THIS entity's own parentheses (e.g. 刘峻光（厨电产线）),
                    # never excuse it via another entity on the same line!
                    in_own_paren = (
                        own_paren is not None
                        and own_paren[0] < c_abs_start
                        and c_abs_end <= own_paren[1]
                    )

                    attributed_to_other = False
                    if not in_own_paren:
                        owners = term_owners.get(cterm, set())
                        if owners:
                            self_dist = _span_distance(start, end, c_abs_start, c_abs_end)
                            between_self = line[end:c_abs_start] if c_abs_start >= end else line[c_abs_end:start]
                            has_sep_from_self = bool(_CLAUSE_SEP_RE.search(between_self))

                            for m_s, m_e, other_eid, _, other_paren in line_mentions:
                                if other_eid == eid or other_eid not in owners:
                                    continue
                                # (1) Valid owner sits strictly between eid and cterm
                                if (m_s >= end and m_e <= c_abs_start) or (m_s >= c_abs_end and m_e <= start):
                                    attributed_to_other = True
                                    break
                                # (2) cterm sits inside valid owner's immediately-following parentheses
                                if other_paren is not None and other_paren[0] < c_abs_start and c_abs_end <= other_paren[1]:
                                    attributed_to_other = True
                                    break
                                # (3) Valid owner is strictly closer to cterm than eid AND separated by clause/coord sep,
                                #     or sits in the same clause (no clause sep to cterm) while eid is separated by a clause sep
                                other_dist = _span_distance(m_s, m_e, c_abs_start, c_abs_end)
                                between_other = line[m_e:c_abs_start] if c_abs_start >= m_e else line[c_abs_end:m_s]
                                has_sep_from_other = bool(_CLAUSE_SEP_RE.search(between_other))
                                if has_sep_from_self and (
                                    other_dist < self_dist or (not has_sep_from_other and other_dist <= window)
                                ):
                                    attributed_to_other = True
                                    break

                    if attributed_to_other:
                        continue

                    violations.append(
                        {
                            "code": "ENTITY_ATTR_CONFLICT",
                            "line": ln_no,
                            "entity_id": eid,
                            "entity_name": nm,
                            "conflict_term": cterm,
                            "window_snippet": win_text.strip(),
                            "message": (
                                f"Entity {nm!r} ({eid}) co-occurs within ±{window} chars of mutually exclusive "
                                f"attribute {cterm!r} at L{ln_no}"
                            ),
                        }
                    )
                    break  # Avoid duplicate reports for same (mention, conflict_term)

    return {
        "passed": len(violations) == 0,
        "checked_entities": len(ent_profiles),
        "window": window,
        "violations": violations,
    }


# ---------------------------------------------------------------------------
# Check 5: Pseudo-Human Audit Claim Interception
# ---------------------------------------------------------------------------


def check_pseudo_human_audit(report_text: str, state: dict[str, Any] | None) -> dict[str, Any]:
    audit_mode = str((state or {}).get("audit_mode", "rule_only")).strip()
    violations: list[dict[str, Any]] = []
    if audit_mode == "human_verified":
        return {"passed": True, "audit_mode": audit_mode, "violations": []}

    for ln_no, line in enumerate(report_text.splitlines(), start=1):
        for pat in _HUMAN_AUDIT_CLAIM_PATTERNS:
            for m in pat.finditer(line):
                prefix = line[max(0, m.start() - 10) : m.start()]
                if _NEGATION_PREFIX_RE.search(prefix.strip()):
                    continue
                violations.append(
                    {
                        "code": "PSEUDO_HUMAN_AUDIT_CLAIM",
                        "line": ln_no,
                        "audit_mode": audit_mode,
                        "matched_phrase": m.group(0),
                        "context": line.strip()[:140],
                        "message": (
                            f"Report claims human audit ({m.group(0)!r}) at L{ln_no} while workspace "
                            f"state.audit_mode={audit_mode!r} (not 'human_verified')"
                        ),
                    }
                )
    return {"passed": len(violations) == 0, "audit_mode": audit_mode, "violations": violations}


# ---------------------------------------------------------------------------
# Check 6: Upstream Stale Asset Verification
# ---------------------------------------------------------------------------


def check_upstream_staleness(workspace: Path) -> dict[str, Any]:
    state_path = common.control_dir(workspace) / "state.json"
    if not state_path.exists():
        return {"passed": True, "skipped": True, "note": "No _control/state.json found", "violations": []}
    state = common.load_state(workspace)
    violations: list[dict[str, Any]] = []
    if state.get("stale") is True:
        violations.append(
            {
                "code": "STALE_UPSTREAM_ASSET",
                "source": "state.json",
                "reasons": state.get("stale_reasons", []),
            }
        )
    is_live_stale, live_reasons = state_and_gates.evaluate_staleness(workspace, update_state=False)
    if is_live_stale:
        violations.append(
            {
                "code": "STALE_UPSTREAM_ASSET",
                "source": "live_hash_check",
                "reasons": live_reasons,
            }
        )
    return {"passed": len(violations) == 0, "violations": violations}


# ---------------------------------------------------------------------------
# Main Verification Orchestrator
# ---------------------------------------------------------------------------


def _is_readonly_os_error(exc: OSError) -> bool:
    return isinstance(exc, PermissionError) or getattr(exc, "errno", None) in (
        errno.EACCES,
        errno.EPERM,
        errno.EROFS,
    )


def verify_report(
    workspace: Path,
    report_path: Path,
    factsheet_path: Path,
    template_path: Path | None = None,
    out_path: Path | None = None,
    isolation_level: str = "cold_subagent",
    window: int = 20,
    read_only: bool = False,
) -> tuple[dict[str, Any], int]:
    ws = workspace.resolve()
    report_text = report_path.read_text(encoding="utf-8-sig")
    factsheet = common.load_structured_file(factsheet_path)
    if not isinstance(factsheet, dict):
        raise ValueError(f"Factsheet must be a JSON/YAML object: {factsheet_path}")

    state_path = common.control_dir(ws) / "state.json"
    state = common.load_state(ws) if state_path.exists() else None

    pk_regexes: list[re.Pattern[str]] = []
    for raw_pat in factsheet.get("pk_patterns") or []:
        pk_regexes.append(re.compile(str(raw_pat)))

    chk1 = check_metrics_and_numbers(report_text, factsheet, ws, pk_regexes, template_path=template_path)
    chk2 = check_unresolved_placeholders(report_text)
    chk3 = check_pk_existence(report_text, factsheet, pk_regexes)
    chk4 = check_entity_attribute_conflicts(report_text, factsheet, window=window)
    chk5 = check_pseudo_human_audit(report_text, state)
    chk6 = check_upstream_staleness(ws)

    checks = {
        "metric_binding_and_number_audit": chk1,
        "unresolved_placeholders": chk2,
        "pk_existence": chk3,
        "entity_attribute_conflict": chk4,
        "pseudo_human_audit": chk5,
        "upstream_staleness": chk6,
    }

    all_violations: list[dict[str, Any]] = []
    for cname, cres in checks.items():
        for v in cres.get("violations", []):
            all_violations.append({"check": cname, **v})

    passed_checks = sum(1 for c in checks.values() if c["passed"])
    overall_passed = all(c["passed"] for c in checks.values())

    audit_report: dict[str, Any] = {
        "schema_version": "2.0",
        "ok": overall_passed,
        "passed": overall_passed,
        "stale": not chk6["passed"],
        "verified_at": common.utc_now_iso(),
        "isolation_level": isolation_level,
        "report_path": str(report_path),
        "report_sha256": common.sha256_file(report_path),
        "factsheet_path": str(factsheet_path),
        "factsheet_sha256": common.sha256_file(factsheet_path),
        "template_path": str(template_path) if template_path else None,
        "summary": {
            "total_checks": len(checks),
            "passed_checks": passed_checks,
            "failed_checks": len(checks) - passed_checks,
            "violation_count": len(all_violations),
        },
        "checks": checks,
        "violations": all_violations,
    }

    target_out = out_path or (ws / "04_analysis" / "audit_report.json")
    ro_fallback = read_only
    if read_only:
        audit_report["read_only_fallback"] = True

    if not read_only or out_path is not None:
        try:
            target_out.parent.mkdir(parents=True, exist_ok=True)
            target_out.write_text(json.dumps(audit_report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        except OSError as exc:
            if _is_readonly_os_error(exc):
                ro_fallback = True
            else:
                raise

    if state is not None and not read_only:
        resolved_out = target_out.resolve()
        try:
            rel_audit_path = str(resolved_out.relative_to(ws))
        except ValueError:
            rel_audit_path = str(target_out)
        state["last_audit"] = {
            "passed": overall_passed,
            "isolation_level": isolation_level,
            "violation_count": len(all_violations),
            "verified_at": audit_report["verified_at"],
            "audit_report_path": rel_audit_path,
        }
        if overall_passed:
            state["current_stage"] = "S5"
        try:
            common.save_state(ws, state)
        except OSError as exc:
            if _is_readonly_os_error(exc):
                ro_fallback = True
            else:
                raise

    if ro_fallback:
        audit_report["read_only_fallback"] = True

    return audit_report, (0 if overall_passed else 1)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Factsheet Verifier v2: 6-layer deterministic anti-hallucination verifier (strict exit 1 on failure)."
    )
    p.add_argument("--workspace", required=True, help="Workspace directory")
    p.add_argument("--report", required=True, help="Compiled report.md path to audit")
    p.add_argument("--factsheet", required=True, help="Authoritative factsheet.json path")
    p.add_argument("--template", default=None, help="Optional report.tpl.md to verify metric placeholder binding")
    p.add_argument("--out", default=None, help="Output audit_report.json path (default: <ws>/04_analysis/audit_report.json)")
    p.add_argument(
        "--isolation-level",
        choices=("cold_subagent", "ephemeral_relay", "degraded_single_session"),
        default="cold_subagent",
        help="Verification session isolation level recorded into audit_report.json",
    )
    p.add_argument("--window", type=int, default=20, help="Half-window chars for entity conflict scan (default: 20)")
    p.add_argument(
        "--read-only",
        action="store_true",
        help="Run in read-only mode without writing state.json or default audit_report.json (for read-only sandboxes)",
    )
    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        report, code = verify_report(
            workspace=Path(args.workspace),
            report_path=Path(args.report),
            factsheet_path=Path(args.factsheet),
            template_path=Path(args.template) if args.template else None,
            out_path=Path(args.out) if args.out else None,
            isolation_level=args.isolation_level,
            window=args.window,
            read_only=args.read_only,
        )
    except Exception as exc:
        print(json.dumps({"ok": False, "passed": False, "error": str(exc)}, ensure_ascii=False, indent=2), file=sys.stderr)
        return 1

    print(json.dumps(report, ensure_ascii=False, indent=2))
    return code


if __name__ == "__main__":
    sys.exit(main())
