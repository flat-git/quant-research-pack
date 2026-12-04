#!/usr/bin/env python3
"""Claude Code Hooks delivery & governance gate interceptor.

Strictly Python 3.9+ standard library only (zero third-party dependencies).
Implements Claude Code Hooks exit code 2 (blocking gate) whenever an agent
attempts to:
  1. Write, edit, overwrite, or redirect into `05_delivery/report.{md,html,pdf}`
     (case-insensitive, excluding `*.tpl.md`) without a fresh, passing,
     non-stale, hash-matching `04_analysis/audit_report.json`;
  2. Directly write, edit, or shell-overwrite tamper-sensitive governance files
     `04_analysis/audit_report.json` or `_control/state.json` outside the
     official Python CLI scripts (`verify_factsheet_v2.py`, `state_and_gates.py`).

Security properties (best-effort defense-in-depth):
  - Trusted-directory script allowlist: resolves script path via `Path.resolve()`
    and requires it to live inside the real `scripts/` or `.claude/hooks/` dir
    (blocks `python3 /tmp/compile_report.py` and symlink escapes).
  - Blocks `python3 -` (stdin script execution, e.g. `python3 - <<EOF`) as well
    as `-c` / `-m` touching protected targets.
  - Quote-aware shell splitting (`;`, `&&`, `||`, `|`, `&`, `\\n`) + `cd`/`pushd`/
    `popd` directory stack + variable assignment tracking (`F=...; echo > $F`) +
    glob/brace/unexpanded-`$` checks (`05_deliver?/report.md`, `{report,x}.md`).
  - Covers `Write`, `Edit`, `MultiEdit`, `NotebookEdit`, and `Bash`.
  - `Path.resolve()` + case-insensitive filename matching (blocks `Report.md`).
  - Fail-closed: empty/malformed stdin JSON, NUL bytes, or runtime errors write
    diagnostics to stderr and return exit code 2.
"""

from __future__ import annotations

import argparse
import fnmatch
import hashlib
import json
import os
import re
import shlex
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple


DELIVERY_PROTECTED_NAMES = ("report.md", "report.html", "report.pdf")
GOVERNANCE_PROTECTED_PAIRS = (
    ("04_analysis", "audit_report.json"),
    ("_control", "state.json"),
)
PROTECTED_REL_TARGETS = (
    "05_delivery/report.md",
    "05_delivery/report.html",
    "05_delivery/report.pdf",
    "04_analysis/audit_report.json",
    "_control/state.json",
)
PROTECTED_DIR_NAMES = ("05_delivery", "04_analysis", "_control")

# Scripts permitted ONLY when resolved inside trusted scripts/ or .claude/hooks/
WHITELISTED_PIPELINE_SCRIPTS = {
    "compile_report.py",
    "verify_factsheet_v2.py",
    "state_and_gates.py",
    "hook_gate.py",
    "pack_relay.py",
    "init_study.py",
    "eda_probe_v2.py",
    "align_apply.py",
    "conservation_bridge.py",
    "stratified_audit_v2.py",
}

PYTHON_BIN_RE = re.compile(r"^python(?:3(?:\.\d+)?)?(?:\.exe)?$", re.IGNORECASE)
SAFE_PYTHON_FLAGS = {"-B", "-u", "-E", "-s", "-O", "-OO", "-I", "-S", "-q", "-v"}

READONLY_SHELL_CMDS = {
    "cat",
    "head",
    "tail",
    "less",
    "more",
    "grep",
    "egrep",
    "fgrep",
    "rg",
    "ls",
    "wc",
    "stat",
    "shasum",
    "sha256sum",
    "md5",
    "md5sum",
    "diff",
    "file",
    "test",
    "[",
    "pwd",
    "dirname",
    "basename",
    "realpath",
    "readlink",
}

PROTECTED_HINT_RE = re.compile(
    r"(?:05_deliver|04_analys|_control|report\.(?:md|html|pdf)|audit_report|state\.json)",
    re.IGNORECASE,
)

HOOK_SELF_DIR = Path(__file__).resolve().parent
HOOK_PACK_SCRIPTS_DIR = Path(__file__).resolve().parents[2] / "scripts"


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _safe_resolve(raw_path: str, base_dir: Path) -> Path:
    if "\x00" in raw_path or "\x00" in str(base_dir):
        raise ValueError("Path contains NUL byte")
    p = Path(raw_path)
    full = p if p.is_absolute() else (base_dir / p)
    return full.resolve(strict=False)


def _trusted_script_dirs(cwd: Path) -> Set[Path]:
    """Return resolved trusted `scripts/` and `.claude/hooks/` directories."""
    dirs: Set[Path] = {
        HOOK_SELF_DIR,
        HOOK_PACK_SCRIPTS_DIR.resolve(strict=False),
        (cwd / "scripts").resolve(strict=False),
        (cwd / ".claude" / "hooks").resolve(strict=False),
    }
    proj_env = os.environ.get("CLAUDE_PROJECT_DIR", "").strip()
    if proj_env and "\x00" not in proj_env:
        proj_p = Path(proj_env).resolve(strict=False)
        dirs.add((proj_p / "scripts").resolve(strict=False))
        dirs.add((proj_p / ".claude" / "hooks").resolve(strict=False))
    return dirs


