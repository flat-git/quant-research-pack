#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
L0 Pure Python 3.9+ Standard Library Foundation (common.py).

Zero hard third-party dependencies. Provides:
  - Cryptographic hashing (sha256_file, sha256_bytes, sha256_json) & UTC ISO timestamps
  - Pure-stdlib YAML reader/writer (JSON-fast-path + indented YAML parser; optional PyYAML accelerator)
  - Compact/Standard workspace & SQLite helpers (connect_ws_db, load_rows for CSV & sqlite://table)
  - Qty(Decimal, dim) dimensional value object with UnitMismatchError guard
  - OpenRefine Fingerprint / N-Gram Fingerprint entity clustering
  - asof_join_bisect (zero-lookahead point-in-time join via bisect_right)
  - Weakest-link evidence grading (S/A/B/C/D/Z & E0-E6)
  - Rubber-stamp approval rejection helper
"""
from __future__ import annotations

import bisect
import csv
import datetime as dt
import difflib
import hashlib
import io
import json
import math
import re
import sqlite3
import unicodedata
from collections import defaultdict
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Iterable, Sequence

# ---------------------------------------------------------------------------
# 1. Hashing & Timestamps
# ---------------------------------------------------------------------------


def sha256_bytes(data: bytes) -> str:
    """Return hex SHA-256 digest of raw bytes."""
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path | str, chunk_size: int = 1024 * 1024) -> str:
    """Stream-hash a file in chunks so large files do not exhaust memory."""
    p = Path(path)
    h = hashlib.sha256()
    with p.open("rb") as fh:
        while True:
            chunk = fh.read(chunk_size)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def sha256_json(obj: Any) -> str:
    """Canonical SHA-256 of any JSON-serializable object."""
    payload = json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"), default=str)
    return sha256_bytes(payload.encode("utf-8"))


def utc_now_iso() -> str:
    """Return current UTC time in strict ISO-8601 format (YYYY-MM-DDTHH:MM:SSZ)."""
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# ---------------------------------------------------------------------------
# 2. Evidence Grading & Anti-Rubber-Stamp Helpers
# ---------------------------------------------------------------------------

EVIDENCE_GRADES: tuple[str, ...] = ("S", "A", "B", "C", "D", "Z")

EVIDENCE_RANK: dict[str, int] = {
    "S": 5,  # Statutory/audited filing or official regulator direct record
    "A": 4,  # Official company primary report / unadjusted primary disclosure
    "B": 3,  # Reputable third-party / cross-verified secondary disclosure
    "C": 2,  # Proxy metric, partial scope, or indirect inference with documented assumptions
    "D": 1,  # Single unverified claim, media report, or anecdotal signal
    "Z": 0,  # No valid evidence / unknown / unsubstantiated
}

OPERATING_LEVEL_RANK: dict[str, int] = {
    "E0": 0,
    "E1": 1,
    "E2": 2,
    "E3": 3,
    "E4": 4,
    "E5": 5,
    "E6": 6,
}

OPERATING_LEVEL_MIN_EVIDENCE: dict[str, str] = {
    "E0": "D",
    "E1": "C",
    "E2": "C",
    "E3": "B",
    "E4": "A",
    "E5": "A",
    "E6": "S",
}

CONCLUSION_STATUSES: tuple[str, ...] = ("holds", "conditional", "not_holds", "undetermined")


def weakest_grade(grades: Iterable[str]) -> str:
    """Compute weakest evidence grade across inputs (weakest-link rule). Empty -> 'Z'."""
    normalized = [str(g).strip().upper() for g in grades if str(g).strip()]
    if not normalized:
        return "Z"
    for g in normalized:
        if g not in EVIDENCE_RANK:
            raise ValueError(f"Invalid evidence grade: {g!r}. Expected one of {EVIDENCE_GRADES}")
    return min(normalized, key=lambda g: EVIDENCE_RANK[g])


def allowed_conclusions_for_grade(grade: str) -> tuple[str, ...]:
    """Return allowed conclusion statuses given the weakest supporting evidence grade."""
    g = str(grade).strip().upper()
    if g not in EVIDENCE_RANK:
        raise ValueError(f"Invalid evidence grade: {grade!r}")
    rank = EVIDENCE_RANK[g]
    if rank >= EVIDENCE_RANK["B"]:
        return ("holds", "conditional", "not_holds", "undetermined")
    if rank >= EVIDENCE_RANK["C"]:
        return ("conditional", "not_holds", "undetermined")
    return ("undetermined", "not_holds")


def can_claim_holds(grade: str) -> bool:
    """Only evidence grade >= B ('S', 'A', 'B') may support conclusion_status='holds'."""
    g = str(grade).strip().upper()
    if g not in EVIDENCE_RANK:
        raise ValueError(f"Invalid evidence grade: {grade!r}")
    return EVIDENCE_RANK[g] >= EVIDENCE_RANK["B"]


RUBBER_STAMP_PHRASES: frozenset[str] = frozenset(
    {
        "继续",
        "好的",
        "好",
        "好吧",
        "是",
        "是的",
        "可以",
        "行",
        "行吧",
        "收到",
        "没问题",
        "同意",
        "批准",
        "通过",
        "确认",
        "就这样",
        "开始",
        "开始吧",
        "继续吧",
        "ok",
        "okay",
        "yes",
        "y",
        "yep",
        "yeah",
        "sure",
        "continue",
        "go",
        "go ahead",
        "proceed",
        "lgtm",
        "approve",
        "approved",
        "pass",
        "fine",
        "looks good",
        "sounds good",
        "confirmed",
        "confirm",
    }
)


def is_rubber_stamp_approval(statement: str) -> bool:
    """Return True if an approval statement is empty or purely non-substantive filler."""
    if not statement or not isinstance(statement, str):
        return True
    cleaned = re.sub(r"[\s\.,!?;:，。！？；：、\-_~`'\"()（）\[\]【】]+", " ", statement).strip().lower()
    if not cleaned:
        return True
    if cleaned in RUBBER_STAMP_PHRASES:
        return True
    # Strip repeated rubber-stamp tokens and check if any substantive content remains
    tokens = [t for t in cleaned.split(" ") if t]
    if tokens and all(t in RUBBER_STAMP_PHRASES for t in tokens):
        return True
    # Compact without spaces (handles Chinese phrases like "好的可以继续")
    compact = cleaned.replace(" ", "")
    if compact in RUBBER_STAMP_PHRASES:
        return True
    rem = compact
    for phrase in sorted(RUBBER_STAMP_PHRASES, key=len, reverse=True):
        if len(phrase) >= 2 and phrase in rem:
            rem = rem.replace(phrase, "")
    if len(rem) < 2:
        return True
    # Single-word ultra-short ASCII/CJK without meaningful confirmation substance
    if len(compact) < 4:
        return True
    return False


# ---------------------------------------------------------------------------
# 3. Pure-Stdlib YAML Reader & Writer
# ---------------------------------------------------------------------------


class YamlParseError(ValueError):
    """Raised when pure-stdlib YAML parsing fails."""


def _strip_yaml_comment(line: str) -> str:
    """Strip unquoted `# comment` from a YAML line."""
    in_single = False
    in_double = False
    escaped = False
    for idx, ch in enumerate(line):
        if escaped:
            escaped = False
            continue
        if in_double:
            if ch == "\\":
                escaped = True
            elif ch == '"':
                in_double = False
            continue
        if in_single:
            if ch == "'":
                # Handle escaped single quote ''
                if idx + 1 < len(line) and line[idx + 1] == "'":
                    escaped = True
                else:
                    in_single = False
            continue
        if ch == "'":
            in_single = True
        elif ch == '"':
            in_double = True
        elif ch == "#" and (idx == 0 or line[idx - 1].isspace()):
            return line[:idx].rstrip()
    return line.rstrip()


def _split_flow_items(inner: str) -> list[str]:
    """Split comma-separated YAML flow collection items respecting quotes and nesting."""
    items: list[str] = []
    buf: list[str] = []
    depth_sq = 0
    depth_cu = 0
    in_single = False
    in_double = False
    escaped = False
    for idx, ch in enumerate(inner):
        if escaped:
            buf.append(ch)
            escaped = False
            continue
        if in_double:
            buf.append(ch)
            if ch == "\\":
                escaped = True
            elif ch == '"':
                in_double = False
            continue
        if in_single:
            buf.append(ch)
            if ch == "'":
                if idx + 1 < len(inner) and inner[idx + 1] == "'":
                    escaped = True
                else:
                    in_single = False
            continue
        if ch == '"':
            in_double = True
            buf.append(ch)
        elif ch == "'":
            in_single = True
            buf.append(ch)
        elif ch == "[":
            depth_sq += 1
            buf.append(ch)
        elif ch == "]":
            depth_sq -= 1
            buf.append(ch)
        elif ch == "{":
            depth_cu += 1
            buf.append(ch)
        elif ch == "}":
            depth_cu -= 1
            buf.append(ch)
        elif ch == "," and depth_sq == 0 and depth_cu == 0:
            items.append("".join(buf).strip())
            buf = []
        else:
            buf.append(ch)
    tail = "".join(buf).strip()
    if tail:
        items.append(tail)
    return items


def _find_mapping_colon(text: str) -> int:
    """Find the index of the key/value `:` separator outside quotes and flow brackets."""
    in_single = False
    in_double = False
    escaped = False
    depth_sq = 0
    depth_cu = 0
    n = len(text)
    for idx, ch in enumerate(text):
        if escaped:
            escaped = False
            continue
        if in_double:
            if ch == "\\":
                escaped = True
            elif ch == '"':
                in_double = False
            continue
        if in_single:
            if ch == "'":
                if idx + 1 < n and text[idx + 1] == "'":
                    escaped = True
                else:
                    in_single = False
            continue
        if ch == '"':
            in_double = True
        elif ch == "'":
            in_single = True
        elif ch == "[":
            depth_sq += 1
        elif ch == "]":
            depth_sq = max(0, depth_sq - 1)
        elif ch == "{":
            depth_cu += 1
        elif ch == "}":
            depth_cu = max(0, depth_cu - 1)
        elif ch == ":" and depth_sq == 0 and depth_cu == 0:
            if idx + 1 == n or text[idx + 1].isspace():
                return idx
    return -1


_INT_RE = re.compile(r"^[+-]?(?:0|[1-9][0-9_]*)$")
_FLOAT_RE = re.compile(r"^[+-]?(?:[0-9][0-9_]*\.[0-9_]*|\.[0-9_]+)(?:[eE][+-]?[0-9]+)?$|^[+-]?[0-9]+[eE][+-]?[0-9]+$")


def _parse_yaml_scalar(raw: str) -> Any:
    """Parse a YAML scalar or inline flow collection."""
    s = raw.strip()
    if not s:
        return None
    if s in ("null", "Null", "NULL", "~"):
        return None
    if s in ("true", "True", "TRUE"):
        return True
    if s in ("false", "False", "FALSE"):
        return False
    # Double-quoted string
    if len(s) >= 2 and s[0] == '"' and s[-1] == '"':
        try:
            return json.loads(s)
        except json.JSONDecodeError:
            # Fallback unescape
            return s[1:-1].replace('\\"', '"').replace("\\n", "\n").replace("\\t", "\t").replace("\\\\", "\\")
    # Single-quoted string
    if len(s) >= 2 and s[0] == "'" and s[-1] == "'":
        return s[1:-1].replace("''", "'")
    # Inline flow list
    if s.startswith("[") and s.endswith("]"):
        inner = s[1:-1].strip()
        if not inner:
            return []
        return [_parse_yaml_scalar(item) for item in _split_flow_items(inner)]
    # Inline flow dict
    if s.startswith("{") and s.endswith("}"):
        inner = s[1:-1].strip()
        if not inner:
            return {}
        out: dict[Any, Any] = {}
        for item in _split_flow_items(inner):
            c_idx = _find_mapping_colon(item)
            if c_idx == -1:
                raise YamlParseError(f"Invalid inline mapping entry: {item!r}")
            k = _parse_yaml_scalar(item[:c_idx].strip())
            v = _parse_yaml_scalar(item[c_idx + 1 :].strip())
            out[k] = v
        return out
    # Integer (avoid converting leading-zero strings like 0012)
    if _INT_RE.match(s):
        try:
            return int(s.replace("_", ""))
        except ValueError:
            pass
    # Float
    if _FLOAT_RE.match(s):
        try:
            return float(s.replace("_", ""))
        except ValueError:
            pass
    return s


def parse_yaml_stdlib(text: str) -> Any:
    """Pure Python standard-library YAML 1.2 subset parser.

    Supports nested mappings, sequences, list-of-mappings, inline flow lists/dicts,
    block scalars (|, |-, |+, >, >-, >+), comments, quoted strings, numbers, bools, nulls.
    """
    stripped_all = text.strip()
    if not stripped_all:
        return {}
    # JSON fast-path (valid JSON is valid YAML 1.2)
    if stripped_all[0] in ("{", "["):
        try:
            return json.loads(stripped_all)
        except json.JSONDecodeError:
            pass

    raw_lines = text.splitlines()
    # Build (line_no, indent, content, raw_line) list; keep blank lines only for block scalars via raw_lines index
    tokens: list[tuple[int, int, str]] = []
    for idx, raw_line in enumerate(raw_lines):
        if "\t" in raw_line[: len(raw_line) - len(raw_line.lstrip(" \t"))]:
            # Normalize leading tabs defensively to 2 spaces
            lead = raw_line[: len(raw_line) - len(raw_line.lstrip(" \t"))]
            raw_line = lead.replace("\t", "  ") + raw_line[len(lead) :]
            raw_lines[idx] = raw_line
        cleaned = _strip_yaml_comment(raw_line)
        content = cleaned.lstrip(" ")
        if not content:
            continue
        if content in ("---", "..."):
            continue
        indent = len(cleaned) - len(content)
        tokens.append((idx, indent, content))

    if not tokens:
        return {}

    n_tok = len(tokens)

    def _consume_block_scalar(start_tok_idx: int, parent_indent: int, indicator: str) -> tuple[str, int]:
        """Collect a YAML block scalar starting after the line at start_tok_idx."""
        style = indicator[0]  # '|' or '>'
        chomp = indicator[1:] if len(indicator) > 1 else ""
        start_raw_idx = tokens[start_tok_idx][0] + 1
        # Determine where block ends in raw_lines
        end_raw_idx = len(raw_lines)
        block_indent: int | None = None
        collected: list[str] = []
        raw_i = start_raw_idx
        while raw_i < len(raw_lines):
            rline = raw_lines[raw_i]
            if not rline.strip():
                collected.append("")
                raw_i += 1
                continue
            cur_ind = len(rline) - len(rline.lstrip(" "))
            if cur_ind <= parent_indent:
                end_raw_idx = raw_i
                break
            if block_indent is None:
                block_indent = cur_ind
            collected.append(rline[block_indent:] if len(rline) >= block_indent else rline.lstrip(" "))
            raw_i += 1

        # Advance token pointer past all tokens whose raw_idx < end_raw_idx
        next_tok = start_tok_idx + 1
        while next_tok < n_tok and tokens[next_tok][0] < end_raw_idx:
            next_tok += 1

        # Trim trailing empty lines according to chomp
        trailing_empties = 0
        while collected and collected[-1] == "":
            collected.pop()
            trailing_empties += 1

        if style == "|":
            body = "\n".join(collected)
        else:
            # Folded '>'
            parts: list[str] = []
            for j, seg in enumerate(collected):
                if j == 0:
                    parts.append(seg)
                elif seg == "" or collected[j - 1] == "":
                    parts.append("\n" + seg)
                else:
                    parts.append(" " + seg)
            body = "".join(parts)

        if chomp == "-":
            return body, next_tok
        if chomp == "+":
            return body + "\n" * (trailing_empties + (1 if collected else 0)), next_tok
        return (body + "\n") if collected else "", next_tok

    def _is_seq_item(content: str) -> bool:
        return content == "-" or content.startswith("- ")

    def _parse_block(pos: int, min_indent: int) -> tuple[Any, int]:
        if pos >= n_tok:
            return None, pos
        _, ind, content = tokens[pos]
        if ind < min_indent:
            return None, pos
        if _is_seq_item(content):
            return _parse_seq(pos, ind)
        if _find_mapping_colon(content) != -1:
            return _parse_map(pos, ind)
        return _parse_yaml_scalar(content), pos + 1

    def _parse_seq(pos: int, seq_indent: int) -> tuple[list[Any], int]:
        items: list[Any] = []
        while pos < n_tok:
            raw_idx, ind, content = tokens[pos]
            if ind < seq_indent:
                break
            if ind > seq_indent or not _is_seq_item(content):
                break
            after = content[1:].lstrip(" ") if len(content) > 1 else ""
            item_indent = ind + 2  # virtual column after "- "
            if not after:
                pos += 1
                if pos < n_tok and tokens[pos][1] > seq_indent:
                    val, pos = _parse_block(pos, tokens[pos][1])
                else:
                    val = None
                items.append(val)
                continue
            if after in ("|", "|-", "|+", ">", ">-", ">+"):
                val, pos = _consume_block_scalar(pos, seq_indent, after)
                items.append(val)
                continue
            if _is_seq_item(after):
                # Nested inline sequence "- - a"
                # Rewrite virtual token and parse nested sequence
                val = _parse_yaml_scalar(after[1:].strip())
                items.append([val])
                pos += 1
                continue
            c_idx = _find_mapping_colon(after)
            if c_idx != -1:
                # Inline mapping inside sequence item: `- key: val`
                k = _parse_yaml_scalar(after[:c_idx].strip())
                v_str = after[c_idx + 1 :].strip()
                item_map: dict[Any, Any] = {}
                if v_str in ("|", "|-", "|+", ">", ">-", ">+"):
                    val, pos = _consume_block_scalar(pos, item_indent - 1, v_str)
                    item_map[k] = val
                elif v_str:
                    item_map[k] = _parse_yaml_scalar(v_str)
                    pos += 1
                else:
                    pos += 1
                    if pos < n_tok and tokens[pos][1] > item_indent:
                        val, pos = _parse_block(pos, tokens[pos][1])
                        item_map[k] = val
                    elif pos < n_tok and tokens[pos][1] == item_indent and _is_seq_item(tokens[pos][2]):
                        val, pos = _parse_seq(pos, tokens[pos][1])
                        item_map[k] = val
                    else:
                        item_map[k] = None
                # Parse sibling keys belonging to this same mapping at indent >= item_indent
                if pos < n_tok and tokens[pos][1] >= item_indent and not _is_seq_item(tokens[pos][2]):
                    sib_indent = tokens[pos][1]
                    rest_map, pos = _parse_map(pos, sib_indent)
                    item_map.update(rest_map)
                items.append(item_map)
                continue
            # Plain scalar sequence item
            items.append(_parse_yaml_scalar(after))
            pos += 1
        return items, pos

    def _parse_map(pos: int, map_indent: int) -> tuple[dict[Any, Any], int]:
        mapping: dict[Any, Any] = {}
        while pos < n_tok:
            _, ind, content = tokens[pos]
            if ind < map_indent:
                break
            if ind > map_indent:
                raise YamlParseError(f"Unexpected indentation at line {tokens[pos][0] + 1}: {content!r}")
            if _is_seq_item(content):
                break
            c_idx = _find_mapping_colon(content)
            if c_idx == -1:
                raise YamlParseError(f"Expected 'key: value' at line {tokens[pos][0] + 1}: {content!r}")
            k = _parse_yaml_scalar(content[:c_idx].strip())
            v_str = content[c_idx + 1 :].strip()
            if v_str in ("|", "|-", "|+", ">", ">-", ">+"):
                val, pos = _consume_block_scalar(pos, map_indent, v_str)
                mapping[k] = val
            elif v_str:
                mapping[k] = _parse_yaml_scalar(v_str)
                pos += 1
            else:
                pos += 1
                if pos < n_tok and tokens[pos][1] > map_indent:
                    val, pos = _parse_block(pos, tokens[pos][1])
                    mapping[k] = val
                elif pos < n_tok and tokens[pos][1] == map_indent and _is_seq_item(tokens[pos][2]):
                    # YAML allows sequence directly aligned under mapping key (same indent)
                    val, pos = _parse_seq(pos, map_indent)
                    mapping[k] = val
                else:
                    mapping[k] = None
        return mapping, pos

    result, _ = _parse_block(0, tokens[0][1])
    return result


def loads_yaml(text: str, prefer_pyyaml: bool = True) -> Any:
    """Load YAML string. Tries JSON fast-path, optional PyYAML if available, else pure-stdlib YAML."""
    stripped = text.strip()
    if not stripped:
        return {}
    if stripped[0] in ("{", "["):
        try:
            return json.loads(stripped)
        except json.JSONDecodeError:
            pass
    if prefer_pyyaml:
        try:
            import yaml  # type: ignore  # L1 optional accelerator only

            loaded = yaml.safe_load(text)
            return {} if loaded is None else loaded
        except ImportError:
            pass
    return parse_yaml_stdlib(text)


def load_yaml(path: Path | str, prefer_pyyaml: bool = True) -> Any:
    """Read and parse a YAML (or JSON) file."""
    p = Path(path)
    return loads_yaml(p.read_text(encoding="utf-8-sig"), prefer_pyyaml=prefer_pyyaml)


def _format_yaml_scalar(val: Any) -> str:
    """Serialize a Python scalar to clean, unambiguous YAML 1.2."""
    if val is None:
        return "null"
    if isinstance(val, bool):
        return "true" if val else "false"
    if isinstance(val, (int, float, Decimal)):
        return str(val)
    s = str(val)
    if s == "":
        return '""'
    needs_quote = (
        s.lower() in ("true", "false", "null", "~", "yes", "no", "on", "off")
        or s[0] in (" ", "\t", "-", "?", ":", ",", "[", "]", "{", "}", "#", "&", "*", "!", "|", ">", "'", '"', "%", "@", "`")
        or s[-1] in (" ", "\t")
        or any(ch in s for ch in (": ", " #", "\n", "\r", "\t", '"', "[", "]", "{", "}"))
        or bool(_INT_RE.match(s))
        or bool(_FLOAT_RE.match(s))
    )
    if needs_quote:
        return json.dumps(s, ensure_ascii=False)
    return s


def dumps_yaml(data: Any, indent: int = 0) -> str:
    """Pure-stdlib deterministic YAML serializer."""
    pad = " " * indent
    if isinstance(data, dict):
        if not data:
            return "{}"
        lines: list[str] = []
        for k, v in data.items():
            k_str = _format_yaml_scalar(k)
            if isinstance(v, dict) and v:
                lines.append(f"{pad}{k_str}:")
                lines.append(dumps_yaml(v, indent + 2))
            elif isinstance(v, list) and v:
                lines.append(f"{pad}{k_str}:")
                lines.append(dumps_yaml(v, indent + 2))
            else:
                lines.append(f"{pad}{k_str}: {_format_yaml_scalar(v)}")
        return "\n".join(lines)
    if isinstance(data, list):
        if not data:
            return "[]"
        lines = []
        for item in data:
            if isinstance(item, dict) and item:
                first = True
                for k, v in item.items():
                    k_str = _format_yaml_scalar(k)
                    prefix = f"{pad}- " if first else f"{pad}  "
                    first = False
                    if isinstance(v, (dict, list)) and v:
                        lines.append(f"{prefix}{k_str}:")
                        lines.append(dumps_yaml(v, indent + 4))
                    else:
                        lines.append(f"{prefix}{k_str}: {_format_yaml_scalar(v)}")
            elif isinstance(item, list) and item:
                lines.append(f"{pad}-")
                lines.append(dumps_yaml(item, indent + 2))
            else:
                lines.append(f"{pad}- {_format_yaml_scalar(item)}")
        return "\n".join(lines)
    return f"{pad}{_format_yaml_scalar(data)}"


def dump_yaml(data: Any, path: Path | str) -> Path:
    """Write Python data structure to a YAML file (UTF-8)."""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(dumps_yaml(data) + "\n", encoding="utf-8")
    return p


def load_structured_file(path: Path | str) -> Any:
    """Load JSON or YAML seamlessly based on extension/content."""
    p = Path(path)
    text = p.read_text(encoding="utf-8-sig")
    if p.suffix.lower() == ".json":
        return json.loads(text)
    return loads_yaml(text)


# ---------------------------------------------------------------------------
# 4. Workspace, Control Plane & Compact Mode SQLite Helpers
# ---------------------------------------------------------------------------

WORKSPACE_SCHEMA_SQL = """
PRAGMA journal_mode=DELETE;
CREATE TABLE IF NOT EXISTS staged_meta (
    table_name TEXT PRIMARY KEY,
    source_path TEXT,
    row_count INTEGER,
    sha256 TEXT,
    created_at TEXT
);
CREATE TABLE IF NOT EXISTS crosswalk (
    source_entity TEXT NOT NULL,
    canonical_entity TEXT NOT NULL,
    match_method TEXT,
    confidence REAL,
    verified INTEGER DEFAULT 0,
    note TEXT
);
CREATE TABLE IF NOT EXISTS exceptions_and_overrides (
    record_id TEXT,
    sampled_category TEXT,
    rule_prediction TEXT,
    matched_terms TEXT,
    text_snippet TEXT,
    human_verdict TEXT DEFAULT '',
    human_note TEXT DEFAULT '',
    seed INTEGER,
    created_at TEXT
);
CREATE TABLE IF NOT EXISTS reconciliation_bridge (
    bridge_id TEXT PRIMARY KEY,
    created_at TEXT,
    passed INTEGER,
    payload_json TEXT
);
CREATE TABLE IF NOT EXISTS quarantine_rejects (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_file TEXT,
    line_no INTEGER,
    reason TEXT,
    raw_content TEXT,
    created_at TEXT
);
"""

_SAFE_IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def sanitize_sql_ident(name: str) -> str:
    """Ensure a SQL table/column identifier is safe."""
    cleaned = re.sub(r"[^A-Za-z0-9_]", "_", name.strip())
    if not cleaned or not (cleaned[0].isalpha() or cleaned[0] == "_"):
        cleaned = "t_" + cleaned
    if not _SAFE_IDENT_RE.match(cleaned):
        raise ValueError(f"Unsafe SQL identifier: {name!r}")
    return cleaned


def get_ws_db_path(workspace: Path | str) -> Path:
    return Path(workspace).resolve() / "workspace.sqlite"


def connect_ws_db(workspace: Path | str, init_schema: bool = False) -> sqlite3.Connection:
    """Open workspace.sqlite with DELETE journal mode (avoids stray -wal/-shm files)."""
    db_path = get_ws_db_path(workspace)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=DELETE;")
    if init_schema:
        conn.executescript(WORKSPACE_SCHEMA_SQL)
        conn.commit()
    return conn


def write_table_to_sqlite(
    conn: sqlite3.Connection,
    table_name: str,
    columns: Sequence[str],
    rows: Sequence[dict[str, Any]],
    overwrite: bool = True,
) -> int:
    """Write rows (list of dicts) into a workspace.sqlite table cleanly."""
    tbl = sanitize_sql_ident(table_name)
    cols = [str(c) for c in columns]
    if not cols:
        raise ValueError("Cannot create SQLite table with zero columns")
    quoted_cols = [f'"{c.replace(chr(34), chr(34)*2)}"' for c in cols]
    if overwrite:
        conn.execute(f'DROP TABLE IF EXISTS "{tbl}"')
    col_defs = ", ".join(f"{qc} TEXT" for qc in quoted_cols)
    conn.execute(f'CREATE TABLE IF NOT EXISTS "{tbl}" ({col_defs})')
    placeholders = ", ".join("?" for _ in cols)
    insert_sql = f'INSERT INTO "{tbl}" ({", ".join(quoted_cols)}) VALUES ({placeholders})'
    payload = [tuple("" if r.get(c) is None else str(r.get(c)) for c in cols) for r in rows]
    conn.executemany(insert_sql, payload)
    conn.commit()
    return len(payload)


def detect_encoding(path: Path | str, sample_bytes: int = 131072) -> str:
    """Auto-detect file text encoding among utf-8-sig, utf-8, gb18030, latin-1."""
    p = Path(path)
    raw = p.read_bytes()[:sample_bytes]
    if raw.startswith(b"\xef\xbb\xbf"):
        return "utf-8-sig"
    for enc in ("utf-8", "gb18030"):
        try:
            raw.decode(enc)
            return enc
        except UnicodeDecodeError:
            continue
    return "latin-1"


def detect_delimiter(sample_text: str) -> str:
    """Auto-detect CSV/TSV delimiter cleanly."""
    lines = [ln for ln in sample_text.splitlines()[:10] if ln.strip()]
    if not lines:
        return ","
    first = lines[0]
    counts = {sep: first.count(sep) for sep in (",", "\t", ";", "|")}
    best = max(counts, key=lambda k: counts[k])
    return best if counts[best] > 0 else ","


def _parse_sqlite_source(source: str, workspace: Path | None) -> tuple[Path, str] | None:
    """Detect sqlite://table, sqlite:table, or path.sqlite::table notation."""
    if source.startswith("sqlite://"):
        table = source[len("sqlite://") :].strip()
        if workspace is None:
            raise ValueError(f"workspace is required to read {source!r}")
        return get_ws_db_path(workspace), table
    if source.startswith("sqlite:"):
        table = source[len("sqlite:") :].strip()
        if workspace is None:
            raise ValueError(f"workspace is required to read {source!r}")
        return get_ws_db_path(workspace), table
    if "::" in source:
        db_part, table = source.split("::", 1)
        return Path(db_part).resolve(), table.strip()
    return None


def load_rows(
    source: str | Path,
    workspace: Path | str | None = None,
    encoding: str = "auto",
) -> tuple[list[str], list[dict[str, Any]]]:
    """Transparently load tabular rows from CSV/TSV/JSON file OR sqlite://table_name."""
    ws_path = Path(workspace).resolve() if workspace is not None else None
    src_str = str(source)
    sql_info = _parse_sqlite_source(src_str, ws_path)
    if sql_info is not None:
        db_path, table_name = sql_info
        if not db_path.exists():
            raise FileNotFoundError(f"SQLite database not found: {db_path}")
        tbl = sanitize_sql_ident(table_name)
        conn = sqlite3.connect(str(db_path))
        conn.row_factory = sqlite3.Row
        try:
            cur = conn.execute(f'SELECT * FROM "{tbl}"')
            cols = [d[0] for d in cur.description] if cur.description else []
            rows = [dict(r) for r in cur.fetchall()]
            return cols, rows
        finally:
            conn.close()

    p = Path(src_str)
    if not p.is_absolute() and ws_path is not None and not p.exists():
        cand = ws_path / p
        if cand.exists():
            p = cand
    if not p.exists():
        raise FileNotFoundError(f"Input source not found: {source}")

    if p.suffix.lower() == ".json":
        data = json.loads(p.read_text(encoding="utf-8-sig"))
        if isinstance(data, list):
            if not data:
                return [], []
            cols = list(dict.fromkeys(k for row in data if isinstance(row, dict) for k in row.keys()))
            return cols, [dict(r) for r in data if isinstance(r, dict)]
        raise ValueError(f"JSON table source must be a list of objects: {p}")

    enc = detect_encoding(p) if encoding == "auto" else encoding
    text = p.read_text(encoding=enc, errors="replace")
    delim = "\t" if p.suffix.lower() == ".tsv" else detect_delimiter(text[:8192])
    reader = csv.DictReader(io.StringIO(text), delimiter=delim)
    cols = [c.strip() for c in (reader.fieldnames or [])]
    rows: list[dict[str, Any]] = []
    for raw_r in reader:
        clean_r = {k.strip(): v for k, v in raw_r.items() if k is not None}
        rows.append(clean_r)
    return cols, rows


def control_dir(workspace: Path | str) -> Path:
    return Path(workspace).resolve() / "_control"


def load_state(workspace: Path | str) -> dict[str, Any]:
    state_path = control_dir(workspace) / "state.json"
    if not state_path.exists():
        raise FileNotFoundError(f"Workspace state.json not found: {state_path}. Run init_study.py first.")
    return json.loads(state_path.read_text(encoding="utf-8"))


def save_state(workspace: Path | str, state: dict[str, Any]) -> Path:
    state_path = control_dir(workspace) / "state.json"
    state_path.parent.mkdir(parents=True, exist_ok=True)
    state["updated_at"] = utc_now_iso()
    state_path.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return state_path


def load_spec(workspace: Path | str) -> dict[str, Any]:
    spec_path = control_dir(workspace) / "study_spec.yaml"
    if not spec_path.exists():
        raise FileNotFoundError(f"Workspace study_spec.yaml not found: {spec_path}. Run init_study.py first.")
    data = load_yaml(spec_path)
    return data if isinstance(data, dict) else {}


def save_spec(workspace: Path | str, spec: dict[str, Any]) -> Path:
    spec_path = control_dir(workspace) / "study_spec.yaml"
    return dump_yaml(spec, spec_path)


def workspace_mode(workspace: Path | str) -> str:
    ws = Path(workspace).resolve()
    state_path = ws / "_control" / "state.json"
    if state_path.exists():
        try:
            st = json.loads(state_path.read_text(encoding="utf-8"))
            if st.get("mode") in ("standard", "compact"):
                return str(st["mode"])
        except Exception:
            pass
    if (ws / "workspace.sqlite").exists() and not (ws / "01_staged").exists():
        return "compact"
    return "standard"


# ---------------------------------------------------------------------------
# 5. Qty(Decimal, dim) Dimensional Value Object
# ---------------------------------------------------------------------------


class UnitMismatchError(ValueError):
    """Raised when attempting illegal arithmetic across incompatible dimensions or units."""


# Dimension -> {unit_symbol: factor_to_base_unit_as_Decimal}
UNIT_CONVERSIONS: dict[str, dict[str, Decimal]] = {
    "mass": {
        "mg": Decimal("0.000001"),
        "g": Decimal("0.001"),
        "kg": Decimal("1"),
        "t": Decimal("1000"),
        "ton": Decimal("1000"),
        "tonne": Decimal("1000"),
        "吨": Decimal("1000"),
    },
    "energy": {
        "Wh": Decimal("0.001"),
        "kWh": Decimal("1"),
        "度": Decimal("1"),
        "MWh": Decimal("1000"),
        "GWh": Decimal("1000000"),
    },
    "currency_cny": {
        "分": Decimal("0.01"),
        "元": Decimal("1"),
        "CNY": Decimal("1"),
        "RMB": Decimal("1"),
        "千元": Decimal("1000"),
        "万元": Decimal("10000"),
        "亿元": Decimal("100000000"),
    },
    "currency_usd": {
        "USD": Decimal("1"),
        "$": Decimal("1"),
        "kUSD": Decimal("1000"),
        "MUSD": Decimal("1000000"),
    },
    "volume": {
        "mL": Decimal("0.001"),
        "L": Decimal("1"),
        "升": Decimal("1"),
        "m3": Decimal("1000"),
        "立方米": Decimal("1000"),
    },
    "co2e": {
        "gCO2e": Decimal("0.001"),
        "kgCO2e": Decimal("1"),
        "tCO2e": Decimal("1000"),
        "MtCO2e": Decimal("1000000000"),
    },
    "ratio": {
        "ratio": Decimal("1"),
        "%": Decimal("0.01"),
        "pct": Decimal("0.01"),
        "bps": Decimal("0.0001"),
        "ppm": Decimal("0.000001"),
    },
    "count": {
        "unit": Decimal("1"),
        "个": Decimal("1"),
        "台": Decimal("1"),
        "件": Decimal("1"),
        "条": Decimal("1"),
        "万台": Decimal("10000"),
        "万件": Decimal("10000"),
    },
}

_UNIT_TO_DIM: dict[str, str] = {
    unit: dim for dim, u_map in UNIT_CONVERSIONS.items() for unit in u_map
}


def register_unit_conversion(dim: str, unit: str, factor_to_base: Decimal | int | float | str) -> None:
    """Register or override a declarative unit conversion factor."""
    UNIT_CONVERSIONS.setdefault(dim, {})[unit] = Decimal(str(factor_to_base))
    _UNIT_TO_DIM[unit] = dim


def to_decimal(val: Decimal | int | float | str) -> Decimal:
    """Convert scalar to exact Decimal cleanly (strips commas and surrounding whitespace)."""
    if isinstance(val, Decimal):
        return val
    if isinstance(val, bool):
        raise ValueError("Boolean cannot be converted to Decimal quantity")
    if isinstance(val, int):
        return Decimal(val)
    s = str(val).strip().replace(",", "")
    try:
        d = Decimal(s)
    except InvalidOperation as exc:
        raise ValueError(f"Cannot convert {val!r} to Decimal") from exc
    if not d.is_finite():
        raise ValueError(f"Non-finite Decimal value: {val!r}")
    return d


class Qty:
    """Dimensional exact-Decimal value object preventing cross-dimension addition/subtraction."""

    __slots__ = ("value", "unit", "dim")

    def __init__(self, value: Decimal | int | float | str, unit: str, dim: str | None = None) -> None:
        self.value: Decimal = to_decimal(value)
        self.unit: str = str(unit).strip()
        if not self.unit:
            raise ValueError("Qty requires a non-empty unit")
        inferred = _UNIT_TO_DIM.get(self.unit)
        if dim is not None:
            if inferred is not None and inferred != dim:
                raise UnitMismatchError(f"Unit {self.unit!r} belongs to dim {inferred!r}, not {dim!r}")
            self.dim: str = dim
        elif inferred is not None:
            self.dim = inferred
        else:
            # Custom standalone dimension keyed by unit itself
            self.dim = f"custom:{self.unit}"

    def to(self, target_unit: str) -> "Qty":
        """Convert to another unit within the same dimension family."""
        target = str(target_unit).strip()
        if target == self.unit:
            return Qty(self.value, self.unit, self.dim)
        u_map = UNIT_CONVERSIONS.get(self.dim)
        if not u_map or self.unit not in u_map or target not in u_map:
            raise UnitMismatchError(
                f"Cannot convert Qty({self.value} {self.unit}, dim={self.dim}) to {target!r}"
            )
        base_val = self.value * u_map[self.unit]
        converted = base_val / u_map[target]
        return Qty(converted, target, self.dim)

    def _align_other(self, other: Any) -> "Qty":
        if not isinstance(other, Qty):
            raise UnitMismatchError(f"Cannot combine Qty({self.unit}) with non-Qty {type(other).__name__}")
        if self.dim != other.dim:
            raise UnitMismatchError(
                f"Dimension mismatch: cannot combine {self.unit} (dim={self.dim}) with {other.unit} (dim={other.dim})"
            )
        return other.to(self.unit)

    def __add__(self, other: Any) -> "Qty":
        aligned = self._align_other(other)
        return Qty(self.value + aligned.value, self.unit, self.dim)

    def __sub__(self, other: Any) -> "Qty":
        aligned = self._align_other(other)
        return Qty(self.value - aligned.value, self.unit, self.dim)

    def __neg__(self) -> "Qty":
        return Qty(-self.value, self.unit, self.dim)

    def __mul__(self, scalar: Decimal | int | float) -> "Qty":
        if isinstance(scalar, Qty):
            raise UnitMismatchError("Direct Qty * Qty multiplication requires explicit compound dimension")
        return Qty(self.value * to_decimal(scalar), self.unit, self.dim)

    def __rmul__(self, scalar: Decimal | int | float) -> "Qty":
        return self.__mul__(scalar)

    def __truediv__(self, other: Any) -> "Qty | Decimal":
        if isinstance(other, Qty):
            aligned = self._align_other(other)
            if aligned.value == 0:
                raise ZeroDivisionError("Division by zero Qty")
            return self.value / aligned.value
        divisor = to_decimal(other)
        if divisor == 0:
            raise ZeroDivisionError("Division by zero")
        return Qty(self.value / divisor, self.unit, self.dim)

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, Qty) or self.dim != other.dim:
            return False
        return self.value == other.to(self.unit).value

    def __lt__(self, other: "Qty") -> bool:
        return self.value < self._align_other(other).value

    def __le__(self, other: "Qty") -> bool:
        return self.value <= self._align_other(other).value

    def __gt__(self, other: "Qty") -> bool:
        return self.value > self._align_other(other).value

    def __ge__(self, other: "Qty") -> bool:
        return self.value >= self._align_other(other).value

    def __repr__(self) -> str:
        return f"Qty({self.value!s}, {self.unit!r}, dim={self.dim!r})"

    def __str__(self) -> str:
        return f"{self.value} {self.unit}"


# ---------------------------------------------------------------------------
# 6. OpenRefine Fingerprint / N-Gram Fingerprint Clustering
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
# 7. Zero-Lookahead Point-in-Time ASOF JOIN (pure stdlib bisect)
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
    # Try ISO datetime / date first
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
        return float(s.replace(",", ""))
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
    """Zero-lookahead point-in-time ASOF JOIN using stdlib bisect_right / bisect_left.

    - direction='backward' (default): matches latest right row with right_on <= left_on (ZERO lookahead!).
    - direction='forward': matches earliest right row with right_on >= left_on.
    - direction='nearest': matches closest right row within tolerance.
    - Strictly preserves 1:1 row cardinality of left_rows (no fan-out).
    """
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

    # Index right_rows per group sorted ascending by parsed time key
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
                if pos >= 0:
                    if tol_val is None or (lk - r_keys[pos]) <= tol_val:
                        matched_right = r_list[pos]
            elif direction == "forward":
                pos = bisect.bisect_left(r_keys, lk)
                if pos < len(r_keys):
                    if tol_val is None or (r_keys[pos] - lk) <= tol_val:
                        matched_right = r_list[pos]
            else:  # nearest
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
