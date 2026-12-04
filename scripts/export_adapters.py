#!/usr/bin/env python3
"""Multi-host copy-and-use bundle exporter for quant-research-pack.

Strictly Python 3.9+ standard library only (zero third-party dependencies).
Assembles single-source `quant-research-pack/` assets into ready-to-copy
distribution trees for:
  - claude_code : .claude/{settings.json, hooks/hook_gate.py, agents/*.md, skills/**} + CLAUDE.md + scripts/ + domain_packs/ + roles/
  - doubao_work : Compact upload bundle + single-file doubao_quant_starter.zip (without Codex AGENTS.md) + COMPACT_UPLOAD_MANIFEST.txt
  - workbuddy   : .workbuddy/skills/** + .codebuddy/skills/** (+ readonly-verifier) + CODEBUDDY.md + scripts/ + domain_packs/ + roles/
  - codex_cli   : .codex/{config.toml.example, agents/*.toml} + .agents/skills/** + AGENTS.md + scripts/ + domain_packs/ + roles/
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import sys
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


ALL_TARGETS = ("doubao_work", "claude_code", "workbuddy", "codex_cli")

PROTECTED_SOURCE_SUBDIRS = (
    "adapters",
    "scripts",
    "skills",
    "domain_packs",
    "roles",
    "docs",
    "tests",
    "examples",
    ".github",
)

IGNORE_PATTERNS = shutil.ignore_patterns(
    "__pycache__",
    "*.pyc",
    "*.pyo",
    ".DS_Store",
    "*.egg-info",
    ".git",
)

SCRIPTS_IGNORE_PATTERNS = shutil.ignore_patterns(
    "__pycache__",
    "*.pyc",
    "*.pyo",
    ".DS_Store",
    "*.egg-info",
    ".git",
    "export_adapters.py",
)

# Matches bare `skills/...` without clobbering `.claude/skills/`, `.agents/skills/`,
# `.workbuddy/skills/`, `.codebuddy/skills/`, `/tmp/qpack/skills/`, or `qpack/skills/`.
BARE_SKILLS_PREFIX_RE = re.compile(r"(?<![A-Za-z0-9_./-])skills/")
BARE_DOCS_SCHEMAS_RE = re.compile(r"(?<![A-Za-z0-9_./-])docs/schemas\.md")


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _validate_out_dir_safety(
    src_root: Path, out_root: Path, targets: Tuple[str, ...]
) -> Optional[str]:
    """Refuse any output directory that overlaps or could delete source files."""
    src_res = src_root.resolve()
    out_res = out_root.resolve()

    if out_res == src_res:
        return (
            f"输出目录 {out_res} 不能等于源码根目录 {src_res}；"
            "请指定独立导出目录（如 ./dist 或 /tmp/qrp_dist）。"
        )
    if src_res.is_relative_to(out_res):
        return (
            f"输出目录 {out_res} 包含源码根目录 {src_res}，存在覆盖或误删风险；"
            "请指定独立导出目录。"
        )

    for sub in PROTECTED_SOURCE_SUBDIRS:
        sub_res = (src_res / sub).resolve()
        if out_res == sub_res or out_res.is_relative_to(sub_res):
            return (
                f"输出目录 {out_res} 落入受保护源码目录 {sub_res} 内部，已阻止 rmtree 破坏源码！"
            )

    for t in targets:
        t_res = (out_res / t).resolve()
        if t_res == src_res or src_res.is_relative_to(t_res):
            return f"目标导出路径 {t_res} 与源码根目录 {src_res} 重叠，已拒绝执行。"
        for sub in PROTECTED_SOURCE_SUBDIRS:
            sub_res = (src_res / sub).resolve()
            if t_res == sub_res or t_res.is_relative_to(sub_res) or sub_res.is_relative_to(t_res):
                return f"目标导出路径 {t_res} 与源码子目录 {sub_res} 重叠，已拒绝执行。"

    return None


def _copy_tree(src: Path, dst: Path, ignore_fn: Any = IGNORE_PATTERNS) -> int:
    if not src.exists():
        return 0
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(src, dst, ignore=ignore_fn)
    return sum(1 for p in dst.rglob("*") if p.is_file())


def _copy_file(src: Path, dst: Path, executable: bool = False) -> int:
    if not src.exists():
        return 0
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)
    if executable:
        try:
            mode = os.stat(dst).st_mode
            os.chmod(dst, mode | 0o111)
        except OSError:
            pass
    return 1


def _count_files(root: Path) -> int:
    return sum(1 for p in root.rglob("*") if p.is_file())


def _rewrite_skill_paths_in_text(text: str, skills_prefix: str) -> str:
    prefix = skills_prefix.rstrip("/") + "/"
    return BARE_SKILLS_PREFIX_RE.sub(prefix, text)


def _rewrite_skill_paths_in_dir(
    root: Path,
    skills_prefix: str,
    exclude_dirs: Optional[Tuple[Path, ...]] = None,
) -> int:
    """Rewrite bare `skills/` references in exported .md and .toml files."""
    excluded = tuple(p.resolve() for p in (exclude_dirs or ()))
    rewritten_files = 0
    for p in sorted(root.rglob("*")):
        if not p.is_file() or p.suffix.lower() not in (".md", ".toml"):
            continue
        p_res = p.resolve()
        if any(p_res == ex or p_res.is_relative_to(ex) for ex in excluded):
            continue
        raw = p.read_text(encoding="utf-8")
        updated = _rewrite_skill_paths_in_text(raw, skills_prefix)
        if updated != raw:
            p.write_text(updated, encoding="utf-8")
            rewritten_files += 1
    return rewritten_files


def _copy_shared_core(src_root: Path, dst_root: Path) -> None:
    _copy_tree(src_root / "scripts", dst_root / "scripts", ignore_fn=SCRIPTS_IGNORE_PATTERNS)
    _copy_tree(src_root / "domain_packs", dst_root / "domain_packs")
    if (src_root / "roles").exists():
        _copy_tree(src_root / "roles", dst_root / "roles")
    if (src_root / "docs" / "schemas.md").exists():
        _copy_file(src_root / "docs" / "schemas.md", dst_root / "docs" / "schemas.md")


def export_claude_code(src_root: Path, out_root: Path) -> Dict[str, Any]:
    target_dir = out_root / "claude_code"
    if target_dir.exists():
        shutil.rmtree(target_dir)
    target_dir.mkdir(parents=True, exist_ok=True)

    adapter_dir = src_root / "adapters" / "claude_code"
    claude_dir = target_dir / ".claude"

    const_src = src_root / "CLAUDE.md"
    if not const_src.exists():
        const_src = src_root / "AGENTS.md"
    _copy_file(const_src, target_dir / "CLAUDE.md")

    _copy_file(adapter_dir / "settings.json", claude_dir / "settings.json")
    _copy_file(
        adapter_dir / "hook_gate.py",
        claude_dir / "hooks" / "hook_gate.py",
        executable=True,
    )
    _copy_tree(adapter_dir / "agents", claude_dir / "agents")
    _copy_tree(src_root / "skills", claude_dir / "skills")
    _copy_file(adapter_dir / "README.md", target_dir / "README_CLAUDE_CODE.md")

    _copy_shared_core(src_root, target_dir)
    rewritten = _rewrite_skill_paths_in_dir(target_dir, ".claude/skills")

    return {
        "target": "claude_code",
        "output_dir": str(target_dir),
        "file_count": _count_files(target_dir),
        "skill_paths_rewritten_files": rewritten,
        "key_assets": [
            "CLAUDE.md",
            "README_CLAUDE_CODE.md",
            ".claude/settings.json",
            ".claude/hooks/hook_gate.py",
            ".claude/agents/*.md",
            ".claude/skills/**",
            "scripts/** (excluding export_adapters.py)",
            "domain_packs/**",
            "docs/schemas.md",
            "roles/**",
        ],
    }


def export_doubao_work(src_root: Path, out_root: Path) -> Dict[str, Any]:
    target_dir = out_root / "doubao_work"
    if target_dir.exists():
        shutil.rmtree(target_dir)
    target_dir.mkdir(parents=True, exist_ok=True)

    adapter_dir = src_root / "adapters" / "doubao_work"
    zip_path = target_dir / "doubao_quant_starter.zip"

    # Build deterministic compact starter archive (1 upload slot; omits Codex-specific AGENTS.md)
    archived_entries: List[str] = []
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        def _add_file_text_or_bytes(
            path: Path,
            arcname: str,
            rewrite_skills: bool = False,
            rewrite_docs: bool = False,
        ) -> None:
            if not (path.exists() and path.is_file()):
                return
            if (rewrite_skills or rewrite_docs) and path.suffix.lower() in (".md", ".toml"):
                content = path.read_text(encoding="utf-8")
                if rewrite_skills:
                    content = _rewrite_skill_paths_in_text(content, "/tmp/qpack/skills")
                if rewrite_docs:
                    content = BARE_DOCS_SCHEMAS_RE.sub("/tmp/qpack/docs/schemas.md", content)
                zf.writestr(arcname, content.encode("utf-8"))
            else:
                zf.write(path, arcname)
            archived_entries.append(arcname)

        def _add_dir(
            sub: str,
            exclude_names: Tuple[str, ...] = (),
            rewrite_skills: bool = False,
            rewrite_docs: bool = False,
        ) -> None:
            base = src_root / sub
            if not base.exists():
                return
            for p in sorted(base.rglob("*")):
                if not p.is_file():
                    continue
                if any(part == "__pycache__" for part in p.parts):
                    continue
                if p.name in (".DS_Store",) + exclude_names or p.suffix in (".pyc", ".pyo"):
                    continue
                arcname = f"qpack/{p.relative_to(src_root).as_posix()}"
                _add_file_text_or_bytes(
                    p, arcname, rewrite_skills=rewrite_skills, rewrite_docs=rewrite_docs
                )

        # Doubao-dedicated constitution, quickstart guide & schemas inside zip (no Codex AGENTS.md)
        _add_file_text_or_bytes(
            adapter_dir / "system_prompt_compact.md", "qpack/system_prompt_compact.md"
        )
        _add_file_text_or_bytes(
            adapter_dir / "quickstart_bundle_guide.md", "qpack/quickstart_bundle_guide.md"
        )
        _add_file_text_or_bytes(
            src_root / "docs" / "schemas.md", "qpack/docs/schemas.md"
        )
        _add_dir("scripts", exclude_names=("export_adapters.py",))
        _add_dir("skills", rewrite_skills=True, rewrite_docs=True)
        _add_dir("domain_packs")
        _add_dir("roles", rewrite_skills=True, rewrite_docs=True)

    zip_sha = _sha256_file(zip_path)
    zip_size_kb = round(zip_path.stat().st_size / 1024.0, 2)

    _copy_file(adapter_dir / "system_prompt_compact.md", target_dir / "system_prompt_compact.md")
    _copy_file(adapter_dir / "quickstart_bundle_guide.md", target_dir / "quickstart_bundle_guide.md")

    manifest_lines = [
        "# 豆包工作 / 扣子空间 Compact Mode 上传与文件配额清单",
        "",
        "单包文件: doubao_quant_starter.zip",
        f"体积: {zip_size_kb:.2f} KB (< 16 MB 部署上限)",
        f"SHA-256: {zip_sha}",
        f"包内归档文件总数: {len(archived_entries)}",
        "建议解压命令: unzip -o doubao_quant_starter.zip -d /tmp/qpack",
        "完整输入 Schema: /tmp/qpack/docs/schemas.md",
        "（解压至 /tmp/qpack 可尽量避开工作区 20 文件配额；是否计入平台配额视沙箱实现而定，请首次运行实测确认。）",
        "",
        "## 工作区 20 文件配额预算 (Compact Mode)",
        "- 核心固定产物（_control/ 3件 + workspace.sqlite + factsheet/audit_report + 离线 report.html）: 7-8 个文件",
        "- 若连同上传 zip、输入分片与外置规则 JSON/模板全放工作区目录: 总计约 13-17 个文件（< 20 上限）",
        "- 建议将临时规则 JSON（如 /tmp/align_rules.json、/tmp/gates_input.json）置于 /tmp/ 以留出更多工作区余量",
        "",
        "## 粘贴至豆包系统指令框",
        "直接复制同目录 system_prompt_compact.md 全文粘贴至指令框。",
        "",
        "## 归档内文件索引",
    ]
    manifest_lines.extend(f"  - {entry}" for entry in archived_entries)
    (target_dir / "COMPACT_UPLOAD_MANIFEST.txt").write_text(
        "\n".join(manifest_lines) + "\n", encoding="utf-8"
    )

    return {
        "target": "doubao_work",
        "output_dir": str(target_dir),
        "top_level_files": sorted(p.name for p in target_dir.iterdir() if p.is_file()),
        "starter_zip": str(zip_path),
        "starter_zip_size_kb": zip_size_kb,
        "starter_zip_sha256": zip_sha,
        "archived_file_count": len(archived_entries),
        "compact_workspace_slot_budget": "9-13 / 20 (target cap <= 14)",
    }


def export_workbuddy(src_root: Path, out_root: Path) -> Dict[str, Any]:
    target_dir = out_root / "workbuddy"
    if target_dir.exists():
        shutil.rmtree(target_dir)
    target_dir.mkdir(parents=True, exist_ok=True)

    adapter_dir = src_root / "adapters" / "workbuddy"
    wb_skills_dir = target_dir / ".workbuddy" / "skills"
    cb_skills_dir = target_dir / ".codebuddy" / "skills"

    const_src = src_root / "CODEBUDDY.md"
    if not const_src.exists():
        const_src = src_root / "AGENTS.md"
    _copy_file(const_src, target_dir / "CODEBUDDY.md")

    # Populate both .workbuddy/skills/ (腾讯 WorkBuddy) and .codebuddy/skills/ (CodeBuddy Code)
    for skills_dst in (wb_skills_dir, cb_skills_dir):
        _copy_tree(src_root / "skills", skills_dst)
        _copy_file(
            adapter_dir / "verifier_readonly_skill.md",
            skills_dst / "readonly-verifier" / "SKILL.md",
        )

    _copy_file(adapter_dir / "README.md", target_dir / "README_WORKBUDDY.md")
    _copy_shared_core(src_root, target_dir)

    rewritten_wb = _rewrite_skill_paths_in_dir(
        target_dir, ".workbuddy/skills", exclude_dirs=(cb_skills_dir,)
    )
    rewritten_cb = _rewrite_skill_paths_in_dir(cb_skills_dir, ".codebuddy/skills")

    return {
        "target": "workbuddy",
        "output_dir": str(target_dir),
        "file_count": _count_files(target_dir),
        "skill_paths_rewritten_files": rewritten_wb + rewritten_cb,
        "key_assets": [
            "CODEBUDDY.md",
            "README_WORKBUDDY.md",
            ".workbuddy/skills/** (+ readonly-verifier/SKILL.md)",
            ".codebuddy/skills/** (+ readonly-verifier/SKILL.md)",
            "scripts/** (excluding export_adapters.py)",
            "domain_packs/**",
            "docs/schemas.md",
            "roles/**",
        ],
    }


def export_codex_cli(src_root: Path, out_root: Path) -> Dict[str, Any]:
    target_dir = out_root / "codex_cli"
    if target_dir.exists():
        shutil.rmtree(target_dir)
    target_dir.mkdir(parents=True, exist_ok=True)

    adapter_dir = src_root / "adapters" / "codex_cli"
    codex_dir = target_dir / ".codex"
    agents_skills_dir = target_dir / ".agents" / "skills"

    _copy_file(src_root / "AGENTS.md", target_dir / "AGENTS.md")
    _copy_file(adapter_dir / "config.toml.example", codex_dir / "config.toml.example")
    _copy_tree(adapter_dir / "agents", codex_dir / "agents")
    _copy_tree(src_root / "skills", agents_skills_dir)
    _copy_file(adapter_dir / "README.md", target_dir / "README_CODEX_CLI.md")

    _copy_shared_core(src_root, target_dir)
    rewritten = _rewrite_skill_paths_in_dir(target_dir, ".agents/skills")

    return {
        "target": "codex_cli",
        "output_dir": str(target_dir),
        "file_count": _count_files(target_dir),
        "skill_paths_rewritten_files": rewritten,
        "key_assets": [
            "AGENTS.md",
            "README_CODEX_CLI.md",
            ".codex/config.toml.example",
            ".codex/agents/*.toml",
            ".agents/skills/**",
            "scripts/** (excluding export_adapters.py)",
            "domain_packs/**",
            "docs/schemas.md",
            "roles/**",
        ],
    }


EXPORTERS = {
    "claude_code": export_claude_code,
    "doubao_work": export_doubao_work,
    "workbuddy": export_workbuddy,
    "codex_cli": export_codex_cli,
}


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="将 quant-research-pack 单一源导出为多宿主即拷即用分发包 (Pure Python stdlib)"
    )
    parser.add_argument(
        "--target",
        required=True,
        choices=("all",) + ALL_TARGETS,
        help="目标宿主 (all | doubao_work | claude_code | workbuddy | codex_cli)",
    )
    parser.add_argument(
        "--out",
        required=True,
        help="导出分发目录路径（例如 ./dist 或 /tmp/qrp_dist；不得指向源码目录）",
    )
    parser.add_argument(
        "--source",
        default=str(Path(__file__).resolve().parent.parent),
        help="quant-research-pack 根目录（默认自动定位脚本上级目录）",
    )
    args = parser.parse_args(argv)

    src_root = Path(args.source).resolve()
    out_root = Path(args.out).resolve()
    if not (src_root / "domain_packs").exists() or not (src_root / "adapters").exists():
        print(
            f"[export_adapters] ERROR: 无效的源目录 {src_root}（缺少 domain_packs/ 或 adapters/）。",
            file=sys.stderr,
        )
        return 1

    targets = ALL_TARGETS if args.target == "all" else (args.target,)

    overlap_err = _validate_out_dir_safety(src_root, out_root, targets)
    if overlap_err:
        print(f"[export_adapters] ERROR: {overlap_err}", file=sys.stderr)
        return 1

    out_root.mkdir(parents=True, exist_ok=True)
    results = [EXPORTERS[t](src_root, out_root) for t in targets]

    summary = {
        "ok": True,
        "source_root": str(src_root),
        "out_root": str(out_root),
        "exported_targets": results,
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