def _norm_parts_lower(path: Path) -> List[str]:
    return [part.lower() for part in path.parts]


def _is_protected_delivery_path(path: Path) -> bool:
    parts = _norm_parts_lower(path)
    if not parts:
        return False
    name = parts[-1]
    if name.endswith(".tpl.md"):
        return False
    if name not in DELIVERY_PROTECTED_NAMES:
        return False
    return len(parts) >= 2 and parts[-2] == "05_delivery"


def _is_protected_governance_path(path: Path) -> bool:
    parts = _norm_parts_lower(path)
    if len(parts) < 2:
        return False
    return (parts[-2], parts[-1]) in GOVERNANCE_PROTECTED_PAIRS


def _infer_workspace_from_report(report_path: Path) -> Path:
    resolved = report_path.resolve(strict=False)
    if resolved.parent.name.lower() == "05_delivery":
        return resolved.parent.parent
    for parent in resolved.parents:
        if (parent / "04_analysis").exists() or (parent / "_control").exists():
            return parent
    return resolved.parent


def _extract_expected_hashes(audit: Dict[str, Any]) -> Dict[str, str]:
    """Extract report hashes from audit_report.json supporting flat & nested schemas."""
    found: Dict[str, str] = {}

    def _pick(obj: Any, keys: Tuple[str, ...]) -> Optional[str]:
        if not isinstance(obj, dict):
            return None
        for k in keys:
            val = obj.get(k)
            if isinstance(val, str) and len(val.strip()) >= 16:
                return val.strip().lower()
        return None

    md_keys = ("report_sha256", "report_md_sha256", "report_hash", "md_sha256")
    html_keys = ("report_html_sha256", "html_sha256")

    containers = [
        audit,
        audit.get("inputs"),
        audit.get("hashes"),
        audit.get("artifacts"),
        audit.get("artifact_hashes"),
        audit.get("files"),
        audit.get("metadata"),
    ]
    for box in containers:
        if "md" not in found:
            val = _pick(box, md_keys)
            if val:
                found["md"] = val
        if "html" not in found:
            val = _pick(box, html_keys)
            if val:
                found["html"] = val
    return found


