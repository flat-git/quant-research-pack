#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Suite 2: Anonymized Executive Matrix Regression & Full 8-Vector Anti-Hallucination Poisoning."""
from __future__ import annotations

import csv
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

PACK_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = PACK_ROOT / "scripts"

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import common  # noqa: E402


def run_script(script: Path, args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(script), *args],
        capture_output=True,
        text=True,
        cwd=str(PACK_ROOT),
    )


# Fully anonymized synthetic executive matrix fixture (aligned with domain_packs/public_opinion/golden_eval.yaml).
# Zero real personal names or real UIDs; preserves all structural edge cases:
#   - Substring overlap (`视听` vs `视听中国区市场`)
#   - Asymmetric multi-entity intervening owner disambiguation (`陈明远-Leo(彩电/视听)与林致远(厨电)`)
#   - Entity attribute conflict regression (`陈明远-Leo->厨电产线` / `周启航->湖北市场`)
SYNTHETIC_EXEC_ROWS: list[dict[str, str]] = [
    {"账号名称": "智造沈清河", "平台UID": "9000000001", "岗位层级代码": "A", "业务条线": "集团管理", "公开身份摘要": "集团决策层A"},
    {"账号名称": "智造顾承泽", "平台UID": "9000000002", "岗位层级代码": "A", "业务条线": "集团管理", "公开身份摘要": "集团决策层B"},
    {"账号名称": "智造许若琳", "平台UID": "9000000003", "岗位层级代码": "A", "业务条线": "集团管理/康养医疗", "公开身份摘要": "集团决策层C"},
    {"账号名称": "智家陆景行", "平台UID": "9000000004", "岗位层级代码": "A", "业务条线": "智家经营管理", "公开身份摘要": "智家经营管理"},
    {"账号名称": "智造苏婉晴", "平台UID": "9000000005", "岗位层级代码": "B", "业务条线": "集团品牌", "公开身份摘要": "集团品牌职能"},
    {"账号名称": "韩书言", "平台UID": "9000000006", "岗位层级代码": "B", "业务条线": "科技研发", "公开身份摘要": "科技研发平台"},
    {"账号名称": "智造宋怀瑾", "平台UID": "9000000007", "岗位层级代码": "B", "业务条线": "工业互联网/集团管理", "公开身份摘要": "工业互联网平台"},
    {"账号名称": "智造叶明轩", "平台UID": "9000000008", "岗位层级代码": "B", "业务条线": "智慧家庭平台", "公开身份摘要": "智慧家庭平台"},
    {"账号名称": "唐知行", "平台UID": "9000000009", "岗位层级代码": "C", "业务条线": "大白电", "公开身份摘要": "大白电产业线"},
    {"账号名称": "Smart魏星辰", "平台UID": "9000000010", "岗位层级代码": "C", "业务条线": "暖通/空气", "公开身份摘要": "空气产业线"},
    {"账号名称": "方景辰Fang", "平台UID": "9000000011", "岗位层级代码": "C", "业务条线": "空调", "公开身份摘要": "空调产业线"},
    {"账号名称": "程子墨-Mo-", "平台UID": "9000000012", "岗位层级代码": "C", "业务条线": "冰箱/制冷", "公开身份摘要": "冰箱产业线"},
    {"账号名称": "Smart谢安澜", "平台UID": "9000000013", "岗位层级代码": "C", "业务条线": "热水器/净水", "公开身份摘要": "水产业线"},
    {"账号名称": "林致远-Lin", "平台UID": "9000000014", "岗位层级代码": "C", "业务条线": "厨电", "公开身份摘要": "智家厨电产业总经理"},
    {"账号名称": "陈明远-Leo", "平台UID": "9000000015", "岗位层级代码": "C", "业务条线": "彩电/视听", "公开身份摘要": "智家彩电产业总经理"},
    {"账号名称": "何以琛Alex", "平台UID": "9000000016", "岗位层级代码": "C", "业务条线": "小家电", "公开身份摘要": "小家电产业线"},
    {"账号名称": "智造傅景深", "平台UID": "9000000017", "岗位层级代码": "C", "业务条线": "机器人", "公开身份摘要": "机器人产业线"},
    {"账号名称": "Smart江逾白", "平台UID": "9000000018", "岗位层级代码": "D", "业务条线": "中国区营销", "公开身份摘要": "中国区营销"},
    {"账号名称": "Smart孟知非", "平台UID": "9000000019", "岗位层级代码": "D", "业务条线": "品牌/渠道", "公开身份摘要": "中国区渠道"},
    {"账号名称": "蒋承宇", "平台UID": "9000000020", "岗位层级代码": "D", "业务条线": "洗涤中国区", "公开身份摘要": "洗涤中国区"},
    {"账号名称": "温知夏Wen-", "平台UID": "9000000021", "岗位层级代码": "D", "业务条线": "制冷中国区", "公开身份摘要": "制冷中国区"},
    {"账号名称": "罗清扬Luo", "平台UID": "9000000022", "岗位层级代码": "D", "业务条线": "空调中国区", "公开身份摘要": "空调中国区"},
    {"账号名称": "高远舟Gao", "平台UID": "9000000023", "岗位层级代码": "D", "业务条线": "空调中国区市场", "公开身份摘要": "空调中国区市场"},
    {"账号名称": "Smart段景明", "平台UID": "9000000024", "岗位层级代码": "D", "业务条线": "水联网中国区市场", "公开身份摘要": "水联网中国区市场"},
    {"账号名称": "Smart周启航", "平台UID": "9000000025", "岗位层级代码": "D", "业务条线": "视听中国区市场", "公开身份摘要": "智家视听产业中国区市场总经理"},
    {"账号名称": "Smart萧景琰", "平台UID": "9000000026", "岗位层级代码": "D", "业务条线": "视听国内市场", "公开身份摘要": "视听产业国内市场"},
    {"账号名称": "黎初见-厨房日记", "平台UID": "9000000027", "岗位层级代码": "D", "业务条线": "厨电国内市场", "公开身份摘要": "厨电产业国内市场"},
    {"账号名称": "夏云深Primo", "平台UID": "9000000028", "岗位层级代码": "D", "业务条线": "洗护产品研发", "公开身份摘要": "洗护产品研发"},
    {"账号名称": "智造潘星河", "平台UID": "9000000029", "岗位层级代码": "E", "业务条线": "新能源", "公开身份摘要": "新能源生态"},
    {"账号名称": "智造岳明川", "平台UID": "9000000030", "岗位层级代码": "E", "业务条线": "新能源/绿能", "公开身份摘要": "绿能生态"},
    {"账号名称": "智造云网杜衡", "平台UID": "9000000031", "岗位层级代码": "E", "业务条线": "工业互联网/云网", "公开身份摘要": "工业互联网子公司"},
    {"账号名称": "智造秦朗", "平台UID": "9000000032", "岗位层级代码": "E", "业务条线": "汽车/车联", "公开身份摘要": "汽车生态"},
]


