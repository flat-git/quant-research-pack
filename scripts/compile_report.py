#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Deterministic Report Compiler & L0 Inline-SVG HTML Builder (compile_report.py) — Pure Python Stdlib.

Features:
  - Compiles `{{ metric.<id> }}` (with optional `:fmt`), `{{ ent.<id>.<attr> }}`,
    `{{ table.<id> }}` (straight from ground-truth tables), and `{{ chart.<id> }}`.
  - Exact Decimal formatting via `Decimal.quantize(..., rounding=ROUND_HALF_UP)` (zero float rounding drift).
  - Fails immediately with `exit 1` if ANY placeholder is undefined or malformed.
  - Built-in pure-Python IBCS-styled SVG chart generator (`bar`, `hbar`, `line`, `bridge`)
    with clean 1/2/5 x 10^k Y-axis ticks and consistent bar-top formatting.
  - Emits zero-external-dependency single-file offline `report.html` with cross-OS CJK font stack.
"""
from __future__ import annotations

import argparse
import html
import json
import math
import re
import sys
from decimal import Decimal, ROUND_HALF_UP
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
# 1. Exact Decimal Value & Metric Formatting (ROUND_HALF_UP)
# ---------------------------------------------------------------------------


def _quantize_half_up(d: Decimal, decimals: int) -> Decimal:
    quantum = Decimal("1") if decimals == 0 else Decimal("1." + ("0" * decimals))
    q = d.quantize(quantum, rounding=ROUND_HALF_UP)
    if q == 0:
        q = Decimal("0").quantize(quantum)
    return q


def format_metric_value(metric_entry: Any, fmt_override: str | None = None) -> str:
    """Deterministically format a metric entry from factsheet['metrics'] using Decimal ROUND_HALF_UP."""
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
    fmt_clean = str(fmt).strip().lower()

    if fmt_clean == "int":
        return f"{int(_quantize_half_up(d, 0)):,}"
    if fmt_clean == "int_plain":
        return f"{int(_quantize_half_up(d, 0))}"
    if fmt_clean in ("f0", "f1", "f2", "f3", "f4"):
        dec = int(fmt_clean[1])
        q = _quantize_half_up(d, dec)
        return f"{q:,.{dec}f}"
    if fmt_clean in ("plain0", "plain1", "plain2", "plain3", "plain4"):
        dec = int(fmt_clean[5])
        q = _quantize_half_up(d, dec)
        return f"{q:.{dec}f}"
    if fmt_clean in ("sign_f0", "sign_f1", "sign_f2"):
        dec = int(fmt_clean[-1])
        q = _quantize_half_up(d, dec)
        return f"{q:+,.{dec}f}"
    if fmt_clean in ("pct0", "pct1", "pct2", "pct3"):
        dec = int(fmt_clean[3])
        pct_d = d if scale == "pct" else d * Decimal("100")
        q = _quantize_half_up(pct_d, dec)
        return f"{q:.{dec}f}%"
    if fmt_clean in ("pct_raw0", "pct_raw1", "pct_raw2"):
        dec = int(fmt_clean[-1])
        q = _quantize_half_up(d, dec)
        return f"{q:.{dec}f}%"
    if fmt_clean in ("sign_pct0", "sign_pct1", "sign_pct2"):
        dec = int(fmt_clean[-1])
        pct_d = d if scale == "pct" else d * Decimal("100")
        q = _quantize_half_up(pct_d, dec)
        return f"{q:+.{dec}f}%"
    if fmt_clean == "cny":
        q = _quantize_half_up(d, 2)
        return f"¥{q:,.2f}"
    if fmt_clean == "cny_int":
        return f"¥{int(_quantize_half_up(d, 0)):,}"
    if fmt_clean == "cny_wan":
        q = _quantize_half_up(d / Decimal("10000"), 2)
        return f"{q:,.2f}万元"
    if fmt_clean == "usd":
        q = _quantize_half_up(d, 2)
        return f"${q:,.2f}"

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
# 3. Pure-Python IBCS Inline SVG Chart Generator (1/2/5 x 10^k Nice Ticks)
# ---------------------------------------------------------------------------


def _svg_escape(text: Any) -> str:
    return html.escape(str(text), quote=True)


def _nice_axis_ticks(v_min: float, v_max: float, target_ticks: int = 5) -> tuple[float, float, list[float], int]:
    """Compute clean 1/2/5 * 10^k axis bounds, tick positions, and consistent decimal precision."""
    if v_max == v_min:
        if v_max == 0:
            v_min, v_max = 0.0, 1.0
        elif v_max > 0:
            v_min = 0.0
        else:
            v_max = 0.0
    raw_span = abs(v_max - v_min) or 1.0
    raw_step = raw_span / max(target_ticks - 1, 1)
    mag = 10.0 ** math.floor(math.log10(raw_step))
    norm = raw_step / mag
    if norm <= 1.0:
        nice_mult = 1.0
    elif norm <= 2.0:
        nice_mult = 2.0
    elif norm <= 5.0:
        nice_mult = 5.0
    else:
        nice_mult = 10.0
    step = nice_mult * mag

    axis_min = math.floor(v_min / step) * step
    axis_max = math.ceil(v_max / step) * step
    if v_min >= 0.0:
        axis_min = max(0.0, axis_min)
    if v_max <= 0.0:
        axis_max = min(0.0, axis_max)
    # Ensure breathing room above max bar / below min bar for value labels
    if v_max > 0 and (axis_max - v_max) < step * 0.25:
        axis_max += step
    if v_min < 0 and (v_min - axis_min) < step * 0.25:
        axis_min -= step

    ticks: list[float] = []
    cur = axis_min
    guard = 0
    while cur <= axis_max + step * 1e-6 and guard < 20:
        ticks.append(0.0 if abs(cur) < 1e-12 else round(cur, 10))
        cur += step
        guard += 1

    if step >= 1.0:
        dec = 0
    else:
        dec = max(1, min(3, -int(math.floor(math.log10(step)))))
    return axis_min, axis_max, ticks, dec


def _series_decimal_precision(values: list[float]) -> int:
    """Choose a single consistent decimal precision for all bar/point data labels in a chart."""
    if not values:
        return 0
    if all(abs(v - round(v)) < 1e-6 for v in values):
        return 0
    if all(abs(v * 10 - round(v * 10)) < 1e-5 for v in values):
        return 1
    return 2


def _fmt_chart_num(val: float, dec: int | None = None) -> str:
    if abs(val) >= 1_000_000:
        q = _quantize_half_up(Decimal(str(val)) / Decimal("1000000"), 2)
        return f"{q:.2f}M"
    if dec is not None:
        q = _quantize_half_up(Decimal(str(val)), dec)
        return f"{q:,.{dec}f}"
    if abs(val - round(val)) < 1e-6:
        return f"{int(_quantize_half_up(Decimal(str(val)), 0)):,}"
    q = _quantize_half_up(Decimal(str(val)), 2)
    return f"{q:,.2f}"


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
    unit_clean = unit.strip()
    subtitle_clean = subtitle.strip()
    if unit_clean and (
        "单位" in subtitle_clean
        or f"({unit_clean})" in subtitle_clean
        or f"（{unit_clean}）" in subtitle_clean
    ):
        sub_line = subtitle_clean
    else:
        sub_line = " · ".join(x for x in (subtitle_clean, f"单位: {unit_clean}" if unit_clean else "") if x)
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
    ml, mr, mt, mb = 64, 28, 72, 64
    pw, ph = width - ml - mr, height - mt - mb

    v_min = min(0.0, min(values))
    v_max = max(0.0, max(values))
    axis_min, axis_max, ticks, tick_dec = _nice_axis_ticks(v_min, v_max, target_ticks=5)
    val_dec = _series_decimal_precision(values)
    total_span = (axis_max - axis_min) or 1.0

    def y_of(v: float) -> float:
        return mt + (axis_max - v) / total_span * ph

    y0 = y_of(0.0)
    for tv in ticks:
        ty = y_of(tv)
        parts.append(f'<line x1="{ml}" y1="{ty:.1f}" x2="{width - mr}" y2="{ty:.1f}" stroke="#F1F5F9" stroke-width="1"/>')
        parts.append(
            f'<text x="{ml - 8}" y="{ty + 4:.1f}" text-anchor="end" font-size="10.5" fill="#64748B">{_svg_escape(_fmt_chart_num(tv, tick_dec))}</text>'
        )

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
            f'<text x="{cx:.1f}" y="{lbl_y:.1f}" text-anchor="middle" font-size="11" font-weight="600" fill="#1E293B">{_svg_escape(_fmt_chart_num(val, val_dec))}</text>'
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
    axis_min, axis_max, _, _ = _nice_axis_ticks(v_min, v_max, target_ticks=4)
    val_dec = _series_decimal_precision(values)
    span = (axis_max - axis_min) or 1.0

    def x_of(v: float) -> float:
        return ml + (v - axis_min) / span * pw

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
            f'<text x="{lbl_x:.1f}" y="{cy + 4:.1f}" text-anchor="{anchor}" font-size="11" font-weight="600" fill="#1E293B">{_svg_escape(_fmt_chart_num(val, val_dec))}</text>'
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
    ml, mr, mt, mb = 64, 92, 72, 56
    pw, ph = width - ml - mr, height - mt - mb

    axis_min, axis_max, ticks, tick_dec = _nice_axis_ticks(min(all_vals), max(all_vals), target_ticks=5)
    val_dec = _series_decimal_precision(all_vals)
    span = (axis_max - axis_min) or 1.0

    def x_of(i: int) -> float:
        return ml + (pw * i / max(len(labels) - 1, 1))

    def y_of(v: float) -> float:
        return mt + (axis_max - v) / span * ph

    for tv in ticks:
        ty = y_of(tv)
        parts.append(f'<line x1="{ml}" y1="{ty:.1f}" x2="{width - mr}" y2="{ty:.1f}" stroke="#F1F5F9" stroke-width="1"/>')
        parts.append(
            f'<text x="{ml - 8}" y="{ty + 4:.1f}" text-anchor="end" font-size="10.5" fill="#64748B">{_svg_escape(_fmt_chart_num(tv, tick_dec))}</text>'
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
        for px, py, _ in pts:
            parts.append(f'<circle cx="{px:.1f}" cy="{py:.1f}" r="3.6" fill="{color}" stroke="#FFFFFF" stroke-width="1.2"/>')
        last_x, last_y, last_v = pts[-1]
        sname = str(s.get("name", ""))
        parts.append(
            f'<text x="{last_x + 8:.1f}" y="{last_y + 4:.1f}" font-size="10.5" font-weight="600" fill="{color}">'
            f'{_svg_escape(sname + " " if sname else "")}{_svg_escape(_fmt_chart_num(last_v, val_dec))}</text>'
        )

    parts.append("</svg>")
    return "\n".join(parts)


def _svg_bridge(spec: dict[str, Any], title: str, subtitle: str, unit: str, width: int, height: int) -> str:
    steps = spec.get("steps") or []
    if not steps:
        return f'<div class="chart-empty">Chart `{_svg_escape(title)}`: empty bridge steps</div>'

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
    axis_min, axis_max, ticks, tick_dec = _nice_axis_ticks(min(all_y), max(all_y), target_ticks=5)
    val_dec = _series_decimal_precision([b["value"] for b in bars])
    total_span = (axis_max - axis_min) or 1.0

    parts = _svg_header(width, height, title, subtitle, unit)
    ml, mr, mt, mb = 64, 28, 72, 68
    pw, ph = width - ml - mr, height - mt - mb

    def y_of(v: float) -> float:
        return mt + (axis_max - v) / total_span * ph

    for tv in ticks:
        ty = y_of(tv)
        parts.append(f'<line x1="{ml}" y1="{ty:.1f}" x2="{width - mr}" y2="{ty:.1f}" stroke="#F1F5F9" stroke-width="1"/>')
        parts.append(
            f'<text x="{ml - 8}" y="{ty + 4:.1f}" text-anchor="end" font-size="10.5" fill="#64748B">{_svg_escape(_fmt_chart_num(tv, tick_dec))}</text>'
        )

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
        if i + 1 < n:
            next_bx = ml + slot * (i + 1.5) - bw / 2.0
            conn_y = y_of(b["y1"])
            parts.append(
                f'<line x1="{bx + bw:.1f}" y1="{conn_y:.1f}" x2="{next_bx:.1f}" y2="{conn_y:.1f}" '
                f'stroke="#94A3B8" stroke-width="1" stroke-dasharray="3,3"/>'
            )
        formatted_v = _fmt_chart_num(b["value"], val_dec)
        val_txt = formatted_v if b["kind"] == "total" else (f"+{formatted_v}" if b["value"] >= 0 else formatted_v)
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
    escaped = re.sub(r"`([^`]+)`", r"<code>\1</code>", escaped)
    escaped = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", escaped)
    escaped = re.sub(r"(?<!\*)\*([^*]+)\*(?!\*)", r"<em>\1</em>", escaped)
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

        cm = _CHART_MARKER_RE.match(stripped)
        if cm:
            cid = cm.group(1)
            if cid in charts_map:
                body_parts.append(f'<figure class="chart-block">{render_svg_chart(charts_map[cid])}</figure>')
                placed_charts.add(cid)
            if i + 1 < n and lines[i + 1].strip().startswith("> *[Chart:"):
                i += 2
            else:
                i += 1
            continue

        if not stripped:
            i += 1
            continue

        if stripped.startswith("<!--"):
            while i < n and "-->" not in lines[i]:
                i += 1
            i += 1
            continue

        if stripped.startswith("```"):
            code_lines: list[str] = []
            i += 1
            while i < n and not lines[i].strip().startswith("```"):
                code_lines.append(lines[i])
                i += 1
            i += 1
            body_parts.append(f"<pre><code>{html.escape(chr(10).join(code_lines))}</code></pre>")
            continue

        if stripped in ("---", "***", "___"):
            body_parts.append("<hr/>")
            i += 1
            continue

        hm = re.match(r"^(#{1,4})\s+(.*)$", stripped)
        if hm:
            lvl = len(hm.group(1))
            body_parts.append(f"<h{lvl}>{_render_inline_md(hm.group(2))}</h{lvl}>")
            i += 1
            continue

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

        if re.match(r"^[-*+]\s+", stripped):
            items: list[str] = []
            while i < n and re.match(r"^\s*[-*+]\s+", lines[i]):
                items.append(re.sub(r"^\s*[-*+]\s+", "", lines[i]).strip())
                i += 1
            body_parts.append("<ul>" + "".join(f"<li>{_render_inline_md(it)}</li>" for it in items) + "</ul>")
            continue

        if re.match(r"^\d+\.\s+", stripped):
            items = []
            while i < n and re.match(r"^\s*\d+\.\s+", lines[i]):
                items.append(re.sub(r"^\s*\d+\.\s+", "", lines[i]).strip())
                i += 1
            body_parts.append("<ol>" + "".join(f"<li>{_render_inline_md(it)}</li>" for it in items) + "</ol>")
            continue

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
            common.format_error_payload(
                f"Failed to compile report template ({len(errors)} placeholder error(s)).",
                next_step="Define all missing metrics/entities/tables/charts in factsheet.json or remove unused placeholders from the template.",
                code="UNRESOLVED_PLACEHOLDER_ERROR",
                error_count=len(errors),
                errors=errors,
            ),
            1,
        )

    out_md.parent.mkdir(parents=True, exist_ok=True)
    out_md.write_text(compiled_md, encoding="utf-8")

    h1_match = re.search(r"^#\s+(.+)$", compiled_md, re.MULTILINE)
    doc_title = h1_match.group(1).strip() if h1_match else str(factsheet.get("study_id", "Quantitative Research Report"))

    html_doc = markdown_to_offline_html(compiled_md, charts_map, title=doc_title)
    out_html.parent.mkdir(parents=True, exist_ok=True)
    out_html.write_text(html_doc, encoding="utf-8")

    state_path = common.control_dir(ws) / "state.json"
    if state_path.exists():
        state = common.load_state(ws)
        now = common.utc_now_iso()
        for key, p in (
            ("report_md", out_md.resolve()),
            ("report_html", out_html.resolve()),
            ("factsheet", factsheet_path.resolve()),
        ):
            rel = common.rel_path_or_str(p, ws)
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
            "template": common.rel_path_or_str(template_path, ws),
            "factsheet": common.rel_path_or_str(factsheet_path, ws),
            "out_md": common.rel_path_or_str(out_md, ws),
            "out_html": common.rel_path_or_str(out_html, ws),
            "bindings_count": len(bindings),
            "charts_rendered": len(charts_map),
            "md_sha256": common.sha256_file(out_md),
            "html_sha256": common.sha256_file(out_html),
            "next_step": f"Run verify_factsheet_v2.py --workspace {ws} --report {out_md} --factsheet {factsheet_path} --template {template_path}.",
        },
        0,
    )


def render_summary(res: dict[str, Any]) -> str:
    if res.get("ok"):
        return (
            f"[COMPILE OK] bindings={res['bindings_count']} charts={res['charts_rendered']} "
            f"md={res['out_md']} html={res['out_html']}\n"
            f"  next_step: {res.get('next_step', '')}"
        )
    lines = [f"[COMPILE FAIL] {res.get('code')}: {res.get('error')}"]
    for e in (res.get("errors") or [])[:8]:
        lines.append(f"  - {e}")
    if res.get("next_step"):
        lines.append(f"  next_step: {res['next_step']}")
    return "\n".join(lines)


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
    p.add_argument("--summary", action="store_true", help="Print concise summary instead of full JSON")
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
        err = common.format_error_payload(
            str(exc),
            next_step="Verify --template, --factsheet, and --charts-json paths and syntax.",
        )
        print(json.dumps(err, ensure_ascii=False, indent=2), file=sys.stderr)
        return 1

    if args.summary:
        print(render_summary(res))
    else:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    return code


if __name__ == "__main__":
    sys.exit(main())