def verify_delivery_gate(
    workspace: Path,
    report_path: Optional[Path] = None,
    audit_path: Optional[Path] = None,
    proposed_content: Optional[str] = None,
) -> Tuple[bool, List[str], Dict[str, Any]]:
    reasons: List[str] = []
    ws = workspace.resolve(strict=False)
    audit_file = (
        audit_path.resolve(strict=False)
        if audit_path
        else (ws / "04_analysis" / "audit_report.json")
    )
    target_report = (
        report_path.resolve(strict=False)
        if report_path
        else (ws / "05_delivery" / "report.md")
    )

    if not audit_file.exists():
        reasons.append(
            f"AUDIT_MISSING: 未找到盲检回执 {audit_file}。"
            "请先经 compile_report.py 编译并运行 verify_factsheet_v2.py 生成通过的 audit_report.json。"
        )
        return False, reasons, {"audit_file": str(audit_file), "report_file": str(target_report)}

    try:
        audit_data = json.loads(audit_file.read_text(encoding="utf-8"))
    except Exception as exc:
        reasons.append(f"AUDIT_INVALID_JSON: 无法解析 {audit_file}: {exc}")
        return False, reasons, {"audit_file": str(audit_file)}

    if not isinstance(audit_data, dict):
        reasons.append(f"AUDIT_MALFORMED: {audit_file} 根对象必须为 JSON object。")
        return False, reasons, {"audit_file": str(audit_file)}

    if audit_data.get("passed") is not True:
        violations = audit_data.get("violations") or []
        v_count = len(violations) if isinstance(violations, list) else "unknown"
        reasons.append(
            f"AUDIT_NOT_PASSED: {audit_file} 显示 passed={audit_data.get('passed')!r} "
            f"（违规项数={v_count}），禁止写入或交付未通过校验的报告。"
        )
    if audit_data.get("stale") is True:
        reasons.append(
            f"AUDIT_STALE: {audit_file} 标记 stale=true，上游资产已变更，请重新编译并重跑 verify_factsheet_v2.py。"
        )

    state_file = ws / "_control" / "state.json"
    if state_file.exists():
        try:
            state_data = json.loads(state_file.read_text(encoding="utf-8"))
            if isinstance(state_data, dict):
                if (
                    state_data.get("stale") is True
                    or state_data.get("is_stale") is True
                    or state_data.get("status") == "STALE"
                ):
                    reasons.append(
                        "UPSTREAM_STALE: _control/state.json 存在陈旧上游依赖，请先重算并重跑 verify_factsheet_v2.py。"
                    )
                stale_assets = state_data.get("stale_assets") or state_data.get("stale_reasons")
                if isinstance(stale_assets, list) and len(stale_assets) > 0:
                    reasons.append(
                        f"UPSTREAM_STALE_ASSETS: 存在未刷新陈旧资产 {stale_assets}，禁止交付。"
                    )
        except Exception as exc:
            reasons.append(f"STATE_INVALID_JSON: 无法解析 {state_file}: {exc}")

    expected_hashes = _extract_expected_hashes(audit_data)
    if not expected_hashes:
        reasons.append(
            "AUDIT_HASH_MISSING: audit_report.json 缺少 report_sha256 哈希指纹，无法核验当前报告与盲检回执一致。"
        )
    else:
        is_html = target_report.name.lower().endswith(".html")
        if is_html and "html" in expected_hashes:
            expected_h = expected_hashes["html"]
            if proposed_content is not None:
                actual_h = sha256_bytes(proposed_content.encode("utf-8"))
            elif target_report.exists():
                actual_h = sha256_file(target_report)
            else:
                actual_h = ""
            if not actual_h or actual_h != expected_h:
                reasons.append(
                    f"REPORT_HASH_MISMATCH: report.html 内容哈希 ({actual_h or 'MISSING'}) "
                    f"与 audit_report.json 记录 ({expected_h}) 不一致（疑似改稿未重检）。"
                )
        else:
            expected_h = expected_hashes.get("md", "")
            md_target = (
                (ws / "05_delivery" / "report.md")
                if (is_html and proposed_content is None)
                else target_report
            )
            if proposed_content is not None and not is_html:
                actual_h = sha256_bytes(proposed_content.encode("utf-8"))
            elif md_target.exists():
                actual_h = sha256_file(md_target)
            else:
                actual_h = ""
            if not expected_h:
                reasons.append("AUDIT_HASH_MISSING: audit_report.json 缺少 report_sha256。")
            elif not actual_h:
                reasons.append(
                    f"REPORT_FILE_MISSING: 未找到已编译报告 {md_target}，禁止跳过 compile_report.py 与 verify_factsheet_v2.py 直接交付。"
                )
            elif actual_h != expected_h:
                reasons.append(
                    f"REPORT_HASH_MISMATCH: {md_target.name} 当前 SHA-256 ({actual_h[:16]}...) "
                    f"与 audit_report.json 记录 ({expected_h[:16]}...) 不一致——检测到改稿未重检，已拦截。"
                )
            elif is_html and proposed_content is not None:
                reasons.append(
                    "DIRECT_HTML_WRITE_BLOCKED: 禁止直接手写覆盖 05_delivery/report.html；"
                    "请修改 report.tpl.md 后经 compile_report.py 编译并重跑 verify_factsheet_v2.py。"
                )

    info = {
        "workspace": str(ws),
        "audit_file": str(audit_file),
        "report_file": str(target_report),
        "passed": len(reasons) == 0,
    }
    return len(reasons) == 0, reasons, info


def _split_shell_segments(cmd: str) -> Tuple[List[str], bool, bool]:
    """Quote-aware shell splitter.

    Returns (segments, has_chain_or_pipe, has_subshell).
    Strips unquoted `# ...` comments to end-of-line and splits on unquoted
    `;`, `&&`, `||`, `|`, `&`, and newlines.
    """
    segments: List[str] = []
    buf: List[str] = []
    in_single = False
    in_double = False
    escape = False
    has_chain_or_pipe = False
    has_subshell = False

    i = 0
    n = len(cmd)
    while i < n:
        ch = cmd[i]

        if escape:
            buf.append(ch)
            escape = False
            i += 1
            continue

        if ch == "\\" and not in_single:
            buf.append(ch)
            escape = True
            i += 1
            continue

        if ch == "'" and not in_double:
            in_single = not in_single
            buf.append(ch)
            i += 1
            continue

        if ch == '"' and not in_single:
            in_double = not in_double
            buf.append(ch)
            i += 1
            continue

        if not in_single:
            if ch == "`":
                has_subshell = True
            elif ch == "$" and i + 1 < n and cmd[i + 1] == "(":
                has_subshell = True
            elif not in_double and ch in ("<", ">") and i + 1 < n and cmd[i + 1] == "(":
                has_subshell = True

        if not in_single and not in_double:
            if ch == "#" and (not buf or buf[-1].isspace()):
                while i < n and cmd[i] != "\n":
                    i += 1
                continue

            if ch in ("\n", ";"):
                seg = "".join(buf).strip()
                if seg:
                    segments.append(seg)
                buf = []
                has_chain_or_pipe = True
                i += 1
                continue

            if ch == "&":
                prev_ch = cmd[i - 1] if i > 0 else ""
                next_ch = cmd[i + 1] if i + 1 < n else ""
                if prev_ch == ">" or next_ch == ">":
                    buf.append(ch)
                    i += 1
                    continue
                seg = "".join(buf).strip()
                if seg:
                    segments.append(seg)
                buf = []
                has_chain_or_pipe = True
                i += 2 if next_ch == "&" else 1
                continue

            if ch == "|":
                prev_ch = cmd[i - 1] if i > 0 else ""
                next_ch = cmd[i + 1] if i + 1 < n else ""
                if prev_ch == ">":
                    buf.append(ch)
                    i += 1
                    continue
                seg = "".join(buf).strip()
                if seg:
                    segments.append(seg)
                buf = []
                has_chain_or_pipe = True
                i += 2 if next_ch == "|" else 1
                continue

        buf.append(ch)
        i += 1

    tail = "".join(buf).strip()
    if tail:
        segments.append(tail)

    return segments, has_chain_or_pipe, has_subshell