def load_synthetic_exec_rows() -> list[dict[str, str]]:
    """Return a fresh copy of the anonymized 32-executive synthetic matrix fixture."""
    return [dict(r) for r in SYNTHETIC_EXEC_ROWS]


def build_synthetic_entity_registry() -> dict[str, dict]:
    """Build authoritative entity_registry from the anonymized synthetic matrix fixture."""
    registry: dict[str, dict] = {}
    for idx, row in enumerate(load_synthetic_exec_rows(), start=1):
        raw_name = row["账号名称"].strip()
        short_name = (
            raw_name.replace("Smart", "")
            .replace("智造云网", "")
            .replace("智家", "")
            .replace("智造", "")
            .split("-")[0]
            .replace("Leo", "")
            .replace("Alex", "")
            .replace("Fang", "")
            .replace("Wen", "")
            .replace("Luo", "")
            .replace("Gao", "")
            .replace("Primo", "")
            .strip()
        )
        aliases = [a for a in (short_name,) if a and a != raw_name]
        unit = row["业务条线"].strip()
        identity = row["公开身份摘要"].strip()
        eid = f"exec_{idx:02d}"
        entry: dict = {
            "canonical_name": raw_name,
            "aliases": aliases,
            "attrs": {
                "uid": row["平台UID"].strip(),
                "tier": row["岗位层级代码"].strip(),
                "unit": unit,
                "role": identity,
            },
        }
        # Explicit regional exclusivity regression check (周启航/陈明远 must not be mislabeled 湖北市场)
        if "周启航" in raw_name or "陈明远" in raw_name:
            entry["exclusive_conflict_terms"] = ["湖北", "湖北市场"]
        registry[eid] = entry
    return registry


