#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Factsheet Verifier v2 (verify_factsheet_v2.py) — L0 Pure Python Stdlib.

Six-layer deterministic verification engine:
  1. Unit-aware quantitative number & metric-binding audit (zero number-bag, scans inline backticks AND
     fenced code blocks, strips multi-line HTML comments without hiding trailing text, captures scientific
     notation and Chinese/SI magnitude units, requires explicit percentage declaration, validates pk_patterns,
     restricts entity attr exemptions to alphanumeric model codes or >=8-digit UIDs, handles ranges & negative prose).
  2. Unresolved placeholder check: zero `{{ ... }}` left in report.md.
  3. Primary-key existence check: every ID matching validated factsheet["pk_patterns"] must exist in pk_index.
  4. Dual-layer deterministic entity attribute conflict scan (±20 chars) with substring self-exemption and
     asymmetric owner-attribution disambiguation.
  5. Pseudo-human audit claim interception (blocks unverified human-audit claims when audit_mode != "human_verified").
  6. Upstream STALE asset verification.

Default `--isolation-level` is `degraded_single_session` (only true cold subagents should pass `cold_subagent`).
ALWAYS exits with code 1 whenever passed == False.
"""
from __future__ import annotations

import argparse
import errno
import json
import re
import sys
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

_SCRIPT_DIR = Path(__file__).resolve().parent
if str(_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_DIR))

import common  # noqa: E402
import compile_report  # noqa: E402
import constants  # noqa: E402
import state_and_gates  # noqa: E402

_PLACEHOLDER_RE = re.compile(r"\{\{[^{}]*\}\}")

# Numeric body: strict thousands-grouped OR plain integer/decimal with optional scientific notation
_NUM_BODY = r"(?:\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)"
_UNIT_SUFFIX = (
    r"(?:万\s*元|亿\s*元|千\s*元|万元|亿元|千元|万|亿|千|百|%|％|"
    r"(?:MtCO2e|kgCO2e|tCO2e|GWh|MWh|kWh|Wh)(?![A-Za-z])|元|倍|[xX](?![A-Za-z0-9_]))"
)
# Do not treat '-' directly after a digit or %/％ as a negative sign (handles ranges 10%-20%, 10-20%, 1-3月)
_NUM_TOKEN_RE = re.compile(
    rf"(?<![A-Za-z0-9_.])(?P<sign>(?<![0-9%％])[-+])?(?P<num>{_NUM_BODY})(?:\s*(?P<unit>{_UNIT_SUFFIX}))?"
)

_RANGE_RIGHT_PCT_RE = re.compile(r"^\s*[-–—~至到]\s*\d+(?:\.\d+)?\s*[%％]")
_DECREASE_CONTEXT_RE = re.compile(
    r"(?:下降|减少|下滑|降幅|缩减|降低|下跌|回落|负增长|收窄|亏损|减幅|下调|降低约|下降约|减少约|下滑约|同比降|环比降|"
    r"decreased?\s+by|declined?\s+by|dropped?\s+by|down\s+by|fell\s+by)\s*(?:约|达|了|为|至)?\s*$",
    re.IGNORECASE,
)

# Strictly non-metric structural/reference contexts exempted from metric-number audit
_EXEMPT_PATTERNS: tuple[re.Pattern[str], ...] = (
    # URLs & Markdown link destinations ](...)
    re.compile(r"\]\([^)]+\)"),
    re.compile(r"https?://\S+"),
    re.compile(r"file://\S+"),
    # National / International standard identifiers (works even adjacent to Chinese text, e.g. 依据GB 12021.2-2025)
    re.compile(
        r"(?<![A-Za-z0-9_])(?:GB/T|GB|ISO|IEC|CISPR|ISSA|GRI|ASTM|EN|DIN|UL)\s*\d+(?:[.\-]\d+)*(?:[:\-]\d{4})?(?![A-Za-z0-9_])",
        re.IGNORECASE,
    ),
    re.compile(r"(?<![A-Za-z0-9_])IFRS\s*S?\d+(?![A-Za-z0-9_])", re.IGNORECASE),
    # Full 3-part calendar dates (YYYY-MM-DD, YYYY/MM/DD, YYYY.MM.DD)
    re.compile(r"(?<![A-Za-z0-9_])(?:19|20)\d{2}([-/.])(?:0?[1-9]|1[0-2])\1(?:0?[1-9]|[12]\d|3[01])(?![A-Za-z0-9_])"),
    # 2-part year-month using '-' or '/' ONLY (NEVER '.' so 2025.12 亿元 is NOT swallowed!)
    re.compile(r"(?<![A-Za-z0-9_])(?:19|20)\d{2}[-/](?:0?[1-9]|1[0-2])(?![A-Za-z0-9_.])"),
    # Explicit Chinese year / year-month / year-month-day & fiscal year
    re.compile(r"(?:19|20)\d{2}\s*(?:年度?|财年)(?:\s*(?:0?[1-9]|1[0-2])\s*月(?:\s*(?:0?[1-9]|[12]\d|3[01])\s*日?)?)?"),
    # Explicit year ranges: 2025-2026, 2025至2026
    re.compile(r"(?<![A-Za-z0-9_])(?:19|20)\d{2}\s*[–—\-~至到]\s*(?:19|20)\d{2}(?:\s*年)?(?![A-Za-z0-9_])"),
    # Explicit calendar month ranges: 1-3月, 01-12月
    re.compile(r"(?<![0-9])(?:0?[1-9]|1[0-2])\s*[-–—~至到]\s*(?:0?[1-9]|1[0-2])\s*月"),
    # Quarters & Fiscal years: 2026Q1, 2026-Q1, FY2025
    re.compile(r"(?<![A-Za-z0-9_])(?:19|20)\d{2}\s*[-–]?\s*[QH][1-4](?![A-Za-z0-9_])", re.IGNORECASE),
    re.compile(r"(?<![A-Za-z0-9_])FY\s*(?:19|20)\d{2}(?![A-Za-z0-9_])", re.IGNORECASE),
    re.compile(r"(?<![A-Za-z0-9_])[QH][1-4](?![A-Za-z0-9_])"),
    # Explicit clock timestamps ONLY: HH:MM:SS, ISO T-prefixed HH:MM, or HH:MM with AM/PM/UTC (NEVER bare ratios like 12:45!)
    re.compile(r"(?<![A-Za-z0-9_])(?:[01]?\d|2[0-3]):[0-5]\d:[0-5]\d(?![A-Za-z0-9_])"),
    re.compile(r"(?<=T)(?:[01]?\d|2[0-3]):[0-5]\d(?![A-Za-z0-9_])"),
    re.compile(r"(?<![A-Za-z0-9_])(?:[01]?\d|2[0-3]):[0-5]\d\s*(?:AM|PM|UTC|GMT)(?![A-Za-z0-9_])", re.IGNORECASE),
    # Framework & governance identifiers (NOT quantitative findings)
    re.compile(r"(?<![A-Za-z0-9_])(?:S[0-5]|T[1-3]|E[0-6]|L[0-2]|ST-[1-6]|MF-[1-7]|P(?:10|25|50|75|90|95|99))(?![A-Za-z0-9_])"),
    re.compile(r"(?<![A-Za-z0-9_])(?:Step|Phase|Gate|Tier|Track|Scope|Layer|Level|CR)\s*\d+(?![A-Za-z0-9_])", re.IGNORECASE),
    re.compile(r"(?<![A-Za-z0-9_])v\d+(?:\.\d+)+(?![A-Za-z0-9_])", re.IGNORECASE),
    re.compile(r"(?<![A-Za-z0-9_])2-Gate(?![A-Za-z0-9_])", re.IGNORECASE),
    # SHA-256 hex snippets (at least 7 hex chars containing both letters and digits)
    re.compile(r"(?<![A-Za-z0-9_])(?=[0-9a-f]*[a-f])(?=[0-9a-f]*\d)[0-9a-f]{7,64}(?![A-Za-z0-9_])", re.IGNORECASE),
)

_QUANT_UNIT_AFTER_RE = re.compile(
    r"^\s*(?:%|％|倍|x|X|位|人|家|款|项|次|条|台|个|件|单|篇|批|组|类|种|年|月|天|日|周|小时|分|秒|"
    r"元|万元|亿元|千元|万|亿|千|百|度|kWh|MWh|GWh|Wh|kg|g|t|吨|L|mL|m3|W|kW|MW|ppm|bps|kgCO2e|tCO2e|MtCO2e|GHz|MHz|MB|GB|KB)"
)
_QUANT_OP_BEFORE_RE = re.compile(r"(?:[=<>≤≥±约达为占至超逾:]|N\s*=)\s*$")

# Affirmative pseudo-human audit patterns (including 人工核对 / 人工审阅)
_HUMAN_AUDIT_CLAIM_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"人工(?:语义)?(?:逐条|全量|抽样|交叉|独立)?(?:复核|核验|核对|审核|审阅|校验|标注|判定|审查)"),
    re.compile(r"经人工(?:确认|复核|核验|核对|审核|审阅|审查|抽检)"),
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

# Magnitude multipliers for unit-aware comparison
_MAGNITUDE_FACTORS: dict[str, tuple[Decimal, str]] = {
    "百": (Decimal("100"), ""),
    "千": (Decimal("1000"), ""),
    "万": (Decimal("10000"), ""),
    "亿": (Decimal("100000000"), ""),
    "千元": (Decimal("1000"), "元"),
    "万元": (Decimal("10000"), "元"),
    "亿元": (Decimal("100000000"), "元"),
}

_STRICT_UNITS: frozenset[str] = frozenset(
    {"%", "百", "千", "万", "亿", "千元", "万元", "亿元", "倍", "kwh", "mwh", "gwh", "wh", "tco2e", "kgco2e", "mtco2e"}
)

_PK_OVERBROAD_PROBES: tuple[str, ...] = ("1", "10", "100", "2025", "99.9%", "营收", "abc", "123456")


def _strip_html_comments_preserve_lines(text: str) -> str:
    """Replace `<!-- ... -->` spans with spaces while preserving every newline so line numbers and trailing prose remain intact."""
    return re.sub(
        r"<!--.*?-->",
        lambda m: re.sub(r"[^\n]", " ", m.group(0)),
        text,
        flags=re.DOTALL,
    )


def _normalize_unit(raw_unit: str | None) -> str:
    if not raw_unit:
        return ""
    u = re.sub(r"\s+", "", str(raw_unit).strip())
    if not u:
        return ""
    if u in ("%", "％", "percent", "pct"):
        return "%"
    if u in ("倍", "x", "X"):
        return "倍"
    if u in ("CNY", "RMB", "cny", "rmb", "元"):
        return "元"
    if u in ("万元", "千元", "亿元", "万", "千", "亿", "百"):
        return u
    ul = u.lower()
    if ul in ("kwh", "mwh", "gwh", "wh", "tco2e", "kgco2e", "mtco2e"):
        return ul
    return ""


def _canonicalize_decimal_str(raw_num: str, sign: str = "") -> str:
    cleaned = raw_num.replace(",", "")
    signed = (sign if sign == "-" else "") + cleaned
    try:
        d = Decimal(signed)
    except InvalidOperation:
        return signed
    if d == 0:
        return "0"
    # Render without scientific notation for consistent comparison (3.5e9 -> 3500000000)
    fixed = format(d.normalize(), "f")
    if "." in fixed:
        fixed = fixed.rstrip("0").rstrip(".")
    return "0" if fixed == "-0" else fixed


def _extract_unit_tokens(text: str) -> list[tuple[str, str]]:
    """Extract (canonical_num, canonical_unit) pairs from a metric display/table string."""
    out: list[tuple[str, str]] = []
    for m in _NUM_TOKEN_RE.finditer(text):
        sign = m.group("sign") or ""
        num = _canonicalize_decimal_str(m.group("num"), sign)
        unit = _normalize_unit(m.group("unit"))
        out.append((num, unit))
    return out


def _add_scaled_equivalents(auth_pairs: set[tuple[str, str]], d: Decimal, norm_unit: str) -> None:
    """Register exact numeric token and unit-consistent equivalents without cross-unit leakage."""
    c_num = _canonicalize_decimal_str(str(d))
    auth_pairs.add((c_num, norm_unit))
    if norm_unit in _MAGNITUDE_FACTORS:
        factor, base_u = _MAGNITUDE_FACTORS[norm_unit]
        base_num = _canonicalize_decimal_str(str(d * factor))
        auth_pairs.add((base_num, base_u))
        if base_u == "元":
            # Also authorize matching bare magnitude word (e.g. 125万元 -> 125万)
            bare_mag = norm_unit[:-1]
            auth_pairs.add((c_num, bare_mag))
            auth_pairs.add((base_num, ""))
    elif norm_unit == "元":
        auth_pairs.add((c_num, ""))


def _is_explicit_pct_metric(fmt_l: str, scale: str, unit_raw: str) -> bool:
    u_l = str(unit_raw or "").strip().lower()
    return (
        scale == "pct"
        or fmt_l.startswith("pct")
        or fmt_l.startswith("sign_pct")
        or u_l in ("%", "％", "percent", "pct", "ratio")
    )


def _add_authorized_number(
    auth_pairs: set[tuple[str, str]],
    val: Any,
    fmt: str | None = None,
    scale: str = "",
    unit: str = "",
) -> None:
    """Add strictly explicit authorized (num, unit) pairs for a single declared metric value."""
    if val is None or isinstance(val, bool):
        return
    norm_u = _normalize_unit(unit)
    if isinstance(val, str):
        for num, u in _extract_unit_tokens(val):
            auth_pairs.add((num, u or norm_u))
        return
    try:
        d = common.to_decimal(val)
    except ValueError:
        return

    fmt_l = str(fmt or "").strip().lower()
    _add_scaled_equivalents(auth_pairs, d, norm_u)

    # Rounded display equivalents ONLY for the declared unit
    if norm_u != "%":
        for dec in (0, 1, 2):
            q = compile_report._quantize_half_up(d, dec)
            _add_scaled_equivalents(auth_pairs, q, norm_u)

    if fmt_l:
        try:
            formatted = compile_report.format_metric_value({"value": d, "format": fmt_l, "scale": scale})
            for num, u in _extract_unit_tokens(formatted):
                auth_pairs.add((num, u))
                if u in _MAGNITUDE_FACTORS:
                    factor, base_u = _MAGNITUDE_FACTORS[u]
                    auth_pairs.add((_canonicalize_decimal_str(str(Decimal(num) * factor)), base_u))
                    if base_u == "元":
                        auth_pairs.add((num, u[:-1]))
        except Exception:
            pass

    # P0-3i: Authorize `%` ONLY when explicitly declared as percentage/ratio (NEVER for plain count=1!)
    if _is_explicit_pct_metric(fmt_l, scale, unit):
        pct_d = d if scale == "pct" else d * Decimal("100")
        for dec in (0, 1, 2):
            q = compile_report._quantize_half_up(pct_d, dec)
            auth_pairs.add((_canonicalize_decimal_str(str(q)), "%"))

    if fmt_l == "cny_wan":
        wan_d = compile_report._quantize_half_up(d / Decimal("10000"), 2)
        auth_pairs.add((_canonicalize_decimal_str(str(wan_d)), "万元"))
        auth_pairs.add((_canonicalize_decimal_str(str(wan_d)), "万"))


def build_authorized_number_set(
    factsheet: dict[str, Any],
    workspace: Path,
    template_bindings: list[dict[str, Any]] | None = None,
) -> set[tuple[str, str]]:
    """Build exact unit-aware authorized (num, unit) set strictly from factsheet metrics + ground-truth tables."""
    auth: set[tuple[str, str]] = set()

    metrics = factsheet.get("metrics") or {}
    if isinstance(metrics, dict):
        for _, entry in metrics.items():
            if isinstance(entry, dict):
                unit_raw = str(entry.get("unit") or "").strip()
                if entry.get("display") is not None:
                    for num, u in _extract_unit_tokens(str(entry["display"])):
                        auth.add((num, u or _normalize_unit(unit_raw)))
                _add_authorized_number(
                    auth,
                    entry.get("value"),
                    fmt=entry.get("format"),
                    scale=str(entry.get("scale", "")).strip().lower(),
                    unit=unit_raw,
                )
            else:
                _add_authorized_number(auth, entry)

    for b in template_bindings or []:
        if b.get("kind") == "metric" and b.get("rendered") is not None:
            for num, u in _extract_unit_tokens(str(b["rendered"])):
                auth.add((num, u))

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
                    for num, u in _extract_unit_tokens(str(cell)):
                        auth.add((num, u))

    for const_v in factsheet.get("authorized_constants") or []:
        if isinstance(const_v, dict):
            _add_authorized_number(
                auth,
                const_v.get("value"),
                fmt=const_v.get("format"),
                scale=str(const_v.get("scale", "")).strip().lower(),
                unit=str(const_v.get("unit", "")),
            )
        else:
            _add_authorized_number(auth, const_v)

    return auth


def _is_exempt_attr_identifier(val: str) -> bool:
    """P0-3h: Exempt ONLY alphanumeric model codes (e.g. BCD-500W) or >=8-digit pure numeric UIDs."""
    s = val.strip()
    if not s or not any(ch.isdigit() for ch in s):
        return False
    has_ascii_alpha = any(ch.isascii() and ch.isalpha() for ch in s)
    if has_ascii_alpha:
        return True
    if s.isdigit() and len(s) >= 8:
        return True
    return False


def _collect_registered_entity_spans(factsheet: dict[str, Any]) -> list[str]:
    """Collect literal registered entity names or alphanumeric/UID identifiers (NEVER short numeric attrs like staff='12000')."""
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
            if _is_exempt_attr_identifier(v):
                spans.add(v)
    return sorted(spans, key=len, reverse=True)


def _validate_pk_patterns(raw_patterns: Any) -> tuple[list[re.Pattern[str]], list[dict[str, Any]]]:
    """P0-3j: Compile pk_patterns and reject overbroad wildcards (e.g. `\\d+`, `.*`, `[0-9]+`)."""
    valid: list[re.Pattern[str]] = []
    violations: list[dict[str, Any]] = []
    for raw in raw_patterns or []:
        pat_str = str(raw).strip()
        if not pat_str:
            continue
        try:
            compiled = re.compile(pat_str)
        except re.error as exc:
            violations.append(
                {
                    "code": "INVALID_PK_PATTERN",
                    "pattern": pat_str,
                    "message": f"Invalid regex in factsheet.pk_patterns: {pat_str!r} ({exc})",
                }
            )
            continue
        matched_probes = [pr for pr in _PK_OVERBROAD_PROBES if compiled.fullmatch(pr) or compiled.search(pr)]
        if matched_probes:
            violations.append(
                {
                    "code": "OVERBROAD_PK_PATTERN",
                    "pattern": pat_str,
                    "matched_probes": matched_probes,
                    "message": (
                        f"Overbroad pk_pattern {pat_str!r} matches generic probe(s) {matched_probes} "
                        "and would mask ordinary numbers from auditing."
                    ),
                }
            )
            continue
        valid.append(compiled)
    return valid, violations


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

    if is_heading:
        m_hd = re.match(r"^\s*#{1,6}\s+\d+(?:\.\d+)*\.?(?=\s)", line)
        if m_hd:
            _blank(m_hd.start(), m_hd.end())
    else:
        m_ol = re.match(r"^\s*\d+\.\s+", line)
        if m_ol:
            _blank(m_ol.start(), m_ol.end())

    for pat in _EXEMPT_PATTERNS:
        for m in pat.finditer(line):
            _blank(m.start(), m.end())

    for esp in entity_spans or []:
        for m in re.finditer(re.escape(esp), line):
            _blank(m.start(), m.end())

    for pk_pat in pk_regexes:
        for m in pk_pat.finditer(line):
            _blank(m.start(), m.end())

    return "".join(chars)


def _is_substantive_number(
    raw_num: str,
    unit: str,
    full_line: str,
    start: int,
    end: int,
    in_table: bool,
    in_backticks: bool,
) -> bool:
    """Decide whether a matched numeric token is a substantive quantitative figure that must be verified."""
    if unit or "." in raw_num or "," in raw_num or "e" in raw_num.lower() or in_table or in_backticks:
        return True
    try:
        int_v = abs(int(raw_num))
    except ValueError:
        return True
    after_slice = full_line[end : end + 12]
    before_slice = full_line[max(0, start - 6) : start]
    if _QUANT_UNIT_AFTER_RE.match(after_slice) or _QUANT_OP_BEFORE_RE.search(before_slice):
        return True
    if int_v >= 10:
        return True
    return False


def _index_backtick_ranges(line: str) -> list[tuple[int, int]]:
    return [(m.start(), m.end()) for m in re.finditer(r"`[^`]+`", line)]


def _in_ranges(pos: int, ranges: list[tuple[int, int]]) -> bool:
    return any(s <= pos < e for s, e in ranges)


def _token_matches_authorized(
    norm_num: str,
    norm_unit: str,
    auth_pairs: set[tuple[str, str]],
    before_context: str,
) -> bool:
    """Unit-aware lookup against authorized (num, unit) pairs, supporting negative-prose polarity."""
    candidates: list[tuple[str, str]] = [(norm_num, norm_unit)]

    # Support negative metric phrased as positive magnitude after decrease word (e.g. "同比下降 5.0%" for -0.05)
    if not norm_num.startswith("-") and _DECREASE_CONTEXT_RE.search(before_context):
        candidates.append((f"-{norm_num}", norm_unit))

    for c_num, c_u in candidates:
        if (c_num, c_u) in auth_pairs:
            return True
        if c_u in _MAGNITUDE_FACTORS:
            # Allow matching exact scaled base value (e.g. 3.5万 matches value=35000, NEVER value=3.5!)
            factor, base_u = _MAGNITUDE_FACTORS[c_u]
            try:
                scaled = _canonicalize_decimal_str(str(Decimal(c_num) * factor))
                if (scaled, base_u) in auth_pairs or (base_u == "元" and (scaled, "") in auth_pairs):
                    return True
            except InvalidOperation:
                pass
        elif c_u == "元":
            if (c_num, "") in auth_pairs:
                return True
        elif c_u == "":
            # Plain number without unit matches exact plain authorized number
            if (c_num, "") in auth_pairs:
                return True
    return False


# ---------------------------------------------------------------------------
# Check 1: Zero Number-Bag / Unit-Aware / Code-Block-Inclusive Metric Audit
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
        _, template_bindings, tpl_errors = compile_report.compile_markdown(
            tpl_text, factsheet, workspace, charts_map
        )
        for err in tpl_errors:
            if err.startswith("Undefined chart placeholder:"):
                continue
            violations.append({"code": "TEMPLATE_COMPILE_ERROR", "message": err})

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

        tpl_no_comments = _strip_html_comments_preserve_lines(tpl_text)
        tpl_no_ph = _PLACEHOLDER_RE.sub(" ", tpl_no_comments)
        auth_for_tpl = build_authorized_number_set(factsheet, workspace, template_bindings)
        for ln_no, raw_ln in enumerate(tpl_no_ph.splitlines(), start=1):
            s = raw_ln.strip()
            if not s or s.startswith("```"):
                continue
            is_h = s.startswith("#")
            in_tbl = s.startswith("|") and s.endswith("|")
            bt_ranges = _index_backtick_ranges(raw_ln)
            masked = _mask_exempt_spans(raw_ln, pk_regexes, is_h, entity_spans=entity_spans)
            for m in _NUM_TOKEN_RE.finditer(masked):
                sign = m.group("sign") or ""
                raw_num = m.group("num")
                unit = _normalize_unit(m.group("unit"))
                if not unit and _RANGE_RIGHT_PCT_RE.match(raw_ln[m.end() :]):
                    unit = "%"
                if not _is_substantive_number(raw_num, unit, raw_ln, m.start(), m.end(), in_tbl, _in_ranges(m.start(), bt_ranges)):
                    continue
                norm_num = _canonicalize_decimal_str(raw_num, sign)
                before_ctx = raw_ln[max(0, m.start() - 24) : m.start()]
                if not _token_matches_authorized(norm_num, unit, auth_for_tpl, before_ctx):
                    tok_disp = m.group(0).strip()
                    violations.append(
                        {
                            "code": "UNBOUND_TEMPLATE_NUMBER",
                            "line": ln_no,
                            "token": tok_disp,
                            "context": s[:140],
                            "message": f"Template hardcodes unbound number {tok_disp!r} outside {{{{ metric.<id> }}}}",
                        }
                    )

    auth_set = build_authorized_number_set(factsheet, workspace, template_bindings)
    cleaned_report = _strip_html_comments_preserve_lines(report_text)

    checked_count = 0
    matched_count = 0

    for ln_no, raw_ln in enumerate(cleaned_report.splitlines(), start=1):
        s = raw_ln.strip()
        # Audit inside fenced code blocks too! Skip only the ``` fence delimiter line itself.
        if not s or s.startswith("```"):
            continue

        is_heading = s.startswith("#")
        in_table = s.startswith("|") and s.endswith("|")
        bt_ranges = _index_backtick_ranges(raw_ln)

        masked = _mask_exempt_spans(raw_ln, pk_regexes, is_heading, entity_spans=entity_spans)
        for m in _NUM_TOKEN_RE.finditer(masked):
            sign = m.group("sign") or ""
            raw_num = m.group("num")
            unit = _normalize_unit(m.group("unit"))
            # Range right-hand percent inheritance: `10-20%` -> 10 inherits `%`
            if not unit and _RANGE_RIGHT_PCT_RE.match(raw_ln[m.end() :]):
                unit = "%"
            in_bt = _in_ranges(m.start(), bt_ranges)
            if not _is_substantive_number(raw_num, unit, raw_ln, m.start(), m.end(), in_table, in_bt):
                continue
            checked_count += 1
            norm_num = _canonicalize_decimal_str(raw_num, sign)
            before_ctx = raw_ln[max(0, m.start() - 24) : m.start()]
            if _token_matches_authorized(norm_num, unit, auth_set, before_ctx):
                matched_count += 1
            else:
                tok_disp = m.group(0).strip()
                violations.append(
                    {
                        "code": "UNBOUND_METRIC_NUMBER",
                        "line": ln_no,
                        "token": tok_disp,
                        "unit": unit,
                        "in_backticks": in_bt,
                        "in_table": in_table,
                        "context": s[:160],
                        "message": f"Number {tok_disp!r} at L{ln_no} is not registered in factsheet.json metrics/tables (or unit mismatches)",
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


def check_pk_existence(
    report_text: str,
    factsheet: dict[str, Any],
    pk_regexes: list[re.Pattern[str]],
    pattern_violations: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    pk_index = {str(x).strip() for x in (factsheet.get("pk_index") or []) if str(x).strip()}
    violations: list[dict[str, Any]] = list(pattern_violations or [])
    checked_pks: list[str] = []

    if not pk_regexes:
        return {
            "passed": len(violations) == 0,
            "checked_pks": 0,
            "pk_index_size": len(pk_index),
            "violations": violations,
        }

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
    window: int = constants.ENTITY_CONFLICT_WINDOW,
) -> dict[str, Any]:
    registry = factsheet.get("entity_registry") or {}
    if not isinstance(registry, dict) or not registry:
        return {"passed": True, "checked_entities": 0, "window": window, "violations": []}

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
        own_exclusive_pool.update(_split_attr_terms(info.get("allowed_attrs") or []))

        explicit_conflicts = _split_attr_terms(info.get("exclusive_conflict_terms") or [])
        ent_profiles[str(eid)] = {
            "names": sorted(names, key=len, reverse=True),
            "allowed": allowed,
            "own_exclusive_pool": own_exclusive_pool,
            "explicit_conflicts": explicit_conflicts,
        }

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

    term_owners: dict[str, set[str]] = {}
    for t in all_conflict_candidates:
        for eid, prof in ent_profiles.items():
            if t in prof["allowed"] or any(t in own for own in prof["allowed"]):
                term_owners.setdefault(t, set()).add(eid)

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
                                if (m_s >= end and m_e <= c_abs_start) or (m_s >= c_abs_end and m_e <= start):
                                    attributed_to_other = True
                                    break
                                if other_paren is not None and other_paren[0] < c_abs_start and c_abs_end <= other_paren[1]:
                                    attributed_to_other = True
                                    break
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
                    break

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


def check_upstream_staleness(workspace: Path, relay_mode: bool = False) -> dict[str, Any]:
    state_path = common.control_dir(workspace) / "state.json"
    if not state_path.exists():
        return {"passed": True, "skipped": True, "note": "No _control/state.json found", "violations": []}
    effective_relay = relay_mode or (common.control_dir(workspace) / constants.RELAY_MANIFEST_NAME).exists()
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
    # Check upstream spec/inputs/scripts/rules/version_lock (not prior audit_report hash);
    # in relay mode, omitted 00_raw/* files are noted as not_in_relay instead of STALE.
    not_in_relay: list[dict[str, Any]] = []
    is_live_stale, live_reasons = state_and_gates.evaluate_staleness(
        workspace,
        update_state=False,
        check_artifacts=False,
        relay_mode=effective_relay,
        not_in_relay_out=not_in_relay,
    )
    if is_live_stale:
        violations.append(
            {
                "code": "STALE_UPSTREAM_ASSET",
                "source": "live_hash_check",
                "reasons": live_reasons,
            }
        )
    res: dict[str, Any] = {
        "passed": len(violations) == 0,
        "relay_mode": effective_relay,
        "violations": violations,
    }
    if not_in_relay:
        res["not_in_relay"] = not_in_relay
    return res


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
    isolation_level: str = constants.DEFAULT_ISOLATION_LEVEL,
    window: int = constants.ENTITY_CONFLICT_WINDOW,
    read_only: bool = False,
    relay_mode: bool = False,
) -> tuple[dict[str, Any], int]:
    ws = workspace.resolve()
    report_text = report_path.read_text(encoding="utf-8-sig")
    factsheet = common.load_structured_file(factsheet_path)
    if not isinstance(factsheet, dict):
        raise ValueError(f"Factsheet must be a JSON/YAML object: {factsheet_path}")

    state_path = common.control_dir(ws) / "state.json"
    state = common.load_state(ws) if state_path.exists() else None
    effective_relay = (
        relay_mode
        or isolation_level == "ephemeral_relay"
        or (common.control_dir(ws) / constants.RELAY_MANIFEST_NAME).exists()
    )

    pk_regexes, pk_pat_violations = _validate_pk_patterns(factsheet.get("pk_patterns"))

    chk1 = check_metrics_and_numbers(report_text, factsheet, ws, pk_regexes, template_path=template_path)
    chk2 = check_unresolved_placeholders(report_text)
    chk3 = check_pk_existence(report_text, factsheet, pk_regexes, pattern_violations=pk_pat_violations)
    chk4 = check_entity_attribute_conflicts(report_text, factsheet, window=window)
    chk5 = check_pseudo_human_audit(report_text, state)
    chk6 = check_upstream_staleness(ws, relay_mode=effective_relay)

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

    report_sha = common.sha256_file(report_path)
    factsheet_sha = common.sha256_file(factsheet_path)

    audit_report: dict[str, Any] = {
        "schema_version": "2.0",
        "ok": overall_passed,
        "passed": overall_passed,
        "stale": not chk6["passed"],
        "verified_at": common.utc_now_iso(),
        "isolation_level": isolation_level,
        "report_path": common.rel_path_or_str(report_path, ws),
        "report_sha256": report_sha,
        "factsheet_path": common.rel_path_or_str(factsheet_path, ws),
        "factsheet_sha256": factsheet_sha,
        "template_path": common.rel_path_or_str(template_path, ws) if template_path else None,
        "summary": {
            "total_checks": len(checks),
            "passed_checks": passed_checks,
            "failed_checks": len(checks) - passed_checks,
            "violation_count": len(all_violations),
        },
        "checks": checks,
        "violations": all_violations,
    }
    if not overall_passed:
        audit_report["next_step"] = (
            "Resolve every violation (add missing metrics or authorized_constants to factsheet.json, fix entity/PK/unit "
            "errors, or re-run upstream steps if STALE), then re-compile and re-verify."
        )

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
        rel_audit_path = common.rel_path_or_str(target_out, ws)
        state["last_audit"] = {
            "passed": overall_passed,
            "isolation_level": isolation_level,
            "violation_count": len(all_violations),
            "verified_at": audit_report["verified_at"],
            "audit_report_path": rel_audit_path,
        }
        if overall_passed:
            state["current_stage"] = "S5"
            state.setdefault("artifacts", {})["report_md"] = {
                "path": common.rel_path_or_str(report_path, ws),
                "sha256": report_sha,
                "status": "VERIFIED",
                "verified_at": audit_report["verified_at"],
            }
            state["artifacts"]["factsheet"] = {
                "path": common.rel_path_or_str(factsheet_path, ws),
                "sha256": factsheet_sha,
                "status": "VERIFIED",
                "verified_at": audit_report["verified_at"],
            }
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


def render_summary(report: dict[str, Any]) -> str:
    status = "PASS" if report.get("passed") else "FAIL"
    sm = report.get("summary") or {}
    lines = [
        f"[VERIFY {status}] checks={sm.get('passed_checks')}/{sm.get('total_checks')} "
        f"violations={sm.get('violation_count')} isolation={report.get('isolation_level')} "
        f"stale={report.get('stale')}"
    ]
    for v in (report.get("violations") or [])[:8]:
        lines.append(f"  - [{v.get('check')}] {v.get('code')}: {v.get('message', '')}")
    if report.get("next_step"):
        lines.append(f"  next_step: {report['next_step']}")
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Factsheet Verifier v2: 6-layer deterministic verifier (strict exit 1 on failure)."
    )
    p.add_argument("--workspace", required=True, help="Workspace directory")
    p.add_argument("--report", required=True, help="Compiled report.md path to audit")
    p.add_argument("--factsheet", required=True, help="Authoritative factsheet.json path")
    p.add_argument("--template", default=None, help="Optional report.tpl.md to verify metric placeholder binding")
    p.add_argument("--out", default=None, help="Output audit_report.json path (default: <ws>/04_analysis/audit_report.json)")
    p.add_argument(
        "--isolation-level",
        choices=constants.ISOLATION_LEVELS,
        default=constants.DEFAULT_ISOLATION_LEVEL,
        help="Verification session isolation level (default: degraded_single_session; pass cold_subagent only in an isolated verifier session)",
    )
    p.add_argument(
        "--window",
        type=int,
        default=constants.ENTITY_CONFLICT_WINDOW,
        help=f"Half-window chars for entity conflict scan (default: {constants.ENTITY_CONFLICT_WINDOW})",
    )
    p.add_argument(
        "--read-only",
        action="store_true",
        help="Run in read-only mode without writing state.json or default audit_report.json (for read-only sandboxes)",
    )
    p.add_argument(
        "--relay-mode",
        action="store_true",
        help="Verify unpacked relay bundle where 00_raw/* files are intentionally omitted (auto-enabled with --isolation-level ephemeral_relay or _control/relay_manifest.json)",
    )
    p.add_argument("--summary", action="store_true", help="Print concise summary instead of full JSON")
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
            relay_mode=args.relay_mode,
        )
    except Exception as exc:
        err = common.format_error_payload(
            str(exc),
            next_step="Verify --workspace, --report, --factsheet, and optional --template paths exist and are valid UTF-8/JSON.",
            passed=False,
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