def _segment_has_redirection(seg: str) -> bool:
    """Return True if segment contains any unquoted shell redirection operator."""
    in_single = False
    in_double = False
    escape = False
    for ch in seg:
        if escape:
            escape = False
            continue
        if ch == "\\" and not in_single:
            escape = True
            continue
        if ch == "'" and not in_double:
            in_single = not in_single
            continue
        if ch == '"' and not in_single:
            in_double = not in_double
            continue
        if not in_single and not in_double and ch in (">", "<"):
            return True
    return False


def _extract_redirection_targets(seg: str) -> List[str]:
    """Extract file targets following unquoted output redirections (`>`, `>>`, `>|`, `&>`, `<>`)."""
    targets: List[str] = []
    out: List[str] = []
    in_single = False
    in_double = False
    escape = False
    i = 0
    n = len(seg)
    while i < n:
        ch = seg[i]
        if escape:
            out.append(ch)
            escape = False
            i += 1
            continue
        if ch == "\\" and not in_single:
            out.append(ch)
            escape = True
            i += 1
            continue
        if ch == "'" and not in_double:
            in_single = not in_single
            out.append(ch)
            i += 1
            continue
        if ch == '"' and not in_single:
            in_double = not in_double
            out.append(ch)
            i += 1
            continue
        if not in_single and not in_double:
            if ch == ">" or (ch == "&" and i + 1 < n and seg[i + 1] == ">") or (
                ch == "<" and i + 1 < n and seg[i + 1] == ">"
            ):
                if out and out[-1].isdigit() and (len(out) == 1 or out[-2].isspace()):
                    out.pop()
                j = i + 1
                if j < n and seg[j] in (">", "|", "&"):
                    j += 1
                if seg[i:j].endswith("&") and j < n and seg[j].isdigit():
                    out.append(" ")
                    i = j + 1
                    continue
                out.append(" __REDIR__ ")
                i = j
                continue
        out.append(ch)
        i += 1

    try:
        toks = shlex.split("".join(out), posix=True)
    except ValueError:
        toks = "".join(out).split()

    for idx, tok in enumerate(toks):
        if tok == "__REDIR__" and idx + 1 < len(toks):
            targets.append(toks[idx + 1])
    return targets


def _expand_simple_braces(token: str) -> List[str]:
    """Expand a single level of shell brace patterns like `05_delivery/{report,x}.md`."""
    m = re.search(r"\{([^{}]+)\}", token)
    if not m or "," not in m.group(1):
        return [token]
    prefix = token[: m.start()]
    suffix = token[m.end() :]
    results: List[str] = []
    for part in m.group(1).split(","):
        results.append(prefix + part + suffix)
    return results


def _expand_env_vars(token: str, env_vars: Dict[str, str]) -> str:
    """Substitute tracked shell variable assignments ($VAR / ${VAR})."""
    if "$" not in token or not env_vars:
        return token

    def _repl(match: re.Match[str]) -> str:
        name = match.group(1) or match.group(2)
        return env_vars.get(name, match.group(0))

    return re.sub(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}|\$([A-Za-z_][A-Za-z0-9_]*)", _repl, token)


