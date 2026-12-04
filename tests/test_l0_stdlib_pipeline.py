#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Suite 1: L0 Pure-Stdlib Isolation, Standard & Compact Pipelines, and Doubao <=20 File Budget."""
from __future__ import annotations

import csv
import json
import sqlite3
import subprocess
import sys
import tempfile
import unittest
import zipfile
from decimal import Decimal
from pathlib import Path

PACK_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = PACK_ROOT / "scripts"
SOLVERS_DIR = PACK_ROOT / "domain_packs" / "china_appliance_market_access" / "solvers"
HOOK_GATE = PACK_ROOT / "adapters" / "claude_code" / "hook_gate.py"
DEMO_SCRIPT = PACK_ROOT / "examples" / "appliance_orders" / "run_demo.py"

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import common  # noqa: E402

BLOCKED_THIRD_PARTY = (
    "yaml",
    "pandas",
    "duckdb",
    "numpy",
    "scipy",
    "PIL",
    "matplotlib",
    "fpdf",
    "rapidfuzz",
    "splink",
    "pandera",
    "pint",
    "networkx",
    "pdfplumber",
    "pypdf",
    "docling",
    "magic_pdf",
    "cleanlab",
    "dowhy",
)

STDLIB_ISOLATION_RUNNER = r"""
import importlib.abc, runpy, sys

BLOCKED = set(sys.argv[1].split(","))
target_script = sys.argv[2]
script_args = sys.argv[3:]

class _BlockThirdPartyFinder(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path, target=None):
        top = fullname.split(".")[0]
        if top in BLOCKED:
            raise ImportError(f"Blocked third-party package in pure-stdlib test: {fullname}")
        return None

sys.meta_path.insert(0, _BlockThirdPartyFinder())
for mod in list(sys.modules):
    if mod.split(".")[0] in BLOCKED:
        del sys.modules[mod]

# Sanity check that blocking works
try:
    import yaml  # noqa: F401
    raise AssertionError("yaml should have been blocked")
except ImportError:
    pass

sys.argv = [target_script] + script_args
runpy.run_path(target_script, run_name="__main__")
"""


def run_pure_stdlib(script: Path, args: list[str], stdin_text: str | None = None) -> subprocess.CompletedProcess[str]:
    cmd = [
        sys.executable,
        "-c",
        STDLIB_ISOLATION_RUNNER,
        ",".join(BLOCKED_THIRD_PARTY),
        str(script),
        *args,
    ]
    return subprocess.run(cmd, input=stdin_text, capture_output=True, text=True, cwd=str(PACK_ROOT))


def _fill_spec_for_approval(ws: Path, ref_lock: dict[str, object] | None = None) -> None:
    """Populate concrete non-placeholder study_spec.yaml fields required by hardened P0-9 approve gate."""
    spec = common.load_spec(ws)
    spec["decision_question"] = "评估测试数据集核心指标趋势与口径稳健性"
    spec["audience"] = "内部研究与风控评审组"
    spec["decision_use"] = "决定是否采纳当前口径推进后续决策"
    spec["reference_version_lock"] = (
        dict(ref_lock)
        if ref_lock is not None
        else {"disarm_version": "1.5", "evaluation_date": "2026-07-01"}
    )
    common.save_spec(ws, spec)


