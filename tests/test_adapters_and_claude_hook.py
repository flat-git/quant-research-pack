#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Suite 4: Claude Code Hook Gate (exit 2), 4-Host Adapter Exporter, Doc<->CLI Cross-Audit, and Repo Boundary Isolation."""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

PACK_ROOT = Path(__file__).resolve().parent.parent
REPO_ROOT = PACK_ROOT.parent
SCRIPTS_DIR = PACK_ROOT / "scripts"
HOOK_GATE = PACK_ROOT / "adapters" / "claude_code" / "hook_gate.py"
EXPORTER = SCRIPTS_DIR / "export_adapters.py"

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import common  # noqa: E402


def run_cmd(cmd: list[str], cwd: Path = PACK_ROOT, stdin_text: str | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, input=stdin_text, capture_output=True, text=True, cwd=str(cwd))


def _fill_public_opinion_spec(ws: Path) -> None:
    spec_path = ws / "_control" / "study_spec.yaml"
    spec = common.load_yaml(spec_path)
    spec["title"] = "只读盲检沙箱验证任务"
    spec["decision_question"] = "验证只读盲检模式下的静态校验与防篡改能力"
    spec["audience"] = "内部质量验收小组"
    spec["decision_use"] = "验收只读门禁脚本"
    spec["reference_version_lock"] = {
        "crawl_window_start": "2026-06-01",
        "crawl_window_end": "2026-06-30",
        "platforms_included": ["weibo"],
        "disarm_version": "DISARM-1.5",
        "campaign_calendar_version": "2026-Q2",
        "role_ontology_file": "02_mappings/roles.csv",
        "role_ontology_sha256": "deadbeef0123",
        "competitor_pool_snapshot": "2026-06-30",
    }
    common.dump_yaml(spec, spec_path)