def _dynamic_pattern_matches_protected(
    raw_token: str,
    cur_cwd: Path,
    env_vars: Dict[str, str],
    is_redirection_target: bool = False,
) -> Optional[str]:
    """Detect unexpanded `$`, `*`, `?`, `{` patterns that may match protected paths."""
    expanded = _expand_env_vars(raw_token, env_vars)
    if expanded != raw_token:
        resolved = _safe_resolve(expanded, cur_cwd)
        if _is_protected_governance_path(resolved):
            return f"GOVERNANCE_FILE_PROTECTED: 变量展开命中受保护治理文件 {resolved}。"
        if _is_protected_delivery_path(resolved):
            return f"BASH_DELIVERY_WRITE_BLOCKED: 变量展开命中受保护交付报告 {resolved}。"

    if not any(ch in expanded for ch in ("$", "*", "?", "{", "[")):
        return None

    # Expand simple braces and test concrete hits first
    variants = _expand_simple_braces(expanded)
    for var in variants:
        if not any(ch in var for ch in ("$", "*", "?", "{", "[")):
            resolved = _safe_resolve(var, cur_cwd)
            if _is_protected_governance_path(resolved) or _is_protected_delivery_path(resolved):
                return f"BASH_BRACE_EXPANSION_BLOCKED: 花括号展开命中受保护路径 {resolved}。"

    # Any redirection target containing an unexpanded `$` variable cannot be statically proven safe
    if is_redirection_target and "$" in expanded:
        return (
            f"DYNAMIC_REDIRECT_BLOCKED: 重定向目标包含未展开环境变量 `{raw_token}`，"
            "无法证明不写入受保护报告或治理文件，已拦截。"
        )

    cwd_lower = cur_cwd.name.lower()
    in_protected_dir = cwd_lower in PROTECTED_DIR_NAMES

    for var in variants:
        v_low = var.replace("\\", "/").strip().lower()
        # Strip leading ./ or relative prefix for pattern testing
        v_clean = v_low.lstrip("./")
        # Convert `$VAR` / `${VAR}` into `*` for conservative glob matching
        glob_pat = re.sub(r"\$\{[^}]+\}|\$[A-Za-z_][A-Za-z0-9_]*", "*", v_clean)
        # Convert unexpanded `{...}` into `*`
        glob_pat = re.sub(r"\{[^}]*\}", "*", glob_pat)

        # Avoid overly broad lone `*` on ordinary non-redirect arguments unless inside a protected dir
        if not is_redirection_target and not in_protected_dir and glob_pat in ("*", "*/*", "**"):
            continue

        for target in PROTECTED_REL_TARGETS:
            t_dir, t_file = target.split("/", 1)
            # Match full relative path (e.g. `05_deliver?/report.md`, `05_delivery/rep*.md`, `*/report.md`)
            if "/" in glob_pat:
                if fnmatch.fnmatchcase(target, glob_pat) or fnmatch.fnmatchcase(
                    target, glob_pat.lstrip("/")
                ):
                    return (
                        f"BASH_DYNAMIC_PATH_BLOCKED: 动态通配/变量参数 `{raw_token}` 可能匹配受保护路径 `{target}`。"
                    )
                # Also match when path has a leading workspace prefix like `ws/05_deliver?/report.md`
                tail_parts = glob_pat.split("/")
                if len(tail_parts) >= 2:
                    tail_two = "/".join(tail_parts[-2:])
                    if fnmatch.fnmatchcase(target, tail_two):
                        return (
                            f"BASH_DYNAMIC_PATH_BLOCKED: 动态通配/变量参数 `{raw_token}` 可能匹配受保护路径 `{target}`。"
                        )
            else:
                # Single filename pattern (e.g. `rep*.md` when inside 05_delivery, or explicit `report*` / `audit_report*` / `state.json*`)
                if in_protected_dir and cwd_lower == t_dir and fnmatch.fnmatchcase(t_file, glob_pat):
                    return (
                        f"BASH_DYNAMIC_PATH_BLOCKED: 当前位于 `{cwd_lower}/` 且动态参数 `{raw_token}` 可能匹配 `{target}`。"
                    )
                if (
                    is_redirection_target
                    or any(k in v_low for k in ("05_deliver", "04_analys", "_control", "report", "audit_report", "state.json"))
                ) and fnmatch.fnmatchcase(t_file, glob_pat):
                    return (
                        f"BASH_DYNAMIC_PATH_BLOCKED: 动态通配/变量参数 `{raw_token}` 可能匹配受保护文件 `{t_file}`。"
                    )

    return None


def _inspect_python_invocation(
    argv: List[str],
    idx: int,
    cwd: Path,
    has_redirection: bool,
    is_single_unchained: bool,
) -> Tuple[Optional[bool], Optional[str]]:
    """Inspect a python/python3 segment.

    Returns:
      (True, None)        -> Clean, trusted single-command whitelisted pipeline script (allow).
      (False, reason_str) -> Definitely blocked (untrusted path, `python3 -`, misused script).
      (None, None)        -> Not a whitelisted script; continue normal argument/path checks.
    """
    trusted_dirs = _trusted_script_dirs(cwd)
    p_idx = idx + 1

    # Walk safe interpreter flags; catch `-`, stdin redirects (`<<EOF`/`<`), `-c`, `-m`
    while p_idx < len(argv):
        tok = argv[p_idx]
        if tok == "-" or tok.startswith("-<") or tok.startswith("<"):
            return (
                False,
                "PYTHON_STDIN_EXEC_BLOCKED: 禁止通过 `python -` 或标准输入重定向执行未审计脚本（如 `python3 - <<EOF`）。",
            )
        if tok in ("-c", "-m") or tok.startswith("-c") or tok.startswith("-m"):
            return None, None
        if tok.startswith("-"):
            if tok in SAFE_PYTHON_FLAGS:
                p_idx += 1
                continue
            return None, None
        break

    if p_idx >= len(argv):
        if not is_single_unchained:
            return (
                False,
                "PYTHON_STDIN_EXEC_BLOCKED: 禁止在管道中通过无脚本参数的 `python` 从标准输入执行未审计代码。",
            )
        return None, None

    script_arg = argv[p_idx]
    script_name = Path(script_arg).name.lower()
    resolved_script = _safe_resolve(script_arg, cwd)

    if script_name in WHITELISTED_PIPELINE_SCRIPTS:
        if resolved_script.parent not in trusted_dirs:
            return (
                False,
                f"UNTRUSTED_SCRIPT_PATH: 拒绝执行位于受信任 `scripts/` 或 `.claude/hooks/` 目录之外的同名脚本 `{resolved_script}`。",
            )

        if not is_single_unchained or has_redirection:
            # Chained or redirected even with trusted script -> inspect remaining segments normally
            return None, None

        # Verify script arguments do not abuse one script to overwrite another script's protected target
        rest_args = argv[p_idx + 1 :]
        for a in rest_args:
            cand = a.split("=", 1)[1] if ("=" in a and a.startswith("-")) else a
            if cand.startswith("-"):
                continue
            resolved_arg = _safe_resolve(cand, cwd)
            if script_name == "compile_report.py" and _is_protected_governance_path(resolved_arg):
                return (
                    False,
                    f"GOVERNANCE_FILE_PROTECTED: compile_report.py 不允许写入受保护治理文件 {resolved_arg}。",
                )
            if (
                script_name not in ("compile_report.py", "verify_factsheet_v2.py", "hook_gate.py", "pack_relay.py")
                and _is_protected_delivery_path(resolved_arg)
            ):
                return (
                    False,
                    f"DELIVERY_MISUSE: {script_name} 不应直接操作交付报告 {resolved_arg}。",
                )
        return True, None

    return None, None


