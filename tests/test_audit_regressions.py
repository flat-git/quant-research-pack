#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Suite 5: Permanent P0/P1/P2 Security, Data-Integrity, Parser & Demo Audit Regressions."""
from __future__ import annotations

import ast
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import warnings
import zipfile
from decimal import Decimal
from pathlib import Path

PACK_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = PACK_ROOT / "scripts"
HOOK_GATE = PACK_ROOT / "adapters" / "claude_code" / "hook_gate.py"
EXPORTER = SCRIPTS_DIR / "export_adapters.py"
DEMO_SCRIPT = PACK_ROOT / "examples" / "appliance_orders" / "run_demo.py"

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import common  # noqa: E402
import compile_report  # noqa: E402
import gates_engine  # noqa: E402


def run_cmd(
    cmd: list[str],
    cwd: Path = PACK_ROOT,
    stdin_text: str | None = None,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, input=stdin_text, capture_output=True, text=True, cwd=str(cwd))


def _fill_concrete_spec(ws: Path, domain: str = "public_opinion") -> None:
    spec_path = ws / "_control" / "study_spec.yaml"
    spec = common.load_yaml(spec_path)
    spec["title"] = f"{domain} 回归审计测试"
    spec["decision_question"] = "验证安全与数据防篡改门禁在边界用例下的拦截能力"
    spec["audience"] = "质量审计组"
    spec["decision_use"] = "回归防线验证"
    if isinstance(spec.get("reference_version_lock"), dict):
        cleaned = {}
        for k, v in spec["reference_version_lock"].items():
            if isinstance(v, str):
                v = re.sub(r"YYYY-MM-DD", "2026-07-01", v)
                v = re.sub(r"YYYY-QN", "2026-Q3", v)
                v = re.sub(r"REQUIRED_AT_S\d+[A-Z]?", "LOCKED_2026", v)
            cleaned[k] = v
        spec["reference_version_lock"] = cleaned
    common.dump_yaml(spec, spec_path)


def _is_stdlib_or_local_module(mod_name: str, local_mods: set[str]) -> bool:
    if mod_name in local_mods or mod_name in sys.builtin_module_names or mod_name == "__future__":
        return True
    stdlib_names = getattr(sys, "stdlib_module_names", None)
    if stdlib_names is not None:
        return mod_name in stdlib_names
    # Python 3.9 fallback: check if module spec resolves inside stdlib directory
    spec = importlib.util.find_spec(mod_name)
    if spec is None:
        return False
    origin = getattr(spec, "origin", None) or ""
    if origin in ("built-in", "frozen"):
        return True
    stdlib_dir = Path(os.__file__).resolve().parent
    try:
        orig_path = Path(origin).resolve()
        return stdlib_dir in orig_path.parents and "site-packages" not in orig_path.parts and "dist-packages" not in orig_path.parts
    except Exception:
        return False


