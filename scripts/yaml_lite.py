#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Pure-Stdlib YAML 1.2 Subset Parser & Serializer (yaml_lite.py) — L0 Pure Python Stdlib.

Hardened against:
  - Empty list/dict serialization (`[]` / `{}` never quoted as `"[]"`)
  - Silent trailing-token truncation (raises YamlParseError whenever pos < n_tok)
  - Apostrophes inside unquoted scalars breaking `# comment` stripping (quotes only open at token starts)
  - Cross-environment drift (default `prefer_pyyaml=False`; unsupported anchors `&`, aliases `*`, merge keys `<<`,
    and explicit tags `!tag` raise YamlParseError rather than silently behaving as strings)
"""
from __future__ import annotations

import datetime as dt
import json
import re
from decimal import Decimal
from pathlib import Path
from typing import Any


class YamlParseError(ValueError):
    """Raised when pure-stdlib YAML parsing fails or encounters unsupported YAML constructs."""


_INT_RE = re.compile(r"^[+-]?(?:0|[1-9][0-9_]*)$")
_FLOAT_RE = re.compile(
    r"^[+-]?(?:[0-9][0-9_]*\.[0-9_]*|\.[0-9_]+)(?:[eE][+-]?[0-9]+)?$|^[+-]?[0-9]+[eE][+-]?[0-9]+$"
)
_ISO_DATE_LIKE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}(?:[T\s]\d{2}:\d{2}(?::\d{2})?.*)?$")
_ANCHOR_OR_ALIAS_RE = re.compile(r"^(?:&[A-Za-z0-9_.-]+|\*[A-Za-z0-9_.-]+)(?:\s|$)")
_TAG_PREFIX_RE = re.compile(r"^![!A-Za-z0-9_/:.-]*(?:\s|$)")


def normalize_json_value(obj: Any) -> Any:
    """Recursively convert date/datetime scalars (e.g., from optional PyYAML) to ISO strings."""
    if isinstance(obj, (dt.datetime, dt.date)):
        return obj.isoformat()
    if isinstance(obj, dict):
        return {str(k): normalize_json_value(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [normalize_json_value(v) for v in obj]
    return obj


def _strip_yaml_comment(line: str) -> str:
    """Strip unquoted `# comment` from a YAML line.

    Quotes (`'` / `"`) only open at valid token starts (start of line, after `: `, `- `, `[`, `{`, `,`)
    so apostrophes inside unquoted scalars (e.g. `note: don't panic # c`) never swallow trailing comments.
    """
    in_single = False
    in_double = False
    escaped = False
    can_open_quote = True
    n = len(line)

    for idx, ch in enumerate(line):
        if escaped:
            escaped = False
            continue
        if in_double:
            if ch == "\\":
                escaped = True
            elif ch == '"':
                in_double = False
                can_open_quote = False
            continue
        if in_single:
            if ch == "'":
                if idx + 1 < n and line[idx + 1] == "'":
                    escaped = True
                else:
                    in_single = False
                    can_open_quote = False
            continue

        if ch in (" ", "\t"):
            # Preserve can_open_quote across whitespace after structural delimiters
            continue
        if ch == "#" and (idx == 0 or line[idx - 1].isspace()):
            return line[:idx].rstrip()
        if ch == '"' and can_open_quote:
            in_double = True
            can_open_quote = False
            continue
        if ch == "'" and can_open_quote:
            in_single = True
            can_open_quote = False
            continue
        if ch in ("[", "{", ","):
            can_open_quote = True
            continue
        if ch == ":" and (idx + 1 == n or line[idx + 1].isspace()):
            can_open_quote = True
            continue
        if ch == "-" and can_open_quote and (idx + 1 == n or line[idx + 1].isspace()):
            can_open_quote = True
            continue
        can_open_quote = False

    if in_single or in_double:
        raise YamlParseError(f"Unclosed quoted string in YAML line: {line!r}")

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
    can_open_quote = True
    n = len(inner)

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
                can_open_quote = False
            continue
        if in_single:
            buf.append(ch)
            if ch == "'":
                if idx + 1 < n and inner[idx + 1] == "'":
                    escaped = True
                else:
                    in_single = False
                    can_open_quote = False
            continue

        if ch in (" ", "\t"):
            buf.append(ch)
            continue
        if ch == '"' and can_open_quote:
            in_double = True
            can_open_quote = False
            buf.append(ch)
        elif ch == "'" and can_open_quote:
            in_single = True
            can_open_quote = False
            buf.append(ch)
        elif ch == "[":
            depth_sq += 1
            can_open_quote = True
            buf.append(ch)
        elif ch == "]":
            depth_sq -= 1
            can_open_quote = False
            buf.append(ch)
        elif ch == "{":
            depth_cu += 1
            can_open_quote = True
            buf.append(ch)
        elif ch == "}":
            depth_cu -= 1
            can_open_quote = False
            buf.append(ch)
        elif ch == ":" and (idx + 1 == n or inner[idx + 1].isspace()):
            can_open_quote = True
            buf.append(ch)
        elif ch == "," and depth_sq == 0 and depth_cu == 0:
            items.append("".join(buf).strip())
            buf = []
            can_open_quote = True
        else:
            can_open_quote = False
            buf.append(ch)

    if depth_sq != 0 or depth_cu != 0 or in_single or in_double:
        raise YamlParseError(f"Unclosed quote or bracket in YAML flow collection: {inner!r}")
    tail = "".join(buf).strip()
    if tail:
        items.append(tail)
    return items


def _find_mapping_colon(text: str) -> int:
    """Find the index of the key/value `:` separator outside quotes and flow brackets."""
    in_single = False
    in_double = False
    escaped = False
    can_open_quote = True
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
                can_open_quote = False
            continue
        if in_single:
            if ch == "'":
                if idx + 1 < n and text[idx + 1] == "'":
                    escaped = True
                else:
                    in_single = False
                    can_open_quote = False
            continue

        if ch in (" ", "\t"):
            continue
        if ch == '"' and can_open_quote:
            in_double = True
            can_open_quote = False
        elif ch == "'" and can_open_quote:
            in_single = True
            can_open_quote = False
        elif ch == "[":
            depth_sq += 1
            can_open_quote = True
        elif ch == "]":
            depth_sq = max(0, depth_sq - 1)
            can_open_quote = False
        elif ch == "{":
            depth_cu += 1
            can_open_quote = True
        elif ch == "}":
            depth_cu = max(0, depth_cu - 1)
            can_open_quote = False
        elif ch == ":" and depth_sq == 0 and depth_cu == 0:
            if idx + 1 == n or text[idx + 1].isspace():
                return idx
            can_open_quote = False
        else:
            can_open_quote = False
    return -1


def _reject_unsupported_yaml_syntax(raw: str) -> None:
    """Explicitly reject unsupported YAML anchors (&a), aliases (*a), and explicit tags (!tag)."""
    s = raw.strip()
    if not s:
        return
    if (len(s) >= 2 and s[0] == '"' and s[-1] == '"') or (len(s) >= 2 and s[0] == "'" and s[-1] == "'"):
        return
    if _ANCHOR_OR_ALIAS_RE.match(s):
        raise YamlParseError(f"Unsupported YAML anchor/alias syntax in L0 stdlib parser: {s!r}")
    if _TAG_PREFIX_RE.match(s):
        raise YamlParseError(f"Unsupported YAML explicit tag syntax in L0 stdlib parser: {s!r}")


def _parse_yaml_scalar(raw: str) -> Any:
    """Parse a YAML scalar or inline flow collection."""
    s = raw.strip()
    if not s:
        return None
    _reject_unsupported_yaml_syntax(s)
    if s in ("null", "Null", "NULL", "~"):
        return None
    if s in ("true", "True", "TRUE"):
        return True
    if s in ("false", "False", "FALSE"):
        return False
    # Double-quoted string (must be closed cleanly)
    if s.startswith('"'):
        if len(s) < 2 or not s.endswith('"'):
            raise YamlParseError(f"Unclosed double-quoted YAML scalar: {s!r}")
        try:
            return json.loads(s)
        except json.JSONDecodeError:
            return s[1:-1].replace('\\"', '"').replace("\\n", "\n").replace("\\t", "\t").replace("\\\\", "\\")
    # Single-quoted string (must be closed cleanly)
    if s.startswith("'"):
        if len(s) < 2 or not s.endswith("'"):
            raise YamlParseError(f"Unclosed single-quoted YAML scalar: {s!r}")
        return s[1:-1].replace("''", "'")
    # Inline flow list (must be closed cleanly)
    if s.startswith("["):
        if not s.endswith("]"):
            raise YamlParseError(f"Unclosed inline YAML sequence: {s!r}")
        inner = s[1:-1].strip()
        if not inner:
            return []
        return [_parse_yaml_scalar(item) for item in _split_flow_items(inner)]
    # Inline flow dict (must be closed cleanly)
    if s.startswith("{"):
        if not s.endswith("}"):
            raise YamlParseError(f"Unclosed inline YAML mapping: {s!r}")
        inner = s[1:-1].strip()
        if not inner:
            return {}
        out: dict[Any, Any] = {}
        for item in _split_flow_items(inner):
            c_idx = _find_mapping_colon(item)
            if c_idx == -1:
                raise YamlParseError(f"Invalid inline mapping entry: {item!r}")
            k = _parse_yaml_scalar(item[:c_idx].strip())
            if k == "<<":
                raise YamlParseError("Unsupported YAML merge key '<<' in L0 stdlib parser")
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
    Raises YamlParseError on malformed indentation, trailing unconsumed tokens, or unsupported
    anchors/aliases/tags/merge-keys.
    """
    stripped_all = text.strip()
    if not stripped_all:
        return {}
    if stripped_all[0] in ("{", "["):
        try:
            return json.loads(stripped_all)
        except json.JSONDecodeError:
            pass

    raw_lines = text.splitlines()
    tokens: list[tuple[int, int, str]] = []
    for idx, raw_line in enumerate(raw_lines):
        lead_len = len(raw_line) - len(raw_line.lstrip(" \t"))
        if "\t" in raw_line[:lead_len]:
            lead = raw_line[:lead_len].replace("\t", "  ")
            raw_line = lead + raw_line[lead_len:]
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
        style = indicator[0]
        chomp = indicator[1:] if len(indicator) > 1 else ""
        start_raw_idx = tokens[start_tok_idx][0] + 1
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
            elif cur_ind < block_indent:
                raise YamlParseError(
                    f"Under-indented line inside YAML block scalar at line {raw_i + 1}: "
                    f"expected indent >= {block_indent}, got {cur_ind} ({rline.strip()!r})"
                )
            collected.append(rline[block_indent:])
            raw_i += 1

        next_tok = start_tok_idx + 1
        while next_tok < n_tok and tokens[next_tok][0] < end_raw_idx:
            next_tok += 1

        trailing_empties = 0
        while collected and collected[-1] == "":
            collected.pop()
            trailing_empties += 1

        if style == "|":
            body = "\n".join(collected)
        else:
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
            if ind > seq_indent:
                raise YamlParseError(
                    f"Unexpected indentation inside sequence at line {raw_idx + 1}: {content!r}"
                )
            if not _is_seq_item(content):
                break
            after = content[1:].lstrip(" ") if len(content) > 1 else ""
            item_indent = ind + 2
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
                val = _parse_yaml_scalar(after[1:].strip())
                items.append([val])
                pos += 1
                continue
            c_idx = _find_mapping_colon(after)
            if c_idx != -1:
                k = _parse_yaml_scalar(after[:c_idx].strip())
                if k == "<<":
                    raise YamlParseError(f"Unsupported YAML merge key '<<' at line {raw_idx + 1}")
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
                if pos < n_tok and tokens[pos][1] >= item_indent and not _is_seq_item(tokens[pos][2]):
                    sib_indent = tokens[pos][1]
                    rest_map, pos = _parse_map(pos, sib_indent)
                    item_map.update(rest_map)
                items.append(item_map)
                continue
            items.append(_parse_yaml_scalar(after))
            pos += 1
        return items, pos

    def _parse_map(pos: int, map_indent: int) -> tuple[dict[Any, Any], int]:
        mapping: dict[Any, Any] = {}
        while pos < n_tok:
            raw_idx, ind, content = tokens[pos]
            if ind < map_indent:
                break
            if ind > map_indent:
                raise YamlParseError(f"Unexpected indentation at line {raw_idx + 1}: {content!r}")
            if _is_seq_item(content):
                break
            c_idx = _find_mapping_colon(content)
            if c_idx == -1:
                raise YamlParseError(f"Expected 'key: value' at line {raw_idx + 1}: {content!r}")
            k = _parse_yaml_scalar(content[:c_idx].strip())
            if k == "<<":
                raise YamlParseError(f"Unsupported YAML merge key '<<' at line {raw_idx + 1}")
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
                    val, pos = _parse_seq(pos, map_indent)
                    mapping[k] = val
                else:
                    mapping[k] = None
        return mapping, pos

    result, end_pos = _parse_block(0, tokens[0][1])
    if end_pos < n_tok:
        bad_line, _, bad_content = tokens[end_pos]
        raise YamlParseError(
            f"Unexpected trailing YAML token at line {bad_line + 1}: {bad_content!r} "
            "(mismatched root structure or indentation)"
        )
    return result