def _candidate_paths_from_token(tok: str) -> List[str]:
    """Extract plausible path substrings from a shell token (handles key=path and inline snippets)."""
    cands: List[str] = []
    if tok:
        cands.append(tok)
    if "=" in tok:
        rhs = tok.split("=", 1)[1].strip("'\"")
        if rhs:
            cands.append(rhs)
    for m in re.finditer(
        r"([A-Za-z0-9_./\\-]*?(?:05_delivery[/\\]report\.(?:md|html|pdf)|04_analysis[/\\]audit_report\.json|_control[/\\]state\.json|report\.(?:md|html|pdf)|audit_report\.json|state\.json))",
        tok,
        flags=re.IGNORECASE,
    ):
        cands.append(m.group(1))
    return cands


def _inspect_bash_command(command: str, cwd: Path) -> Tuple[bool, List[str]]:
    """Inspect a Bash tool command. Returns (allowed, block_reasons)."""
    cmd = command.strip()
    if not cmd:
        return True, []

    base_cwd = _safe_resolve(".", cwd)
    segments, has_chain_or_pipe, has_subshell = _split_shell_segments(cmd)

    # 1. Single unchained python invocation fast-path / untrusted-script check
    if not has_subshell and not has_chain_or_pipe and len(segments) == 1:
        seg0 = segments[0]
        has_redir0 = _segment_has_redirection(seg0)
        try:
            argv0 = shlex.split(seg0, posix=True)
        except ValueError:
            argv0 = []
        idx0 = 0
        while idx0 < len(argv0) and re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", argv0[idx0]):
            idx0 += 1
        if idx0 < len(argv0) and PYTHON_BIN_RE.match(Path(argv0[idx0]).name):
            verdict, py_reason = _inspect_python_invocation(
                argv0, idx0, base_cwd, has_redirection=has_redir0, is_single_unchained=True
            )
            if verdict is True:
                return True, []
            if verdict is False and py_reason:
                return False, [py_reason]

    # 2. Block subshell / command substitution referencing any protected file/dir
    if has_subshell and PROTECTED_HINT_RE.search(cmd):
        return False, [
            "BASH_SUBSHELL_BLOCKED: 命令包含子命令替换 (`...` / $(...)) 且涉及受保护路径"
            "（05_delivery/report.*、04_analysis/audit_report.json 或 _control/state.json），已拦截。"
        ]

    # 3. Walk every segment while tracking `cd`/`pushd`/`popd` and shell variable assignments
    cur_cwd = base_cwd
    dir_stack: List[Path] = []
    env_vars: Dict[str, str] = {}
    reasons: List[str] = []

    for seg in segments:
        if not seg:
            continue

        # Check output redirection targets unconditionally
        redir_targets = _extract_redirection_targets(seg)
        for rt in redir_targets:
            dyn_err = _dynamic_pattern_matches_protected(
                rt, cur_cwd, env_vars, is_redirection_target=True
            )
            if dyn_err:
                reasons.append(dyn_err)
                continue
            resolved = _safe_resolve(rt, cur_cwd)
            if _is_protected_governance_path(resolved):
                reasons.append(
                    f"GOVERNANCE_FILE_PROTECTED: 禁止通过 Shell 重定向覆盖 {resolved}。"
                    "请使用 verify_factsheet_v2.py 或 state_and_gates.py 生成。"
                )
            elif _is_protected_delivery_path(resolved):
                reasons.append(
                    f"BASH_DELIVERY_REDIRECT_BLOCKED: 禁止通过 Shell 重定向直接写入交付报告 {resolved}。"
                    "请编辑 report.tpl.md 后经 scripts/compile_report.py 编译并重跑 verify_factsheet_v2.py。"
                )

        try:
            argv = shlex.split(seg, posix=True)
        except ValueError:
            if PROTECTED_HINT_RE.search(seg):
                reasons.append(
                    f"BASH_PARSE_FAIL_CLOSED: 无法安全解析涉及受保护路径的命令片段: {seg[:120]}"
                )
            continue

        if not argv:
            continue

        # Record leading/standalone VAR=VALUE assignments (e.g. `F=05_delivery/report.md`)
        idx = 0
        while idx < len(argv) and re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", argv[idx]):
            k, v = argv[idx].split("=", 1)
            env_vars[k] = _expand_env_vars(v, env_vars)
            idx += 1
        if idx >= len(argv):
            continue

        cmd_name = Path(argv[idx]).name.lower()

        # Track `export VAR=VALUE`
        if cmd_name == "export":
            for a in argv[idx + 1 :]:
                if "=" in a and re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", a):
                    k, v = a.split("=", 1)
                    env_vars[k] = _expand_env_vars(v, env_vars)
            continue

        # Track `cd`, `pushd`, `popd`
        if cmd_name == "cd":
            if idx + 1 < len(argv) and not argv[idx + 1].startswith("-"):
                target_dir = _expand_env_vars(argv[idx + 1], env_vars)
                cur_cwd = _safe_resolve(target_dir, cur_cwd)
            continue
        if cmd_name == "pushd":
            if idx + 1 < len(argv) and not argv[idx + 1].startswith("-"):
                dir_stack.append(cur_cwd)
                target_dir = _expand_env_vars(argv[idx + 1], env_vars)
                cur_cwd = _safe_resolve(target_dir, cur_cwd)
            continue
        if cmd_name == "popd":
            if dir_stack:
                cur_cwd = dir_stack.pop()
            continue

        # Check python segments inside chained/heredoc commands (catches `python3 - <<EOF`, `python3 /tmp/compile_report.py`)
        if PYTHON_BIN_RE.match(cmd_name):
            verdict, py_reason = _inspect_python_invocation(
                argv, idx, cur_cwd, has_redirection=bool(redir_targets), is_single_unchained=False
            )
            if verdict is False and py_reason:
                reasons.append(py_reason)

        # Pure read-only command with NO redirections in this segment is safe
        if cmd_name in READONLY_SHELL_CMDS and not redir_targets:
            continue

        # Any other command touching a protected or dynamically matching path is blocked
        for tok in argv[idx + 1 :]:
            dyn_err = _dynamic_pattern_matches_protected(
                tok, cur_cwd, env_vars, is_redirection_target=False
            )
            if dyn_err:
                reasons.append(dyn_err)
                continue
            for cand in _candidate_paths_from_token(tok):
                if not cand or cand.startswith("-"):
                    continue
                resolved = _safe_resolve(_expand_env_vars(cand, env_vars), cur_cwd)
                if _is_protected_governance_path(resolved):
                    reasons.append(
                        f"GOVERNANCE_FILE_PROTECTED: 禁止通过 `{cmd_name}` 修改受保护治理文件 {resolved}。"
                    )
                elif _is_protected_delivery_path(resolved):
                    reasons.append(
                        f"BASH_DELIVERY_WRITE_BLOCKED: 禁止通过 `{cmd_name}` 直接写入/覆盖交付报告 {resolved}。"
                        "请编辑 report.tpl.md 后经 scripts/compile_report.py 编译并重跑 verify_factsheet_v2.py。"
                    )

    deduped = list(dict.fromkeys(reasons))
    return len(deduped) == 0, deduped


