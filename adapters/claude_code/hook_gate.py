#!/usr/bin/env python3
"""Claude Code Hooks hard-gate interceptor for quantitative research delivery.

Strictly Python 3.9+ standard library only (zero third-party dependencies).
Implements Claude Code Hooks standard exit code 2 (hard block) whenever an
agent attempts to write, edit, overwrite, or deliver `05_delivery/report.md`
or `05_delivery/report.html` without a fresh, passing, hash-matching
`04_analysis/audit_report.json`.

Supports two modes:
1. Claude Code Hook stdin JSON mode (PreToolUse / PostToolUse):
   Reads hook payload from stdin, inspects Write/Edit/MultiEdit/Bash tool_input.
2. Direct CLI verification mode (for CI / manual verification / testing):
   python3 hook_gate.py --workspace <ws_dir> [--report <path>] [--audit <path>]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


DELIVERY_PROTECTED_NAMES = ("report.md", "report.html", "report.pdf")
ALLOWED_BASH_GENERATORS = (
    "compile_report.py",
    "verify_factsheet_v2.py",
    "hook_gate.py",
    "pack_relay.py",
)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _is_protected_delivery_path(raw_path: str) -> bool:
    norm = raw_path.replace("\\", "/").strip()
    if not norm:
        return False
    # Never block the source template report.tpl.md
    if norm.endswith(".tpl.md"):
        return False
    parts = [p for p in norm.split("/") if p]
    if len(parts) >= 2 and parts[-2] == "05_delivery" and parts[-1] in DELIVERY_PROTECTED_NAMES:
        return True
    if "05_delivery/" in norm and Path(norm).name in DELIVERY_PROTECTED_NAMES:
        return True
    return False


def _infer_workspace_from_report(report_path: Path) -> Path:
    resolved = report_path.resolve()
    if resolved.parent.name == "05_delivery":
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
    ws = workspace.resolve()
    audit_file = audit_path.resolve() if audit_path else (ws / "04_analysis" / "audit_report.json")
    target_report = (
        report_path.resolve() if report_path else (ws / "05_delivery" / "report.md")
    )

    # 1. Check audit_report.json existence & readability
    if not audit_file.exists():
        reasons.append(
            f"AUDIT_MISSING: 未找到盲检回执 {audit_file}。"
            "必须先经 compile_report.py 编译并运行 verify_factsheet_v2.py 生成通过的 audit_report.json。"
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

    # 2. Check passed == True and audit stale flag
    if audit_data.get("passed") is not True:
        violations = audit_data.get("violations") or []
        v_count = len(violations) if isinstance(violations, list) else "unknown"
        reasons.append(
            f"AUDIT_NOT_PASSED: {audit_file} 显示 passed={audit_data.get('passed')!r} "
            f"（违规项数={v_count}），严禁写入或交付未通过校验的报告。"
        )
    if audit_data.get("stale") is True:
        reasons.append(
            f"AUDIT_STALE: {audit_file} 标记 stale=true，上游资产已变更，必须重新编译并重跑 verify_factsheet_v2.py。"
        )

    # 3. Check upstream STALE state in _control/state.json if present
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
                        "UPSTREAM_STALE: _control/state.json 存在陈旧上游依赖，请先重算并重新运行 verify_factsheet_v2.py。"
                    )
                stale_assets = state_data.get("stale_assets") or state_data.get("stale_reasons")
                if isinstance(stale_assets, list) and len(stale_assets) > 0:
                    reasons.append(
                        f"UPSTREAM_STALE_ASSETS: 存在未刷新陈旧资产 {stale_assets}，禁止交付。"
                    )
        except Exception:
            pass

    # 4. Report content hash consistency (detects post-audit edits / 改稿未重检!)
    expected_hashes = _extract_expected_hashes(audit_data)
    if not expected_hashes:
        reasons.append(
            "AUDIT_HASH_MISSING: audit_report.json 缺少 report_sha256 哈希指纹，无法证明当前报告与盲检回执一致。"
        )
    else:
        is_html = target_report.name.endswith(".html")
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
            # When verifying report.html without a separate html hash, also verify sibling report.md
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
                    f"与 audit_report.json 记录 ({expected_h[:16]}...) 不一致——检测到改稿未重检，已硬拦截！"
                )
            elif is_html and proposed_content is not None:
                # Direct manual Write to report.html without matching html hash is blocked
                reasons.append(
                    "DIRECT_HTML_WRITE_BLOCKED: 禁止直接手写覆盖 05_delivery/report.html；"
                    "请修改 report.tpl.md 后经 compile_report.py 编译并重新运行 verify_factsheet_v2.py。"
                )

    info = {
        "workspace": str(ws),
        "audit_file": str(audit_file),
        "report_file": str(target_report),
        "passed": len(reasons) == 0,
    }
    return len(reasons) == 0, reasons, info


def _inspect_bash_command(command: str, cwd: Path) -> Optional[Path]:
    """Detect Bash commands attempting to write/publish protected 05_delivery/report.*."""
    cmd = command.strip()
    if not cmd:
        return None
    # Allow official pipeline scripts to compile and verify reports
    if any(script in cmd for script in ALLOWED_BASH_GENERATORS):
        return None

    m = re.search(
        r"([^\s\"';|&>]*05_delivery/report\.(?:md|html|pdf))\b",
        cmd,
    )
    if not m:
        return None

    # Ignore purely read-only inspection commands (cat/head/tail/less/grep/ls/wc/shasum)
    first_token = cmd.split()[0]
    if first_token in ("cat", "head", "tail", "less", "grep", "rg", "ls", "wc", "stat", "shasum", "sha256sum") and ">" not in cmd:
        return None

    raw_target = m.group(1)
    p = Path(raw_target)
    return p if p.is_absolute() else (cwd / p)


def _handle_hook_stdin(phase: str) -> int:
    raw = sys.stdin.read().strip()
    if not raw:
        return 0
    try:
        event = json.loads(raw)
    except json.JSONDecodeError as exc:
        print(f"[hook_gate] 无法解析 Claude Code Hook stdin JSON: {exc}", file=sys.stderr)
        return 0

    if not isinstance(event, dict):
        return 0

    tool_name = str(event.get("tool_name", "")).strip()
    tool_input = event.get("tool_input") or {}
    if not isinstance(tool_input, dict):
        tool_input = {}
    cwd = Path(str(event.get("cwd") or ".")).resolve()

    target_path: Optional[Path] = None
    proposed_content: Optional[str] = None

    if tool_name in ("Write", "Edit", "MultiEdit"):
        fp = str(tool_input.get("file_path") or tool_input.get("path") or "").strip()
        if not _is_protected_delivery_path(fp):
            return 0
        p = Path(fp)
        target_path = p if p.is_absolute() else (cwd / p)
        if phase == "pre" and tool_name == "Write" and isinstance(tool_input.get("content"), str):
            proposed_content = tool_input["content"]
        elif phase == "pre" and tool_name in ("Edit", "MultiEdit"):
            # Editing an already audited report invalidates its hash -> block immediately
            ws = _infer_workspace_from_report(target_path)
            print(
                "[hook_gate] BLOCKED (exit 2): 禁止直接用 Edit/MultiEdit 手改已编译交付物 "
                f"{target_path}！请编辑 05_delivery/report.tpl.md，重新运行 compile_report.py 编译，"
                "再由只读盲检员运行 verify_factsheet_v2.py 刷新 04_analysis/audit_report.json。",
                file=sys.stderr,
            )
            return 2

    elif tool_name == "Bash" and phase == "pre":
        cmd = str(tool_input.get("command") or "")
        target_path = _inspect_bash_command(cmd, cwd)
        if target_path is None:
            return 0
    else:
        return 0

    ws = _infer_workspace_from_report(target_path)
    ok, reasons, _ = verify_delivery_gate(
        workspace=ws,
        report_path=target_path,
        proposed_content=proposed_content,
    )
    if not ok:
        print(
            f"[hook_gate] BLOCKED (exit 2) — 交付硬门禁拦截 ({tool_name} -> {target_path}):",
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


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Claude Code Hooks 交付硬门禁拦截器（未过检/改稿未重检严格返回 exit code 2）"
    )
    parser.add_argument(
        "--phase",
        choices=("pre", "post"),
        default="pre",
        help="Hook 触发阶段 (PreToolUse=pre / PostToolUse=post)",
    )
    parser.add_argument("--workspace", help="CLI 直接校验模式：研究工作目录路径")
    parser.add_argument("--report", help="CLI 直接校验模式：目标报告路径（默认 <workspace>/05_delivery/report.md）")
    parser.add_argument("--audit", help="CLI 直接校验模式：audit_report.json 路径（默认 <workspace>/04_analysis/audit_report.json）")
    args = parser.parse_args(argv)

    if args.workspace or args.report:
        report_p = Path(args.report) if args.report else None
        ws_p = (
            Path(args.workspace)
            if args.workspace
            else _infer_workspace_from_report(report_p)  # type: ignore[arg-type]
        )
        audit_p = Path(args.audit) if args.audit else None
        ok, reasons, info = verify_delivery_gate(ws_p, report_path=report_p, audit_path=audit_p)
        if not ok:
            print("[hook_gate] BLOCKED (exit 2) — 交付硬门禁未通过:", file=sys.stderr)
            for idx, reason in enumerate(reasons, 1):
                print(f"  {idx}. {reason}", file=sys.stderr)
            return 2
        print(json.dumps({"status": "PASS", **info}, ensure_ascii=False))
        return 0

    return _handle_hook_stdin(args.phase)


if __name__ == "__main__":
    sys.exit(main())
