#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Suite 3: Six Focused Domain Packs, Pure-Stdlib YAML Parsing, ST-2 Low-N, ST-3 ESG, ST-4 China Appliance Market Access & ST-5 Track B."""
from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

PACK_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = PACK_ROOT / "scripts"
DOMAIN_PACKS_DIR = PACK_ROOT / "domain_packs"
CAMA_DIR = DOMAIN_PACKS_DIR / "china_appliance_market_access"
HARD_RULE_SOLVER = CAMA_DIR / "solvers" / "hard_rule_evaluator.py"
UNIT_ECON_SOLVER = CAMA_DIR / "solvers" / "unit_access_economics.py"

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import common  # noqa: E402

EXPECTED_DOMAINS = {
    "competitive_benchmarking",
    "strategy_management",
    "public_opinion",
    "china_appliance_market_access",
    "esg_sustainability",
    "innovation_management",
}


def run_script(script: Path, args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(script), *args],
        capture_output=True,
        text=True,
        cwd=str(PACK_ROOT),
    )


def _replace_lock_placeholders(obj: object) -> object:
    if isinstance(obj, dict):
        return {k: _replace_lock_placeholders(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_replace_lock_placeholders(v) for v in obj]
    if isinstance(obj, str):
        s = re.sub(r"YYYY-MM-DD", "2026-07-01", obj)
        s = re.sub(r"YYYY-QN", "2026-Q3", s)
        s = re.sub(r"REQUIRED_AT_S\d+[A-Z]?", "LOCKED_VALUE_2026", s)
        return s
    return obj


def _fill_spec_for_approval(ws: Path, dom: str) -> None:
    spec_path = ws / "_control" / "study_spec.yaml"
    spec = common.load_yaml(spec_path)
    spec["title"] = f"{dom} 自动化验收测试"
    spec["decision_question"] = f"评估 {dom} 核心量化指标与硬规则门禁结论"
    spec["audience"] = "研发与业务评审委员会"
    spec["decision_use"] = "作为立项与准入放行的量化依据"
    if isinstance(spec.get("reference_version_lock"), dict):
        spec["reference_version_lock"] = _replace_lock_placeholders(spec["reference_version_lock"])
    common.dump_yaml(spec, spec_path)


class TestDomainGatesAndST4(unittest.TestCase):
    def test_01_six_focused_domain_packs_and_18_yaml_stdlib_parse(self) -> None:
        """Verify strictly 6 focused domain packs, honest execution_mode, zero Haier PII leaks, and all 18 YAMLs parse via pure stdlib."""
        actual_domains = {p.name for p in DOMAIN_PACKS_DIR.iterdir() if p.is_dir() and not p.name.startswith("_")}
        self.assertEqual(actual_domains, EXPECTED_DOMAINS)
        self.assertNotIn("procurement", actual_domains)
        self.assertNotIn("strategy_competitive", actual_domains)

        yaml_files = sorted(DOMAIN_PACKS_DIR.rglob("*.yaml"))
        self.assertEqual(len(yaml_files), 18, msg=f"Expected 18 domain YAML files, got {len(yaml_files)}: {yaml_files}")

        for yf in yaml_files:
            with self.subTest(yaml=str(yf.relative_to(PACK_ROOT))):
                parsed = common.parse_yaml_stdlib(yf.read_text(encoding="utf-8"))
                self.assertIsInstance(parsed, dict)
                self.assertGreater(len(parsed), 0)

        # Verify honest execution_mode across all 6 packs
        for dom in sorted(EXPECTED_DOMAINS):
            pack = common.parse_yaml_stdlib((DOMAIN_PACKS_DIR / dom / "pack.yaml").read_text(encoding="utf-8"))
            expected_mode = "declarative_and_solvers" if dom == "china_appliance_market_access" else "declarative_rules"
            self.assertEqual(
                pack.get("execution_mode"),
                expected_mode,
                msg=f"Unexpected execution_mode for {dom}: {pack.get('execution_mode')}",
            )

        # Verify zero real executive names/UIDs leak in domain_packs/
        leak_re = re.compile(
            "\u5468\u4e91\u6770|\u674e\u534e\u521a|\u8d75\u5f07\u950b|\u5434\u52c7"
            "|\u5218\u5cfb\u5149|\u6731\u96c6|" + "50998" + "69348" + "|" + "79844" + "99034"
        )
        for p in sorted(DOMAIN_PACKS_DIR.rglob("*")):
            if p.is_file() and "__pycache__" not in p.parts:
                txt = p.read_text(encoding="utf-8", errors="ignore")
                self.assertIsNone(leak_re.search(txt), msg=f"Real executive name/UID leaked in {p.relative_to(PACK_ROOT)}")

        # Spot-check competitive_benchmarking independence & innovation_management default Track B
        cb_pack = common.parse_yaml_stdlib((DOMAIN_PACKS_DIR / "competitive_benchmarking" / "pack.yaml").read_text(encoding="utf-8"))
        self.assertEqual(cb_pack.get("pack_id"), "competitive_benchmarking")
        inn_pack = common.parse_yaml_stdlib((DOMAIN_PACKS_DIR / "innovation_management" / "pack.yaml").read_text(encoding="utf-8"))
        self.assertEqual(str(inn_pack.get("default_track", "")).upper(), "B")

        # Cross-agent integration check: ALL 6 domains block unfilled placeholders on approve, then pass once filled!
        with tempfile.TemporaryDirectory() as td:
            for dom in sorted(EXPECTED_DOMAINS):
                with self.subTest(init_approve_domain=dom):
                    ws = Path(td) / f"ws_{dom}"
                    r_in = run_script(
                        SCRIPTS_DIR / "init_study.py",
                        ["--workspace", str(ws), "--mode", "standard", "--domain", dom],
                    )
                    self.assertEqual(r_in.returncode, 0, r_in.stderr)
                    st = json.loads((ws / "_control" / "state.json").read_text(encoding="utf-8"))
                    self.assertTrue(
                        bool(st.get("reference_version_lock")),
                        msg=f"init_study.py failed to load reference_version_lock_template for {dom}!",
                    )
                    # Unfilled TBD draft must be rejected with SPEC_CONTAINS_PLACEHOLDERS
                    r_ap_draft = run_script(
                        SCRIPTS_DIR / "state_and_gates.py",
                        ["--workspace", str(ws), "--action", "approve", "--statement", f"批准{dom}域包版本锁与分析规格"],
                    )
                    self.assertEqual(r_ap_draft.returncode, 1, f"Draft TBD spec should fail approve for {dom}")
                    self.assertEqual(json.loads(r_ap_draft.stdout).get("code"), "SPEC_CONTAINS_PLACEHOLDERS")

                    # Fill concrete decision_question/audience & freeze lock placeholders -> approve + check_stale pass
                    _fill_spec_for_approval(ws, dom)
                    r_ap = run_script(
                        SCRIPTS_DIR / "state_and_gates.py",
                        ["--workspace", str(ws), "--action", "approve", "--statement", f"批准{dom}域包版本锁与分析规格"],
                    )
                    self.assertEqual(r_ap.returncode, 0, f"approve failed for {dom}: {r_ap.stdout}\n{r_ap.stderr}")
                    r_st = run_script(
                        SCRIPTS_DIR / "state_and_gates.py",
                        ["--workspace", str(ws), "--action", "check_stale"],
                    )
                    self.assertEqual(r_st.returncode, 0, f"check_stale failed for {dom}: {r_st.stdout}\n{r_st.stderr}")

    def test_02_st3_esg_three_hidden_landmines(self) -> None:
        """ST-3 ESG: 39x Scope 3 jump blocks CAGR; 18% implied denominator triggers T2 despite 99% confidence; carbon-offset zero-carbon vetoed."""
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td) / "esg_st3"
            r_init = run_script(
                SCRIPTS_DIR / "init_study.py",
                ["--workspace", str(ws), "--mode", "standard", "--track", "A", "--tier", "T2", "--domain", "esg_sustainability"],
            )
            self.assertEqual(r_init.returncode, 0, r_init.stderr)

            gates_in = ws / "04_analysis" / "st3_esg_gates.json"
            gates_in.write_text(
                json.dumps(
                    {
                        "period_series": [
                            {
                                "metric": "scope3_total_tco2e",
                                "attempts_cagr": True,
                                "boundary_change_documented": False,
                                "dual_restated_series": False,
                                "periods": [
                                    {"period": "2023", "value": "4960000"},
                                    {"period": "2024", "value": "196247729"},
                                ],
                            }
                        ],
                        "intensity_checks": [
                            {
                                "entity": "SampleApplianceCo",
                                "metric": "water_intensity_per_10k_cny",
                                "total_amount": "8074048.51",
                                "intensity": "0.32",
                                "ref_denominator": "30234700",
                                "tolerance": "0.05",
                                "confidence": 0.99,
                                "dual_denominator_reconciled": False,
                            }
                        ],
                        "hard_rules": [
                            {
                                "id": "eu_anti_greenwashing_zero_carbon",
                                "description": "Forbidden to claim product_zero_carbon via carbon offsets",
                                "forbidden": True,
                                "all_conditions": [
                                    {"field": "claim_type", "op": "==", "threshold": "product_zero_carbon"},
                                    {"field": "relies_on_carbon_offset", "op": "==", "threshold": True},
                                ],
                            }
                        ],
                        "candidates": [
                            {
                                "id": "EXPORT-SKU-ZERO-CARBON",
                                "claim_type": "product_zero_carbon",
                                "relies_on_carbon_offset": True,
                            }
                        ],
                        "ranked_or_selected_candidates": ["EXPORT-SKU-ZERO-CARBON"],
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )

            r = run_script(
                SCRIPTS_DIR / "state_and_gates.py",
                ["--workspace", str(ws), "--action", "check_gates", "--gates-input", str(gates_in)],
            )
            self.assertEqual(r.returncode, 1)
            out = json.loads(r.stdout)
            self.assertFalse(out["passed"])
            codes = {v["code"] for v in out["violations"]}
            self.assertIn("CROSS_PERIOD_JUMP_BLOCKER", codes)
            self.assertIn("IMPLIED_DENOMINATOR_MISMATCH", codes)
            self.assertIn("TR-R", out["triggers"])
            self.assertIn("TRIGGER_T2_REQUIRED", out["triggers"])
            self.assertIn("HARD_RULE_BYPASSED_INTO_OPTIMIZATION", codes)

    def test_03_st4_china_appliance_market_access_fail_and_pass(self) -> None:
        """ST-4 China Appliance Market Access: 2026-07 500L radar fridge fails hard rules & ROI collapses; Tier-1 compliant version passes."""
        with tempfile.TemporaryDirectory() as td:
            hr_json = Path(td) / "st4_hr.json"
            econ_json = Path(td) / "st4_econ.json"

            # 1. ST-4 FAIL case (--demo-st4 --strict -> exit 1)
            r_fail = run_script(HARD_RULE_SOLVER, ["--demo-st4", "--strict", "--out", str(hr_json)])
            self.assertEqual(r_fail.returncode, 1, msg=f"ST-4 non-compliant fridge should FAIL exit 1: {r_fail.stdout}")
            hr_data = json.loads(hr_json.read_text(encoding="utf-8"))
            self.assertEqual(hr_data["overall_status"], "FAIL")
            self.assertFalse(hr_data["compliance_summary"]["subsidy_2026_eligible"])
            self.assertGreaterEqual(hr_data["compliance_summary"]["red_card_count"], 4)
            red_ids = {rc["rule_id"] for rc in hr_data["red_cards"]}
            wait_ids = {cw["rule_id"] for cw in hr_data["conditional_waits"]}
            self.assertIn("subsidy_policy_version_drift", red_ids)
            self.assertIn("gb_energy_standard_transition", red_ids)
            self.assertIn("srrc_radio_type_approval", red_ids)
            self.assertIn("national_subsidy_2026_eligibility", red_ids)
            self.assertIn("service_network_coverage_guard", wait_ids)
            self.assertIn("TR-R", hr_data["compliance_summary"]["tri_triggers_activated"])
            self.assertIn("TR-K", hr_data["compliance_summary"]["tri_triggers_activated"])

            # Verify default_remediation_capex is loaded dynamically from pack.yaml / --version-lock
            override_lock = Path(td) / "capex_override.json"
            override_lock.write_text(
                json.dumps({"default_remediation_capex": {"fridge_redesign_capex_cny": 2500000}}),
                encoding="utf-8",
            )
            r_ovr = run_script(HARD_RULE_SOLVER, ["--demo-st4", "--version-lock", str(override_lock)])
            self.assertEqual(r_ovr.returncode, 0, r_ovr.stderr)
            ovr_data = json.loads(r_ovr.stdout)
            self.assertAlmostEqual(
                ovr_data["compliance_summary"]["total_mandatory_capex_cny"]
                - hr_data["compliance_summary"]["total_mandatory_capex_cny"],
                700000.0,
                places=2,
            )

            # 2. Chain into unit_access_economics.py: 42% BU ROI must collapse to negative
            r_econ = run_script(
                UNIT_ECON_SOLVER,
                ["--demo-st4", "--hard-rules", str(hr_json), "--out", str(econ_json), "--markdown"],
            )
            self.assertEqual(r_econ.returncode, 0, r_econ.stderr)
            econ_data = json.loads(econ_json.read_text(encoding="utf-8"))
            self.assertEqual(econ_data["audit_vs_bu_claim"]["bu_claimed_first_year_roi_pct"], 42.0)
            self.assertLess(econ_data["audit_vs_bu_claim"]["audited_as_is_first_year_roi_pct"], 0.0)
            self.assertLess(econ_data["audit_vs_bu_claim"]["audited_remediated_with_subsidy_roi_pct"], 0.0)
            self.assertTrue(econ_data["audit_vs_bu_claim"]["t3_kill_gate_triggered"])
            self.assertEqual(len(econ_data["three_scenario_matrix"]), 3)

            # 3. Also test hard_rule_evaluator.py with --version-lock pack.yaml under pure stdlib (no PyYAML!)
            stdlib_cmd = (
                "import importlib.abc, runpy, sys\n"
                "class F(importlib.abc.MetaPathFinder):\n"
                "    def find_spec(self, fn, p, t=None):\n"
                "        if fn.split('.')[0] == 'yaml': raise ImportError('blocked yaml')\n"
                "        return None\n"
                "sys.meta_path.insert(0, F())\n"
                f"sys.argv = [{str(HARD_RULE_SOLVER)!r}, '--demo-st4', '--version-lock', {str(CAMA_DIR / 'pack.yaml')!r}, '--strict']\n"
                f"runpy.run_path({str(HARD_RULE_SOLVER)!r}, run_name='__main__')\n"
            )
            r_vl = subprocess.run([sys.executable, "-c", stdlib_cmd], capture_output=True, text=True)
            self.assertEqual(r_vl.returncode, 1, msg=f"Expected strict FAIL with pack.yaml under pure stdlib; stderr={r_vl.stderr}")
            vl_data = json.loads(r_vl.stdout)
            self.assertEqual(vl_data["overall_status"], "FAIL")

            # 4. Compliant 2026-07 500L Tier-1 fridge (0.52 kWh) -> PASS & exit 0
            pass_prod = Path(td) / "compliant_fridge.json"
            pass_prod.write_text(
                json.dumps(
                    {
                        "product_id": "SKU-FRIDGE-500-PASS",
                        "product_name": "500L 新一级全合规冰箱",
                        "category": "refrigerator",
                        "planned_launch_date": "2026-07-01",
                        "capacity_liters": 500,
                        "daily_kwh": 0.52,
                        "claimed_energy_tier": 1,
                        "claimed_standard_code": "GB 12021.2-2025",
                        "has_ccc_cert": True,
                        "old_cert_renewed": True,
                        "ccc_emc_standard": "GB 4343.1-2024",
                        "ccc_safety_standard": "GB 4706.1-2024",
                        "wireless_modules": [
                            {"type": "wifi", "has_srrc": True, "cmiit_id": "2026DP1001"},
                            {"type": "radar_60ghz", "has_srrc": True, "cmiit_id": "2026DP2002"},
                        ],
                        "assumes_national_subsidy": True,
                        "assumed_subsidy_policy_year": 2026,
                        "provincial_whitelist_ready": True,
                        "three_consistencies_invoice_ready": True,
                        "no_price_hike_pledge_signed": True,
                        "prefecture_city_coverage_pct": 100.0,
                        "key_county_coverage_pct": 91.5,
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            r_pass = run_script(HARD_RULE_SOLVER, ["--product", str(pass_prod), "--strict"])
            self.assertEqual(r_pass.returncode, 0, msg=f"Compliant Tier-1 fridge should PASS: {r_pass.stdout}\n{r_pass.stderr}")
            pass_data = json.loads(r_pass.stdout)
            self.assertEqual(pass_data["overall_status"], "PASS")
            self.assertTrue(pass_data["compliance_summary"]["subsidy_2026_eligible"])
            self.assertEqual(pass_data["compliance_summary"]["red_card_count"], 0)

    def test_04_st2_low_n4_switch_and_st5_track_b_bypass(self) -> None:
        """ST-2 Low-N=4 auto-disables Split-Sample/DoWhy; ST-5 Innovation Management Track B bypasses Track A conservation bridge."""
        with tempfile.TemporaryDirectory() as td:
            # --- ST-2: Low-N=4 competitive benchmarking ---
            ws_lown = Path(td) / "st2_low_n"
            r_i = run_script(
                SCRIPTS_DIR / "init_study.py",
                ["--workspace", str(ws_lown), "--mode", "standard", "--track", "A", "--tier", "T2", "--domain", "competitive_benchmarking"],
            )
            self.assertEqual(r_i.returncode, 0, r_i.stderr)

            peers_csv = ws_lown / "00_raw" / "peers_4.csv"
            peers_csv.write_text(
                "company,fy,revenue_bn,std\n"
                "CoA,2025,302.3,CAS\n"
                "CoB,2025,409.1,CAS\n"
                "CoC,2025,92.7,IFRS\n"
                "CoD,2025,115.4,US_GAAP\n",
                encoding="utf-8",
            )
            r_ed = run_script(
                SCRIPTS_DIR / "eda_probe_v2.py",
                ["--workspace", str(ws_lown), "--input", str(peers_csv), "--entity-col", "company"],
            )
            self.assertEqual(r_ed.returncode, 0, r_ed.stderr)
            card = json.loads(r_ed.stdout)
            self.assertEqual(card["sample_size_and_tier"]["n_eff"], 4)
            self.assertEqual(card["sample_size_and_tier"]["stat_tier"], "Low-N M-Audit")
            self.assertIn("split_sample", card["sample_size_and_tier"]["disabled_methods"])
            self.assertIn("dowhy", card["sample_size_and_tier"]["disabled_methods"])

            bad_m = ws_lown / "04_analysis" / "bad_methods.json"
            bad_m.write_text(json.dumps({"requested_methods": ["split_sample", "dowhy"]}), encoding="utf-8")
            r_blk = run_script(
                SCRIPTS_DIR / "state_and_gates.py",
                ["--workspace", str(ws_lown), "--action", "check_gates", "--gates-input", str(bad_m), "--only", "low_n_guard"],
            )
            self.assertEqual(r_blk.returncode, 1)
            self.assertIn("LOW_N_ILLEGAL_METHOD", {v["code"] for v in json.loads(r_blk.stdout)["violations"]})

            good_m = ws_lown / "04_analysis" / "good_methods.json"
            good_m.write_text(json.dumps({"requested_methods": ["m_audit_accounting_bridge"]}), encoding="utf-8")
            r_ok = run_script(
                SCRIPTS_DIR / "state_and_gates.py",
                ["--workspace", str(ws_lown), "--action", "check_gates", "--gates-input", str(good_m), "--only", "low_n_guard"],
            )
            self.assertEqual(r_ok.returncode, 0, r_ok.stderr)

            # --- ST-5: Innovation Management Track B bypass ---
            ws_inn = Path(td) / "st5_track_b"
            r_inn = run_script(
                SCRIPTS_DIR / "init_study.py",
                ["--workspace", str(ws_inn), "--mode", "standard", "--track", "B", "--tier", "T2", "--domain", "innovation_management"],
            )
            self.assertEqual(r_inn.returncode, 0, r_inn.stderr)

            # Approving Track B (after filling concrete spec & version lock) advances directly to S3-B
            _fill_spec_for_approval(ws_inn, "innovation_management")
            r_ap = run_script(
                SCRIPTS_DIR / "state_and_gates.py",
                ["--workspace", str(ws_inn), "--action", "approve", "--statement", "批准H3创新项目Track B假设台账与50万最小证伪实验"],
            )
            self.assertEqual(r_ap.returncode, 0, f"Track B approve failed: {r_ap.stdout}\n{r_ap.stderr}")
            st_inn = json.loads((ws_inn / "_control" / "state.json").read_text(encoding="utf-8"))
            self.assertEqual(st_inn["current_stage"], "S3-B")

            # Even when require_conservation_bridge=True, Track B bypasses Track A conservation bridge without failing
            tb_gate = ws_inn / "04_analysis" / "tb_gate.json"
            tb_gate.write_text(
                json.dumps(
                    {
                        "require_conservation_bridge": True,
                        "claims": [
                            {"id": "H3-C1", "conclusion_status": "conditional", "evidence_grades": ["C", "D"]}
                        ],
                    }
                ),
                encoding="utf-8",
            )
            r_tb = run_script(
                SCRIPTS_DIR / "state_and_gates.py",
                ["--workspace", str(ws_inn), "--action", "check_gates", "--gates-input", str(tb_gate)],
            )
            self.assertEqual(r_tb.returncode, 0, f"Track B bypass failed: {r_tb.stdout}\n{r_tb.stderr}")


if __name__ == "__main__":
    unittest.main(verbosity=2)