def _handle_hook_stdin(phase: str) -> int:
    raw = sys.stdin.read()
    if not raw or not raw.strip():
        print(
            "[hook_gate] BLOCKED (exit 2) — FAIL_CLOSED: Claude Code Hook stdin 为空，拒绝放行。",
            file=sys.stderr,
        )
        return 2

    try:
        event = json.loads(raw)
    except json.JSONDecodeError as exc:
        print(
            f"[hook_gate] BLOCKED (exit 2) — FAIL_CLOSED: 无法解析 Claude Code Hook stdin JSON: {exc}",
            file=sys.stderr,
        )
        return 2

    if not isinstance(event, dict):
        print(
            "[hook_gate] BLOCKED (exit 2) — FAIL_CLOSED: Hook stdin JSON 根对象必须为 object。",
            file=sys.stderr,
        )
        return 2

    tool_name = str(event.get("tool_name", "")).strip()
    tool_input = event.get("tool_input") or {}
    if not isinstance(tool_input, dict):
        print(
            "[hook_gate] BLOCKED (exit 2) — FAIL_CLOSED: Hook tool_input 格式非法。",
            file=sys.stderr,
        )
        return 2

    raw_cwd = str(event.get("cwd") or ".")
    cwd = _safe_resolve(raw_cwd, Path.cwd())

    if tool_name in ("Write", "Edit", "MultiEdit", "NotebookEdit"):
        fp = str(
            tool_input.get("file_path")
            or tool_input.get("notebook_path")
            or tool_input.get("path")
            or ""
        ).strip()
        if not fp:
            return 0
        target_path = _safe_resolve(fp, cwd)

        if _is_protected_governance_path(target_path):
            print(
                f"[hook_gate] BLOCKED (exit 2) — GOVERNANCE_FILE_PROTECTED ({tool_name} -> {target_path}):\n"
                "  禁止直接用 Write/Edit/NotebookEdit 修改 04_analysis/audit_report.json 或 _control/state.json。\n"
                "  请仅通过 scripts/verify_factsheet_v2.py 或 scripts/state_and_gates.py 生成和更新。",
                file=sys.stderr,
            )
            return 2

        if not _is_protected_delivery_path(target_path):
            return 0

        if phase == "pre" and tool_name in ("Edit", "MultiEdit", "NotebookEdit"):
            print(
                f"[hook_gate] BLOCKED (exit 2): 禁止直接用 {tool_name} 手改已编译交付物 "
                f"{target_path}。请编辑 05_delivery/report.tpl.md，经 compile_report.py 编译，"
                "再运行 verify_factsheet_v2.py 刷新 04_analysis/audit_report.json。",
                file=sys.stderr,
            )
            return 2

        proposed_content: Optional[str] = None
        if phase == "pre" and tool_name == "Write" and isinstance(tool_input.get("content"), str):
            proposed_content = tool_input["content"]

        ws = _infer_workspace_from_report(target_path)
        ok, reasons, _ = verify_delivery_gate(
            workspace=ws,
            report_path=target_path,
            proposed_content=proposed_content,
        )
        if not ok:
            print(
                f"[hook_gate] BLOCKED (exit 2) — 交付门禁拦截 ({tool_name} -> {target_path}):",
                file=sys.stderr,
            )
            for idx, reason in enumerate(reasons, 1):
                print(f"  {idx}. {reason}", file=sys.stderr)
            print(
                "修复路径: 编辑 report.tpl.md -> 运行 scripts/compile_report.py -> 运行 scripts/verify_factsheet_v2.py 通过校验。",
                file=sys.stderr,
            )
            return 2
        return 0

    if tool_name == "Bash" and phase == "pre":
        cmd = str(tool_input.get("command") or "")
        allowed, reasons = _inspect_bash_command(cmd, cwd)
        if not allowed:
            print("[hook_gate] BLOCKED (exit 2) — Bash 门禁拦截:", file=sys.stderr)
            for idx, reason in enumerate(reasons, 1):
                print(f"  {idx}. {reason}", file=sys.stderr)
            return 2
        return 0

    return 0