def loads_yaml(text: str, prefer_pyyaml: bool = False) -> Any:
    """Load YAML string deterministically.

    Defaults to `prefer_pyyaml=False` so parsing behaves identically across all environments
    (stdlib-only sandboxes and machines with PyYAML installed).
    """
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
            import yaml  # type: ignore  # optional accelerator only when explicitly requested

            loaded = yaml.safe_load(text)
            return {} if loaded is None else normalize_json_value(loaded)
        except ImportError:
            pass
    return parse_yaml_stdlib(text)


def load_yaml(path: Path | str, prefer_pyyaml: bool = False) -> Any:
    """Read and parse a YAML (or JSON) file."""
    p = Path(path)
    return loads_yaml(p.read_text(encoding="utf-8-sig"), prefer_pyyaml=prefer_pyyaml)


def _format_yaml_scalar(val: Any) -> str:
    """Serialize a Python scalar (or empty collection) to clean, unambiguous YAML 1.2."""
    if val is None:
        return "null"
    if isinstance(val, bool):
        return "true" if val else "false"
    if isinstance(val, (int, float, Decimal)):
        return str(val)
    if isinstance(val, list) and not val:
        return "[]"
    if isinstance(val, dict) and not val:
        return "{}"
    if isinstance(val, (dt.datetime, dt.date)):
        return json.dumps(val.isoformat(), ensure_ascii=False)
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
        or bool(_ISO_DATE_LIKE_RE.match(s))
    )
    if needs_quote:
        return json.dumps(s, ensure_ascii=False)
    return s


