#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Suite 2: Real Haier Executive Regression (roles.csv) & Full 7-Vector Anti-Hallucination Poisoning."""
from __future__ import annotations

import csv
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

PACK_ROOT = Path(__file__).resolve().parent.parent
REPO_ROOT = PACK_ROOT.parent
SCRIPTS_DIR = PACK_ROOT / "scripts"
HAIER_ROLES_CSV = REPO_ROOT / "research" / "weibo-haier-2026-11" / "analysis" / "config" / "roles.csv"


def run_script(script: Path, args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(script), *args],
        capture_output=True,
        text=True,
        cwd=str(PACK_ROOT),
    )


# Fallback anonymized executive matrix fixture used in standalone clones where parent repo's roles.csv is absent.
# Preserves all real edge cases: substring overlap (`视听` vs `视听中国区市场`), asymmetric multi-entity
# disambiguation (`刘峻光(彩电/视听)与杨林(厨电)`), and Haier v2.2 conflict regression (`刘峻光->厨电` / `朱集->湖北市场`).
FALLBACK_EXEC_ROWS: list[dict[str, str]] = [
    {"账号名称": "海尔周云杰", "微博UID": "9000000001", "岗位层级代码": "A", "业务条线": "集团管理", "公开身份摘要": "集团决策层A"},
    {"账号名称": "海尔梁海山", "微博UID": "9000000002", "岗位层级代码": "A", "业务条线": "集团管理", "公开身份摘要": "集团决策层B"},
    {"账号名称": "海尔谭丽霞", "微博UID": "9000000003", "岗位层级代码": "A", "业务条线": "集团管理/康养医疗", "公开身份摘要": "集团决策层C"},
    {"账号名称": "海尔智家李华刚", "微博UID": "9000000004", "岗位层级代码": "A", "业务条线": "智家经营管理", "公开身份摘要": "智家经营管理"},
    {"账号名称": "海尔王梅艳", "微博UID": "9000000005", "岗位层级代码": "B", "业务条线": "集团品牌", "公开身份摘要": "集团品牌职能"},
    {"账号名称": "王晔", "微博UID": "9000000006", "岗位层级代码": "B", "业务条线": "科技研发", "公开身份摘要": "科技研发平台"},
    {"账号名称": "海尔展波", "微博UID": "9000000007", "岗位层级代码": "B", "业务条线": "工业互联网/集团管理", "公开身份摘要": "工业互联网平台"},
    {"账号名称": "海尔崔振", "微博UID": "9000000008", "岗位层级代码": "B", "业务条线": "智慧家庭平台", "公开身份摘要": "智慧家庭平台"},
    {"账号名称": "赵弇锋", "微博UID": "9000000009", "岗位层级代码": "C", "业务条线": "大白电", "公开身份摘要": "大白电产业线"},
    {"账号名称": "Haier管江勇", "微博UID": "9000000010", "岗位层级代码": "C", "业务条线": "暖通/空气", "公开身份摘要": "空气产业线"},
    {"账号名称": "宋玉军Song", "微博UID": "9000000011", "岗位层级代码": "C", "业务条线": "空调", "公开身份摘要": "空调产业线"},
    {"账号名称": "吴勇-Yong-", "微博UID": "9000000012", "岗位层级代码": "C", "业务条线": "冰箱/制冷", "公开身份摘要": "冰箱产业线"},
    {"账号名称": "Haier郑伟", "微博UID": "9000000013", "岗位层级代码": "C", "业务条线": "热水器/净水", "公开身份摘要": "水产业线"},
    {"账号名称": "杨林-YangLin", "微博UID": "9000000014", "岗位层级代码": "C", "业务条线": "厨电", "公开身份摘要": "厨电产业线总经理"},
    {"账号名称": "刘峻光-Leo", "微博UID": "9000000015", "岗位层级代码": "C", "业务条线": "彩电/视听", "公开身份摘要": "彩电产业总经理"},
    {"账号名称": "杜毅林Alex", "微博UID": "9000000016", "岗位层级代码": "C", "业务条线": "小家电", "公开身份摘要": "小家电产业线"},
    {"账号名称": "海尔丁来国", "微博UID": "9000000017", "岗位层级代码": "C", "业务条线": "机器人", "公开身份摘要": "机器人产业线"},
    {"账号名称": "Haier任鹏", "微博UID": "9000000018", "岗位层级代码": "D", "业务条线": "中国区营销", "公开身份摘要": "中国区营销"},
    {"账号名称": "Haier丁仲鹏", "微博UID": "9000000019", "岗位层级代码": "D", "业务条线": "品牌/渠道", "公开身份摘要": "中国区渠道"},
    {"账号名称": "程传岭", "微博UID": "9000000020", "岗位层级代码": "D", "业务条线": "洗涤中国区", "公开身份摘要": "洗涤中国区"},
    {"账号名称": "王健Wangjian-", "微博UID": "9000000021", "岗位层级代码": "D", "业务条线": "制冷中国区", "公开身份摘要": "制冷中国区"},
    {"账号名称": "李喜武Li", "微博UID": "9000000022", "岗位层级代码": "D", "业务条线": "空调中国区", "公开身份摘要": "空调中国区"},
    {"账号名称": "杜宏伟Du", "微博UID": "9000000023", "岗位层级代码": "D", "业务条线": "空调中国区市场", "公开身份摘要": "空调中国区市场"},
    {"账号名称": "Haier张涛", "微博UID": "9000000024", "岗位层级代码": "D", "业务条线": "水联网中国区市场", "公开身份摘要": "水联网中国区市场"},
    {"账号名称": "Haier朱集", "微博UID": "9000000025", "岗位层级代码": "D", "业务条线": "视听中国区市场", "公开身份摘要": "视听产业中国区市场总经理"},
    {"账号名称": "Haier钟铭镝", "微博UID": "9000000026", "岗位层级代码": "D", "业务条线": "视听国内市场", "公开身份摘要": "视听产业国内市场"},
    {"账号名称": "李栋-栋见厨房", "微博UID": "9000000027", "岗位层级代码": "D", "业务条线": "厨电国内市场", "公开身份摘要": "厨电产业国内市场"},
    {"账号名称": "翁宗元Primo", "微博UID": "9000000028", "岗位层级代码": "D", "业务条线": "洗护产品研发", "公开身份摘要": "洗护产品研发"},
    {"账号名称": "海尔解居志", "微博UID": "9000000029", "岗位层级代码": "E", "业务条线": "新能源", "公开身份摘要": "新能源生态"},
    {"账号名称": "海尔季晓健", "微博UID": "9000000030", "岗位层级代码": "E", "业务条线": "新能源/绿能", "公开身份摘要": "绿能生态"},
    {"账号名称": "海尔卡奥斯谢海琴", "微博UID": "9000000031", "岗位层级代码": "E", "业务条线": "工业互联网/卡奥斯", "公开身份摘要": "工业互联网子公司"},
    {"账号名称": "海尔刘斥", "微博UID": "9000000032", "岗位层级代码": "E", "业务条线": "汽车/卡泰驰", "公开身份摘要": "汽车生态"},
]