def main(argv: Optional[List[str]] = None) -> int:
    try:
        parser = argparse.ArgumentParser(
            description="Claude Code Hooks 交付与治理门禁拦截器（未过检/改稿未重检/篡改回执返回 exit code 2）"
        )
        parser.add_argument(
            "--phase",
            choices=("pre", "post"),
            default="pre",
            help="Hook 触发阶段 (PreToolUse=pre / PostToolUse=post)",
        )
        parser.add_argument("--workspace", help="CLI 直接校验模式：研究工作目录路径")
        parser.add_argument(
            "--report",
            help="CLI 直接校验模式：目标报告路径（默认 <workspace>/05_delivery/report.md）",
        )
        parser.add_argument(
            "--audit",
            help="CLI 直接校验模式：audit_report.json 路径（默认 <workspace>/04_analysis/audit_report.json）",
        )
        args = parser.parse_args(argv)

        if args.workspace or args.report:
            report_p = _safe_resolve(args.report, Path.cwd()) if args.report else None
            ws_p = (
                _safe_resolve(args.workspace, Path.cwd())
                if args.workspace
                else _infer_workspace_from_report(report_p)  # type: ignore[arg-type]
            )
            audit_p = _safe_resolve(args.audit, Path.cwd()) if args.audit else None
            ok, reasons, info = verify_delivery_gate(
                ws_p, report_path=report_p, audit_path=audit_p
            )
            if not ok:
                print("[hook_gate] BLOCKED (exit 2) — 交付门禁未通过:", file=sys.stderr)
                for idx, reason in enumerate(reasons, 1):
                    print(f"  {idx}. {reason}", file=sys.stderr)
                return 2
            print(json.dumps({"status": "PASS", **info}, ensure_ascii=False))
            return 0

        return _handle_hook_stdin(args.phase)
    except SystemExit as exc:
        code = exc.code if isinstance(exc.code, int) else 2
        return code
    except Exception as exc:
        print(
            f"[hook_gate] BLOCKED (exit 2) — FAIL_CLOSED 内部异常: {type(exc).__name__}: {exc}",
            file=sys.stderr,
        )
        return 2


if __name__ == "__main__":
    sys.exit(main())