class TestAdaptersAndClaudeHook(unittest.TestCase):
    def test_01_claude_code_hook_gate_exit_2_matrix(self) -> None:
        """hook_gate.py strictly returns exit 2 on missing/failed/stale/tampered/unaudited Write, exit 0 on valid report & report.tpl.md."""
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td) / "hook_ws"
            (ws / "_control").mkdir(parents=True)
            (ws / "04_analysis").mkdir(parents=True)
            (ws / "05_delivery").mkdir(parents=True)

            rep_md = ws / "05_delivery" / "report.md"
            rep_tpl = ws / "05_delivery" / "report.tpl.md"
            audit_json = ws / "04_analysis" / "audit_report.json"
            state_json = ws / "_control" / "state.json"

            rep_md.write_text("# Verified Report\n\nMetric = 100.\n", encoding="utf-8")
            rep_tpl.write_text("# Draft Template\n\nMetric = {{ metric.m1 }}.\n", encoding="utf-8")
            state_json.write_text(json.dumps({"stale": False, "stale_reasons": []}), encoding="utf-8")

            # 1. Missing audit_report.json -> exit 2
            r_miss = run_cmd([sys.executable, str(HOOK_GATE), "--workspace", str(ws)])
            self.assertEqual(r_miss.returncode, 2, r_miss.stderr)

            # 2. passed=false -> exit 2
            rep_sha = common.sha256_file(rep_md)
            audit_json.write_text(
                json.dumps({"passed": False, "stale": False, "report_sha256": rep_sha, "violations": [{"code": "X"}]}),
                encoding="utf-8",
            )
            r_fail = run_cmd([sys.executable, str(HOOK_GATE), "--workspace", str(ws)])
            self.assertEqual(r_fail.returncode, 2, r_fail.stderr)

            # 3. stale=true -> exit 2
            audit_json.write_text(
                json.dumps({"passed": True, "stale": True, "report_sha256": rep_sha}),
                encoding="utf-8",
            )
            r_stale = run_cmd([sys.executable, str(HOOK_GATE), "--workspace", str(ws)])
            self.assertEqual(r_stale.returncode, 2, r_stale.stderr)

            # 4. Valid audit passes -> exit 0
            audit_json.write_text(
                json.dumps({"passed": True, "stale": False, "report_sha256": rep_sha}),
                encoding="utf-8",
            )
            r_ok = run_cmd([sys.executable, str(HOOK_GATE), "--workspace", str(ws)])
            self.assertEqual(r_ok.returncode, 0, r_ok.stderr)

            # 5. Tamper report.md by 1 byte -> exit 2
            rep_md.write_text("# Verified Report\n\nMetric = 101.\n", encoding="utf-8")
            r_tamp = run_cmd([sys.executable, str(HOOK_GATE), "--workspace", str(ws)])
            self.assertEqual(r_tamp.returncode, 2, r_tamp.stderr)

            # 6. Hook stdin PreToolUse Write to report.md with unaudited content -> exit 2
            write_event = json.dumps(
                {
                    "tool_name": "Write",
                    "cwd": str(ws),
                    "tool_input": {
                        "file_path": str(rep_md),
                        "content": "# Tampered Write Attempt\n",
                    },
                }
            )
            r_stdin_blk = run_cmd([sys.executable, str(HOOK_GATE), "--phase", "pre"], stdin_text=write_event)
            self.assertEqual(r_stdin_blk.returncode, 2, r_stdin_blk.stderr)

            # 7. Hook stdin PreToolUse Edit to report.md -> exit 2
            edit_event = json.dumps(
                {
                    "tool_name": "Edit",
                    "cwd": str(ws),
                    "tool_input": {"file_path": str(rep_md), "old_string": "100", "new_string": "999"},
                }
            )
            r_edit_blk = run_cmd([sys.executable, str(HOOK_GATE), "--phase", "pre"], stdin_text=edit_event)
            self.assertEqual(r_edit_blk.returncode, 2, r_edit_blk.stderr)

            # 8. Hook stdin PreToolUse Write to uncompiled report.tpl.md -> exit 0
            tpl_event = json.dumps(
                {
                    "tool_name": "Write",
                    "cwd": str(ws),
                    "tool_input": {
                        "file_path": str(rep_tpl),
                        "content": "# Updated Template {{ metric.m1 }}\n",
                    },
                }
            )
            r_tpl_ok = run_cmd([sys.executable, str(HOOK_GATE), "--phase", "pre"], stdin_text=tpl_event)
            self.assertEqual(r_tpl_ok.returncode, 0, r_tpl_ok.stderr)

    def test_02_export_adapters_all_four_hosts(self) -> None:
        """export_adapters.py --target all produces valid, self-contained packages for Doubao, Claude Code, WorkBuddy, Codex CLI."""
        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td) / "dist"
            r = run_cmd([sys.executable, str(EXPORTER), "--target", "all", "--out", str(out_dir)])
            self.assertEqual(r.returncode, 0, r.stderr)
            summary = json.loads(r.stdout)
            self.assertTrue(summary["ok"])
            self.assertEqual(len(summary["exported_targets"]), 4)

            # 1. Doubao Work: zip < 16MB, excludes AGENTS.md & export_adapters.py, includes compact prompt & quickstart guide
            doubao_dir = out_dir / "doubao_work"
            starter_zip = doubao_dir / "doubao_quant_starter.zip"
            self.assertTrue(starter_zip.exists())
            self.assertLess(starter_zip.stat().st_size, 16 * 1024 * 1024)
            self.assertTrue((doubao_dir / "COMPACT_UPLOAD_MANIFEST.txt").exists())

            unpacked = Path(td) / "doubao_unpacked"
            with zipfile.ZipFile(starter_zip, "r") as zf:
                zip_names = set(zf.namelist())
                zf.extractall(unpacked)
            self.assertFalse(any(n.endswith("AGENTS.md") for n in zip_names), f"AGENTS.md leaked into Doubao zip: {zip_names}")
            self.assertFalse(any(n.endswith("export_adapters.py") for n in zip_names), "export_adapters.py leaked into Doubao zip")
            self.assertTrue(any(n.endswith("system_prompt_compact.md") for n in zip_names), "Missing system_prompt_compact.md in Doubao zip")
            self.assertTrue(any(n.endswith("quickstart_bundle_guide.md") for n in zip_names), "Missing quickstart_bundle_guide.md in Doubao zip")
            unpacked_init = unpacked / "qpack" / "scripts" / "init_study.py"
            self.assertTrue(unpacked_init.exists())
            stdlib_probe = (
                "import importlib.abc, runpy, sys\n"
                "BLOCKED = {'yaml','pandas','duckdb','numpy','scipy','PIL','matplotlib','fpdf'}\n"
                "class F(importlib.abc.MetaPathFinder):\n"
                "    def find_spec(self, fn, p, t=None):\n"
                "        if fn.split('.')[0] in BLOCKED: raise ImportError(fn)\n"
                "        return None\n"
                "sys.meta_path.insert(0, F())\n"
                f"sys.argv = [{str(unpacked_init)!r}, '--workspace', {str(Path(td)/'db_ws')!r}, '--mode', 'compact', '--domain', 'public_opinion']\n"
                f"runpy.run_path({str(unpacked_init)!r}, run_name='__main__')\n"
            )
            r_db = run_cmd([sys.executable, "-c", stdlib_probe], cwd=unpacked)
            self.assertEqual(r_db.returncode, 0, r_db.stderr)

            # 2. Claude Code: 5 subagents (no coordinator.md), comma-separated tools frontmatter, no experimental AGENT_TEAMS default
            cc_dir = out_dir / "claude_code"
            cc_settings = cc_dir / ".claude" / "settings.json"
            cc_hook = cc_dir / ".claude" / "hooks" / "hook_gate.py"
            cc_agents_dir = cc_dir / ".claude" / "agents"
            cc_ver = cc_agents_dir / "readonly-verifier.md"
            self.assertTrue(cc_settings.exists())
            self.assertTrue(cc_hook.exists())
            self.assertTrue(cc_ver.exists())
            self.assertFalse((cc_agents_dir / "coordinator.md").exists(), "Redundant coordinator.md must be absent")
            self.assertEqual(len(list(cc_agents_dir.glob("*.md"))), 5)
            self.assertFalse((cc_dir / "scripts" / "export_adapters.py").exists())
            settings_data = json.loads(cc_settings.read_text(encoding="utf-8"))
            self.assertIn("PreToolUse", settings_data.get("hooks", {}))
            self.assertIn("PostToolUse", settings_data.get("hooks", {}))
            self.assertNotIn(
                "CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS",
                settings_data.get("env", {}),
                "CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS should not be enabled by default in settings.json",
            )
            ver_txt = cc_ver.read_text(encoding="utf-8")
            m_tools = re.search(r"^tools:\s*([^\[\n]+)$", ver_txt, re.MULTILINE)
            self.assertIsNotNone(m_tools, "readonly-verifier.md must use comma-separated tools frontmatter")
            tools_list = [t.strip() for t in m_tools.group(1).split(",") if t.strip()]
            self.assertIn("Read", tools_list)
            for forbidden in ("Edit", "Write", "MultiEdit"):
                self.assertNotIn(forbidden, tools_list)
            self.assertRegex(ver_txt, r"(?m)^disallowedTools:\s*.*Write", "Missing disallowedTools Write")
            self.assertRegex(ver_txt, r"(?m)^disallowedTools:\s*.*Edit", "Missing disallowedTools Edit")
            self.assertRegex(ver_txt, r"(?m)^model:\s*inherit\s*$")

            # 3. WorkBuddy: BOTH .workbuddy/skills/ and .codebuddy/skills/ + CODEBUDDY.md + readonly-verifier
            wb_dir = out_dir / "workbuddy"
            self.assertTrue((wb_dir / "CODEBUDDY.md").exists())
            self.assertFalse((wb_dir / "scripts" / "export_adapters.py").exists())
            for skill_root in (wb_dir / ".workbuddy" / "skills", wb_dir / ".codebuddy" / "skills"):
                wb_ver = skill_root / "readonly-verifier" / "SKILL.md"
                self.assertTrue(wb_ver.exists(), f"Missing {wb_ver}")
                self.assertTrue((skill_root / "quant-core" / "SKILL.md").exists(), f"Missing quant-core in {skill_root}")
                wb_ver_txt = wb_ver.read_text(encoding="utf-8")
                m_wb = re.search(r"^allowed-tools:\s*(.+)$", wb_ver_txt, re.MULTILINE)
                self.assertIsNotNone(m_wb, f"WorkBuddy readonly-verifier missing allowed-tools frontmatter in {wb_ver}")
                for forbidden in ("Edit", "Write", "MultiEdit"):
                    self.assertNotIn(forbidden, m_wb.group(1))

            # 4. Codex CLI: .codex/{config.toml.example, agents/*.toml} with name/description & read-only verifier
            cx_dir = out_dir / "codex_cli"
            cx_cfg = cx_dir / ".codex" / "config.toml.example"
            cx_agents_dir = cx_dir / ".codex" / "agents"
            cx_ver = cx_agents_dir / "verifier.toml"
            self.assertTrue(cx_cfg.exists())
            self.assertTrue(cx_ver.exists())
            self.assertFalse((cx_dir / "scripts" / "export_adapters.py").exists())
            cx_ver_txt = cx_ver.read_text(encoding="utf-8")
            self.assertRegex(cx_ver_txt, r'sandbox_mode\s*=\s*"read-only"')
            self.assertIn("--read-only", cx_ver_txt)
            for agent_toml in sorted(cx_agents_dir.glob("*.toml")):
                atxt = agent_toml.read_text(encoding="utf-8")
                self.assertRegex(atxt, r'(?m)^name\s*=\s*"[^"]+"', msg=f"{agent_toml.name} missing name")
                self.assertRegex(atxt, r'(?m)^description\s*=\s*"[^"]+"', msg=f"{agent_toml.name} missing description")
            if sys.version_info >= (3, 11):
                import tomllib

                cfg_parsed = tomllib.loads(cx_cfg.read_text(encoding="utf-8"))
                ver_parsed = tomllib.loads(cx_ver_txt)
                self.assertTrue(cfg_parsed.get("features", {}).get("multi_agent"))
                self.assertEqual(ver_parsed.get("sandbox_mode"), "read-only")

            # 5. All 4 exported bundles include docs/schemas.md, have ZERO bare `skills/` prefixes, and ZERO broken relative Markdown links
            self.assertTrue(any(n.endswith("qpack/docs/schemas.md") for n in zip_names), "Missing qpack/docs/schemas.md in Doubao zip")
            for host_dir in (cc_dir, wb_dir, cx_dir):
                self.assertTrue((host_dir / "docs" / "schemas.md").exists(), f"Missing docs/schemas.md in {host_dir.name}")

            bare_skills_re = re.compile(r"(?<![A-Za-z0-9_./-])skills/")
            exported_broken_links: list[str] = []
            for host_dir in (cc_dir, wb_dir, cx_dir):
                for md_or_toml in sorted(host_dir.rglob("*")):
                    if md_or_toml.is_file() and md_or_toml.suffix.lower() in (".md", ".toml"):
                        txt = md_or_toml.read_text(encoding="utf-8")
                        self.assertIsNone(
                            bare_skills_re.search(txt),
                            msg=f"Unrewritten bare skills/ path in exported {md_or_toml.relative_to(out_dir)}",
                        )
            for export_tree in (cc_dir, wb_dir, cx_dir, unpacked / "qpack"):
                for md_f in sorted(export_tree.rglob("*.md")):
                    raw_md = md_f.read_text(encoding="utf-8")
                    no_code = re.sub(r"```.*?```", "", raw_md, flags=re.DOTALL)
                    for m in re.finditer(r"\[[^\]]+\]\(([^)]+)\)", no_code):
                        href = m.group(1).strip().split("#")[0]
                        if (
                            not href
                            or href.startswith(("http://", "https://", "mailto:", "file://", "/"))
                            or "<" in href
                            or "*" in href
                        ):
                            continue
                        target = (md_f.parent / href).resolve()
                        if not target.exists():
                            exported_broken_links.append(f"{export_tree.name}/{md_f.relative_to(export_tree)} -> {href}")
            self.assertEqual(
                exported_broken_links,
                [],
                msg="Broken relative Markdown links inside exported host bundles:\n" + "\n".join(exported_broken_links),
            )

    def test_03_codex_readonly_sandbox_simulation(self) -> None:
        """Verify whether verifier commands in Codex read-only sandbox actually work without crashing on read-only FS."""
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td) / "ro_ws"
            r_i = run_cmd(
                [sys.executable, str(SCRIPTS_DIR / "init_study.py"), "--workspace", str(ws), "--mode", "standard", "--domain", "public_opinion"]
            )
            self.assertEqual(r_i.returncode, 0, r_i.stderr)
            _fill_public_opinion_spec(ws)
            r_ap = run_cmd(
                [sys.executable, str(SCRIPTS_DIR / "state_and_gates.py"), "--workspace", str(ws), "--action", "approve", "--statement", "批准只读盲检沙箱测试"]
            )
            self.assertEqual(r_ap.returncode, 0, f"approve failed: {r_ap.stdout}\n{r_ap.stderr}")
            fs = ws / "04_analysis" / "factsheet.json"
            fs.write_text(json.dumps({"metrics": {"m1": {"value": 10}}}), encoding="utf-8")
            rep = ws / "05_delivery" / "report.md"
            rep.write_text("# Read-Only Test\n\nKPI = 10。\n", encoding="utf-8")
            gates_in = ws / "04_analysis" / "ro_gates.json"
            gates_in.write_text(
                json.dumps({"claims": [{"id": "C1", "conclusion_status": "holds", "evidence_grades": ["A"]}]}),
                encoding="utf-8",
            )

            # Make workspace completely read-only (0o555 dirs, 0o444 files) to simulate Codex sandbox_mode="read-only"
            all_paths = sorted(ws.rglob("*"), reverse=True) + [ws]
            try:
                for p in all_paths:
                    os.chmod(p, 0o444 if p.is_file() else 0o555)
                r_stale = run_cmd(
                    [sys.executable, str(SCRIPTS_DIR / "state_and_gates.py"), "--workspace", str(ws), "--action", "check_stale", "--read-only"]
                )
                r_gates = run_cmd(
                    [
                        sys.executable,
                        str(SCRIPTS_DIR / "state_and_gates.py"),
                        "--workspace", str(ws),
                        "--action", "check_gates",
                        "--gates-input", str(gates_in),
                        "--read-only",
                    ]
                )
                r_ver = run_cmd(
                    [
                        sys.executable,
                        str(SCRIPTS_DIR / "verify_factsheet_v2.py"),
                        "--workspace", str(ws),
                        "--report", str(rep),
                        "--factsheet", str(fs),
                    ]
                )
                r_ver_ro = run_cmd(
                    [
                        sys.executable,
                        str(SCRIPTS_DIR / "verify_factsheet_v2.py"),
                        "--workspace", str(ws),
                        "--report", str(rep),
                        "--factsheet", str(fs),
                        "--read-only",
                    ]
                )
                self.assertEqual(r_stale.returncode, 0, msg=f"check_stale crashed on read-only workspace: {r_stale.stdout}\n{r_stale.stderr}")
                self.assertEqual(r_gates.returncode, 0, msg=f"check_gates crashed on read-only workspace: {r_gates.stdout}\n{r_gates.stderr}")
                self.assertGreaterEqual(json.loads(r_gates.stdout).get("executed_gate_count", 0), 1)
                self.assertEqual(r_ver.returncode, 0, msg=f"verify_factsheet_v2 crashed on read-only workspace: {r_ver.stdout}\n{r_ver.stderr}")
                self.assertEqual(r_ver_ro.returncode, 0, msg=f"verify_factsheet_v2 --read-only failed: {r_ver_ro.stdout}\n{r_ver_ro.stderr}")
                self.assertTrue(json.loads(r_ver.stdout).get("passed"))
            finally:
                for p in [ws] + sorted(ws.rglob("*")):
                    try:
                        os.chmod(p, 0o755 if p.is_dir() else 0o644)
                    except OSError:
                        pass

            # Verify read-only mode STILL exits 1 on poisoned report (never silently swallows failures!)
            rep.write_text("# Read-Only Poison\n\nHallucinated = 99.9%.\n", encoding="utf-8")
            try:
                for p in all_paths:
                    os.chmod(p, 0o444 if p.is_file() else 0o555)
                r_poison_ro = run_cmd(
                    [
                        sys.executable,
                        str(SCRIPTS_DIR / "verify_factsheet_v2.py"),
                        "--workspace", str(ws),
                        "--report", str(rep),
                        "--factsheet", str(fs),
                    ]
                )
                self.assertEqual(r_poison_ro.returncode, 1, msg=f"Poisoned report in read-only mode must exit 1: {r_poison_ro.stdout}")
                self.assertFalse(json.loads(r_poison_ro.stdout).get("passed"))
            finally:
                for p in [ws] + sorted(ws.rglob("*")):
                    try:
                        os.chmod(p, 0o755 if p.is_dir() else 0o644)
                    except OSError:
                        pass

    def test_04_docs_cli_consistency_and_no_negative_case_praise(self) -> None:
        """All documented CLI flags match real argparse; zero obsolete gate names; zero negative-case praise; zero broken local links."""
        valid_flags: dict[str, set[str]] = {}
        for p in sorted(PACK_ROOT.rglob("*.py")):
            if "tests" in p.parts:
                continue
            src = p.read_text(encoding="utf-8")
            if "if __name__" not in src:
                continue
            r = run_cmd([sys.executable, str(p), "--help"])
            self.assertEqual(r.returncode, 0, f"{p} --help failed: {r.stderr}")
            valid_flags[p.name] = set(re.findall(r"(--[a-zA-Z0-9][a-zA-Z0-9_-]*)", r.stdout))

        doc_files = sorted(
            p for p in PACK_ROOT.rglob("*.md") if "tests" not in p.parts
        )
        mismatches: list[str] = []
        forbidden_praise: list[str] = []
        obsolete_gates: list[str] = []
        broken_links: list[str] = []

        praise_re = re.compile(r"(?:uci[-_]retail|appliance[-_]esg|\bbsh\b|bsh-competitive)", re.I)
        obsolete_gate_re = re.compile(r"\b(?:anti_fanout_and_conservation_bridge|freshness_and_staleness_guard)\b")

        for doc in doc_files:
            raw_text = doc.read_text(encoding="utf-8")
            # 1. Check no praise/mention of negative cases & no obsolete non-existent gate names
            for ln_no, line in enumerate(raw_text.splitlines(), 1):
                if praise_re.search(line):
                    forbidden_praise.append(f"{doc.relative_to(PACK_ROOT)}:{ln_no}: {line.strip()}")
                if obsolete_gate_re.search(line):
                    obsolete_gates.append(f"{doc.relative_to(PACK_ROOT)}:{ln_no}: {line.strip()}")

            # 2. Check CLI flags in joined lines
            joined = re.sub(r"\\\n\s*", " ", raw_text)
            for ln_no, line in enumerate(joined.splitlines(), 1):
                for sname, sflags in valid_flags.items():
                    if sname in line and ("python" in line or f"/{sname}" in line):
                        after = line.split(sname, 1)[1]
                        after = re.split(r"&&|\|\||;|`|\)\s", after)[0]
                        used = re.findall(r"(--[a-zA-Z0-9][a-zA-Z0-9_-]*)", after)
                        bad = [f for f in used if f not in sflags]
                        if bad:
                            mismatches.append(f"{doc.relative_to(PACK_ROOT)}:{ln_no} ({sname}): invalid flags {bad}")

            # 3. Check relative markdown links exist (ignoring code blocks & placeholders)
            no_code = re.sub(r"```.*?```", "", raw_text, flags=re.DOTALL)
            for m in re.finditer(r"\[[^\]]+\]\(([^)]+)\)", no_code):
                href = m.group(1).strip().split("#")[0]
                if not href or href.startswith(("http://", "https://", "mailto:", "file://")) or "<" in href or "*" in href:
                    continue
                target = (doc.parent / href).resolve()
                if not target.exists():
                    broken_links.append(f"{doc.relative_to(PACK_ROOT)} -> {href}")

        self.assertEqual(mismatches, [], msg="Doc<->CLI flag mismatches:\n" + "\n".join(mismatches))
        self.assertEqual(forbidden_praise, [], msg="Forbidden negative-case references:\n" + "\n".join(forbidden_praise))
        self.assertEqual(obsolete_gates, [], msg="Obsolete non-existent gate names in docs:\n" + "\n".join(obsolete_gates))
        self.assertEqual(broken_links, [], msg="Broken relative Markdown links:\n" + "\n".join(broken_links))

    def test_05_open_source_readiness_and_repo_boundary(self) -> None:
        """Verify standalone open-source artifacts & zero local-path leaks; also enforce parent repo cleanliness when nested."""
        # 1. Open-source release files must exist and CI workflow must parse cleanly
        required_oss_files = (
            PACK_ROOT / "LICENSE",
            PACK_ROOT / ".gitignore",
            PACK_ROOT / "docs" / "architecture-blueprint.md",
            PACK_ROOT / "docs" / "schemas.md",
            PACK_ROOT / "examples" / "appliance_orders" / "run_demo.py",
            PACK_ROOT / ".github" / "workflows" / "ci.yml",
        )
        for req_f in required_oss_files:
            self.assertTrue(req_f.exists() and req_f.is_file(), msg=f"Missing open-source release file: {req_f}")
        ci_parsed = common.parse_yaml_stdlib((PACK_ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8"))
        self.assertIsInstance(ci_parsed, dict)
        self.assertIn("jobs", ci_parsed)

        # 2. Zero local absolute user paths, file:// links, or real personal names/UIDs anywhere in quant-research-pack/ (incl. tests/)
        user_path_re = re.compile(r"/Us" + r"ers/|C:\\Us" + r"ers\\|" + r"file:" + r"///", re.I)
        real_pii_re = re.compile(
            "\u5468\u4e91\u6770|\u674e\u534e\u521a|\u8d75\u5f07\u950b|\u5434\u52c7"
            "|\u5218\u5cfb\u5149|\u6731\u96c6|\u6881\u6d77\u5c71|\u8c2d\u4e3d\u971e"
            "|" + "50998" + "69348" + "|" + "79844" + "99034"
        )
        leaked_paths: list[str] = []
        leaked_pii: list[str] = []
        text_exts = {".md", ".py", ".yaml", ".yml", ".json", ".toml", ".txt", ""}
        for p in sorted(PACK_ROOT.rglob("*")):
            if not p.is_file() or "__pycache__" in p.parts or ".git" in p.parts:
                continue
            if p.suffix.lower() not in text_exts:
                continue
            txt = p.read_text(encoding="utf-8", errors="ignore")
            for ln_no, line in enumerate(txt.splitlines(), 1):
                if user_path_re.search(line):
                    leaked_paths.append(f"{p.relative_to(PACK_ROOT)}:{ln_no}: {line.strip()[:120]}")
                if real_pii_re.search(line):
                    leaked_pii.append(f"{p.relative_to(PACK_ROOT)}:{ln_no}: {line.strip()[:120]}")
        self.assertEqual(leaked_paths, [], msg="Local machine path / file-URI leak detected:\n" + "\n".join(leaked_paths))
        self.assertEqual(leaked_pii, [], msg="Real personal executive name/UID leak detected:\n" + "\n".join(leaked_pii))

        # 3. When nested inside parent EIQAS repo (not a standalone clone), confirm zero modifications to tracked parent files
        if (REPO_ROOT / ".git").exists() and not (PACK_ROOT / ".git").exists():
            r = run_cmd(["git", "status", "--short"], cwd=REPO_ROOT)
            self.assertEqual(r.returncode, 0, r.stderr)
            modified_tracked = [
                ln for ln in r.stdout.splitlines() if ln.strip() and not ln.startswith("?? ")
            ]
            self.assertEqual(
                modified_tracked,
                [],
                msg=f"Tracked repo files outside quant-research-pack/ were modified: {modified_tracked}",
            )


if __name__ == "__main__":
    unittest.main(verbosity=2)