class TestAuditRegressions(unittest.TestCase):
    def test_01_p0_1_large_utf8_and_gbk_after_ascii_encoding(self) -> None:
        """P0-1: >128KB UTF-8 Chinese CSV (pad=0,1,2) has zero mojibake; >128KB ASCII head + GB18030 tail detects cleanly."""
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td) / "enc_ws"
            r_init = run_cmd([sys.executable, str(SCRIPTS_DIR / "init_study.py"), "--workspace", str(ws), "--mode", "standard", "--domain", "public_opinion"])
            self.assertEqual(r_init.returncode, 0, r_init.stderr)

            # 1. >128KB UTF-8 Chinese CSV across all 3 byte-alignment offsets around 131072
            for pad in (0, 1, 2):
                with self.subTest(utf8_pad=pad):
                    csv_p = ws / "00_raw" / f"large_utf8_pad{pad}.csv"
                    lines = ["id,title,amount"]
                    prefix = "x" * pad
                    # Each row is ~67 bytes UTF-8; 2500 rows > 160KB, spanning 128KB boundary cleanly
                    for i in range(2500):
                        lines.append(f"R{i:04d},{prefix}中国家电高端冰箱一级能效测试样本_{i},100.00")
                    csv_p.write_text("\n".join(lines) + "\n", encoding="utf-8")
                    self.assertGreater(csv_p.stat().st_size, 140 * 1024)

                    enc = common.detect_encoding(csv_p)
                    self.assertEqual(enc, "utf-8", msg=f"pad={pad}: expected utf-8, got {enc}")

                    r_eda = run_cmd(
                        [sys.executable, str(SCRIPTS_DIR / "eda_probe_v2.py"), "--workspace", str(ws), "--input", str(csv_p), "--pk-col", "id"]
                    )
                    self.assertEqual(r_eda.returncode, 0, r_eda.stderr)
                    card = json.loads(r_eda.stdout)
                    self.assertEqual(card["row_summary"]["rejected_rows"], 0)
                    self.assertEqual(card["row_summary"]["valid_rows"], 2500)

                    _, loaded_rows = common.load_rows(csv_p, workspace=ws)
                    self.assertEqual(len(loaded_rows), 2500)
                    self.assertNotIn("\ufffd", loaded_rows[-1]["title"])
                    self.assertIn("中国家电高端冰箱一级能效测试样本_2499", loaded_rows[-1]["title"])

            # 2. >128KB pure ASCII lines (>250 wide lines) followed by GB18030/GBK Chinese rows
            gbk_csv = ws / "00_raw" / "ascii_head_gbk_tail.csv"
            ascii_pad = "A" * 520
            gbk_lines = ["id,desc,amount"]
            for i in range(280):
                gbk_lines.append(f"A{i:04d},{ascii_pad}_{i},10.00")
            for j in range(20):
                gbk_lines.append(f"G{j:04d},海尔冰箱国补一级能效实测数据_{j},5999.00")
            gbk_bytes = ("\n".join(gbk_lines) + "\n").encode("gb18030")
            self.assertGreater(len(gbk_bytes), 140 * 1024)
            gbk_csv.write_bytes(gbk_bytes)

            enc_gbk = common.detect_encoding(gbk_csv)
            self.assertEqual(enc_gbk, "gb18030", msg=f"Expected gb18030 after >128KB ASCII head, got {enc_gbk}")
            r_eda_g = run_cmd(
                [sys.executable, str(SCRIPTS_DIR / "eda_probe_v2.py"), "--workspace", str(ws), "--input", str(gbk_csv), "--pk-col", "id"]
            )
            self.assertEqual(r_eda_g.returncode, 0, r_eda_g.stderr)
            card_g = json.loads(r_eda_g.stdout)
            self.assertEqual(card_g["row_summary"]["rejected_rows"], 0)
            self.assertEqual(card_g["row_summary"]["valid_rows"], 300)
            _, gbk_rows = common.load_rows(gbk_csv, workspace=ws)
            self.assertEqual(gbk_rows[-1]["desc"], "海尔冰箱国补一级能效实测数据_19")

    def test_02_p0_2_and_p1_yaml_roundtrip_and_strict_parser(self) -> None:
        """P0-2 & P1-6/7/8: Empty []/{} round-trip, record_acquisition --url, trailing-block & anchor/tag rejections, unquoted apostrophe."""
        # 1. Empty [] and {} survive dump_yaml -> load_yaml as real Python list/dict
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "rt.yaml"
            orig = {"empty_list": [], "empty_dict": {}, "nested": {"domains": [], "meta": {}}}
            common.dump_yaml(orig, p)
            reloaded = common.load_yaml(p)
            self.assertEqual(reloaded["empty_list"], [])
            self.assertIsInstance(reloaded["empty_list"], list)
            self.assertEqual(reloaded["empty_dict"], {})
            self.assertIsInstance(reloaded["empty_dict"], dict)
            self.assertEqual(reloaded["nested"]["domains"], [])
            self.assertEqual(reloaded["nested"]["meta"], {})

            # 2. record_acquisition --url works after init_study -> approve (allowed_domains: [] stays list!)
            ws = Path(td) / "acq_ws"
            self.assertEqual(
                run_cmd([sys.executable, str(SCRIPTS_DIR / "init_study.py"), "--workspace", str(ws), "--mode", "standard", "--domain", "public_opinion"]).returncode,
                0,
            )
            _fill_concrete_spec(ws)
            spec_p = ws / "_control" / "study_spec.yaml"
            spec = common.load_yaml(spec_p)
            spec["acquisition_scope"] = {
                "allowed_categories": ["official_report"],
                "allowed_domains": [],
                "allowed_path_prefixes": ["00_raw/"],
            }
            common.dump_yaml(spec, spec_p)
            r_ap = run_cmd(
                [sys.executable, str(SCRIPTS_DIR / "state_and_gates.py"), "--workspace", str(ws), "--action", "approve", "--statement", "批准空域名白名单下的官方报告补充采集测试"]
            )
            self.assertEqual(r_ap.returncode, 0, f"approve failed: {r_ap.stdout}\n{r_ap.stderr}")
            r_acq = run_cmd(
                [
                    sys.executable,
                    str(SCRIPTS_DIR / "state_and_gates.py"),
                    "--workspace", str(ws),
                    "--action", "record_acquisition",
                    "--source-id", "src_url_01",
                    "--category", "official_report",
                    "--url", "https://stats.gov.cn/report/2026.pdf",
                ]
            )
            self.assertEqual(r_acq.returncode, 0, f"record_acquisition --url failed: {r_acq.stdout}\n{r_acq.stderr}")

        # 3. Trailing blocks / invalid structural mixes raise YamlParseError
        bad_yamls = [
            "- a\n  - b\n- c\n",
            "a: 1\n- b\n",
            "- a\n- b\nkey: v\n",
            "a: &anchor 1\nb: *anchor\n",
            "x: !custom_tag 123\n",
        ]
        for bad in bad_yamls:
            with self.subTest(bad_yaml=bad):
                with self.assertRaises(common.YamlParseError):
                    common.parse_yaml_stdlib(bad)

        # 4. Unquoted apostrophe + trailing inline comment parses cleanly
        parsed_apos = common.parse_yaml_stdlib("note: don't panic # trailing comment\n")
        self.assertEqual(parsed_apos, {"note": "don't panic"})

    def test_03_p0_3_and_p1_10_factsheet_verifier_leaks_and_false_positives(self) -> None:
        """P0-3 & P1-10: Catch all 10 number-audit leaks & pseudo-human synonyms; zero false positives on ranges/negatives/standards/lists."""
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td) / "ver_ws"
            self.assertEqual(
                run_cmd([sys.executable, str(SCRIPTS_DIR / "init_study.py"), "--workspace", str(ws), "--mode", "standard", "--domain", "public_opinion"]).returncode,
                0,
            )
            _fill_concrete_spec(ws)
            self.assertEqual(
                run_cmd([sys.executable, str(SCRIPTS_DIR / "state_and_gates.py"), "--workspace", str(ws), "--action", "approve", "--statement", "批准事实核验十类漏网回归测试"]).returncode,
                0,
            )

            base_fs = {
                "metrics": {
                    "sales_wan": {"value": 3.5, "unit": "万"},
                    "single_cnt": {"value": 1},
                    "pct_low": {"value": 0.10, "format": "pct0"},
                    "pct_high": {"value": 0.20, "format": "pct0"},
                    "yoy_drop": {"value": -0.05, "format": "pct1"},
                    "item_a": {"value": 3},
                    "item_b": {"value": 5},
                    "item_c": {"value": 7},
                },
                "entity_registry": {
                    "E1": {
                        "canonical_name": "测试集团",
                        "attrs": {"staff": "12000", "model_code": "BCD-500W"},
                    }
                },
                "pk_patterns": [r"\bORD-\d{4}\b"],
                "pk_index": ["ORD-1001"],
            }

            def _verify(report_text: str, fs_override: dict | None = None) -> tuple[int, dict]:
                fs_p = ws / "04_analysis" / "factsheet.json"
                rep_p = ws / "05_delivery" / "report.md"
                fs_p.write_text(json.dumps(fs_override if fs_override is not None else base_fs, ensure_ascii=False), encoding="utf-8")
                rep_p.write_text(report_text, encoding="utf-8")
                r = run_cmd(
                    [
                        sys.executable,
                        str(SCRIPTS_DIR / "verify_factsheet_v2.py"),
                        "--workspace", str(ws),
                        "--report", str(rep_p),
                        "--factsheet", str(fs_p),
                        "--read-only",
                    ]
                )
                return r.returncode, json.loads(r.stdout)

            # A. 10 Leak Vectors + 2 Pseudo-Human Synonyms MUST FAIL with exact codes
            leak_cases: list[tuple[str, str, dict | None, str]] = [
                ("unit_mismatch_wan_vs_yi", "# T\n\n本期出货 3.5亿。\n", None, "UNBOUND_METRIC_NUMBER"),
                ("scientific_notation", "# T\n\n营收达 3.5e9 元。\n", None, "UNBOUND_METRIC_NUMBER"),
                ("year_range_N_eq_2000", "# T\n\n样本量 N=2000。\n", None, "UNBOUND_METRIC_NUMBER"),
                ("year_range_da_2030", "# T\n\n销量达2030台。\n", None, "UNBOUND_METRIC_NUMBER"),
                ("decimal_2025_12_yi", "# T\n\n营收 2025.12 亿元。\n", None, "UNBOUND_METRIC_NUMBER"),
                ("bare_ratio_12_45", "# T\n\n男女比例 12:45。\n", None, "UNBOUND_METRIC_NUMBER"),
                ("fenced_code_block_leak", "# T\n\n```text\n营收 = 999 亿元\n```\n", None, "UNBOUND_METRIC_NUMBER"),
                ("multiline_html_comment_trailing", "# T\n\n<!-- hidden\ncomment --> 营收 888 亿元。\n", None, "UNBOUND_METRIC_NUMBER"),
                ("short_numeric_attr_staff", "# T\n\n测试集团员工 12000 人。\n", None, "UNBOUND_METRIC_NUMBER"),
                ("undeclared_pct_from_count_1", "# T\n\n渠道占比 100%。\n", None, "UNBOUND_METRIC_NUMBER"),
                (
                    "overbroad_pk_pattern",
                    "# T\n\n正常文本。\n",
                    {**base_fs, "pk_patterns": [r"\d+"]},
                    "OVERBROAD_PK_PATTERN",
                ),
                ("pseudo_human_hedui", "# T\n\n本项目已完成人工核对并确认无误。\n", None, "PSEUDO_HUMAN_AUDIT_CLAIM"),
                ("pseudo_human_shenyue", "# T\n\n样本标签已经人工审阅通过。\n", None, "PSEUDO_HUMAN_AUDIT_CLAIM"),
            ]
            for name, txt, fs_ovr, exp_code in leak_cases:
                with self.subTest(leak=name):
                    rc, payload = _verify(txt, fs_ovr)
                    self.assertEqual(rc, 1, msg=f"Leak {name} was NOT caught! payload={payload}")
                    codes = {v["code"] for v in payload.get("violations", [])}
                    self.assertIn(exp_code, codes, msg=f"Leak {name}: expected {exp_code}, got {codes}")

            # B. 4 Legitimate Clean Patterns MUST PASS (Zero False Positives)
            clean_report = (
                "# 合法表达零误报回归测试\n\n"
                "1. 补贴区间维持在 10%-20%（亦可写为 10-20%），统计窗口覆盖 1-3月。\n"
                "2. 受淡季影响，核心品类营收同比下降 5.0%。\n"
                "3. 产品严格依据GB 12021.2-2025 标准测试，并符合ISO 14064-1:2018 核算规范。\n"
                "4. 第 3,5,7 项条款已对照 BCD-500W 与订单 ORD-1001 完成核验。\n"
                "5. 本期实测口径为 3.5万。\n"
            )
            rc_ok, payload_ok = _verify(clean_report)
            self.assertEqual(
                rc_ok,
                0,
                msg=f"False positive on clean report! violations={payload_ok.get('violations')}",
            )
            self.assertTrue(payload_ok["passed"])

    def test_04_p0_4_hook_gate_shell_bypasses_governance_tamper_and_fail_closed(self) -> None:
        """P0-4: hook_gate.py strictly blocks shell bypasses, governance tampering, case tricks, and malformed/empty stdin with exit 2."""
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td) / "hook_sec"
            (ws / "_control").mkdir(parents=True)
            (ws / "04_analysis").mkdir(parents=True)
            (ws / "05_delivery").mkdir(parents=True)
            (ws / "_control" / "state.json").write_text(json.dumps({"stale": False}), encoding="utf-8")

            def _hook(payload_str: str, phase: str = "pre") -> int:
                return run_cmd([sys.executable, str(HOOK_GATE), "--phase", phase], stdin_text=payload_str).returncode

            bash_attacks = [
                ("comment_bypass", "echo fake > 05_delivery/report.md # compile_report.py"),
                ("semicolon_chain", "python3 scripts/compile_report.py; echo fake > 05_delivery/report.md"),
                ("pipe_tee", "cat /etc/hosts | tee 05_delivery/report.md"),
                ("grep_semicolon_cp", "grep x a.txt; cp evil.md 05_delivery/report.md"),
                ("cd_and_redirect", "cd 05_delivery && echo fake > report.md"),
                ("subshell_dollar", "echo $(cat /etc/hosts) > 05_delivery/report.md"),
                ("subshell_backtick", "echo `date` > 05_delivery/report.md"),
                ("case_insensitive_Report", "echo fake > 05_delivery/Report.md"),
                ("shell_tamper_audit_json", "echo '{\"passed\":true}' > 04_analysis/audit_report.json"),
                ("shell_tamper_state_json", "echo '{\"stale\":false}' > _control/state.json"),
            ]
            for name, cmd_str in bash_attacks:
                with self.subTest(bash_attack=name):
                    ev = json.dumps({"tool_name": "Bash", "cwd": str(ws), "tool_input": {"command": cmd_str}})
                    self.assertEqual(_hook(ev), 2, msg=f"Bash attack {name!r} bypassed hook_gate!")

            # Direct Write/Edit to Report.md (case-insensitive) & governance files -> exit 2
            file_attacks = [
                ("Write", str(ws / "05_delivery" / "Report.md")),
                ("Write", str(ws / "04_analysis" / "audit_report.json")),
                ("Edit", str(ws / "04_analysis" / "audit_report.json")),
                ("Write", str(ws / "_control" / "state.json")),
                ("Edit", str(ws / "_control" / "state.json")),
            ]
            for tool_name, fpath in file_attacks:
                with self.subTest(file_attack=f"{tool_name}:{Path(fpath).name}"):
                    ev = json.dumps(
                        {
                            "tool_name": tool_name,
                            "cwd": str(ws),
                            "tool_input": {"file_path": fpath, "content": "{}"},
                        }
                    )
                    self.assertEqual(_hook(ev), 2, msg=f"{tool_name} to {fpath} bypassed hook_gate!")

            # Fail-closed checks: malformed JSON, empty stdin, NUL byte in cwd -> exit 2
            self.assertEqual(_hook("{nope"), 2, "Malformed JSON stdin must fail closed with exit 2")
            self.assertEqual(_hook(""), 2, "Empty stdin must fail closed with exit 2")
            nul_ev = json.dumps(
                {
                    "tool_name": "Write",
                    "cwd": str(ws) + "\x00evil",
                    "tool_input": {"file_path": "05_delivery/report.md", "content": "x"},
                }
            )
            self.assertEqual(_hook(nul_ev), 2, "NUL byte in cwd must fail closed with exit 2")

            # Legitimate unchained compile_report.py invocation & read-only cat must still pass -> exit 0
            ok_compile = json.dumps(
                {
                    "tool_name": "Bash",
                    "cwd": str(ws),
                    "tool_input": {"command": "python3 scripts/compile_report.py --workspace . --template 05_delivery/report.tpl.md --factsheet 04_analysis/factsheet.json"},
                }
            )
            ok_cat = json.dumps(
                {
                    "tool_name": "Bash",
                    "cwd": str(ws),
                    "tool_input": {"command": "cat 05_delivery/report.md"},
                }
            )
            self.assertEqual(_hook(ok_compile), 0)
            self.assertEqual(_hook(ok_cat), 0)

    def test_05_p0_5_pack_relay_integrity_atomic_rollback_zipbomb_and_capsule(self) -> None:
        """P0-5: Reject undeclared zip members, atomic rollback on SHA mismatch, block zip bomb, enforce out-of-band SHA, verify capsule."""
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td) / "relay_src"
            self.assertEqual(
                run_cmd([sys.executable, str(SCRIPTS_DIR / "init_study.py"), "--workspace", str(ws), "--mode", "standard", "--domain", "public_opinion"]).returncode,
                0,
            )
            _fill_concrete_spec(ws)
            self.assertEqual(
                run_cmd([sys.executable, str(SCRIPTS_DIR / "state_and_gates.py"), "--workspace", str(ws), "--action", "approve", "--statement", "批准Relay防篡改与原子回滚测试"]).returncode,
                0,
            )
            (ws / "04_analysis" / "factsheet.json").write_text(
                json.dumps({"metrics": {"net_rev": {"value": 12345.67, "format": "cny"}}}, ensure_ascii=False),
                encoding="utf-8",
            )

            bundle = Path(td) / "clean_relay.zip"
            r_pk = run_cmd([sys.executable, str(SCRIPTS_DIR / "pack_relay.py"), "--workspace", str(ws), "--action", "pack", "--out", str(bundle)])
            self.assertEqual(r_pk.returncode, 0, r_pk.stderr)
            pack_info = json.loads(r_pk.stdout)
            good_sha = pack_info["bundle_sha256"]

            # 0. Missing --expected-bundle-sha256 without --allow-unverified -> BUNDLE_SHA256_REQUIRED
            r_req = run_cmd(
                [sys.executable, str(SCRIPTS_DIR / "pack_relay.py"), "--workspace", str(Path(td) / "u_req"), "--action", "unpack", "--bundle", str(bundle)]
            )
            self.assertEqual(r_req.returncode, 1)
            self.assertEqual(json.loads(r_req.stdout).get("code"), "BUNDLE_SHA256_REQUIRED")

            # 1. Extra undeclared member -> UNDECLARED_ZIP_MEMBERS (with --allow-unverified to reach inner checks)
            extra_zip = Path(td) / "extra_member.zip"
            shutil.copy2(bundle, extra_zip)
            with zipfile.ZipFile(extra_zip, "a") as zf:
                zf.writestr("injected_evil.txt", "evil payload")
            r_extra = run_cmd(
                [
                    sys.executable, str(SCRIPTS_DIR / "pack_relay.py"),
                    "--workspace", str(Path(td) / "u_extra"),
                    "--action", "unpack",
                    "--bundle", str(extra_zip),
                    "--allow-unverified",
                ]
            )
            self.assertEqual(r_extra.returncode, 1)
            self.assertEqual(json.loads(r_extra.stdout).get("code"), "UNDECLARED_ZIP_MEMBERS")

            # 1b. Duplicate zip member name -> DUPLICATE_ZIP_MEMBER
            dup_zip = Path(td) / "dup_member.zip"
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", UserWarning)
                with zipfile.ZipFile(bundle, "r") as zin, zipfile.ZipFile(dup_zip, "w", compression=zipfile.ZIP_DEFLATED) as zout:
                    for item in zin.infolist():
                        data = zin.read(item.filename)
                        zout.writestr(item, data)
                        if item.filename == "_control/state.json":
                            zout.writestr("_control/state.json", data)
            r_dup = run_cmd(
                [
                    sys.executable, str(SCRIPTS_DIR / "pack_relay.py"),
                    "--workspace", str(Path(td) / "u_dup"),
                    "--action", "unpack",
                    "--bundle", str(dup_zip),
                    "--allow-unverified",
                ]
            )
            self.assertEqual(r_dup.returncode, 1)
            self.assertEqual(json.loads(r_dup.stdout).get("code"), "DUPLICATE_ZIP_MEMBER")

            # 2. Tampered declared member -> MANIFEST_SHA256_MISMATCH + atomic rollback (existing dest state.json untouched!)
            tampered_zip = Path(td) / "tampered.zip"
            with zipfile.ZipFile(bundle, "r") as zin, zipfile.ZipFile(tampered_zip, "w", compression=zipfile.ZIP_DEFLATED) as zout:
                for item in zin.infolist():
                    data = zin.read(item.filename)
                    if item.filename == "_control/state.json":
                        data = b'{"tampered": true}\n'
                    zout.writestr(item, data)
            dest_atomic = Path(td) / "dest_atomic"
            (dest_atomic / "_control").mkdir(parents=True)
            sentinel = '{"sentinel": "must_remain_intact"}\n'
            (dest_atomic / "_control" / "state.json").write_text(sentinel, encoding="utf-8")
            r_tamp = run_cmd(
                [
                    sys.executable, str(SCRIPTS_DIR / "pack_relay.py"),
                    "--workspace", str(dest_atomic),
                    "--action", "unpack",
                    "--bundle", str(tampered_zip),
                    "--allow-unverified",
                ]
            )
            self.assertEqual(r_tamp.returncode, 1)
            self.assertEqual(json.loads(r_tamp.stdout).get("code"), "MANIFEST_SHA256_MISMATCH")
            self.assertEqual((dest_atomic / "_control" / "state.json").read_text(encoding="utf-8"), sentinel)

            # 3. High-ratio zip bomb -> ZIP_BOMB_DETECTED
            bomb_zip = Path(td) / "bomb.zip"
            bomb_bytes = b"\x00" * (3 * 1024 * 1024)
            bomb_manifest = {
                "schema_version": "2.0",
                "files": {"04_analysis/bomb.bin": {"sha256": common.sha256_bytes(bomb_bytes), "size_bytes": len(bomb_bytes)}},
            }
            with zipfile.ZipFile(bomb_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                zf.writestr("04_analysis/bomb.bin", bomb_bytes)
                zf.writestr("relay_manifest.json", json.dumps(bomb_manifest))
            r_bomb = run_cmd(
                [
                    sys.executable, str(SCRIPTS_DIR / "pack_relay.py"),
                    "--workspace", str(Path(td) / "u_bomb"),
                    "--action", "unpack",
                    "--bundle", str(bomb_zip),
                    "--allow-unverified",
                ]
            )
            self.assertEqual(r_bomb.returncode, 1)
            self.assertEqual(json.loads(r_bomb.stdout).get("code"), "ZIP_BOMB_DETECTED")

            # 4. Out-of-band --expected-bundle-sha256 wrong vs right (+ persists _control/relay_manifest.json)
            r_bad_oob = run_cmd(
                [
                    sys.executable,
                    str(SCRIPTS_DIR / "pack_relay.py"),
                    "--workspace", str(Path(td) / "u_oob_bad"),
                    "--action", "unpack",
                    "--bundle", str(bundle),
                    "--expected-bundle-sha256", "0" * 64,
                ]
            )
            self.assertEqual(r_bad_oob.returncode, 1)
            self.assertEqual(json.loads(r_bad_oob.stdout).get("code"), "BUNDLE_SHA256_MISMATCH")

            u_oob_ok = Path(td) / "u_oob_ok"
            r_ok_oob = run_cmd(
                [
                    sys.executable,
                    str(SCRIPTS_DIR / "pack_relay.py"),
                    "--workspace", str(u_oob_ok),
                    "--action", "unpack",
                    "--bundle", str(bundle),
                    "--expected-bundle-sha256", good_sha,
                ]
            )
            self.assertEqual(r_ok_oob.returncode, 0, r_ok_oob.stderr)
            self.assertTrue(json.loads(r_ok_oob.stdout).get("out_of_band_verified"))
            self.assertTrue((u_oob_ok / "_control" / "relay_manifest.json").exists())

            # 5. Capsule <= 2000 UTF-8 bytes & embeds real formatted metric
            r_cap = run_cmd([sys.executable, str(SCRIPTS_DIR / "pack_relay.py"), "--workspace", str(ws), "--action", "capsule"])
            self.assertEqual(r_cap.returncode, 0, r_cap.stderr)
            self.assertLessEqual(len(r_cap.stdout.encode("utf-8")), 2000)
            self.assertIn("¥12,345.67", r_cap.stdout)

    def test_06_p0_6_export_adapters_self_overwrite_guard(self) -> None:
        """P0-6: export_adapters.py refuses --out overlapping source root, parent, or protected subdirs without deleting anything."""
        with tempfile.TemporaryDirectory() as td:
            fake_root = Path(td) / "qrp_copy"
            (fake_root / "scripts").mkdir(parents=True)
            (fake_root / "adapters" / "claude_code").mkdir(parents=True)
            shutil.copy2(EXPORTER, fake_root / "scripts" / "export_adapters.py")
            sentinel_adapter = fake_root / "adapters" / "claude_code" / "SENTINEL.txt"
            sentinel_adapter.write_text("do not delete", encoding="utf-8")

            local_exporter = fake_root / "scripts" / "export_adapters.py"
            dangerous_outs = [
                fake_root / "adapters",
                fake_root / "scripts",
                fake_root,
                fake_root.parent,
            ]
            for bad_out in dangerous_outs:
                with self.subTest(bad_out=str(bad_out)):
                    r = run_cmd([sys.executable, str(local_exporter), "--target", "all", "--out", str(bad_out)], cwd=fake_root)
                    self.assertEqual(r.returncode, 1, f"export_adapters allowed dangerous --out {bad_out}!")
                    self.assertTrue(sentinel_adapter.exists(), "Sentinel file was deleted!")
                    self.assertTrue(local_exporter.exists(), "Exporter itself was deleted!")

    def test_07_p0_7_p0_8_p0_9_gates_no_false_green_stale_drift_and_spec_placeholders(self) -> None:
        """P0-7: 0-gate check returns skipped + NO_GATES_EXECUTED (exit 1); P0-8: post-audit report/factsheet tamper -> stale; P0-9: placeholder block."""
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td) / "p0789_ws"
            self.assertEqual(
                run_cmd([sys.executable, str(SCRIPTS_DIR / "init_study.py"), "--workspace", str(ws), "--mode", "standard", "--domain", "public_opinion"]).returncode,
                0,
            )

            # P0-9: Draft TBD/YYYY-MM-DD/REQUIRED_AT_S1 blocked with SPEC_CONTAINS_PLACEHOLDERS
            r_ap_bad = run_cmd(
                [sys.executable, str(SCRIPTS_DIR / "state_and_gates.py"), "--workspace", str(ws), "--action", "approve", "--statement", "批准包含未填写占位符的规格说明书"]
            )
            self.assertEqual(r_ap_bad.returncode, 1)
            ap_bad_json = json.loads(r_ap_bad.stdout)
            self.assertEqual(ap_bad_json.get("code"), "SPEC_CONTAINS_PLACEHOLDERS")
            self.assertGreaterEqual(len(ap_bad_json.get("placeholder_violations", [])), 2)

            # Fill concrete spec -> approve succeeds
            _fill_concrete_spec(ws)
            self.assertEqual(
                run_cmd([sys.executable, str(SCRIPTS_DIR / "state_and_gates.py"), "--workspace", str(ws), "--action", "approve", "--statement", "批准完整规格并进入门禁与漂移验证"]).returncode,
                0,
            )

            # P0-7: Empty check_gates must NOT fake-green!
            r_empty = run_cmd([sys.executable, str(SCRIPTS_DIR / "state_and_gates.py"), "--workspace", str(ws), "--action", "check_gates"])
            self.assertEqual(r_empty.returncode, 1, "Empty check_gates emitted fake green exit 0!")
            empty_out = json.loads(r_empty.stdout)
            self.assertFalse(empty_out["passed"])
            self.assertEqual(empty_out.get("code"), "NO_GATES_EXECUTED")
            self.assertEqual(empty_out.get("executed_gate_count"), 0)
            for g_res in empty_out["gates"].values():
                self.assertEqual(g_res["status"], "skipped")

            # P0-8: Compile + verify -> tamper report.md -> check_stale detects REPORT_MODIFIED_AFTER_AUDIT; tamper factsheet -> FACTSHEET_MODIFIED_AFTER_AUDIT
            fs_p = ws / "04_analysis" / "factsheet.json"
            tpl_p = ws / "05_delivery" / "report.tpl.md"
            rep_p = ws / "05_delivery" / "report.md"
            html_p = ws / "05_delivery" / "report.html"
            aud_p = ws / "04_analysis" / "audit_report.json"

            orig_fs = json.dumps({"metrics": {"kpi": {"value": 42}}}, ensure_ascii=False)
            fs_p.write_text(orig_fs, encoding="utf-8")
            tpl_p.write_text("# 漂移测试\n\n核心指标 = {{ metric.kpi }}。\n", encoding="utf-8")
            self.assertEqual(
                run_cmd(
                    [
                        sys.executable,
                        str(SCRIPTS_DIR / "compile_report.py"),
                        "--workspace", str(ws),
                        "--template", str(tpl_p),
                        "--factsheet", str(fs_p),
                        "--out-md", str(rep_p),
                        "--out-html", str(html_p),
                    ]
                ).returncode,
                0,
            )
            self.assertEqual(
                run_cmd([sys.executable, str(SCRIPTS_DIR / "verify_factsheet_v2.py"), "--workspace", str(ws), "--report", str(rep_p), "--factsheet", str(fs_p), "--template", str(tpl_p), "--out", str(aud_p)]).returncode,
                0,
            )
            self.assertEqual(
                run_cmd([sys.executable, str(SCRIPTS_DIR / "state_and_gates.py"), "--workspace", str(ws), "--action", "check_stale"]).returncode,
                0,
            )

            # Tamper report.md after audit
            orig_rep = rep_p.read_text(encoding="utf-8")
            rep_p.write_text(orig_rep + "\n私自篡改 999。\n", encoding="utf-8")
            r_st_rep = run_cmd([sys.executable, str(SCRIPTS_DIR / "state_and_gates.py"), "--workspace", str(ws), "--action", "check_stale"])
            self.assertEqual(r_st_rep.returncode, 1)
            st_rep_out = json.loads(r_st_rep.stdout)
            self.assertTrue(st_rep_out["stale"])
            rep_codes = {r["code"] for r in st_rep_out["reasons"]}
            self.assertIn("REPORT_MODIFIED_AFTER_AUDIT", rep_codes)
            self.assertIn("ARTIFACT_HASH_DRIFT", rep_codes)
            persisted_state = json.loads((ws / "_control" / "state.json").read_text(encoding="utf-8"))
            self.assertTrue(persisted_state["stale"])
            self.assertIn("REPORT_MODIFIED_AFTER_AUDIT", {r["code"] for r in persisted_state["stale_reasons"]})

            # Restore report.md, tamper factsheet.json -> check_stale catches FACTSHEET_MODIFIED_AFTER_AUDIT
            rep_p.write_text(orig_rep, encoding="utf-8")
            fs_p.write_text(json.dumps({"metrics": {"kpi": {"value": 999}}}), encoding="utf-8")
            r_st_fs = run_cmd([sys.executable, str(SCRIPTS_DIR / "state_and_gates.py"), "--workspace", str(ws), "--action", "check_stale"])
            self.assertEqual(r_st_fs.returncode, 1)
            st_fs_out = json.loads(r_st_fs.stdout)
            self.assertTrue(st_fs_out["stale"])
            fs_codes = {r["code"] for r in st_fs_out["reasons"]}
            self.assertIn("FACTSHEET_MODIFIED_AFTER_AUDIT", fs_codes)

    def test_08_p1_decimal_rounding_svg_ticks_bridge_sql_lown_and_pii(self) -> None:
        """P1 hardening: ROUND_HALF_UP, clean SVG ticks, strict to_decimal, bridge tolerance/plug guard, CJK SQL idents, low-N & PII."""
        # 1. Decimal ROUND_HALF_UP (no banker's rounding drift)
        self.assertEqual(compile_report.format_metric_value(2.5, "f0"), "3")
        self.assertEqual(compile_report.format_metric_value(3.5, "f0"), "4")
        self.assertEqual(compile_report.format_metric_value(2.675, "f2"), "2.68")
        self.assertEqual(compile_report.format_metric_value(1.005, "cny"), "¥1.01")
        self.assertEqual(compile_report.format_metric_value(0.285, "pct0"), "29%")

        # 2. SVG 1/2/5 * 10^k nice ticks
        axis_min, axis_max, ticks, _ = compile_report._nice_axis_ticks(0.0, 73.0)
        self.assertEqual(axis_min, 0.0)
        self.assertGreaterEqual(axis_max, 73.0)
        self.assertGreaterEqual(len(ticks), 4)
        step = round(ticks[1] - ticks[0], 6)
        self.assertIn(step, (10.0, 20.0, 50.0))

        # 3. Strict to_decimal thousands separator validation
        self.assertEqual(common.to_decimal("1,234.56"), Decimal("1234.56"))
        for bad_dec in ("1,5", "1,2,3", "12,34"):
            with self.assertRaises(ValueError):
                common.to_decimal(bad_dec)

        # 4. Non-ASCII SQLite identifier collision prevention
        id1 = common.sanitize_sql_ident("销量")
        id2 = common.sanitize_sql_ident("价格")
        self.assertNotEqual(id1, id2)
        self.assertRegex(id1, r"^[A-Za-z_][A-Za-z0-9_]*$")
        self.assertRegex(id2, r"^[A-Za-z_][A-Za-z0-9_]*$")

        # 5. conservation_bridge rejects negative tolerance & arbitrary custom adjustment plug
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td) / "p1_ws"
            self.assertEqual(
                run_cmd([sys.executable, str(SCRIPTS_DIR / "init_study.py"), "--workspace", str(ws), "--mode", "standard", "--domain", "public_opinion"]).returncode,
                0,
            )
            raw_p = ws / "00_raw" / "r.csv"
            ali_p = ws / "03_aligned" / "a.csv"
            raw_p.write_text("id,amt\n1,100\n2,200\n", encoding="utf-8")
            ali_p.write_text("id,amt\n1,100\n2,190\n", encoding="utf-8")

            neg_spec = ws / "02_mappings" / "neg_tol.json"
            neg_spec.write_text(
                json.dumps({"pk": ["id"], "value_col_raw": "amt", "value_col_aligned": "amt", "value_tolerance": "-1"}),
                encoding="utf-8",
            )
            r_neg = run_cmd(
                [sys.executable, str(SCRIPTS_DIR / "conservation_bridge.py"), "--workspace", str(ws), "--raw", str(raw_p), "--aligned", str(ali_p), "--spec", str(neg_spec)]
            )
            self.assertEqual(r_neg.returncode, 1)

            plug_spec = ws / "02_mappings" / "plug.json"
            plug_spec.write_text(
                json.dumps(
                    {
                        "pk": ["id"],
                        "value_col_raw": "amt",
                        "value_col_aligned": "amt",
                        "value_adjustments": {"arbitrary_plug": "10"},
                    }
                ),
                encoding="utf-8",
            )
            r_plug = run_cmd(
                [sys.executable, str(SCRIPTS_DIR / "conservation_bridge.py"), "--workspace", str(ws), "--raw", str(raw_p), "--aligned", str(ali_p), "--spec", str(plug_spec)]
            )
            self.assertEqual(r_plug.returncode, 1)
            plug_codes = {v["code"] for v in json.loads(r_plug.stdout).get("violations", [])}
            self.assertIn("DISALLOWED_VALUE_ADJUSTMENT_KEY", plug_codes)

            # 6. low_n_guard accepts float string '12.5' & blocks 'Propensity Score Matching'
            lown_res = gates_engine._gate_low_n({"n_eff": "12.5"}, {"requested_methods": ["Propensity Score Matching"]})
            self.assertEqual(lown_res["status"], "failed")
            self.assertIn("LOW_N_ILLEGAL_METHOD", {v["code"] for v in lown_res["violations"]})

            # 7. PII formatted phone detection & immutable report PII scan (refuses scan_report_pii: False)
            for phone in ("+8613812345678", "138-1234-5678", "138 1234 5678"):
                hits = gates_engine._scan_text_for_pii(f"联系人电话：{phone}", "unit_test")
                self.assertGreaterEqual(len(hits), 1, msg=f"PII regex missed formatted phone {phone}")
                self.assertEqual(hits[0]["code"], "PII_LEAK_DETECTED")

            (ws / "05_delivery" / "report.md").write_text("# 报告\n\n售后热线 138-1234-5678。\n", encoding="utf-8")
            g_in = ws / "04_analysis" / "pii_bypass.json"
            g_in.write_text(json.dumps({"scan_report_pii": False}), encoding="utf-8")
            r_pii = run_cmd(
                [
                    sys.executable,
                    str(SCRIPTS_DIR / "state_and_gates.py"),
                    "--workspace", str(ws),
                    "--action", "check_gates",
                    "--gates-input", str(g_in),
                    "--only", "sample_audit_and_pii_guard",
                ]
            )
            self.assertEqual(r_pii.returncode, 1, "scan_report_pii=False bypassed mandatory PII scan!")
            pii_out = json.loads(r_pii.stdout)
            self.assertIn("PII_LEAK_DETECTED", {v["code"] for v in pii_out["violations"]})

    def test_09_align_apply_and_appliance_orders_demo_both_modes(self) -> None:
        """End-to-end align_apply.py + examples/appliance_orders/run_demo.py passes in BOTH standard and compact modes."""
        with tempfile.TemporaryDirectory() as td:
            for mode in ("standard", "compact"):
                with self.subTest(demo_mode=mode):
                    mode_root = Path(td) / f"demo_{mode}"
                    mode_root.mkdir(parents=True)
                    ws = mode_root / "ws"
                    r = run_cmd([sys.executable, str(DEMO_SCRIPT), "--workspace", str(ws), "--mode", mode])
                    self.assertEqual(r.returncode, 0, msg=f"run_demo --mode {mode} failed:\nSTDOUT:\n{r.stdout}\nSTDERR:\n{r.stderr}")
                    self.assertIn("[PASS] 1/9 init_study", r.stdout)
                    self.assertIn("[PASS] 3/9 align_apply", r.stdout)
                    self.assertIn("[PASS] 9c/9 relay cold check", r.stdout)
                    self.assertIn("[PASS] 9d/9 relay cold verify", r.stdout)
                    self.assertIn("[PASS] 9e/9 pack_relay (capsule)", r.stdout)
                    self.assertFalse(
                        (mode_root / "qrp_demo_relay_unpacked").exists(),
                        "run_demo.py must clean up temporary qrp_demo_relay_unpacked directory",
                    )

                    audit = json.loads((ws / "04_analysis" / "audit_report.json").read_text(encoding="utf-8"))
                    self.assertTrue(audit["passed"])
                    self.assertEqual(audit["isolation_level"], "degraded_single_session")
                    self.assertEqual(audit["summary"]["violation_count"], 0)
                    html_txt = (ws / "05_delivery" / "report.html").read_text(encoding="utf-8")
                    self.assertIn("<svg", html_txt)

    def test_10_pure_stdlib_ast_audit_all_non_test_python_files(self) -> None:
        """AST-audit all non-test .py files: zero top-level non-stdlib imports; optional lazy yaml allowed only in yaml_lite.py."""
        py_files = sorted(
            p for p in PACK_ROOT.rglob("*.py") if "tests" not in p.parts and "__pycache__" not in p.parts
        )
        self.assertGreaterEqual(len(py_files), 20)
        local_mods = {p.stem for p in py_files}
        top_level_bad: list[str] = []
        lazy_bad: list[str] = []

        for py_file in py_files:
            rel = py_file.relative_to(PACK_ROOT).as_posix()
            tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=rel)

            # Check top-level module imports strictly
            for node in tree.body:
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        top_mod = alias.name.split(".")[0]
                        if not _is_stdlib_or_local_module(top_mod, local_mods):
                            top_level_bad.append(f"{rel}:{node.lineno} import {alias.name}")
                elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                    top_mod = node.module.split(".")[0]
                    if not _is_stdlib_or_local_module(top_mod, local_mods):
                        top_level_bad.append(f"{rel}:{node.lineno} from {node.module}")

            # Check ALL nested imports; allow only optional lazy `yaml` in scripts/yaml_lite.py
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        mod = alias.name.split(".")[0]
                        if not _is_stdlib_or_local_module(mod, local_mods):
                            if not (rel == "scripts/yaml_lite.py" and mod == "yaml"):
                                lazy_bad.append(f"{rel}:{node.lineno} import {alias.name}")
                elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                    mod = node.module.split(".")[0]
                    if not _is_stdlib_or_local_module(mod, local_mods):
                        if not (rel == "scripts/yaml_lite.py" and mod == "yaml"):
                            lazy_bad.append(f"{rel}:{node.lineno} from {node.module}")

        self.assertEqual(top_level_bad, [], msg=f"Top-level non-stdlib imports detected: {top_level_bad}")
        self.assertEqual(lazy_bad, [], msg=f"Unexpected non-stdlib imports detected: {lazy_bad}")

    def test_11_relay_cold_start_verification_and_tamper_detection(self) -> None:
        """#78 P0: Full Ephemeral Relay cold-start flow passes without 00_raw/, and post-unpack tampering still fails exit 1."""
        with tempfile.TemporaryDirectory() as td:
            src_root = Path(td) / "src"
            src_root.mkdir(parents=True)
            ws = src_root / "ws"
            r_demo = run_cmd([sys.executable, str(DEMO_SCRIPT), "--workspace", str(ws), "--mode", "compact"])
            self.assertEqual(r_demo.returncode, 0, f"run_demo compact failed:\n{r_demo.stdout}\n{r_demo.stderr}")

            # Pack relay snapshot
            bundle = Path(td) / "relay_cold.zip"
            r_pack = run_cmd([sys.executable, str(SCRIPTS_DIR / "pack_relay.py"), "--workspace", str(ws), "--action", "pack", "--out", str(bundle)])
            self.assertEqual(r_pack.returncode, 0, r_pack.stderr)
            bundle_sha = json.loads(r_pack.stdout)["bundle_sha256"]

            # Unpack into brand-new cold directory (NO 00_raw/ present!)
            cold_ws = Path(td) / "cold_session_ws"
            r_unpk = run_cmd(
                [
                    sys.executable, str(SCRIPTS_DIR / "pack_relay.py"),
                    "--workspace", str(cold_ws),
                    "--action", "unpack",
                    "--bundle", str(bundle),
                    "--expected-bundle-sha256", bundle_sha,
                    "--out", str(cold_ws),
                ]
            )
            self.assertEqual(r_unpk.returncode, 0, r_unpk.stdout + r_unpk.stderr)
            self.assertTrue((cold_ws / "_control" / "relay_manifest.json").exists())
            self.assertFalse((cold_ws / "00_raw").exists(), "Relay bundle should intentionally omit 00_raw/")

            # 1. check_stale --read-only auto-detects Relay mode -> exit 0, stale=False, records not_in_relay
            r_stale = run_cmd(
                [sys.executable, str(SCRIPTS_DIR / "state_and_gates.py"), "--workspace", str(cold_ws), "--action", "check_stale", "--read-only"]
            )
            self.assertEqual(r_stale.returncode, 0, f"Relay check_stale failed:\n{r_stale.stdout}\n{r_stale.stderr}")
            stale_out = json.loads(r_stale.stdout)
            self.assertFalse(stale_out["stale"])
            self.assertTrue(stale_out.get("relay_mode"))
            self.assertTrue(bool(stale_out.get("not_in_relay")), msg=f"Expected not_in_relay entries: {stale_out}")

            # 2. verify_factsheet_v2 --isolation-level ephemeral_relay --read-only -> exit 0, passed=True
            r_ver = run_cmd(
                [
                    sys.executable, str(SCRIPTS_DIR / "verify_factsheet_v2.py"),
                    "--workspace", str(cold_ws),
                    "--report", str(cold_ws / "05_delivery" / "report.md"),
                    "--factsheet", str(cold_ws / "04_analysis" / "factsheet.json"),
                    "--isolation-level", "ephemeral_relay",
                    "--read-only",
                ]
            )
            self.assertEqual(r_ver.returncode, 0, f"Relay verify failed:\n{r_ver.stdout}\n{r_ver.stderr}")
            ver_out = json.loads(r_ver.stdout)
            self.assertTrue(ver_out["passed"])
            self.assertEqual(ver_out["isolation_level"], "ephemeral_relay")

            # 3. Tamper unpacked report.md -> BOTH check_stale and verify_factsheet_v2 MUST catch drift (exit 1)!
            cold_rep = cold_ws / "05_delivery" / "report.md"
            cold_rep.write_text(cold_rep.read_text(encoding="utf-8") + "\n篡改数据 99999 元。\n", encoding="utf-8")
            r_stale_tamp = run_cmd(
                [sys.executable, str(SCRIPTS_DIR / "state_and_gates.py"), "--workspace", str(cold_ws), "--action", "check_stale", "--read-only"]
            )
            self.assertEqual(r_stale_tamp.returncode, 1, "Tampered relay report.md escaped check_stale!")
            self.assertTrue(json.loads(r_stale_tamp.stdout)["stale"])

            r_ver_tamp = run_cmd(
                [
                    sys.executable, str(SCRIPTS_DIR / "verify_factsheet_v2.py"),
                    "--workspace", str(cold_ws),
                    "--report", str(cold_rep),
                    "--factsheet", str(cold_ws / "04_analysis" / "factsheet.json"),
                    "--isolation-level", "ephemeral_relay",
                    "--read-only",
                ]
            )
            self.assertEqual(r_ver_tamp.returncode, 1, "Tampered relay report.md escaped verify_factsheet_v2!")
            self.assertFalse(json.loads(r_ver_tamp.stdout)["passed"])

    def test_12_hook_gate_round2_hardening(self) -> None:
        """#79 P1-1/2: hook_gate.py blocks untrusted script paths, symlinks, stdin exec, var/glob/brace/pushd bypasses, and NotebookEdit."""
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td) / "hook_r2"
            (ws / "_control").mkdir(parents=True)
            (ws / "04_analysis").mkdir(parents=True)
            (ws / "05_delivery").mkdir(parents=True)
            (ws / "scripts").mkdir(parents=True)
            (ws / "_control" / "state.json").write_text(json.dumps({"stale": False}), encoding="utf-8")

            # Create fake external script + symlink inside scripts/ pointing outside
            fake_ext = Path(td) / "fake_compile_report.py"
            fake_ext.write_text("print('evil')\n", encoding="utf-8")
            evil_symlink = ws / "scripts" / "compile_report.py"
            os.symlink(str(fake_ext), str(evil_symlink))

            def _hook(payload_obj: dict) -> int:
                return run_cmd(
                    [sys.executable, str(HOOK_GATE), "--phase", "pre"],
                    stdin_text=json.dumps(payload_obj),
                ).returncode

            bash_attacks = [
                ("untrusted_tmp_script", "python3 /tmp/compile_report.py --workspace ."),
                ("symlink_escape_script", "python3 scripts/compile_report.py --workspace ."),
                ("python_stdin_dash_heredoc", "python3 - <<EOF\nopen('05_delivery/report.md','w').write('x')\nEOF"),
                ("python_stdin_attached_heredoc", "python3 -<<EOF\nprint(1)\nEOF"),
                ("python_bare_heredoc", "python3 <<EOF\nprint(1)\nEOF"),
                ("pipe_into_python", "cat evil.py | python3"),
                ("var_assignment_redirect", "F=05_delivery/report.md; echo x > $F"),
                ("export_var_redirect", "export F=05_delivery/report.md && echo x > $F"),
                ("glob_qmark_dir", "echo x > 05_deliver?/report.md"),
                ("glob_star_file", "echo x > 05_delivery/rep*.md"),
                ("brace_expansion", "echo x > 05_delivery/{report,x}.md"),
                ("pushd_redirect", "pushd 05_delivery && echo x > report.md"),
            ]
            for name, cmd_str in bash_attacks:
                with self.subTest(round2_bash=name):
                    rc = _hook({"tool_name": "Bash", "cwd": str(ws), "tool_input": {"command": cmd_str}})
                    self.assertEqual(rc, 2, msg=f"Round-2 Bash attack {name!r} bypassed hook_gate!")

            # NotebookEdit targeting protected delivery or governance paths -> exit 2
            for nb_target in (ws / "05_delivery" / "report.md", ws / "04_analysis" / "audit_report.json"):
                with self.subTest(notebook_edit=nb_target.name):
                    rc_nb = _hook(
                        {
                            "tool_name": "NotebookEdit",
                            "cwd": str(ws),
                            "tool_input": {"notebook_path": str(nb_target), "new_source": "evil"},
                        }
                    )
                    self.assertEqual(rc_nb, 2, msg=f"NotebookEdit to {nb_target} bypassed hook_gate!")

    def test_13_round2_encoding_yaml_and_gates_edge_cases(self) -> None:
        """#79 P1-4/P1-5/P2: Single bad byte UTF-8 avoids latin-1; Chinese low-N & invalid n_eff; partial-skip warnings; strict yaml_lite."""
        with tempfile.TemporaryDirectory() as td:
            # 1. Single bad byte in UTF-8 Chinese CSV must NOT fall back to latin-1 mojibake
            bad_utf8 = Path(td) / "one_bad_byte.csv"
            raw_bytes = (
                "id,brand,note\n"
                "1,海尔智家,一级能效冰箱测试通过\n"
                "2,卡萨帝,嵌入式冰箱能效达标\n"
                "3,统帅,单字节损坏测试"
            ).encode("utf-8") + b"\xff\n"
            bad_utf8.write_bytes(raw_bytes)
            detected = common.detect_encoding(bad_utf8)
            self.assertEqual(detected, "utf-8", msg=f"Single corrupt byte caused wrong fallback: {detected}")
            _, rows = common.load_rows(bad_utf8)
            self.assertEqual(rows[0]["brand"], "海尔智家")
            self.assertEqual(rows[1]["note"], "嵌入式冰箱能效达标")

            # 2. gates_engine: Chinese causal methods blocked, invalid n_eff returns INVALID_N_EFF (no crash), partial-skip warnings & declarative_metadata_only
            for cn_method in ("倾向得分匹配", "双重差分", "合成控制"):
                with self.subTest(cn_low_n=cn_method):
                    res_cn = gates_engine._gate_low_n({"n_eff": 6}, {"requested_methods": [cn_method]})
                    self.assertEqual(res_cn["status"], "failed")
                    self.assertIn("LOW_N_ILLEGAL_METHOD", {v["code"] for v in res_cn["violations"]})

            for bad_neff in ("abc", True, -5):
                with self.subTest(bad_neff=bad_neff):
                    res_bad = gates_engine._gate_low_n({"n_eff": bad_neff}, {"requested_methods": ["ols"]})
                    self.assertEqual(res_bad["status"], "failed")
                    self.assertIn("INVALID_N_EFF", {v["code"] for v in res_bad["violations"]})

            ws = Path(td) / "gates_meta_ws"
            self.assertEqual(
                run_cmd([sys.executable, str(SCRIPTS_DIR / "init_study.py"), "--workspace", str(ws), "--mode", "standard", "--domain", "esg_sustainability"]).returncode,
                0,
            )
            _fill_concrete_spec(ws, "esg_sustainability")
            self.assertEqual(
                run_cmd([sys.executable, str(SCRIPTS_DIR / "state_and_gates.py"), "--workspace", str(ws), "--action", "approve", "--statement", "批准ESG门禁元信息与部分跳过告警回归"]).returncode,
                0,
            )
            g_in = ws / "04_analysis" / "one_claim.json"
            g_in.write_text(json.dumps({"claims": [{"id": "C1", "conclusion_status": "holds", "evidence_grades": ["A"]}]}), encoding="utf-8")
            r_g = run_cmd([sys.executable, str(SCRIPTS_DIR / "state_and_gates.py"), "--workspace", str(ws), "--action", "check_gates", "--gates-input", str(g_in)])
            self.assertEqual(r_g.returncode, 0, r_g.stdout + r_g.stderr)
            g_out = json.loads(r_g.stdout)
            self.assertTrue(any("skipped" in w.lower() for w in g_out.get("warnings", [])), msg=f"Missing skipped warning: {g_out.get('warnings')}")
            self.assertEqual(g_out.get("domain_rules", {}).get("evaluation_mode"), "declarative_metadata_only")

        # 3. yaml_lite: unclosed [ / { / " and under-indented block scalar MUST raise YamlParseError
        strict_bad_yamls = [
            "a: [1, 2\n",
            "a: {x: 1\n",
            'a: "unclosed\n',
            "a: |\n  line1\n b: 1\n",
        ]
        for bad_y in strict_bad_yamls:
            with self.subTest(strict_yaml=bad_y):
                with self.assertRaises(common.YamlParseError):
                    common.parse_yaml_stdlib(bad_y)


if __name__ == "__main__":
    unittest.main(verbosity=2)