class TestExecutiveMatrixRegressionAndPoison(unittest.TestCase):
    def setUp(self) -> None:
        self._td = tempfile.TemporaryDirectory()
        self.ws = Path(self._td.name) / "exec_matrix_reg"
        r = run_script(
            SCRIPTS_DIR / "init_study.py",
            ["--workspace", str(self.ws), "--mode", "standard", "--track", "A", "--tier", "T2", "--domain", "public_opinion"],
        )
        self.assertEqual(r.returncode, 0, r.stderr)

        # Create clean raw input and approve spec
        self.raw_csv = self.ws / "00_raw" / "exec_sample.csv"
        self.raw_csv.write_text("post_id,exec,val\nPOST-1001,陈明远,81\nPOST-1002,周启航,51\n", encoding="utf-8")
        r_ed = run_script(
            SCRIPTS_DIR / "eda_probe_v2.py",
            ["--workspace", str(self.ws), "--input", str(self.raw_csv)],
        )
        self.assertEqual(r_ed.returncode, 0, r_ed.stderr)

        spec = common.load_spec(self.ws)
        spec["decision_question"] = "核验合成高管社媒矩阵内部联动结构与战略信号"
        spec["audience"] = "战略与品牌评审组"
        spec["decision_use"] = "作为独立竞品观察附件"
        spec["reference_version_lock"] = {"disarm_version": "1.5", "evaluation_date": "2026-11-05"}
        common.save_spec(self.ws, spec)

        r_ap = run_script(
            SCRIPTS_DIR / "state_and_gates.py",
            ["--workspace", str(self.ws), "--action", "approve", "--statement", "批准脱敏合成高管社媒矩阵回归测试口径"],
        )
        self.assertEqual(r_ap.returncode, 0, r_ap.stdout + r_ap.stderr)

        self.registry = build_synthetic_entity_registry()
        self.factsheet_path = self.ws / "04_analysis" / "factsheet.json"
        self.factsheet = {
            "schema_version": "2.0",
            "study_id": "exec_matrix_regression",
            "metrics": {
                "core_panel_posts": {"value": 4612, "format": "int"},
                "ceo_indegree_share": {"value": 0.687, "format": "pct1"},
                "pair_coretweet_cnt": {"value": 81, "format": "int_plain"},
                "louvain_q": {"value": 0.07, "format": "plain2"},
            },
            "entity_registry": self.registry,
            "pk_patterns": [r"\bPOST-\d{4}\b", r"\b5\d{15}\b"],
            "pk_index": ["POST-1001", "POST-1002", "5271220652085327"],
            "tables": {
                "summary_tbl": {
                    "columns": ["指标", "数值"],
                    "rows": [["核心面板帖数", "4,612"], ["沈清河入度占比", "68.7%"]],
                }
            },
        }
        self.factsheet_path.write_text(json.dumps(self.factsheet, ensure_ascii=False, indent=2), encoding="utf-8")

        self.tpl_path = self.ws / "05_delivery" / "report.tpl.md"
        self.tpl_path.write_text(
            "# 脱敏合成高管社媒矩阵回归验证\n\n"
            "- 核心平衡面板含 {{ metric.core_panel_posts:int }} 条样本，沈清河占内部入度 {{ metric.ceo_indegree_share:pct1 }}，Louvain 模块度 Q={{ metric.louvain_q:plain2 }}。\n"
            "- 固定搭档陈明远-Leo（彩电/视听）与周启航（视听中国区市场）共转 {{ metric.pair_coretweet_cnt:int_plain }} 次，详见主键 `POST-1001` 与原帖 `5271220652085327`。\n"
            "- 另：陈明远-Leo（彩电/视听）与林致远（厨电）分别负责不同产业线，尚未进行人工语义复核。\n\n"
            "{{ table.summary_tbl }}\n",
            encoding="utf-8",
        )
        self.report_md = self.ws / "05_delivery" / "report.md"
        self.report_html = self.ws / "05_delivery" / "report.html"
        r_cp = run_script(
            SCRIPTS_DIR / "compile_report.py",
            [
                "--workspace", str(self.ws), "--template", str(self.tpl_path),
                "--factsheet", str(self.factsheet_path), "--out-md", str(self.report_md), "--out-html", str(self.report_html),
            ],
        )
        self.assertEqual(r_cp.returncode, 0, r_cp.stderr)

    def tearDown(self) -> None:
        self._td.cleanup()

    def test_01_clean_exec_report_passes_including_intervening_owner(self) -> None:
        """Accurate synthetic report (陈明远-Leo=彩电/视听, 周启航=视听中国区市场, intervening 林致远=厨电) passes verify_factsheet_v2."""
        r = run_script(
            SCRIPTS_DIR / "verify_factsheet_v2.py",
            ["--workspace", str(self.ws), "--report", str(self.report_md), "--factsheet", str(self.factsheet_path), "--template", str(self.tpl_path)],
        )
        self.assertEqual(r.returncode, 0, f"Clean synthetic report unexpectedly failed:\n{r.stdout}\n{r.stderr}")
        out = json.loads(r.stdout)
        self.assertTrue(out["passed"])
        self.assertEqual(out["summary"]["violation_count"], 0)

    def test_02_entity_attr_hallucination_caught(self) -> None:
        """Mislabeled executive roles (陈明远-Leo->厨电产线, 周启航->湖北市场) trigger ENTITY_ATTR_CONFLICT + exit 1."""
        bad_md = self.ws / "05_delivery" / "report_entity_bug.md"
        base = self.report_md.read_text(encoding="utf-8")
        poisoned = base + "\n- 业务条线固定搭档：陈明远-Leo（厨电产线）与周启航（湖北市场）高频共转。\n"
        bad_md.write_text(poisoned, encoding="utf-8")

        r = run_script(
            SCRIPTS_DIR / "verify_factsheet_v2.py",
            ["--workspace", str(self.ws), "--report", str(bad_md), "--factsheet", str(self.factsheet_path)],
        )
        self.assertEqual(r.returncode, 1)
        out = json.loads(r.stdout)
        self.assertFalse(out["passed"])
        codes = {v["code"] for v in out["violations"]}
        self.assertIn("ENTITY_ATTR_CONFLICT", codes)
        conflict_terms = {v["conflict_term"] for v in out["violations"] if v["code"] == "ENTITY_ATTR_CONFLICT"}
        self.assertTrue({"厨电", "湖北", "湖北市场"} & conflict_terms, msg=f"Got conflict terms: {conflict_terms}")

    def test_03_all_poisoning_vectors_strict_exit_1(self) -> None:
        """All 8 poisoning attacks (unbound numbers, tables, backticks, fake PKs, pseudo-human, placeholders, STALE) MUST return exit 1."""
        base_text = self.report_md.read_text(encoding="utf-8")
        vectors = [
            ("prose_unbound_number", base_text + "\n补充发现：该维度渗透率达到 73.4%。\n", "UNBOUND_METRIC_NUMBER"),
            ("markdown_table_self_whitelist", base_text + "\n| 虚构指标 | 数值 |\n| :--- | ---: |\n| 凭空指标 | 88.8% |\n", "UNBOUND_METRIC_NUMBER"),
            ("inline_backtick_number", base_text + "\n注：关键指标稳定在 `99.9%` 水平。\n", "UNBOUND_METRIC_NUMBER"),
            ("fake_pk_short", base_text + "\n详见代表样本 `POST-9999`。\n", "INVALID_PK_REFERENCE"),
            ("fake_pk_16digit_id", base_text + "\n详见原帖 `5275852968891421`。\n", "INVALID_PK_REFERENCE"),
            ("pseudo_human_audit_claim", base_text + "\n本文对抽样样本逐条进行了人工语义复核，准确率达 68.7%。\n", "PSEUDO_HUMAN_AUDIT_CLAIM"),
            ("pseudo_human_check_synonym", base_text + "\n本文已完成人工核对并经人工审阅确认。\n", "PSEUDO_HUMAN_AUDIT_CLAIM"),
            ("unresolved_placeholder", base_text + "\n遗留占位符：{{ metric.x }}。\n", "UNRESOLVED_PLACEHOLDER"),
        ]

        for name, poisoned_text, expected_code in vectors:
            with self.subTest(vector=name):
                p_md = self.ws / "05_delivery" / f"poison_{name}.md"
                p_md.write_text(poisoned_text, encoding="utf-8")
                r = run_script(
                    SCRIPTS_DIR / "verify_factsheet_v2.py",
                    ["--workspace", str(self.ws), "--report", str(p_md), "--factsheet", str(self.factsheet_path)],
                )
                self.assertEqual(r.returncode, 1, msg=f"Poison vector {name} escaped with exit 0! stdout={r.stdout}")
                out = json.loads(r.stdout)
                self.assertFalse(out["passed"])
                codes = {v["code"] for v in out["violations"]}
                self.assertIn(expected_code, codes, msg=f"Vector {name} expected {expected_code}, got {codes}")

        # Vector 9: Upstream STALE (tamper raw input file after approval)
        self.raw_csv.write_text("post_id,exec,val\nPOST-1001,陈明远,999\n", encoding="utf-8")
        r_stale = run_script(
            SCRIPTS_DIR / "verify_factsheet_v2.py",
            ["--workspace", str(self.ws), "--report", str(self.report_md), "--factsheet", str(self.factsheet_path)],
        )
        self.assertEqual(r_stale.returncode, 1)
        out_stale = json.loads(r_stale.stdout)
        self.assertIn("STALE_UPSTREAM_ASSET", {v["code"] for v in out_stale["violations"]})

    def test_04_synthetic_executives_stratified_audit_negative_lookahead(self) -> None:
        """Verify stratified_audit_v2 on the 32-executive synthetic matrix with negative lookahead regexes."""
        exec_rows = load_synthetic_exec_rows()
        self.assertGreaterEqual(len(exec_rows), 30)

        posts_csv = self.ws / "01_staged" / "exec_posts_regex.csv"
        samples = [
            ("P01", exec_rows[0]["账号名称"], "制造集团AI中试基地面向工业制造全面落地"),
            ("P02", exec_rows[14]["账号名称"], "巴黎圣日耳曼足球俱乐部周末赛事打卡"),  # should NOT match 巴黎(?!圣日耳曼)
            ("P03", exec_rows[15]["账号名称"], "智家品牌在巴黎发布欧洲本土化高端彩电新品"),  # SHOULD match 巴黎(?!圣日耳曼)
            ("P04", exec_rows[24]["账号名称"], "好房东分享租房生活故事"),  # should NOT match 好房子
            ("P05", exec_rows[25]["账号名称"], "智慧家庭助力好房子全屋视听焕新方案"),  # SHOULD match 好房子
            ("P06", exec_rows[1]["账号名称"], "立冬节气问候大家注意保暖"),  # negative bucket
        ]
        with posts_csv.open("w", encoding="utf-8", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(["post_id", "account", "text"])
            w.writerows(samples)

        rules_f = self.ws / "02_mappings" / "exec_rules.json"
        rules_f.write_text(
            json.dumps(
                {
                    "globalization": {"patterns": [r"巴黎(?!圣日耳曼)", r"欧洲本土化"]},
                    "domestic_policy": {"patterns": [r"好房子"]},
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        r = run_script(
            SCRIPTS_DIR / "stratified_audit_v2.py",
            [
                "--workspace", str(self.ws), "--mode", "sample",
                "--input", str(posts_csv), "--rules", str(rules_f),
                "--text-col", "text", "--id-col", "post_id", "--n-pos", "10", "--n-neg", "10",
            ],
        )
        self.assertEqual(r.returncode, 0, r.stderr)
        res = json.loads(r.stdout)
        # Negative lookahead excludes P02 (巴黎圣日耳曼), only P03 hits globalization
        self.assertEqual(res["per_category"]["globalization"]["population_hits"], 1)
        # P04 (好房东) excluded, only P05 hits domestic_policy
        self.assertEqual(res["per_category"]["domestic_policy"]["population_hits"], 1)
        # Remaining 4 posts fall into negative bucket for Recall auditing
        self.assertEqual(res["total_unmatched_rows"], 4)


if __name__ == "__main__":
    unittest.main(verbosity=2)