def dumps_yaml(data: Any, indent: int = 0) -> str:
    """Pure-stdlib deterministic YAML serializer (preserves bare `[]` and `{}` cleanly)."""
    pad = " " * indent
    if isinstance(data, dict):
        if not data:
            return "{}"
        lines: list[str] = []
        for k, v in data.items():
            k_str = _format_yaml_scalar(k)
            if isinstance(v, dict):
                if v:
                    lines.append(f"{pad}{k_str}:")
                    lines.append(dumps_yaml(v, indent + 2))
                else:
                    lines.append(f"{pad}{k_str}: {{}}")
            elif isinstance(v, list):
                if v:
                    lines.append(f"{pad}{k_str}:")
                    lines.append(dumps_yaml(v, indent + 2))
                else:
                    lines.append(f"{pad}{k_str}: []")
            else:
                lines.append(f"{pad}{k_str}: {_format_yaml_scalar(v)}")
        return "\n".join(lines)
    if isinstance(data, list):
        if not data:
            return "[]"
        lines = []
        for item in data:
            if isinstance(item, dict):
                if not item:
                    lines.append(f"{pad}- {{}}")
                    continue
                first = True
                for k, v in item.items():
                    k_str = _format_yaml_scalar(k)
                    prefix = f"{pad}- " if first else f"{pad}  "
                    first = False
                    if isinstance(v, dict):
                        if v:
                            lines.append(f"{prefix}{k_str}:")
                            lines.append(dumps_yaml(v, indent + 4))
                        else:
                            lines.append(f"{prefix}{k_str}: {{}}")
                    elif isinstance(v, list):
                        if v:
                            lines.append(f"{prefix}{k_str}:")
                            lines.append(dumps_yaml(v, indent + 4))
                        else:
                            lines.append(f"{prefix}{k_str}: []")
                    else:
                        lines.append(f"{prefix}{k_str}: {_format_yaml_scalar(v)}")
            elif isinstance(item, list):
                if item:
                    lines.append(f"{pad}-")
                    lines.append(dumps_yaml(item, indent + 2))
                else:
                    lines.append(f"{pad}- []")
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


def load_structured_file(path: Path | str, prefer_pyyaml: bool = False) -> Any:
    """Load JSON or YAML seamlessly based on extension/content."""
    p = Path(path)
    text = p.read_text(encoding="utf-8-sig")
    if p.suffix.lower() == ".json":
        return json.loads(text)
    return loads_yaml(text, prefer_pyyaml=prefer_pyyaml)