def load_haier_exec_rows() -> list[dict[str, str]]:
    """Load real roles.csv when present in parent workspace; fall back seamlessly to embedded fixture in standalone clones."""
    if HAIER_ROLES_CSV.exists():
        with HAIER_ROLES_CSV.open("r", encoding="utf-8-sig", newline="") as fh:
            return list(csv.DictReader(fh))
    return [dict(r) for r in FALLBACK_EXEC_ROWS]


def build_haier_entity_registry() -> dict[str, dict]:
    """Build authoritative entity_registry from real roles.csv (or standalone embedded fallback fixture)."""
    registry: dict[str, dict] = {}
    for idx, row in enumerate(load_haier_exec_rows(), start=1):
        raw_name = row["账号名称"].strip()
        short_name = (
            raw_name.replace("Haier", "")
            .replace("海尔智家", "")
            .replace("海尔", "")
            .split("-")[0]
            .replace("Leo", "")
            .replace("Alex", "")
            .replace("Song", "")
            .replace("Yong", "")
            .replace("YangLin", "")
            .replace("Wangjian", "")
            .replace("Li", "")
            .replace("Du", "")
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
                "uid": row["微博UID"].strip(),
                "tier": row["岗位层级代码"].strip(),
                "unit": unit,
                "role": identity,
            },
        }
        # Explicit regional exclusivity for real Haier v2.2 regression check (朱集 was falsely labeled 湖北市场)
        if "朱集" in raw_name or "刘峻光" in raw_name:
            entry["exclusive_conflict_terms"] = ["湖北", "湖北市场"]
        registry[eid] = entry
    return registry


