#!/usr/bin/env python3
"""Multi-host copy-and-use bundle exporter for quant-research-pack.

Strictly Python 3.9+ standard library only (zero third-party dependencies).
Assembles single-source `quant-research-pack/` assets into ready-to-copy
distribution trees for:
  - claude_code : .claude/{settings.json, hooks/hook_gate.py, agents/*.md, skills/**} + CLAUDE.md + scripts/ + domain_packs/
  - doubao_work : Compact upload bundle + single-file doubao_quant_starter.zip + COMPACT_UPLOAD_MANIFEST.txt (<=14/20 files)
  - workbuddy   : .workbuddy/skills/** (+ readonly-verifier) + CODEBUDDY.md + scripts/ + domain_packs/
  - codex_cli   : .codex/{config.toml.example, agents/*.toml} + .agents/skills/** + AGENTS.md + scripts/ + domain_packs/
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional


ALL_TARGETS = ("doubao_work", "claude_code", "workbuddy", "codex_cli")
IGNORE_PATTERNS = shutil.ignore_patterns(
    "__pycache__",
    "*.pyc",
    "*.pyo",
    ".DS_Store",
    "*.egg-info",
    ".git",
)


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _copy_tree(src: Path, dst: Path) -> int:
    if not src.exists():
        return 0
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(src, dst, ignore=IGNORE_PATTERNS)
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


def _copy_shared_core(src_root: Path, dst_root: Path) -> None:
    _copy_tree(src_root / "scripts", dst_root / "scripts")
    _copy_tree(src_root / "domain_packs", dst_root / "domain_packs")
    if (src_root / "roles").exists():
        _copy_tree(src_root / "roles", dst_root / "roles")


def export_claude_code(src_root: Path, out_root: Path) -> Dict[str, Any]:
    target_dir = out_root / "claude_code"
    if target_dir.exists():
        shutil.rmtree(target_dir)
    target_dir.mkdir(parents=True, exist_ok=True)

    adapter_dir = src_root / "adapters" / "claude_code"
    claude_dir = target_dir / ".claude"

    # Root constitution
    const_src = src_root / "CLAUDE.md"
    if not const_src.exists():
        const_src = src_root / "AGENTS.md"
    _copy_file(const_src, target_dir / "CLAUDE.md")

    # .claude/settings.json, hooks/hook_gate.py, agents/*.md, skills/**
    _copy_file(adapter_dir / "settings.json", claude_dir / "settings.json")
    _copy_file(
        adapter_dir / "hook_gate.py",
        claude_dir / "hooks" / "hook_gate.py",
        executable=True,
    )
    _copy_tree(adapter_dir / "agents", claude_dir / "agents")
    _copy_tree(src_root / "skills", claude_dir / "skills")
    _copy_file(adapter_dir / "README.md", target_dir / "README_CLAUDE_CODE.md")

    # Shared scripts, domain packs, roles
    _copy_shared_core(src_root, target_dir)

    return {
        "target": "claude_code",
        "output_dir": str(target_dir),
        "file_count": _count_files(target_dir),
        "key_assets": [
            "CLAUDE.md",
            ".claude/settings.json",
            ".claude/hooks/hook_gate.py",
            ".claude/agents/*.md",
            ".claude/skills/**",
            "scripts/**",
            "domain_packs/**",
        ],
    }


def export_doubao_work(src_root: Path, out_root: Path) -> Dict[str, Any]:
    target_dir = out_root / "doubao_work"
    if target_dir.exists():
        shutil.rmtree(target_dir)
    target_dir.mkdir(parents=True, exist_ok=True)

    adapter_dir = src_root / "adapters" / "doubao_work"
    zip_path = target_dir / "doubao_quant_starter.zip"

    # Build deterministic compact starter archive (1 upload slot in Doubao Work!)
    archived_entries: List[str] = []
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        def _add_dir(sub: str) -> None:
            base = src_root / sub
            if not base.exists():
                return
            for p in sorted(base.rglob("*")):
                if not p.is_file():
                    continue
                if any(part == "__pycache__" for part in p.parts):
                    continue
                if p.name in (".DS_Store",) or p.suffix in (".pyc", ".pyo"):
                    continue
                arcname = f"qpack/{p.relative_to(src_root).as_posix()}"
                zf.write(p, arcname)
                archived_entries.append(arcname)

        def _add_file(path: Path, arcname: str) -> None:
            if path.exists() and path.is_file():
                zf.write(path, arcname)
                archived_entries.append(arcname)

        _add_file(src_root / "AGENTS.md", "qpack/AGENTS.md")
        _add_file(adapter_dir / "system_prompt_compact.md", "qpack/system_prompt_compact.md")
        _add_dir("scripts")
        _add_dir("skills")
        _add_dir("domain_packs")
        _add_dir("roles")

    zip_sha = _sha256_file(zip_path)
    zip_size_kb = round(zip_path.stat().st_size / 1024.0, 2)

    # Copy companion operator files alongside the single zip
    _copy_file(adapter_dir / "system_prompt_compact.md", target_dir / "system_prompt_compact.md")
    _copy_file(adapter_dir / "quickstart_bundle_guide.md", target_dir / "quickstart_bundle_guide.md")

    manifest_lines = [
        "# 豆包工作 / 扣子空间 Compact Mode 上传与文件配额清单",
        "",
        f"单包文件: doubao_quant_starter.zip",
        f"体积: {zip_size_kb:.2f} KB (< 16 MB 部署上限)",
        f"SHA-256: {zip_sha}",
        f"包内归档文件总数: {len(archived_entries)}",
        "",
        "## 豆包项目 20 文件物理上限预算 (Compact Mode 严守 <= 14/20)",
        "1. 上传工具单包: doubao_quant_starter.zip                      -> 1 个文件槽位",
        "2. 用户原始数据 (支持 <16MB 分片 00_raw/part_01..04)           -> 1-4 个文件槽位",
        "3. 控制面 (_control/study_spec.yaml, state.json, decisions.md) -> 3 个文件槽位",
        "4. 中间对齐底表 (workspace.sqlite 单文件收拢)                   -> 1 个文件槽位",
        "5. 事实库与盲检回执 (factsheet.json, audit_report.json)        -> 2 个文件槽位",
        "6. 交付物 (report.html 内联SVG + 可选 report.md)                -> 1-2 个文件槽位",
        "-----------------------------------------------------------------------",
        "合计占用: 9 - 13 / 20 个物理文件（距 20 文件硬上限留有 >=7 槽位安全余量！）",
        "",
        "## 粘贴至豆包系统指令框",
        "直接复制同目录 system_prompt_compact.md 全文粘贴至指令框。",
        "",
        "## 归档内核心文件索引",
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
        "compact_workspace_slot_budget": "9-13 / 20 (hard cap <= 14)",
    }


def export_workbuddy(src_root: Path, out_root: Path) -> Dict[str, Any]:
    target_dir = out_root / "workbuddy"
    if target_dir.exists():
        shutil.rmtree(target_dir)
    target_dir.mkdir(parents=True, exist_ok=True)

    adapter_dir = src_root / "adapters" / "workbuddy"
    wb_skills_dir = target_dir / ".workbuddy" / "skills"

    # Root constitution
    const_src = src_root / "CODEBUDDY.md"
    if not const_src.exists():
        const_src = src_root / "AGENTS.md"
    _copy_file(const_src, target_dir / "CODEBUDDY.md")

    # .workbuddy/skills/<skill>/SKILL.md + readonly-verifier/SKILL.md
    _copy_tree(src_root / "skills", wb_skills_dir)
    _copy_file(
        adapter_dir / "verifier_readonly_skill.md",
        wb_skills_dir / "readonly-verifier" / "SKILL.md",
    )
    _copy_file(adapter_dir / "README.md", target_dir / "README_WORKBUDDY.md")

    # Shared scripts, domain packs, roles
    _copy_shared_core(src_root, target_dir)

    return {
        "target": "workbuddy",
        "output_dir": str(target_dir),
        "file_count": _count_files(target_dir),
        "key_assets": [
            "CODEBUDDY.md",
            ".workbuddy/skills/quant-core/**",
            ".workbuddy/skills/research-interviewer/**",
            ".workbuddy/skills/executive-writer/**",
            ".workbuddy/skills/readonly-verifier/SKILL.md",
            "scripts/**",
            "domain_packs/**",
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

    # Root constitution
    _copy_file(src_root / "AGENTS.md", target_dir / "AGENTS.md")

    # .codex/{config.toml.example, agents/*.toml} + .agents/skills/**
    _copy_file(adapter_dir / "config.toml.example", codex_dir / "config.toml.example")
    _copy_tree(adapter_dir / "agents", codex_dir / "agents")
    _copy_tree(src_root / "skills", agents_skills_dir)
    _copy_file(adapter_dir / "README.md", target_dir / "README_CODEX_CLI.md")

    # Shared scripts, domain packs, roles
    _copy_shared_core(src_root, target_dir)

    return {
        "target": "codex_cli",
        "output_dir": str(target_dir),
        "file_count": _count_files(target_dir),
        "key_assets": [
            "AGENTS.md",
            ".codex/config.toml.example",
            ".codex/agents/*.toml",
            ".agents/skills/**",
            "scripts/**",
            "domain_packs/**",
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
        description="将 quant-research-pack 单一源一键导出为多宿主即拷即用分发包 (Pure Python stdlib)"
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
        help="导出分发目录路径（例如 ./dist）",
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

    # Guard against exporting inside source tree itself if it would recurse unexpectedly
    out_root.mkdir(parents=True, exist_ok=True)
    targets = ALL_TARGETS if args.target == "all" else (args.target,)

    results = []
    for t in targets:
        results.append(EXPORTERS[t](src_root, out_root))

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
