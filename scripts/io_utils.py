#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Hashing, Encoding, SQLite, CSV & Control-Plane IO Utilities (io_utils.py) — L0 Pure Python Stdlib.

Hardened against:
  - >128KB multi-byte UTF-8 truncation mojibake (uses incremental UTF-8 / GB18030 decoding + deep scan)
  - Large CSV cell crashes (sets csv.field_size_limit to 10MB)
  - Non-ASCII SQLite table identifier collisions (appends deterministic short hash suffix)
  - Absolute path leaks in workspace metadata (rel_path_or_str stores portable workspace-relative paths)
"""
from __future__ import annotations

import codecs
import csv
import datetime as dt
import hashlib
import io
import json
import re
import sqlite3
import sys
from pathlib import Path
from typing import Any, Iterable, Sequence

_SCRIPT_DIR = Path(__file__).resolve().parent
if str(_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_DIR))

import constants  # noqa: E402
import yaml_lite  # noqa: E402

try:
    csv.field_size_limit(min(sys.maxsize, constants.CSV_FIELD_SIZE_LIMIT))
except (OverflowError, ValueError):
    pass

# ---------------------------------------------------------------------------
# 1. Hashing, Timestamps & Path Helpers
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


def rel_path_or_str(path: Path | str, workspace: Path | str) -> str:
    """Return portable POSIX workspace-relative path when inside workspace, else resolved path string."""
    ws = Path(workspace).resolve()
    p = Path(path)
    if not p.is_absolute():
        p = (ws / p).resolve()
    else:
        p = p.resolve()
    try:
        return p.relative_to(ws).as_posix()
    except ValueError:
        return str(p)


def format_error_payload(
    error: str,
    next_step: str,
    code: str | None = None,
    **extra: Any,
) -> dict[str, Any]:
    """Build a structured, Agent-friendly error JSON payload with an actionable `next_step`."""
    payload: dict[str, Any] = {"ok": False}
    if code:
        payload["code"] = code
    payload["error"] = error
    payload["next_step"] = next_step
    payload.update(extra)
    return payload


# ---------------------------------------------------------------------------
# 2. Evidence Grading & Anti-Rubber-Stamp Helpers
# ---------------------------------------------------------------------------


def weakest_grade(grades: Iterable[str]) -> str:
    """Compute weakest evidence grade across inputs (weakest-link rule). Empty -> 'Z'."""
    normalized = [str(g).strip().upper() for g in grades if str(g).strip()]
    if not normalized:
        return "Z"
    for g in normalized:
        if g not in constants.EVIDENCE_RANK:
            raise ValueError(f"Invalid evidence grade: {g!r}. Expected one of {constants.EVIDENCE_GRADES}")
    return min(normalized, key=lambda g: constants.EVIDENCE_RANK[g])


def allowed_conclusions_for_grade(grade: str) -> tuple[str, ...]:
    """Return allowed conclusion statuses given the weakest supporting evidence grade."""
    g = str(grade).strip().upper()
    if g not in constants.EVIDENCE_RANK:
        raise ValueError(f"Invalid evidence grade: {grade!r}")
    rank = constants.EVIDENCE_RANK[g]
    if rank >= constants.EVIDENCE_RANK["B"]:
        return ("holds", "conditional", "not_holds", "undetermined")
    if rank >= constants.EVIDENCE_RANK["C"]:
        return ("conditional", "not_holds", "undetermined")
    return ("undetermined", "not_holds")


def can_claim_holds(grade: str) -> bool:
    """Only evidence grade >= B ('S', 'A', 'B') may support conclusion_status='holds'."""
    g = str(grade).strip().upper()
    if g not in constants.EVIDENCE_RANK:
        raise ValueError(f"Invalid evidence grade: {grade!r}")
    return constants.EVIDENCE_RANK[g] >= constants.EVIDENCE_RANK["B"]


def is_rubber_stamp_approval(statement: str) -> bool:
    """Return True if an approval statement is empty or purely non-substantive filler."""
    if not statement or not isinstance(statement, str):
        return True
    cleaned = re.sub(r"[\s\.,!?;:，。！？；：、\-_~`'\"()（）\[\]【】]+", " ", statement).strip().lower()
    if not cleaned:
        return True
    if cleaned in constants.RUBBER_STAMP_PHRASES:
        return True
    tokens = [t for t in cleaned.split(" ") if t]
    if tokens and all(t in constants.RUBBER_STAMP_PHRASES for t in tokens):
        return True
    compact = cleaned.replace(" ", "")
    if compact in constants.RUBBER_STAMP_PHRASES:
        return True
    rem = compact
    for phrase in sorted(constants.RUBBER_STAMP_PHRASES, key=len, reverse=True):
        if len(phrase) >= 2 and phrase in rem:
            rem = rem.replace(phrase, "")
    if len(rem) < 2:
        return True
    if len(compact) < 4:
        return True
    return False


# ---------------------------------------------------------------------------
# 3. SQLite & Safe Identifier Helpers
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
    """Ensure a SQL table/column identifier is safe and collision-free for non-ASCII names."""
    raw = str(name or "").strip()
    if not raw:
        raise ValueError("SQL identifier cannot be empty")
    if _SAFE_IDENT_RE.match(raw):
        return raw
    cleaned = re.sub(r"[^A-Za-z0-9_]", "_", raw)
    cleaned = re.sub(r"_+", "_", cleaned).strip("_")
    digest = hashlib.sha1(raw.encode("utf-8")).hexdigest()[:8]
    if not cleaned:
        result = f"t_{digest}"
    else:
        if not (cleaned[0].isalpha() or cleaned[0] == "_"):
            cleaned = "t_" + cleaned
        result = f"{cleaned}_{digest}"
    if not _SAFE_IDENT_RE.match(result):
        raise ValueError(f"Unsafe SQL identifier: {name!r}")
    return result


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


# ---------------------------------------------------------------------------
# 4. Hardened Encoding & Tabular Data Loader
# ---------------------------------------------------------------------------


def _can_decode_incremental(data: bytes, encoding: str, is_eof: bool) -> bool:
    """Test whether `data` decodes cleanly under `encoding` without failing on truncated trailing bytes."""
    dec = codecs.getincrementaldecoder(encoding)(errors="strict")
    try:
        dec.decode(data, final=is_eof)
        return True
    except UnicodeDecodeError:
        return False


def _score_lossy_encoding(chunks: list[tuple[bytes, bool]], encoding: str) -> tuple[int, int]:
    """Return (valid_non_ascii_lines, -replacement_char_count) to rank UTF-8 vs GB18030 when stray corrupt bytes exist."""
    valid_non_ascii = 0
    repl_chars = 0
    for chunk, _ in chunks:
        for b_ln in chunk.splitlines():
            if b_ln.isascii():
                continue
            try:
                b_ln.decode(encoding)
                valid_non_ascii += 1
            except UnicodeDecodeError:
                repl_chars += b_ln.decode(encoding, errors="replace").count("\ufffd")
    return valid_non_ascii, -repl_chars


def detect_encoding(path: Path | str, sample_bytes: int = constants.ENCODING_SAMPLE_BYTES) -> str:
    """Auto-detect file text encoding among utf-8-sig, utf-8, gb18030.

    Uses incremental decoding so truncating mid-character at `sample_bytes` (e.g. >128KB UTF-8 CJK CSVs)
    never triggers false fallback. NEVER silently falls back to latin-1 when stray bad bytes appear in
    a UTF-8/GB18030 file — ranks utf-8 vs gb18030 by valid non-ASCII lines and replacement count instead.
    """
    p = Path(path)
    file_size = p.stat().st_size
    if file_size == 0:
        return "utf-8"

    with p.open("rb") as fh:
        head = fh.read(sample_bytes)
        if head.startswith(b"\xef\xbb\xbf"):
            return "utf-8-sig"

        chunks_to_check: list[tuple[bytes, bool]] = [(head, file_size <= sample_bytes)]

        if file_size > sample_bytes:
            if head.isascii():
                remaining_budget = min(file_size - sample_bytes, constants.ENCODING_SCAN_EXTRA_BYTES)
                extra = fh.read(remaining_budget)
                if extra and not extra.isascii():
                    first_nl = extra.find(b"\n")
                    aligned = extra[first_nl + 1 :] if first_nl != -1 else extra
                    if aligned:
                        chunks_to_check.append((aligned, (sample_bytes + len(extra)) >= file_size))
            else:
                tail_len = min(65536, file_size - sample_bytes)
                if tail_len > 0:
                    fh.seek(file_size - tail_len)
                    tail = fh.read(tail_len)
                    first_nl = tail.find(b"\n")
                    aligned_tail = tail[first_nl + 1 :] if first_nl != -1 else tail
                    if aligned_tail:
                        chunks_to_check.append((aligned_tail, True))

    for enc in ("utf-8", "gb18030"):
        if all(_can_decode_incremental(chunk, enc, is_eof) for chunk, is_eof in chunks_to_check):
            return enc

    # Isolated corrupt bytes in an otherwise UTF-8 or GB18030 file: NEVER fall back to latin-1!
    utf8_score = _score_lossy_encoding(chunks_to_check, "utf-8")
    gb_score = _score_lossy_encoding(chunks_to_check, "gb18030")
    return "utf-8" if utf8_score >= gb_score else "gb18030"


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
    try:
        text = p.read_text(encoding=enc, errors="strict")
    except UnicodeDecodeError:
        text = p.read_text(encoding=enc, errors="replace")
        repl_cnt = text.count("\ufffd")
        print(
            f"[WARN] load_rows({p.name}): decoded with {enc} using errors='replace' "
            f"({repl_cnt} replacement char(s)); run eda_probe_v2.py --stage-table to quarantine corrupt lines.",
            file=sys.stderr,
        )
    delim = "\t" if p.suffix.lower() == ".tsv" else detect_delimiter(text[:8192])
    reader = csv.DictReader(io.StringIO(text), delimiter=delim)
    cols = [c.strip() for c in (reader.fieldnames or [])]
    rows: list[dict[str, Any]] = []
    for raw_r in reader:
        clean_r = {k.strip(): v for k, v in raw_r.items() if k is not None}
        rows.append(clean_r)
    return cols, rows


# ---------------------------------------------------------------------------
# 5. Workspace Control Plane Helpers
# ---------------------------------------------------------------------------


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
    data = yaml_lite.load_yaml(spec_path)
    return data if isinstance(data, dict) else {}


def save_spec(workspace: Path | str, spec: dict[str, Any]) -> Path:
    spec_path = control_dir(workspace) / "study_spec.yaml"
    return yaml_lite.dump_yaml(spec, spec_path)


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


def load_raw_manifest(workspace: Path | str) -> list[dict[str, Any]]:
    """Read raw_manifest.json from _control/raw_manifest.json (falling back to legacy 00_raw/raw_manifest.json)."""
    ws = Path(workspace).resolve()
    for cand in (control_dir(ws) / "raw_manifest.json", ws / "00_raw" / "raw_manifest.json"):
        if cand.exists():
            data = json.loads(cand.read_text(encoding="utf-8"))
            return data if isinstance(data, list) else []
    return []
