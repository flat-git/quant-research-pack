#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Deterministic Report Compiler & L0 Inline-SVG HTML Builder (compile_report.py) — Pure Python Stdlib.

Features:
  - Compiles `{{ metric.<id> }}` (with optional `:fmt`), `{{ ent.<id>.<attr> }}`,
    `{{ table.<id> }}` (straight from ground-truth tables), and `{{ chart.<id> }}`.
  - Fails immediately with `exit 1` if ANY placeholder is undefined or malformed.
  - Built-in pure-Python IBCS-styled SVG chart generator (`bar`, `hbar`, `line`, `bridge`)
    requiring ZERO matplotlib / PIL / third-party libraries.
  - Emits zero-external-dependency single-file offline `report.html` with cross-OS CJK font stack.
"""
from __future__ import annotations

import argparse
import html
import json
import math
import re
import sys
from decimal import Decimal
from pathlib import Path
from typing import Any

_SCRIPT_DIR = Path(__file__).resolve().parent
if str(_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_DIR))

import common  # noqa: E402

_PLACEHOLDER_RE = re.compile(r"\{\{\s*([^{}]+?)\s*\}\}")
_CHART_MARKER_RE = re.compile(r"<!--\s*CHART:([A-Za-z0-9_.\-]+)\s*-->")

CROSS_OS_FONT_STACK = (
    "'PingFang SC', 'Noto Sans CJK SC', 'WenQuanYi Micro Hei', 'Microsoft YaHei', "
    "'Hiragino Sans GB', system-ui, -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif"
)

# ---------------------------------------------------------------------------
# 1. Value & Metric Formatting
# ---------------------------------------------------------------------------


def format_metric_value(metric_entry: Any, fmt_override: str | None = None) -> str:
    """Deterministically format a metric entry from factsheet['metrics']."""
    if isinstance(metric_entry, dict):
        if fmt_override is None and metric_entry.get("display") is not None:
            return str(metric_entry["display"])
        val = metric_entry.get("value")
        fmt = fmt_override or metric_entry.get("format")
        scale = str(metric_entry.get("scale", "")).strip().lower()
    else:
        val = metric_entry
        fmt = fmt_override
        scale = ""

    if val is None:
        return "N/A"
    if isinstance(val, str) and not fmt:
        return val

    if fmt is None or fmt == "raw":
        if isinstance(val, int) and not isinstance(val, bool):
            return f"{val:,}" if abs(val) >= 1000 else str(val)
        return str(val)

    d = common.to_decimal(val)
    f = float(d)
    fmt_clean = str(fmt).strip().lower()

    if fmt_clean == "int":
        return f"{int(round(f)):,}"
    if fmt_clean == "int_plain":
        return f"{int(round(f))}"
    if fmt_clean in ("f0", "f1", "f2", "f3", "f4"):
        dec = int(fmt_clean[1])
        return f"{f:,.{dec}f}"
    if fmt_clean in ("plain0", "plain1", "plain2", "plain3", "plain4"):
        dec = int(fmt_clean[5])
        return f"{f:.{dec}f}"
    if fmt_clean in ("sign_f0", "sign_f1", "sign_f2"):
        dec = int(fmt_clean[-1])
        return f"{f:+,.{dec}f}"
    if fmt_clean in ("pct0", "pct1", "pct2", "pct3"):
        dec = int(fmt_clean[3])
        pct_val = f if scale == "pct" else f * 100.0
        return f"{pct_val:.{dec}f}%"
    if fmt_clean in ("pct_raw0", "pct_raw1", "pct_raw2"):
        dec = int(fmt_clean[-1])
        return f"{f:.{dec}f}%"
    if fmt_clean in ("sign_pct0", "sign_pct1", "sign_pct2"):
        dec = int(fmt_clean[-1])
        pct_val = f if scale == "pct" else f * 100.0
        return f"{pct_val:+.{dec}f}%"
    if fmt_clean == "cny":
        return f"¥{f:,.2f}"
    if fmt_clean == "cny_int":
        return f"¥{int(round(f)):,}"
    if fmt_clean == "cny_wan":
        return f"{f / 10000.0:,.2f}万元"
    if fmt_clean == "usd":
        return f"${f:,.2f}"

    raise ValueError(f"Unsupported metric format specifier: {fmt!r}")


# ---------------------------------------------------------------------------
# 2. Ground-Truth Table Compiler (Markdown)
# ---------------------------------------------------------------------------


def load_table_spec(table_entry: Any, workspace: Path) -> tuple[list[str], list[list[str]]]:
    """Load table columns & stringified rows from inline factsheet entry or CSV/SQLite source."""
    if not isinstance(table_entry, dict):
        raise ValueError(f"Table entry must be an object, got {type(table_entry).__name__}")

    if "source" in table_entry or "source_path" in table_entry:
        src = str(table_entry.get("source") or table_entry.get("source_path"))
        cols, dict_rows = common.load_rows(src, workspace=workspace)
        if table_entry.get("columns"):
            cols = [str(c) for c in table_entry["columns"]]
        max_rows = int(table_entry.get("max_rows", 200))
        rows = [["" if r.get(c) is None else str(r.get(c)) for c in cols] for r in dict_rows[:max_rows]]
        return cols, rows

    cols = [str(c) for c in (table_entry.get("columns") or [])]
    raw_rows = table_entry.get("rows") or []
    rows_out: list[list[str]] = []
    if raw_rows and isinstance(raw_rows[0], dict):
        if not cols:
            cols = list(dict.fromkeys(str(k) for r in raw_rows if isinstance(r, dict) for k in r.keys()))
        for r in raw_rows:
            rows_out.append(["" if r.get(c) is None else str(r.get(c)) for c in cols])
    else:
        for r in raw_rows:
            rows_out.append(["" if x is None else str(x) for x in r])
    return cols, rows_out


def _looks_numeric_cell(s: str) -> bool:
    t = s.strip().replace(",", "").lstrip("+-¥$€£").rstrip("%万亿元台件条个度")
    if not t:
        return False
    try:
        float(t)
        return True
    except ValueError:
        return False


def render_markdown_table(cols: list[str], rows: list[list[str]]) -> str:
    if not cols:
        return ""
    esc = lambda s: str(s).replace("|", "\\|").replace("\n", " ").strip()
    aligns: list[str] = []
    for ci in range(len(cols)):
        col_cells = [r[ci] for r in rows if ci < len(r) and str(r[ci]).strip()]
        is_num = bool(col_cells) and all(_looks_numeric_cell(c) for c in col_cells)
        aligns.append("---:" if is_num else ":---")
    lines = [
        "| " + " | ".join(esc(c) for c in cols) + " |",
        "| " + " | ".join(aligns) + " |",
    ]
    for r in rows:
        padded = [r[i] if i < len(r) else "" for i in range(len(cols))]
        lines.append("| " + " | ".join(esc(c) for c in padded) + " |")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# 3. Pure-Python IBCS Inline SVG Chart Generator (L0 Zero Dependency)
# ---------------------------------------------------------------------------


def _svg_escape(text: Any) -> str:
    return html.escape(str(text), quote=True)


def _fmt_num_short(val: float) -> str:
    if abs(val) >= 1_000_000:
        return f"{val / 1_000_000:.2f}M"
    if abs(val) >= 10_000 and abs(val) == int(abs(val)):
        return f"{int(val):,}"
    if abs(val - round(val)) < 1e-6:
        return f"{int(round(val)):,}"
    return f"{val:,.2f}"


def render_svg_chart(spec: dict[str, Any]) -> str:
    """Render an IBCS-styled standalone inline SVG chart (`bar`, `hbar`, `line`, `bridge`)."""
    ctype = str(spec.get("type", "bar")).strip().lower()
    title = str(spec.get("title", ""))
    subtitle = str(spec.get("subtitle", ""))
    unit = str(spec.get("unit", ""))
    width = int(spec.get("width", 780))
    height = int(spec.get("height", 360))

    if ctype == "hbar":
        return _svg_hbar(spec, title, subtitle, unit, width, height)
    if ctype == "line":
        return _svg_line(spec, title, subtitle, unit, width, height)
    if ctype in ("bridge", "variance_bridge", "waterfall"):
        return _svg_bridge(spec, title, subtitle, unit, width, height)
    return _svg_bar(spec, title, subtitle, unit, width, height)


def _svg_header(width: int, height: int, title: str, subtitle: str, unit: str) -> list[str]:
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
        f'width="100%" style="max-width:{width}px;height:auto;display:block;margin:16px auto;'
        f'background:#FFFFFF;border:1px solid #E2E8F0;border-radius:6px;font-family:{CROSS_OS_FONT_STACK};">',
        f'<rect x="0" y="0" width="{width}" height="{height}" fill="#FFFFFF"/>',
    ]
    if title:
        parts.append(
            f'<text x="24" y="30" font-size="15" font-weight="700" fill="#0F172A">{_svg_escape(title)}</text>'
        )
    sub_line = " · ".join(x for x in (subtitle, f"单位: {unit}" if unit else "") if x)
    if sub_line:
        parts.append(
            f'<text x="24" y="50" font-size="11.5" fill="#64748B">{_svg_escape(sub_line)}</text>'
        )
    return parts


def _svg_bar(spec: dict[str, Any], title: str, subtitle: str, unit: str, width: int, height: int) -> str:
    labels = [str(x) for x in (spec.get("labels") or [])]
    values = [float(x) for x in (spec.get("values") or [])]
    highlights = set(str(x) for x in (spec.get("highlight") or []))
    if not labels or len(labels) != len(values):
        return f'<div class="chart-empty">Chart `{_svg_escape(title)}`: invalid bar data</div>'

    parts = _svg_header(width, height, title, subtitle, unit)
    ml, mr, mt, mb = 60, 28, 72, 64
    pw, ph = width - ml - mr, height - mt - mb

    v_min = min(0.0, min(values))
    v_max = max(0.0, max(values))
    span = (v_max - v_min) or 1.0
    v_max_pad = v_max + span * 0.14 if v_max > 0 else 0.0
    v_min_pad = v_min - span * 0.12 if v_min < 0 else 0.0
    total_span = (v_max_pad - v_min_pad) or 1.0

    def y_of(v: float) -> float:
        return mt + (v_max_pad - v) / total_span * ph

    y0 = y_of(0.0)
    # Subtle horizontal gridlines
    for tick_i in range(5):
        tv = v_min_pad + total_span * tick_i / 4.0
        ty = y_of(tv)
        parts.append(f'<line x1="{ml}" y1="{ty:.1f}" x2="{width - mr}" y2="{ty:.1f}" stroke="#F1F5F9" stroke-width="1"/>')
        parts.append(
            f'<text x="{ml - 8}" y="{ty + 4:.1f}" text-anchor="end" font-size="10.5" fill="#64748B">{_svg_escape(_fmt_num_short(tv))}</text>'
        )

    # Zero baseline
    parts.append(f'<line x1="{ml}" y1="{y0:.1f}" x2="{width - mr}" y2="{y0:.1f}" stroke="#475569" stroke-width="1.4"/>')

    n = len(values)
    slot = pw / max(n, 1)
    bw = min(56.0, slot * 0.58)
    for i, (lab, val) in enumerate(zip(labels, values)):
        cx = ml + slot * (i + 0.5)
        bx = cx - bw / 2.0
        yv = y_of(val)
        by = min(yv, y0)
        bh = max(abs(y0 - yv), 1.5)
        fill = "#0F766E" if lab in highlights else ("#B91C1C" if val < 0 else "#334155")
        parts.append(f'<rect x="{bx:.1f}" y="{by:.1f}" width="{bw:.1f}" height="{bh:.1f}" fill="{fill}" rx="2"/>')
        lbl_y = by - 6 if val >= 0 else by + bh + 13
        parts.append(
            f'<text x="{cx:.1f}" y="{lbl_y:.1f}" text-anchor="middle" font-size="11" font-weight="600" fill="#1E293B">{_svg_escape(_fmt_num_short(val))}</text>'
        )
        short_lab = lab if len(lab) <= 12 else lab[:11] + "…"
        parts.append(
            f'<text x="{cx:.1f}" y="{height - mb + 20:.1f}" text-anchor="middle" font-size="11" fill="#334155">{_svg_escape(short_lab)}</text>'
        )

    parts.append("</svg>")
    return "\n".join(parts)


def _svg_hbar(spec: dict[str, Any], title: str, subtitle: str, unit: str, width: int, height: int) -> str:
    labels = [str(x) for x in (spec.get("labels") or [])]
    values = [float(x) for x in (spec.get("values") or [])]
    highlights = set(str(x) for x in (spec.get("highlight") or []))
    if not labels or len(labels) != len(values):
        return f'<div class="chart-empty">Chart `{_svg_escape(title)}`: invalid hbar data</div>'

    n = len(values)
    height = max(height, 96 + n * 34)
    parts = _svg_header(width, height, title, subtitle, unit)
    ml, mr, mt, mb = 156, 72, 68, 28
    pw, ph = width - ml - mr, height - mt - mb

    v_min = min(0.0, min(values))
    v_max = max(0.0, max(values))
    span = (v_max - v_min) or 1.0

    def x_of(v: float) -> float:
        return ml + (v - v_min) / span * pw

    x0 = x_of(0.0)
    parts.append(f'<line x1="{x0:.1f}" y1="{mt}" x2="{x0:.1f}" y2="{height - mb}" stroke="#475569" stroke-width="1.4"/>')

    row_h = ph / max(n, 1)
    bh = min(22.0, row_h * 0.62)
    for i, (lab, val) in enumerate(zip(labels, values)):
        cy = mt + row_h * (i + 0.5)
        by = cy - bh / 2.0
        xv = x_of(val)
        bx = min(x0, xv)
        bw = max(abs(xv - x0), 1.5)
        fill = "#0F766E" if lab in highlights else ("#B91C1C" if val < 0 else "#334155")
        short_lab = lab if len(lab) <= 16 else lab[:15] + "…"
        parts.append(
            f'<text x="{ml - 10}" y="{cy + 4:.1f}" text-anchor="end" font-size="11.5" fill="#1E293B">{_svg_escape(short_lab)}</text>'
        )
        parts.append(f'<rect x="{bx:.1f}" y="{by:.1f}" width="{bw:.1f}" height="{bh:.1f}" fill="{fill}" rx="2"/>')
        lbl_x = bx + bw + 6 if val >= 0 else bx - 6
        anchor = "start" if val >= 0 else "end"
        parts.append(
            f'<text x="{lbl_x:.1f}" y="{cy + 4:.1f}" text-anchor="{anchor}" font-size="11" font-weight="600" fill="#1E293B">{_svg_escape(_fmt_num_short(val))}</text>'
        )

    parts.append("</svg>")
    return "\n".join(parts)


def _svg_line(spec: dict[str, Any], title: str, subtitle: str, unit: str, width: int, height: int) -> str:
    labels = [str(x) for x in (spec.get("labels") or [])]
    series_list = spec.get("series")
    if not series_list and spec.get("values") is not None:
        series_list = [{"name": spec.get("series_name", "Series"), "values": spec["values"]}]
    if not labels or not series_list:
        return f'<div class="chart-empty">Chart `{_svg_escape(title)}`: invalid line data</div>'

    palette = ["#0F766E", "#334155", "#B91C1C", "#D97706", "#2563EB"]
    all_vals = [float(v) for s in series_list for v in s.get("values", []) if v is not None]
    ref_line = spec.get("reference_line")
    if ref_line is not None:
        all_vals.append(float(ref_line))
    if not all_vals:
        return f'<div class="chart-empty">Chart `{_svg_escape(title)}`: empty line values</div>'

    parts = _svg_header(width, height, title, subtitle, unit)
    ml, mr, mt, mb = 60, 88, 72, 56
    pw, ph = width - ml - mr, height - mt - mb

    v_min = min(all_vals)
    v_max = max(all_vals)
    pad = ((v_max - v_min) or abs(v_max) or 1.0) * 0.14
    lo, hi = v_min - pad, v_max + pad
    span = (hi - lo) or 1.0

    def x_of(i: int) -> float:
        return ml + (pw * i / max(len(labels) - 1, 1))

    def y_of(v: float) -> float:
        return mt + (hi - v) / span * ph

    for tick_i in range(5):
        tv = lo + span * tick_i / 4.0
        ty = y_of(tv)
        parts.append(f'<line x1="{ml}" y1="{ty:.1f}" x2="{width - mr}" y2="{ty:.1f}" stroke="#F1F5F9" stroke-width="1"/>')
        parts.append(
            f'<text x="{ml - 8}" y="{ty + 4:.1f}" text-anchor="end" font-size="10.5" fill="#64748B">{_svg_escape(_fmt_num_short(tv))}</text>'
        )

    if ref_line is not None:
        ry = y_of(float(ref_line))
        parts.append(
            f'<line x1="{ml}" y1="{ry:.1f}" x2="{width - mr}" y2="{ry:.1f}" stroke="#B91C1C" stroke-width="1.2" stroke-dasharray="5,4"/>'
        )
        ref_lbl = str(spec.get("reference_label", f"Ref {ref_line}"))
        parts.append(f'<text x="{width - mr + 6}" y="{ry + 4:.1f}" font-size="10.5" fill="#B91C1C">{_svg_escape(ref_lbl)}</text>')

    parts.append(f'<line x1="{ml}" y1="{height - mb}" x2="{width - mr}" y2="{height - mb}" stroke="#475569" stroke-width="1.2"/>')

    step_lbl = max(1, math.ceil(len(labels) / 10))
    for i, lab in enumerate(labels):
        if i % step_lbl == 0 or i == len(labels) - 1:
            parts.append(
                f'<text x="{x_of(i):.1f}" y="{height - mb + 20}" text-anchor="middle" font-size="10.5" fill="#334155">{_svg_escape(lab)}</text>'
            )

    for s_idx, s in enumerate(series_list):
        color = str(s.get("color") or palette[s_idx % len(palette)])
        vals = s.get("values") or []
        pts: list[tuple[float, float, float]] = []
        for i, v in enumerate(vals):
            if v is not None and i < len(labels):
                fv = float(v)
                pts.append((x_of(i), y_of(fv), fv))
        if not pts:
            continue
        poly = " ".join(f"{px:.1f},{py:.1f}" for px, py, _ in pts)
        parts.append(f'<polyline fill="none" stroke="{color}" stroke-width="2.4" points="{poly}"/>')
        for px, py, fv in pts:
            parts.append(f'<circle cx="{px:.1f}" cy="{py:.1f}" r="3.6" fill="{color}" stroke="#FFFFFF" stroke-width="1.2"/>')
        last_x, last_y, last_v = pts[-1]
        sname = str(s.get("name", ""))
        parts.append(
            f'<text x="{last_x + 8:.1f}" y="{last_y + 4:.1f}" font-size="10.5" font-weight="600" fill="{color}">'
            f'{_svg_escape(sname + " " if sname else "")}{_svg_escape(_fmt_num_short(last_v))}</text>'
        )

    parts.append("</svg>")
    return "\n".join(parts)


def _svg_bridge(spec: dict[str, Any], title: str, subtitle: str, unit: str, width: int, height: int) -> str:
    steps = spec.get("steps") or []
    if not steps:
        return f'<div class="chart-empty">Chart `{_svg_escape(title)}`: empty bridge steps</div>'

    # Compute waterfall bar intervals: kind in ('total', 'delta')
    bars: list[dict[str, Any]] = []
    running = 0.0
    for idx, st in enumerate(steps):
        lab = str(st.get("label", f"S{idx+1}"))
        val = float(st.get("value", 0.0))
        kind = str(st.get("kind") or ("total" if idx in (0, len(steps) - 1) else "delta")).lower()
        if kind == "total":
            y0, y1 = 0.0, val
            running = val
            color = "#1E293B" if idx == len(steps) - 1 else "#334155"
        else:
            y0, y1 = running, running + val
            running = y1
            color = "#0F766E" if val >= 0 else "#B91C1C"
        bars.append({"label": lab, "value": val, "kind": kind, "y0": y0, "y1": y1, "color": color})

    all_y = [0.0] + [b["y0"] for b in bars] + [b["y1"] for b in bars]
    v_min, v_max = min(all_y), max(all_y)
    span = (v_max - v_min) or 1.0
    lo = v_min - (span * 0.12 if v_min < 0 else 0.0)
    hi = v_max + span * 0.16
    total_span = (hi - lo) or 1.0

    parts = _svg_header(width, height, title, subtitle, unit)
    ml, mr, mt, mb = 64, 28, 72, 68
    pw, ph = width - ml - mr, height - mt - mb

    def y_of(v: float) -> float:
        return mt + (hi - v) / total_span * ph

    y_zero = y_of(0.0)
    parts.append(f'<line x1="{ml}" y1="{y_zero:.1f}" x2="{width - mr}" y2="{y_zero:.1f}" stroke="#475569" stroke-width="1.3"/>')

    n = len(bars)
    slot = pw / max(n, 1)
    bw = min(56.0, slot * 0.56)

    for i, b in enumerate(bars):
        cx = ml + slot * (i + 0.5)
        bx = cx - bw / 2.0
        top_y = y_of(max(b["y0"], b["y1"]))
        bot_y = y_of(min(b["y0"], b["y1"]))
        bh = max(bot_y - top_y, 2.0)
        parts.append(f'<rect x="{bx:.1f}" y="{top_y:.1f}" width="{bw:.1f}" height="{bh:.1f}" fill="{b["color"]}" rx="2"/>')
        # Connector to next bar
        if i + 1 < n:
            next_bx = ml + slot * (i + 1.5) - bw / 2.0
            conn_y = y_of(b["y1"])
            parts.append(
                f'<line x1="{bx + bw:.1f}" y1="{conn_y:.1f}" x2="{next_bx:.1f}" y2="{conn_y:.1f}" '
                f'stroke="#94A3B8" stroke-width="1" stroke-dasharray="3,3"/>'
            )
        val_txt = (_fmt_num_short(b["value"]) if b["kind"] == "total" else (f"+{_fmt_num_short(b['value'])}" if b["value"] >= 0 else _fmt_num_short(b["value"])))
        lbl_y = top_y - 6 if b["y1"] >= b["y0"] else bot_y + 13
        parts.append(
            f'<text x="{cx:.1f}" y="{lbl_y:.1f}" text-anchor="middle" font-size="11" font-weight="600" fill="{b["color"]}">{_svg_escape(val_txt)}</text>'
        )
        short_lab = b["label"] if len(b["label"]) <= 11 else b["label"][:10] + "…"
        parts.append(
            f'<text x="{cx:.1f}" y="{height - mb + 20}" text-anchor="middle" font-size="11" fill="#334155">{_svg_escape(short_lab)}</text>'
        )

    parts.append("</svg>")
    return "\n".join(parts)


# ---------------------------------------------------------------------------
# 4. Template Compiler
# ---------------------------------------------------------------------------


def _load_charts_map(factsheet: dict[str, Any], charts_json: Path | None) -> dict[str, dict[str, Any]]:
    charts: dict[str, dict[str, Any]] = {}

    def _ingest(obj: Any) -> None:
        if isinstance(obj, dict):
            if "charts" in obj and isinstance(obj["charts"], (list, dict)):
                _ingest(obj["charts"])
                return
            for k, v in obj.items():
                if isinstance(v, dict):
                    charts[str(k)] = {"id": str(k), **v}
        elif isinstance(obj, list):
            for idx, item in enumerate(obj):
                if isinstance(item, dict):
                    cid = str(item.get("id") or f"chart_{idx + 1}")
                    charts[cid] = {"id": cid, **item}

    if factsheet.get("charts"):
        _ingest(factsheet["charts"])
    if charts_json is not None:
        _ingest(common.load_structured_file(charts_json))
    return charts


def compile_markdown(
    template_text: str,
    factsheet: dict[str, Any],
    workspace: Path,
    charts_map: dict[str, dict[str, Any]],
) -> tuple[str, list[dict[str, Any]], list[str]]:
    """Compile template placeholders strictly against factsheet. Returns (md, bindings, errors)."""
    metrics = factsheet.get("metrics") or {}
    entities = factsheet.get("entity_registry") or {}
    tables = factsheet.get("tables") or {}

    bindings: list[dict[str, Any]] = []
    errors: list[str] = []

    def _replace(match: re.Match[str]) -> str:
        raw_expr = match.group(1).strip()
        # Split optional format specifier: metric.foo:pct1
        if ":" in raw_expr:
            expr, fmt = raw_expr.split(":", 1)
            expr = expr.strip()
            fmt = fmt.strip()
        else:
            expr, fmt = raw_expr, None

        parts = expr.split(".")
        kind = parts[0]

        if kind == "metric" and len(parts) >= 2:
            mid = ".".join(parts[1:])
            if mid not in metrics:
                errors.append(f"Undefined metric placeholder: {{{{ {raw_expr} }}}}")
                return match.group(0)
            try:
                rendered = format_metric_value(metrics[mid], fmt)
            except Exception as exc:
                errors.append(f"Format error for {{{{ {raw_expr} }}}}: {exc}")
                return match.group(0)
            bindings.append({"kind": "metric", "id": mid, "placeholder": raw_expr, "rendered": rendered})
            return rendered

        if kind == "ent" and len(parts) >= 3:
            eid = parts[1]
            attr = ".".join(parts[2:])
            ent = entities.get(eid)
            if not isinstance(ent, dict):
                errors.append(f"Undefined entity placeholder: {{{{ {raw_expr} }}}}")
                return match.group(0)
            attrs = ent.get("attrs") if isinstance(ent.get("attrs"), dict) else {}
            if attr in attrs:
                val = attrs[attr]
            elif attr in ent:
                val = ent[attr]
            elif attr == "name" and "canonical_name" in ent:
                val = ent["canonical_name"]
            elif attr == "canonical_name" and "name" in ent:
                val = ent["name"]
            else:
                errors.append(f"Undefined entity attribute {attr!r} on entity {eid!r}: {{{{ {raw_expr} }}}}")
                return match.group(0)
            rendered = str(val)
            bindings.append({"kind": "entity", "id": f"{eid}.{attr}", "placeholder": raw_expr, "rendered": rendered})
            return rendered

        if kind == "table" and len(parts) >= 2:
            tid = ".".join(parts[1:])
            if tid not in tables:
                errors.append(f"Undefined table placeholder: {{{{ {raw_expr} }}}}")
                return match.group(0)
            try:
                cols, rows = load_table_spec(tables[tid], workspace)
                rendered = render_markdown_table(cols, rows)
            except Exception as exc:
                errors.append(f"Table compile error for {{{{ {raw_expr} }}}}: {exc}")
                return match.group(0)
            bindings.append({"kind": "table", "id": tid, "placeholder": raw_expr, "rows": len(rows)})
            return rendered

        if kind == "chart" and len(parts) >= 2:
            cid = ".".join(parts[1:])
            if cid not in charts_map:
                errors.append(f"Undefined chart placeholder: {{{{ {raw_expr} }}}}")
                return match.group(0)
            title = charts_map[cid].get("title", cid)
            bindings.append({"kind": "chart", "id": cid, "placeholder": raw_expr})
            return f"<!-- CHART:{cid} -->\n> *[Chart: {title}]*"

        errors.append(f"Unsupported placeholder syntax: {{{{ {raw_expr} }}}}")
        return match.group(0)

    compiled = _PLACEHOLDER_RE.sub(_replace, template_text)
    return compiled, bindings, errors


# ---------------------------------------------------------------------------
# 5. Single-File Offline IBCS HTML Compiler (Zero External Dependencies)
# ---------------------------------------------------------------------------


def _render_inline_md(text: str) -> str:
    escaped = html.escape(text)
    # Inline code
    escaped = re.sub(r"`([^`]+)`", r"<code>\1</code>", escaped)
    # Bold
    escaped = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", escaped)
    # Italic
    escaped = re.sub(r"(?<!\*)\*([^*]+)\*(?!\*)", r"<em>\1</em>", escaped)
    # Markdown links [label](url)
    escaped = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r'<a href="\2">\1</a>', escaped)
    return escaped


def markdown_to_offline_html(
    md_text: str,
    charts_map: dict[str, dict[str, Any]],
    title: str = "Quantitative Research Report",
) -> str:
    """Convert compiled Markdown + chart markers into a single-file offline IBCS HTML5 document."""
    lines = md_text.splitlines()
    body_parts: list[str] = []
    placed_charts: set[str] = set()

    i = 0
    n = len(lines)
    while i < n:
        line = lines[i]
        stripped = line.strip()

        # Chart marker
        cm = _CHART_MARKER_RE.match(stripped)
        if cm:
            cid = cm.group(1)
            if cid in charts_map:
                body_parts.append(f'<figure class="chart-block">{render_svg_chart(charts_map[cid])}</figure>')
                placed_charts.add(cid)
            # Skip immediately following fallback markdown quote `> *[Chart: ...]*`
            if i + 1 < n and lines[i + 1].strip().startswith("> *[Chart:"):
                i += 2
            else:
                i += 1
            continue

        # Blank line
        if not stripped:
            i += 1
            continue

        # Multi-line or single-line HTML comment (excluding CHART markers already handled above)
        if stripped.startswith("<!--"):
            while i < n and "-->" not in lines[i]:
                i += 1
            i += 1
            continue

        # Fenced code block
        if stripped.startswith("```"):
            code_lines: list[str] = []
            i += 1
            while i < n and not lines[i].strip().startswith("```"):
                code_lines.append(lines[i])
                i += 1
            i += 1
            body_parts.append(f"<pre><code>{html.escape(chr(10).join(code_lines))}</code></pre>")
            continue

        # Horizontal rule
        if stripped in ("---", "***", "___"):
            body_parts.append("<hr/>")
            i += 1
            continue

        # Headings
        hm = re.match(r"^(#{1,4})\s+(.*)$", stripped)
        if hm:
            lvl = len(hm.group(1))
            body_parts.append(f"<h{lvl}>{_render_inline_md(hm.group(2))}</h{lvl}>")
            i += 1
            continue

        # GFM Table
        if stripped.startswith("|") and stripped.endswith("|") and i + 1 < n and re.match(
            r"^\|\s*:?-{2,}:?\s*(?:\|\s*:?-{2,}:?\s*)+\|$", lines[i + 1].strip()
        ):
            header_cells = [c.strip() for c in stripped.strip("|").split("|")]
            align_cells = [c.strip() for c in lines[i + 1].strip().strip("|").split("|")]
            aligns = [
                "right" if (a.endswith(":") and not a.startswith(":")) else ("center" if (a.startswith(":") and a.endswith(":")) else "left")
                for a in align_cells
            ]
            t_html = ['<div class="table-wrap"><table><thead><tr>']
            for ci, hc in enumerate(header_cells):
                al = aligns[ci] if ci < len(aligns) else "left"
                t_html.append(f'<th style="text-align:{al};">{_render_inline_md(hc)}</th>')
            t_html.append("</tr></thead><tbody>")
            i += 2
            while i < n and lines[i].strip().startswith("|") and lines[i].strip().endswith("|"):
                cells = [c.strip() for c in lines[i].strip().strip("|").split("|")]
                t_html.append("<tr>")
                for ci, cell in enumerate(cells):
                    al = aligns[ci] if ci < len(aligns) else "left"
                    cls = ' class="num"' if al == "right" else ""
                    t_html.append(f'<td{cls} style="text-align:{al};">{_render_inline_md(cell)}</td>')
                t_html.append("</tr>")
                i += 1
            t_html.append("</tbody></table></div>")
            body_parts.append("".join(t_html))
            continue

        # Blockquote / Callout
        if stripped.startswith(">"):
            q_lines: list[str] = []
            while i < n and lines[i].strip().startswith(">"):
                q_lines.append(lines[i].strip()[1:].lstrip())
                i += 1
            callout_cls = "callout-note"
            callout_title = ""
            if q_lines:
                am = re.match(r"^\[!(NOTE|TIP|IMPORTANT|WARNING|CAUTION)\]\s*(.*)$", q_lines[0], re.IGNORECASE)
                if am:
                    kind = am.group(1).upper()
                    callout_cls = f"callout-{kind.lower()}"
                    callout_title = kind
                    q_lines[0] = am.group(2)
            inner = "<br/>".join(_render_inline_md(ql) for ql in q_lines if ql)
            hdr = f'<div class="callout-title">{callout_title}</div>' if callout_title else ""
            body_parts.append(f'<blockquote class="callout {callout_cls}">{hdr}<div>{inner}</div></blockquote>')
            continue

        # Unordered list
        if re.match(r"^[-*+]\s+", stripped):
            items: list[str] = []
            while i < n and re.match(r"^\s*[-*+]\s+", lines[i]):
                items.append(re.sub(r"^\s*[-*+]\s+", "", lines[i]).strip())
                i += 1
            body_parts.append("<ul>" + "".join(f"<li>{_render_inline_md(it)}</li>" for it in items) + "</ul>")
            continue

        # Ordered list
        if re.match(r"^\d+\.\s+", stripped):
            items = []
            while i < n and re.match(r"^\s*\d+\.\s+", lines[i]):
                items.append(re.sub(r"^\s*\d+\.\s+", "", lines[i]).strip())
                i += 1
            body_parts.append("<ol>" + "".join(f"<li>{_render_inline_md(it)}</li>" for it in items) + "</ol>")
            continue

        # Paragraph
        para_lines = [stripped]
        i += 1
        while (
            i < n
            and lines[i].strip()
            and not lines[i].strip().startswith(("#", "|", ">", "```", "---", "<!-- CHART:"))
            and not re.match(r"^(?:[-*+]|\d+\.)\s+", lines[i].strip())
        ):
            para_lines.append(lines[i].strip())
            i += 1
        body_parts.append(f"<p>{_render_inline_md(' '.join(para_lines))}</p>")

    # Append any charts provided via --charts-json not explicitly placed via {{ chart.<id> }}
    unplaced = [cid for cid in charts_map if cid not in placed_charts]
    if unplaced:
        body_parts.append("<h2>Charts Appendix</h2>")
        for cid in unplaced:
            body_parts.append(f'<figure class="chart-block">{render_svg_chart(charts_map[cid])}</figure>')

    css = f"""
    :root {{
      --ink: #0F172A; --muted: #475569; --subtle: #64748B; --line: #CBD5E1;
      --bg: #F8FAFC; --card: #FFFFFF; --accent: #0F766E; --danger: #B91C1C; --warn: #B45309;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0; padding: 32px 16px; background: var(--bg); color: var(--ink);
      font-family: {CROSS_OS_FONT_STACK}; font-size: 15px; line-height: 1.72;
      -webkit-font-smoothing: antialiased;
    }}
    main {{
      max-width: 960px; margin: 0 auto; background: var(--card);
      padding: 44px 52px; border: 1px solid #E2E8F0; border-radius: 8px;
      box-shadow: 0 1px 3px rgba(15,23,42,0.05);
    }}
    h1 {{ font-size: 26px; margin: 0 0 16px; padding-bottom: 12px; border-bottom: 2.5px solid var(--ink); letter-spacing: -0.01em; }}
    h2 {{ font-size: 19px; margin: 30px 0 12px; padding-bottom: 6px; border-bottom: 1px solid var(--line); color: var(--ink); }}
    h3 {{ font-size: 16px; margin: 22px 0 8px; color: #1E293B; }}
    h4 {{ font-size: 14.5px; margin: 16px 0 6px; color: var(--muted); }}
    p {{ margin: 10px 0; }}
    ul, ol {{ margin: 8px 0 12px; padding-left: 24px; }}
    li {{ margin: 4px 0; }}
    code {{ background: #F1F5F9; padding: 1px 5px; border-radius: 3px; font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; font-size: 0.9em; }}
    pre {{ background: #0F172A; color: #E2E8F0; padding: 14px 16px; border-radius: 6px; overflow-x: auto; font-size: 13px; }}
    pre code {{ background: transparent; padding: 0; color: inherit; }}
    hr {{ border: 0; border-top: 1px solid var(--line); margin: 24px 0; }}
    .table-wrap {{ overflow-x: auto; margin: 16px 0; }}
    table {{ width: 100%; border-collapse: collapse; font-size: 13.5px; font-variant-numeric: tabular-nums; }}
    thead th {{ border-top: 2px solid var(--ink); border-bottom: 1.5px solid var(--ink); padding: 8px 10px; font-weight: 700; background: #F8FAFC; }}
    tbody td {{ border-bottom: 1px solid #E2E8F0; padding: 7px 10px; }}
    tbody tr:last-child td {{ border-bottom: 1.5px solid var(--ink); }}
    td.num {{ font-variant-numeric: tabular-nums; font-weight: 500; }}
    blockquote.callout {{
      margin: 16px 0; padding: 12px 16px; border-left: 4px solid var(--accent);
      background: #F0FDFA; border-radius: 0 4px 4px 0; color: #134E4A;
    }}
    blockquote.callout-warning, blockquote.callout-caution {{ border-left-color: var(--danger); background: #FEF2F2; color: #7F1D1D; }}
    blockquote.callout-important {{ border-left-color: #1D4ED8; background: #EFF6FF; color: #1E3A8A; }}
    .callout-title {{ font-weight: 700; font-size: 12px; letter-spacing: 0.06em; margin-bottom: 4px; }}
    figure.chart-block {{ margin: 18px 0; padding: 0; }}
    footer {{ margin-top: 36px; padding-top: 12px; border-top: 1px solid #E2E8F0; font-size: 12px; color: var(--subtle); }}
    @media print {{
      body {{ background: #FFFFFF; padding: 0; }}
      main {{ border: none; box-shadow: none; padding: 0; max-width: none; }}
    }}
    """

    return (
        "<!DOCTYPE html>\n"
        '<html lang="zh-CN">\n'
        "<head>\n"
        '<meta charset="utf-8"/>\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1"/>\n'
        f"<title>{html.escape(title)}</title>\n"
        f"<style>{css}</style>\n"
        "</head>\n"
        "<body>\n"
        "<main>\n"
        + "\n".join(body_parts)
        + f"\n<footer>Compiled deterministically by quant-research-pack (L0 stdlib, offline SVG) · {common.utc_now_iso()}</footer>\n"
        "</main>\n"
        "</body>\n"
        "</html>\n"
    )


# ---------------------------------------------------------------------------
# CLI Entry Point
# ---------------------------------------------------------------------------


def compile_report(
    workspace: Path,
    template_path: Path,
    factsheet_path: Path,
    out_md: Path,
    out_html: Path,
    charts_json: Path | None = None,
) -> tuple[dict[str, Any], int]:
    ws = workspace.resolve()
    template_text = template_path.read_text(encoding="utf-8-sig")
    factsheet = common.load_structured_file(factsheet_path)
    if not isinstance(factsheet, dict):
        raise ValueError(f"Factsheet must be a JSON/YAML object: {factsheet_path}")

    charts_map = _load_charts_map(factsheet, charts_json)
    compiled_md, bindings, errors = compile_markdown(template_text, factsheet, ws, charts_map)

    if errors:
        return (
            {
                "ok": False,
                "code": "UNRESOLVED_PLACEHOLDER_ERROR",
                "error_count": len(errors),
                "errors": errors,
            },
            1,
        )

    out_md.parent.mkdir(parents=True, exist_ok=True)
    out_md.write_text(compiled_md, encoding="utf-8")

    # Derive title from first H1 or study_id
    h1_match = re.search(r"^#\s+(.+)$", compiled_md, re.MULTILINE)
    doc_title = h1_match.group(1).strip() if h1_match else str(factsheet.get("study_id", "Quantitative Research Report"))

    html_doc = markdown_to_offline_html(compiled_md, charts_map, title=doc_title)
    out_html.parent.mkdir(parents=True, exist_ok=True)
    out_html.write_text(html_doc, encoding="utf-8")

    # Register compiled artifacts in state.json if initialized
    state_path = common.control_dir(ws) / "state.json"
    if state_path.exists():
        state = common.load_state(ws)
        now = common.utc_now_iso()
        for key, p in (("report_md", out_md.resolve()), ("report_html", out_html.resolve())):
            try:
                rel = str(p.relative_to(ws))
            except ValueError:
                rel = str(p)
            state.setdefault("artifacts", {})[key] = {
                "path": rel,
                "sha256": common.sha256_file(p),
                "status": "FRESH",
                "compiled_at": now,
            }
        common.save_state(ws, state)

    return (
        {
            "ok": True,
            "workspace": str(ws),
            "template": str(template_path),
            "factsheet": str(factsheet_path),
            "out_md": str(out_md),
            "out_html": str(out_html),
            "bindings_count": len(bindings),
            "charts_rendered": len(charts_map),
            "md_sha256": common.sha256_file(out_md),
            "html_sha256": common.sha256_file(out_html),
        },
        0,
    )


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Deterministic Report Compiler & L0 Offline IBCS HTML/SVG Builder."
    )
    p.add_argument("--workspace", required=True, help="Workspace directory")
    p.add_argument("--template", required=True, help="Report Markdown template (*.tpl.md)")
    p.add_argument("--factsheet", required=True, help="Authoritative factsheet.json path")
    p.add_argument("--out-md", required=True, help="Output compiled Markdown report path")
    p.add_argument("--out-html", required=True, help="Output single-file offline HTML report path")
    p.add_argument("--charts-json", default=None, help="Optional JSON/YAML chart specs for pure-Python inline SVG")
    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        res, code = compile_report(
            workspace=Path(args.workspace),
            template_path=Path(args.template),
            factsheet_path=Path(args.factsheet),
            out_md=Path(args.out_md),
            out_html=Path(args.out_html),
            charts_json=Path(args.charts_json) if args.charts_json else None,
        )
    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False, indent=2), file=sys.stderr)
        return 1

    print(json.dumps(res, ensure_ascii=False, indent=2))
    return code


if __name__ == "__main__":
    sys.exit(main())