class TestHaierRegressionAndPoison(unittest.TestCase):
    def setUp(self) -> None:
        self._td = tempfile.TemporaryDirectory()
        self.ws = Path(self._td.name) / "haier_reg"
        r = run_script(
            SCRIPTS_DIR / "init_study.py",
            ["--workspace", str(self.ws), "--mode", "standard", "--track", "A", "--tier", "T2", "--domain", "public_opinion"],
        )
        self.assertEqual(r.returncode, 0, r.stderr)

        # Create clean raw input and approve spec
        self.raw_csv = self.ws / "00_raw" / "haier_sample.csv"
        self.raw_csv.write_text("post_id,exec,val\nPOST-1001,刘峻光,81\nPOST-1002,朱集,51\n", encoding="utf-8")
        r_ed = run_script(
            SCRIPTS_DIR / "eda_probe_v2.py",
            ["--workspace", str(self.ws), "--input", str(self.raw_csv)],
        )
        self.assertEqual(r_ed.returncode, 0, r_ed.stderr)

        r_ap = run_script(
            SCRIPTS_DIR / "state_and_gates.py",
            ["--workspace", str(self.ws), "--action", "approve", "--statement", "批准海尔高管微博矩阵回归测试口径"],
        )
        self.assertEqual(r_ap.returncode, 0, r_ap.stderr)

        self.registry = build_haier_entity_registry()
        self.factsheet_path = self.ws / "04_analysis" / "factsheet.json"
        self.factsheet = {
            "schema_version": "2.0",
            "study_id": "haier_regression",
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
                    "rows": [["核心面板帖数", "4,612"], ["周云杰入度占比", "68.7%"]],
                }
            },
        }
        self.factsheet_path.write_text(json.dumps(self.factsheet, ensure_ascii=False, indent=2), encoding="utf-8")

        self.tpl_path = self.ws / "05_delivery" / "report.tpl.md"
        self.tpl_path.write_text(
            "# 海尔高管微博矩阵回归验证\n\n"
            "- 核心平衡面板含 {{ metric.core_panel_posts:int }} 条样本，周云杰占内部入度 {{ metric.ceo_indegree_share:pct1 }}，Louvain 模块度 Q={{ metric.louvain_q:plain2 }}。\n"
            "- 固定搭档刘峻光（彩电/视听）与朱集（视听中国区市场）共转 {{ metric.pair_coretweet_cnt:int_plain }} 次，详见主键 `POST-1001` 与原帖 `5271220652085327`。\n"
            "- 另：刘峻光（彩电/视听）与杨林（厨电）分别负责不同产业线，尚未进行人工语义复核。\n\n"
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

    def test_01_clean_haier_report_passes_including_intervening_owner(self) -> None:
        """Accurate Haier report (with Liu=TV/AV and intervening YangLin=Kitchen) passes verify_factsheet_v2."""
        r = run_script(
            SCRIPTS_DIR / "verify_factsheet_v2.py",
            ["--workspace", str(self.ws), "--report", str(self.report_md), "--factsheet", str(self.factsheet_path), "--template", str(self.tpl_path)],
        )
        self.assertEqual(r.returncode, 0, f"Clean Haier report unexpectedly failed:\n{r.stdout}\n{r.stderr}")
        out = json.loads(r.stdout)
        self.assertTrue(out["passed"])
        self.assertEqual(out["summary"]["violation_count"], 0)

    def test_02_haier_v22_entity_hallucination_caught(self) -> None:
        """Reproduce real Haier v2.2.md:79,317 bug: Liu Junguang/Zhu Ji mislabeled as 厨电产线/湖北市场 -> ENTITY_ATTR_CONFLICT + exit 1."""
        bad_md = self.ws / "05_delivery" / "report_haier_bug.md"
        base = self.report_md.read_text(encoding="utf-8")
        poisoned = base + "\n- 业务条线固定搭档：刘峻光（厨电产线）与朱集（湖北市场）高频共转。\n"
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

    def test_03_all_seven_poisoning_vectors_strict_exit_1(self) -> None:
        """All 7 poisoning attacks (covering all 4 legacy verify_factsheet.py loopholes) MUST return exit 1."""
        base_text = self.report_md.read_text(encoding="utf-8")
        vectors = [
            ("prose_unbound_number", base_text + "\n补充发现：该维度渗透率达到 73.4%。\n", "UNBOUND_METRIC_NUMBER"),
            ("markdown_table_self_whitelist", base_text + "\n| 虚构指标 | 数值 |\n| :--- | ---: |\n| 凭空指标 | 88.8% |\n", "UNBOUND_METRIC_NUMBER"),
            ("inline_backtick_number", base_text + "\n注：关键指标稳定在 `99.9%` 水平。\n", "UNBOUND_METRIC_NUMBER"),
            ("fake_pk_short", base_text + "\n详见代表样本 `POST-9999`。\n", "INVALID_PK_REFERENCE"),
            ("fake_pk_haier_v1_weibo_id", base_text + "\n详见原帖 `5275852968891421`。\n", "INVALID_PK_REFERENCE"),
            ("pseudo_human_audit_claim", base_text + "\n本文对抽样样本逐条进行了人工语义复核，准确率达 68.7%。\n", "PSEUDO_HUMAN_AUDIT_CLAIM"),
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

        # Vector 8: Upstream STALE (tamper raw input file after approval)
        self.raw_csv.write_text("post_id,exec,val\nPOST-1001,刘峻光,999\n", encoding="utf-8")
        r_stale = run_script(
            SCRIPTS_DIR / "verify_factsheet_v2.py",
            ["--workspace", str(self.ws), "--report", str(self.report_md), "--factsheet", str(self.factsheet_path)],
        )
        self.assertEqual(r_stale.returncode, 1)
        out_stale = json.loads(r_stale.stdout)
        self.assertIn("STALE_UPSTREAM_ASSET", {v["code"] for v in out_stale["violations"]})

    def test_04_haier_real_executives_stratified_audit_negative_lookahead(self) -> None:
        """Verify stratified_audit_v2 on Haier executives (real roles.csv or standalone fallback) with negative lookahead regexes."""
        exec_rows = load_haier_exec_rows()
        self.assertGreaterEqual(len(exec_rows), 30)

        posts_csv = self.ws / "01_staged" / "haier_posts_regex.csv"
        samples = [
            ("P01", exec_rows[0]["账号名称"], "海尔AI中试基地面向工业制造全面落地"),
            ("P02", exec_rows[14]["账号名称"], "巴黎圣日耳曼足球俱乐部周末赛事打卡"),  # should NOT match 巴黎(?!圣日耳曼)
            ("P03", exec_rows[15]["账号名称"], "海尔智家在巴黎发布欧洲本土化高端彩电新品"),  # SHOULD match 巴黎(?!圣日耳曼)
            ("P04", exec_rows[24]["账号名称"], "好房东分享租房生活故事"),  # should NOT match 好房子
            ("P05", exec_rows[25]["账号名称"], "海尔智慧家助力好房子全屋视听焕新方案"),  # SHOULD match 好房子
            ("P06", exec_rows[1]["账号名称"], "立冬节气问候大家注意保暖"),  # negative bucket
        ]
        with posts_csv.open("w", encoding="utf-8", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(["post_id", "account", "text"])
            w.writerows(samples)

        rules_f = self.ws / "02_mappings" / "haier_rules.json"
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