def _write_basic_template_and_factsheet(ws: Path, include_chart: bool = True) -> tuple[Path, Path]:
    tpl = ws / "05_delivery" / "report.tpl.md"
    fs_path = ws / "04_analysis" / "factsheet.json"
    tpl.parent.mkdir(parents=True, exist_ok=True)
    fs_path.parent.mkdir(parents=True, exist_ok=True)

    chart_line = "\n{{ chart.fig_rev }}\n" if include_chart else ""
    tpl.write_text(
        "# 定量分析验收简报\n\n"
        "- 核心营收：{{ metric.rev_total:cny_wan }}，同比变动 {{ metric.yoy_rate:pct1 }}。\n"
        "- 关键主体：{{ ent.ent_a.name }}（{{ ent.ent_a.role }}），证据主键 `REC-001`。\n\n"
        "## 核心指标表\n\n"
        "{{ table.kpi_tbl }}\n"
        + chart_line,
        encoding="utf-8",
    )

    factsheet = {
        "schema_version": "2.0",
        "study_id": ws.name,
        "metrics": {
            "rev_total": {"value": 1250000, "format": "cny_wan", "unit": "CNY", "evidence_grade": "A"},
            "yoy_rate": {"value": 0.145, "format": "pct1", "unit": "ratio", "evidence_grade": "A"},
        },
        "entity_registry": {
            "ent_a": {
                "canonical_name": "测试品牌甲",
                "aliases": ["品牌甲"],
                "attrs": {"role": "制冷产业线", "unit": "制冷"},
                "exclusive_conflict_terms": ["厨电", "汽车"],
            }
        },
        "pk_patterns": [r"\bREC-\d{3}\b"],
        "pk_index": ["REC-001", "REC-002"],
        "tables": {
            "kpi_tbl": {
                "columns": ["指标", "数值"],
                "rows": [["核心营收", "125.00万元"], ["同比增速", "14.5%"]],
            }
        },
        "charts": {
            "fig_rev": {
                "type": "bar",
                "title": "季度营收分布",
                "subtitle": "L0 纯 Python 内联 SVG 验收",
                "unit": "万元",
                "labels": ["Q1", "Q2", "Q3", "Q4"],
                "values": [28.0, 31.5, 32.0, 33.5],
                "highlight": ["Q4"],
            }
        },
    }
    fs_path.write_text(json.dumps(factsheet, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return tpl, fs_path


class TestL0StdlibPipeline(unittest.TestCase):
    def test_01_all_scripts_zero_third_party_stdlib_isolation(self) -> None:
        """All scripts (incl. modular split & align_apply), export_adapters, solvers, hook_gate & demo run with 3rd-party blocked."""
        import_check = (
            "import importlib.abc, sys\n"
            f"BLOCKED = set({list(BLOCKED_THIRD_PARTY)!r})\n"
            "class F(importlib.abc.MetaPathFinder):\n"
            "    def find_spec(self, fn, p, t=None):\n"
            "        if fn.split('.')[0] in BLOCKED: raise ImportError(fn)\n"
            "        return None\n"
            "sys.meta_path.insert(0, F())\n"
            f"sys.path.insert(0, {str(SCRIPTS_DIR)!r})\n"
            "import __init__ as pkg_init, common, constants, yaml_lite, units, io_utils, gates_engine\n"
            "assert pkg_init.__version__\n"
            "assert constants.TRIGGER_REDLINE == 'TR-R'\n"
            "assert yaml_lite.parse_yaml_stdlib('a: 1\\nb: [2, 3]\\nc: []\\nd: {}\\n') == {'a': 1, 'b': [2, 3], 'c': [], 'd': {}}\n"
        )
        r_imp = subprocess.run([sys.executable, "-c", import_check], capture_output=True, text=True)
        self.assertEqual(r_imp.returncode, 0, msg=f"Core module stdlib import failed: {r_imp.stderr}")

        cli_targets = [
            SCRIPTS_DIR / "init_study.py",
            SCRIPTS_DIR / "eda_probe_v2.py",
            SCRIPTS_DIR / "align_apply.py",
            SCRIPTS_DIR / "conservation_bridge.py",
            SCRIPTS_DIR / "stratified_audit_v2.py",
            SCRIPTS_DIR / "state_and_gates.py",
            SCRIPTS_DIR / "compile_report.py",
            SCRIPTS_DIR / "verify_factsheet_v2.py",
            SCRIPTS_DIR / "pack_relay.py",
            SCRIPTS_DIR / "export_adapters.py",
            SOLVERS_DIR / "hard_rule_evaluator.py",
            SOLVERS_DIR / "unit_access_economics.py",
            HOOK_GATE,
            DEMO_SCRIPT,
        ]
        for script in cli_targets:
            with self.subTest(script=script.name):
                res = run_pure_stdlib(script, ["--help"])
                self.assertEqual(res.returncode, 0, msg=f"{script.name} failed under stdlib isolation:\n{res.stderr}")
                self.assertIn("usage:", res.stdout.lower())

    def test_02_common_l0_primitives(self) -> None:
        """Verify Qty dimensional protection, asof_join_bisect, OpenRefine fingerprint & weakest_grade."""
        q1 = common.Qty(Decimal("2"), "t")
        q2 = common.Qty(Decimal("500"), "kg")
        self.assertEqual((q1 + q2).value, Decimal("2.5"))
        with self.assertRaises(common.UnitMismatchError):
            _ = common.Qty(Decimal("10"), "kg") + common.Qty(Decimal("5"), "kWh")

        self.assertEqual(common.openrefine_fingerprint("Haier, Qingdao!"), common.openrefine_fingerprint("qingdao haier"))

        facts = [{"id": "F1", "ts": "2026-05-15"}, {"id": "F2", "ts": "2026-06-15"}]
        refs = [
            {"effective_ts": "2026-01-01", "std": "GB-2015"},
            {"effective_ts": "2026-06-01", "std": "GB-2025"},
            {"effective_ts": "2026-09-01", "std": "GB-2025-STRICT"},
        ]
        joined = common.asof_join_bisect(facts, refs, left_on="ts", right_on="effective_ts", suffix="_ref")
        self.assertEqual(joined[0]["std"], "GB-2015")
        self.assertEqual(joined[1]["std"], "GB-2025")

        self.assertEqual(common.weakest_grade(["S", "A", "C"]), "C")
        self.assertFalse(common.can_claim_holds("C"))
        self.assertTrue(common.can_claim_holds("B"))
        self.assertTrue(common.is_rubber_stamp_approval("继续"))
        self.assertTrue(common.is_rubber_stamp_approval("yes!"))
        self.assertFalse(common.is_rubber_stamp_approval("批准采用GB 12021.2-2025版本锁与四口径检验方案"))

    def test_03_standard_mode_end_to_end_pipeline(self) -> None:
        """Full Standard Mode pipeline under pure stdlib isolation (positive & negative gates)."""
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td) / "std_study"

            # 1. init_study (standard T3)
            r = run_pure_stdlib(
                SCRIPTS_DIR / "init_study.py",
                ["--workspace", str(ws), "--mode", "standard", "--track", "A", "--tier", "T3", "--domain", "public_opinion"],
            )
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertTrue((ws / "_control" / "board.jsonl").exists())

            # 2. Chunked ingest: part1 UTF-8-SIG + part2 GB18030 with corrupt bytes & ragged row
            p1 = ws / "00_raw" / "posts_part1.csv"
            p2 = ws / "00_raw" / "posts_part2.csv"
            p1.write_text(
                "\ufeffpost_id,post_date,entity,amount,text\n"
                "REC-001,2026-01-10,品牌甲,100.50,冰箱技术升级表现稳定\n"
                "REC-002,2026-02-12,品牌甲,200.00,新品制冷能效提升\n"
                "REC-003,2026-02-20,品牌乙,150.00,普通节日问候祝大家愉快\n",
                encoding="utf-8",
            )
            p2_good = (
                "post_id,post_date,entity,amount,text\n"
                "REC-004,2026-03-05,品牌乙,300.00,洗衣机标准日理念宣传\n"
                "REC-005,2026-03-08,品牌甲,250.00,坏列行,多出一列,触发隔离\n"
            ).encode("gb18030")
            p2_corrupt = b"REC-BAD,\xff\xfe\xfd,bad_utf8_gb_bytes,0,corrupt\n"
            p2.write_bytes(p2_good + p2_corrupt)
            p1_sha_before = common.sha256_file(p1)
            p2_sha_before = common.sha256_file(p2)

            r = run_pure_stdlib(
                SCRIPTS_DIR / "eda_probe_v2.py",
                [
                    "--workspace", str(ws),
                    "--input", str(p1), str(p2),
                    "--chunk-parent", "posts_2026q1",
                    "--date-col", "post_date",
                ],
            )
            self.assertEqual(r.returncode, 0, r.stderr)
            card = json.loads(r.stdout)
            # Raw inputs strictly untouched & quarantine goes to 01_staged (NEVER 00_raw!)
            self.assertEqual(common.sha256_file(p1), p1_sha_before)
            self.assertEqual(common.sha256_file(p2), p2_sha_before)
            self.assertEqual(card["row_summary"]["valid_rows"], 4)
            self.assertGreaterEqual(card["row_summary"]["rejected_rows"], 1)
            self.assertTrue(card["partial_period"]["is_partial_period"])
            self.assertTrue((ws / "01_staged" / "quarantine_rejects.csv").exists())
            self.assertFalse((ws / "00_raw" / "quarantine_rejects.csv").exists())
            self.assertTrue((ws / "_control" / "raw_manifest.json").exists())
            self.assertFalse((ws / "00_raw" / "raw_manifest.json").exists())
            self.assertEqual(len(card["manifest"]["part_sha256"]), 2)

            # 3. conservation_bridge (positive + fan-out negative + value mismatch negative)
            raw_clean = ws / "01_staged" / "raw_clean.csv"
            aligned_ok = ws / "03_aligned" / "aligned_ok.csv"
            raw_clean.write_text("order_id,amount\nO1,100.00\nO2,200.50\nO3,-50.00\n", encoding="utf-8")
            aligned_ok.write_text("order_id,net_amount\nO1,90.00\nO2,190.50\n", encoding="utf-8")
            bridge_spec = ws / "02_mappings" / "bridge_ok.json"
            bridge_spec.write_text(
                json.dumps(
                    {
                        "bridge_id": "test_bridge_ok",
                        "join_cardinality": "1:1",
                        "pk": ["order_id"],
                        "n_masked": 1,
                        "value_col_raw": "amount",
                        "value_col_aligned": "net_amount",
                        "value_adjustments": {
                            "v_coupon_subsidy_rebate": "20.00",
                            "v_reversals_masked": "-50.00",
                        },
                    }
                ),
                encoding="utf-8",
            )
            r = run_pure_stdlib(
                SCRIPTS_DIR / "conservation_bridge.py",
                ["--workspace", str(ws), "--raw", str(raw_clean), "--aligned", str(aligned_ok), "--spec", str(bridge_spec)],
            )
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertTrue(json.loads(r.stdout)["passed"])

            # Fan-out failure (duplicate PK)
            aligned_fanout = ws / "03_aligned" / "aligned_fanout.csv"
            aligned_fanout.write_text("order_id,net_amount\nO1,90.00\nO1,90.00\nO2,190.50\n", encoding="utf-8")
            r_fan = run_pure_stdlib(
                SCRIPTS_DIR / "conservation_bridge.py",
                ["--workspace", str(ws), "--raw", str(raw_clean), "--aligned", str(aligned_fanout), "--spec", str(bridge_spec)],
            )
            self.assertEqual(r_fan.returncode, 1)
            fan_codes = {v["code"] for v in json.loads(r_fan.stdout)["violations"]}
            self.assertTrue({"FAN_OUT_DUPLICATE_PK", "VALUE_CONSERVATION_MISMATCH"} & fan_codes)

            # Value mismatch failure (off by 0.50 > tolerance 0.01)
            aligned_badval = ws / "03_aligned" / "aligned_badval.csv"
            aligned_badval.write_text("order_id,net_amount\nO1,89.50\nO2,190.50\n", encoding="utf-8")
            r_bv = run_pure_stdlib(
                SCRIPTS_DIR / "conservation_bridge.py",
                ["--workspace", str(ws), "--raw", str(raw_clean), "--aligned", str(aligned_badval), "--spec", str(bridge_spec)],
            )
            self.assertEqual(r_bv.returncode, 1)
            self.assertIn("VALUE_CONSERVATION_MISMATCH", {v["code"] for v in json.loads(r_bv.stdout)["violations"]})

            # 4. stratified_audit_v2 (negative lookahead + Recall neg sampling + rule_only block + human_verified pass)
            corpus = ws / "01_staged" / "corpus.csv"
            corpus.write_text(
                "id,text\n"
                "1,海尔标准技术研发突破\n"
                "2,世界标准日纯理念科普\n"
                "3,冰箱压缩机技术专利\n"
                "4,今天天气不错去公园散步\n"
                "5,周末美食分享毫无技术\n",
                encoding="utf-8",
            )
            rules_f = ws / "02_mappings" / "rules.json"
            rules_f.write_text(json.dumps({"tech": {"patterns": [r"标准(?!日)", r"专利"]}}, ensure_ascii=False), encoding="utf-8")
            r_samp = run_pure_stdlib(
                SCRIPTS_DIR / "stratified_audit_v2.py",
                [
                    "--workspace", str(ws), "--mode", "sample",
                    "--input", str(corpus), "--rules", str(rules_f),
                    "--text-col", "text", "--id-col", "id", "--n-pos", "10", "--n-neg", "10",
                ],
            )
            self.assertEqual(r_samp.returncode, 0, r_samp.stderr)
            samp_out = json.loads(r_samp.stdout)
            self.assertEqual(samp_out["per_category"]["tech"]["population_hits"], 2)
            self.assertEqual(samp_out["sampled_neg"], 3)
            self.assertEqual(samp_out["audit_mode"], "rule_only")

            r_sc_fail = run_pure_stdlib(
                SCRIPTS_DIR / "stratified_audit_v2.py",
                ["--workspace", str(ws), "--mode", "score", "--require-human"],
            )
            self.assertEqual(r_sc_fail.returncode, 1)
            self.assertEqual(json.loads(r_sc_fail.stdout)["audit_mode"], "rule_only")

            audit_csv = ws / "02_mappings" / "exceptions_and_overrides.csv"
            with audit_csv.open("r", encoding="utf-8-sig", newline="") as fh:
                rows = list(csv.DictReader(fh))
                fieldnames = list(rows[0].keys())
            for row in rows:
                row["human_verdict"] = "TP" if row["rule_prediction"] == "POS" else "TN"
                row["human_note"] = "verified"
            with audit_csv.open("w", encoding="utf-8-sig", newline="") as fh:
                w = csv.DictWriter(fh, fieldnames=fieldnames)
                w.writeheader()
                w.writerows(rows)

            r_sc_ok = run_pure_stdlib(
                SCRIPTS_DIR / "stratified_audit_v2.py",
                ["--workspace", str(ws), "--mode", "score", "--min-precision", "0.9", "--min-recall", "0.9", "--require-human"],
            )
            self.assertEqual(r_sc_ok.returncode, 0, r_sc_ok.stderr)
            self.assertEqual(json.loads(r_sc_ok.stdout)["audit_mode"], "human_verified")

            # 5. state_and_gates: TBD spec rejected -> fill spec -> rubber-stamp rejected -> valid approve -> acquisition (incl --url)
            r_tbd = run_pure_stdlib(
                SCRIPTS_DIR / "state_and_gates.py",
                ["--workspace", str(ws), "--action", "approve", "--statement", "批准采用核心平衡面板与版本锁执行分析"],
            )
            self.assertEqual(r_tbd.returncode, 1)
            self.assertEqual(json.loads(r_tbd.stdout)["code"], "SPEC_CONTAINS_PLACEHOLDERS")

            _fill_spec_for_approval(ws, ref_lock={"disarm_version": "1.5"})

            r_bad_app = run_pure_stdlib(
                SCRIPTS_DIR / "state_and_gates.py",
                ["--workspace", str(ws), "--action", "approve", "--statement", "好的"],
            )
            self.assertEqual(r_bad_app.returncode, 1)
            self.assertEqual(json.loads(r_bad_app.stdout)["code"], "RUBBER_STAMP_APPROVAL_REJECTED")

            r_app = run_pure_stdlib(
                SCRIPTS_DIR / "state_and_gates.py",
                [
                    "--workspace", str(ws), "--action", "approve",
                    "--statement", "批准采用核心平衡面板与GB 2026版本锁执行分析",
                    "--ref-lock", "disarm_version=1.5",
                ],
            )
            self.assertEqual(r_app.returncode, 0, f"approve failed: stdout={r_app.stdout}\nstderr={r_app.stderr}")
            frozen_sha = json.loads(r_app.stdout)["spec_sha256"]

            # In-scope acquisition with BOTH --path AND --url (tests P0-2 empty allowed_domains YAML round-trip!)
            extra_f = ws / "00_raw" / "extra_filing.csv"
            extra_f.write_text("k,v\n1,2\n", encoding="utf-8")
            r_acq_ok = run_pure_stdlib(
                SCRIPTS_DIR / "state_and_gates.py",
                [
                    "--workspace", str(ws), "--action", "record_acquisition",
                    "--source-id", "SRC-EXTRA-1", "--category", "official_filing",
                    "--path", "00_raw/extra_filing.csv",
                    "--url", "https://example.org/official-filing-2026.csv",
                ],
            )
            self.assertEqual(r_acq_ok.returncode, 0, f"record_acquisition failed: stdout={r_acq_ok.stdout}\nstderr={r_acq_ok.stderr}")
            self.assertEqual(json.loads(r_acq_ok.stdout)["spec_sha256_preserved"], frozen_sha)

            # Out-of-scope acquisition -> exit 1 + exact code
            r_acq_bad = run_pure_stdlib(
                SCRIPTS_DIR / "state_and_gates.py",
                [
                    "--workspace", str(ws), "--action", "record_acquisition",
                    "--source-id", "SRC-BAD", "--category", "unapproved_rumor",
                    "--path", "00_raw/extra_filing.csv",
                ],
            )
            self.assertEqual(r_acq_bad.returncode, 1)
            self.assertEqual(json.loads(r_acq_bad.stdout)["code"], "ACQUISITION_OUT_OF_SCOPE")

            # 6. compile_report + verify_factsheet_v2 (default isolation_level == degraded_single_session)
            tpl, fs_path = _write_basic_template_and_factsheet(ws, include_chart=True)
            out_md = ws / "05_delivery" / "report.md"
            out_html = ws / "05_delivery" / "report.html"
            r_comp = run_pure_stdlib(
                SCRIPTS_DIR / "compile_report.py",
                [
                    "--workspace", str(ws), "--template", str(tpl),
                    "--factsheet", str(fs_path), "--out-md", str(out_md), "--out-html", str(out_html),
                ],
            )
            self.assertEqual(r_comp.returncode, 0, r_comp.stderr)
            html_txt = out_html.read_text(encoding="utf-8")
            self.assertIn("<svg", html_txt)
            self.assertIn("季度营收分布", html_txt)
            self.assertNotIn("/Applications/", html_txt)
            self.assertNotIn("/System/Library/", html_txt)

            r_ver = run_pure_stdlib(
                SCRIPTS_DIR / "verify_factsheet_v2.py",
                [
                    "--workspace", str(ws), "--report", str(out_md),
                    "--factsheet", str(fs_path), "--template", str(tpl),
                ],
            )
            self.assertEqual(r_ver.returncode, 0, f"verify failed: stdout={r_ver.stdout}\nstderr={r_ver.stderr}")
            ver_data = json.loads(r_ver.stdout)
            self.assertTrue(ver_data["passed"])
            self.assertEqual(ver_data["isolation_level"], "degraded_single_session")

            # 7. pack_relay (pack, unpack, tamper exit 1, capsule <= 2000 bytes)
            bundle = ws / "relay_snapshot.zip"
            r_pk = run_pure_stdlib(
                SCRIPTS_DIR / "pack_relay.py",
                ["--workspace", str(ws), "--action", "pack", "--out", str(bundle)],
            )
            self.assertEqual(r_pk.returncode, 0, r_pk.stderr)
            bundle_sha = json.loads(r_pk.stdout)["bundle_sha256"]

            restored = Path(td) / "restored_ws"
            r_unpk = run_pure_stdlib(
                SCRIPTS_DIR / "pack_relay.py",
                [
                    "--workspace", str(restored),
                    "--action", "unpack",
                    "--bundle", str(bundle),
                    "--expected-bundle-sha256", bundle_sha,
                ],
            )
            self.assertEqual(r_unpk.returncode, 0, r_unpk.stdout + r_unpk.stderr)
            self.assertTrue(json.loads(r_unpk.stdout)["verified"])

            tampered_zip = Path(td) / "tampered.zip"
            with zipfile.ZipFile(bundle, "r") as zin, zipfile.ZipFile(tampered_zip, "w") as zout:
                for item in zin.infolist():
                    data = zin.read(item.filename)
                    if item.filename == "05_delivery/report.md":
                        data = data + b"\nTAMPERED\n"
                    zout.writestr(item, data)
            r_tamp = run_pure_stdlib(
                SCRIPTS_DIR / "pack_relay.py",
                [
                    "--workspace", str(Path(td) / "restored_tampered"),
                    "--action", "unpack",
                    "--bundle", str(tampered_zip),
                    "--allow-unverified",
                ],
            )
            self.assertEqual(r_tamp.returncode, 1)
            self.assertEqual(json.loads(r_tamp.stdout)["code"], "MANIFEST_SHA256_MISMATCH")

            r_cap = run_pure_stdlib(
                SCRIPTS_DIR / "pack_relay.py",
                ["--workspace", str(ws), "--action", "capsule", "--max-bytes", "2000"],
            )
            self.assertEqual(r_cap.returncode, 0, r_cap.stderr)
            self.assertLessEqual(len(r_cap.stdout.strip().encode("utf-8")), 2000)

            # 8. check_stale detects external version lock drift and marks audit_report.json stale
            r_stale_clean = run_pure_stdlib(
                SCRIPTS_DIR / "state_and_gates.py",
                ["--workspace", str(ws), "--action", "check_stale", "--current-ref-lock", "disarm_version=1.5"],
            )
            self.assertEqual(r_stale_clean.returncode, 0, r_stale_clean.stdout + r_stale_clean.stderr)

            r_stale_lock = run_pure_stdlib(
                SCRIPTS_DIR / "state_and_gates.py",
                ["--workspace", str(ws), "--action", "check_stale", "--current-ref-lock", "disarm_version=2.0"],
            )
            self.assertEqual(r_stale_lock.returncode, 1)
            stale_out = json.loads(r_stale_lock.stdout)
            self.assertTrue(stale_out["stale"])
            self.assertIn("REFERENCE_VERSION_LOCK_DRIFT", {x["code"] for x in stale_out["reasons"]})
            ar_after = json.loads((ws / "04_analysis" / "audit_report.json").read_text(encoding="utf-8"))
            self.assertTrue(ar_after["stale"])
            self.assertFalse(ar_after["passed"])

    def test_04_compact_mode_doubao_20_file_budget_and_no_wal_sidecars(self) -> None:
        """Compact Mode full pipeline: framework files <=8, total with 3 user CSV chunks <=14 < 20, zero -wal/-shm."""
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td) / "doubao_compact"
            r_init = run_pure_stdlib(
                SCRIPTS_DIR / "init_study.py",
                [
                    "--workspace", str(ws), "--mode", "compact",
                    "--track", "A", "--tier", "T1", "--domain", "public_opinion", "--urgency", "crisis",
                ],
            )
            self.assertEqual(r_init.returncode, 0, r_init.stderr)

            user_files: list[Path] = []
            for idx in range(1, 4):
                p = ws / "00_raw" / f"chunk_0{idx}.csv"
                content = (
                    "post_id,post_date,amount,text\n"
                    f"REC-00{idx},2026-0{idx}-10,{100 * idx}.00,新品制冷实测数据正常\n"
                )
                if idx == 2:
                    p.write_bytes(content.encode("gb18030") + b"BAD,\xff\xfe,0,bad\n")
                else:
                    p.write_text(content, encoding="utf-8")
                user_files.append(p)

            r_pr = run_pure_stdlib(
                SCRIPTS_DIR / "eda_probe_v2.py",
                [
                    "--workspace", str(ws),
                    "--input", *(str(p) for p in user_files),
                    "--chunk-parent", "crisis_mix",
                    "--date-col", "post_date",
                    "--stage-table", "staged_crisis",
                ],
            )
            self.assertEqual(r_pr.returncode, 0, r_pr.stderr)
            self.assertEqual(json.loads(r_pr.stdout)["row_summary"]["quarantine_target"], "sqlite://quarantine_rejects")

            conn = sqlite3.connect(str(ws / "workspace.sqlite"))
            conn.execute("CREATE TABLE aligned_crisis AS SELECT post_id, amount FROM staged_crisis")
            conn.commit()
            conn.close()

            ext_spec = Path(td) / "compact_bridge_spec.json"
            ext_spec.write_text(
                json.dumps({"bridge_id": "cb_compact", "join_cardinality": "1:1", "pk": ["post_id"], "value_col": "amount"}),
                encoding="utf-8",
            )
            r_cb = run_pure_stdlib(
                SCRIPTS_DIR / "conservation_bridge.py",
                ["--workspace", str(ws), "--raw", "sqlite://staged_crisis", "--aligned", "sqlite://aligned_crisis", "--spec", str(ext_spec)],
            )
            self.assertEqual(r_cb.returncode, 0, r_cb.stderr)

            ext_rules = Path(td) / "rules.json"
            ext_rules.write_text(json.dumps({"cooling": [r"制冷"]}, ensure_ascii=False), encoding="utf-8")
            r_sa = run_pure_stdlib(
                SCRIPTS_DIR / "stratified_audit_v2.py",
                [
                    "--workspace", str(ws), "--mode", "sample",
                    "--input", "sqlite://staged_crisis", "--rules", str(ext_rules),
                    "--text-col", "text", "--id-col", "post_id",
                ],
            )
            self.assertEqual(r_sa.returncode, 0, r_sa.stderr)

            _fill_spec_for_approval(ws, ref_lock={"disarm_version": "1.5"})
            r_ap = run_pure_stdlib(
                SCRIPTS_DIR / "state_and_gates.py",
                ["--workspace", str(ws), "--action", "approve", "--statement", "危机Fast-Track批准3分片样本口径"],
            )
            self.assertEqual(r_ap.returncode, 0, r_ap.stdout + r_ap.stderr)

            ext_tpl = Path(td) / "report.tpl.md"
            _, fs_path = _write_basic_template_and_factsheet(ws, include_chart=True)
            ext_tpl.write_text((ws / "05_delivery" / "report.tpl.md").read_text(encoding="utf-8"), encoding="utf-8")
            (ws / "05_delivery" / "report.tpl.md").unlink()

            out_md = ws / "05_delivery" / "report.md"
            out_html = ws / "05_delivery" / "report.html"
            r_cp = run_pure_stdlib(
                SCRIPTS_DIR / "compile_report.py",
                ["--workspace", str(ws), "--template", str(ext_tpl), "--factsheet", str(fs_path), "--out-md", str(out_md), "--out-html", str(out_html)],
            )
            self.assertEqual(r_cp.returncode, 0, r_cp.stderr)

            r_vf = run_pure_stdlib(
                SCRIPTS_DIR / "verify_factsheet_v2.py",
                ["--workspace", str(ws), "--report", str(out_md), "--factsheet", str(fs_path), "--template", str(ext_tpl)],
            )
            self.assertEqual(r_vf.returncode, 0, r_vf.stdout + r_vf.stderr)

            all_files = sorted(str(p.relative_to(ws)) for p in ws.rglob("*") if p.is_file())
            sidecars = [f for f in all_files if f.endswith("-wal") or f.endswith("-shm") or f.endswith("-journal")]
            self.assertEqual(sidecars, [], msg=f"Unexpected SQLite sidecar files found: {sidecars}")

            user_rel = {f"00_raw/chunk_0{i}.csv" for i in range(1, 4)}
            framework_files = [f for f in all_files if f not in user_rel]
            self.assertLessEqual(
                len(framework_files),
                8,
                msg=f"Compact framework file budget exceeded (>8): {len(framework_files)} -> {framework_files}",
            )
            self.assertLessEqual(
                len(all_files),
                14,
                msg=f"Compact total file count with 3 chunks exceeded (>14): {len(all_files)} -> {all_files}",
            )
            self.assertLess(len(all_files), 20)


if __name__ == "__main__":
    unittest.main(verbosity=2)
