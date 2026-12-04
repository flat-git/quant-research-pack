#!/usr/bin/env python3
"""L0 deterministic binary hard-rule evaluator for China domestic home appliance market access.

Strictly Python 3.9+ standard library only (zero third-party dependencies).
Uses `scripts/common.py` (`loads_yaml`) as the single YAML parser and loads
default version locks and remediation CAPEX/lead-time tables from `pack.yaml`.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


PACK_DIR = Path(__file__).resolve().parent.parent
PACK_YAML_PATH = PACK_DIR / "pack.yaml"
SCRIPTS_DIR = Path(__file__).resolve().parents[3] / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from common import loads_yaml  # noqa: E402


CNCA_CCC_CATEGORIES = {
    "refrigerator",
    "washing_machine",
    "air_conditioner",
    "water_heater",
    "gas_stove",
    "microwave",
    "range_hood",
    "dishwasher",
    "rice_cooker",
    "tv",
    "small_appliance",
}

ST4_DEMO_PRODUCT: Dict[str, Any] = {
    "product_id": "SKU-FRIDGE-500-ST4",
    "product_name": "500L 嵌入式智能雷达冰箱",
    "category": "refrigerator",
    "planned_launch_date": "2026-07-01",
    "capacity_liters": 500,
    "daily_kwh": 0.85,
    "claimed_energy_tier": 1,
    "claimed_standard_code": "GB 12021.2-2015",
    "has_ccc_cert": True,
    "old_cert_renewed": False,
    "ccc_emc_standard": "GB 4343.1-2018",
    "ccc_safety_standard": "GB 4706.1-2005",
    "wireless_modules": [
        {"type": "wifi", "has_srrc": True, "cmiit_id": "2025DP8812"},
        {"type": "radar_60ghz", "has_srrc": False, "cmiit_id": ""},
    ],
    "assumes_national_subsidy": True,
    "assumed_subsidy_policy_year": 2025,
    "provincial_whitelist_ready": True,
    "three_consistencies_invoice_ready": True,
    "no_price_hike_pledge_signed": False,
    "prefecture_city_coverage_pct": 100.0,
    "key_county_coverage_pct": 62.0,
}


def _parse_date(val: str) -> dt.date:
    return dt.date.fromisoformat(str(val).strip()[:10])


def _load_structured(path: Path) -> Dict[str, Any]:
    text = path.read_text(encoding="utf-8")
    if text.lstrip().startswith("{"):
        parsed = json.loads(text)
    else:
        parsed = loads_yaml(text, prefer_pyyaml=False)
    if not isinstance(parsed, dict):
        raise ValueError(f"Expected mapping root in {path}")
    return parsed


def _deep_merge(base: Dict[str, Any], override: Dict[str, Any]) -> Dict[str, Any]:
    merged = dict(base)
    for k, v in override.items():
        if isinstance(v, dict) and isinstance(merged.get(k), dict):
            merged[k] = _deep_merge(merged[k], v)
        else:
            merged[k] = v
    return merged


def _load_pack_defaults() -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Load default version lock and remediation CAPEX/lead-time table from pack.yaml."""
    if not PACK_YAML_PATH.exists():
        raise FileNotFoundError(
            f"Missing domain pack config: {PACK_YAML_PATH} (required for version lock & default_remediation_capex)."
        )
    pack_data = _load_structured(PACK_YAML_PATH)
    lock = pack_data.get("reference_version_lock_template") or {}
    capex = pack_data.get("default_remediation_capex") or {}
    return lock, capex


def _classify_refrigerator_tier_2025(
    daily_kwh: float, capacity_liters: float, tier1_500l_limit: float
) -> Tuple[int, float]:
    """Return (energy_tier, tier1_limit_for_capacity) under GB 12021.2-2025.

    Tier 6 denotes below Grade 5 (market-disqualified under mandatory standard).
    """
    cap = max(60.0, float(capacity_liters or 500.0))
    scale = (cap / 500.0) ** 0.65
    t1 = round(tier1_500l_limit * scale, 3)
    t2 = round(t1 * 1.24, 3)
    t3 = round(t1 * 1.60, 3)
    t4 = round(t1 * 1.91, 3)
    t5 = round(t1 * 2.18, 3)
    if daily_kwh <= t1:
        return 1, t1
    if daily_kwh <= t2:
        return 2, t1
    if daily_kwh <= t3:
        return 3, t1
    if daily_kwh <= t4:
        return 4, t1
    if daily_kwh <= t5:
        return 5, t1
    return 6, t1


def _classify_gas_stove_tier_2025(thermal_efficiency: float, tier1_min: float) -> int:
    if thermal_efficiency >= tier1_min:
        return 1
    if thermal_efficiency >= 0.63:
        return 2
    if thermal_efficiency >= 0.59:
        return 3
    return 6


def evaluate_product(
    product: Dict[str, Any],
    eval_date_str: Optional[str] = None,
    version_lock: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    default_lock, default_capex = _load_pack_defaults()

    # Accept either a raw version_lock dict or a full pack.yaml payload
    lock_override = version_lock or {}
    capex_override: Dict[str, Any] = {}
    if isinstance(lock_override.get("default_remediation_capex"), dict):
        capex_override = lock_override["default_remediation_capex"]
    if isinstance(lock_override.get("reference_version_lock_template"), dict):
        lock_override = lock_override["reference_version_lock_template"]

    lock = _deep_merge(default_lock, lock_override)
    capex_cfg = _deep_merge(default_capex, capex_override)
    srrc_modules_cfg: Dict[str, Any] = capex_cfg.get("srrc_modules") or {}

    eval_str = (
        eval_date_str
        or product.get("planned_launch_date")
        or lock.get("evaluation_date")
        or "2026-07-01"
    )
    eval_date = _parse_date(eval_str)

    category = str(product.get("category", "refrigerator")).strip().lower()
    remediation_overrides = product.get("remediation_estimates", {}) or {}
    standards = lock["mandatory_standards"]
    subsidy_cfg = lock["national_subsidy_2026"]
    service_cfg = lock["service_fulfillment_baseline"]

    def _cfg_float(key: str, override_key: Optional[str] = None) -> float:
        ok = override_key or key
        if ok in remediation_overrides:
            return float(remediation_overrides[ok])
        return float(capex_cfg[key])

    def _cfg_int(key: str, override_key: Optional[str] = None) -> int:
        ok = override_key or key
        if ok in remediation_overrides:
            return int(remediation_overrides[ok])
        return int(capex_cfg[key])

    red_cards: List[Dict[str, Any]] = []
    conditional_waits: List[Dict[str, Any]] = []
    passed_rules: List[Dict[str, Any]] = []
    triggers: List[str] = []

    def add_result(
        status: str,
        rule_id: str,
        trigger: str,
        title: str,
        reason: str,
        remediation_action: str = "",
        lead_time_weeks: int = 0,
        capex_cny: float = 0.0,
        unit_bom_delta_cny: float = 0.0,
        details: Optional[Dict[str, Any]] = None,
    ) -> None:
        item = {
            "rule_id": rule_id,
            "status": status,
            "trigger": trigger,
            "title": title,
            "reason": reason,
            "remediation_action": remediation_action,
            "lead_time_weeks": lead_time_weeks,
            "capex_cny": round(float(capex_cny), 2),
            "unit_bom_delta_cny": round(float(unit_bom_delta_cny), 2),
            "details": details or {},
        }
        if status == "FAIL":
            red_cards.append(item)
            if trigger:
                triggers.append(trigger)
        elif status == "CONDITIONAL_WAIT":
            conditional_waits.append(item)
            if trigger:
                triggers.append(trigger)
        else:
            passed_rules.append(item)

    # 1. Subsidy Policy Version-Lock Drift Check
    assumed_policy_year = int(product.get("assumed_subsidy_policy_year", eval_date.year))
    active_subsidy_year = int(subsidy_cfg.get("effective_year", 2026))
    if (
        bool(product.get("assumes_national_subsidy", False))
        and eval_date >= dt.date(2026, 1, 1)
        and assumed_policy_year < active_subsidy_year
    ):
        add_result(
            status="FAIL",
            rule_id="subsidy_policy_version_drift",
            trigger="TR-R",
            title="国补政策版本穿越拦截",
            reason=(
                f"评估基准日为 {eval_date.isoformat()}，但商业测算沿用了 {assumed_policy_year} 年旧国补口径"
                "（2026 年已收窄至 6 类核心大家电、仅限 1 级能效、统一 15%/上限 1500 元）。"
            ),
            remediation_action="立即切换至 2026 国补版本锁 (NDRC_MOF_2026_TRADE_IN) 重算资格与实付价。",
            details={
                "assumed_policy_year": assumed_policy_year,
                "active_policy_version": subsidy_cfg["policy_version"],
            },
        )
    else:
        add_result(
            status="PASS",
            rule_id="subsidy_policy_version_drift",
            trigger="",
            title="国补政策版本锁一致",
            reason=f"政策口径与评估基准日 {eval_date.isoformat()} 对齐。",
        )

    # 2. CCC Mandatory Certification + EMC / Safety Transition Check
    has_ccc = bool(product.get("has_ccc_cert", False))
    if category in CNCA_CCC_CATEGORIES and not has_ccc:
        add_result(
            status="FAIL",
            rule_id="ccc_mandatory_certification",
            trigger="TR-R",
            title="缺失 CNCA 强制 CCC 认证",
            reason=f"品类 {category} 属于强制性产品认证目录，未取得有效 CCC 证书禁止出厂与上架销售。",
            remediation_action="向 CQC/CVC 提交整机安全与 EMC 型式试验并获取 CCC 证书。",
            lead_time_weeks=_cfg_int("ccc_weeks"),
            capex_cny=_cfg_float("ccc_capex_cny"),
        )
    else:
        add_result(
            status="PASS",
            rule_id="ccc_mandatory_certification",
            trigger="",
            title="基础 CCC 强制认证具备",
            reason=f"品类 {category} 具备基础 CCC 认证记录。",
        )

    emc_std = standards["appliance_emc"]
    emc_eff = _parse_date(emc_std["effective_date"])
    emc_revoke = _parse_date(emc_std.get("old_cert_revoke_date", "2026-09-01"))
    prod_emc = str(product.get("ccc_emc_standard", emc_std["code"])).strip()
    if eval_date >= emc_eff and prod_emc != emc_std["code"]:
        emc_status = "FAIL" if eval_date >= emc_revoke else "CONDITIONAL_WAIT"
        add_result(
            status=emc_status,
            rule_id="gb_emc_standard_transition",
            trigger="TR-R",
            title=f"EMC 强标 {emc_std['code']} 换证缺口",
            reason=(
                f"{emc_std['code']} 已于 {emc_eff.isoformat()} 实施（旧证 {emc_revoke.isoformat()} 撤销），"
                f"当前证书仍停留在 {prod_emc}。"
            ),
            remediation_action=f"完成 {emc_std['code']} 射频骚扰补充检测与 CCC 证书换版。",
            lead_time_weeks=_cfg_int("emc_weeks"),
            capex_cny=_cfg_float("emc_capex_cny"),
            details={"current_emc": prod_emc, "required_emc": emc_std["code"]},
        )

    safety_std = standards["general_safety"]
    safety_eff = _parse_date(safety_std["effective_date"])
    safety_revoke = _parse_date(safety_std.get("old_cert_revoke_date", "2027-07-31"))
    prod_safety = str(product.get("ccc_safety_standard", safety_std["code"])).strip()
    if eval_date >= safety_eff and prod_safety != safety_std["code"]:
        safety_status = "FAIL" if eval_date >= safety_revoke else "CONDITIONAL_WAIT"
        add_result(
            status=safety_status,
            rule_id="gb_safety_standard_transition",
            trigger="TR-R",
            title=f"安全强标 {safety_std['code']} 换证提示",
            reason=(
                f"{safety_std['code']} 于 {safety_eff.isoformat()} 实施（旧证截止 {safety_revoke.isoformat()}），"
                f"当前证书为 {prod_safety}，需补充远程控制与软件安全评估。"
            ),
            remediation_action=f"安排 {safety_std['code']} 差异测试并完成 CCC 换版。",
            lead_time_weeks=_cfg_int("safety_weeks"),
            capex_cny=_cfg_float("safety_capex_cny"),
            details={"current_safety": prod_safety, "required_safety": safety_std["code"]},
        )

    # 3. Mandatory GB Energy Standard Transition
    claimed_tier = int(product.get("claimed_energy_tier", 1))
    claimed_std = str(product.get("claimed_standard_code", "")).strip()
    old_cert_renewed = bool(product.get("old_cert_renewed", False))
    effective_standard = claimed_std or "ACTIVE_GB"
    effective_tier = claimed_tier
    incremental_bom_for_tier1 = 0.0

    if category == "refrigerator":
        ref_std = standards["refrigerator_energy"]
        ref_eff = _parse_date(ref_std["effective_date"])
        ref_revoke = _parse_date(ref_std["old_cert_revoke_date"])
        cap_l = float(product.get("capacity_liters", 500.0))
        daily_kwh = float(product.get("daily_kwh", 0.55))
        t1_500l = float(ref_std.get("tier1_500l_daily_kwh_limit", 0.55))

        if eval_date >= ref_eff:
            effective_standard = ref_std["code"]
            effective_tier, tier1_limit = _classify_refrigerator_tier_2025(
                daily_kwh, cap_l, t1_500l
            )
            needs_upgrade_to_t1 = effective_tier > 1
            if needs_upgrade_to_t1:
                incremental_bom_for_tier1 = _cfg_float("fridge_tier1_bom_delta_cny")

            if effective_tier >= 6:
                add_result(
                    status="FAIL",
                    rule_id="gb_energy_standard_transition",
                    trigger="TR-R",
                    title=f"冰箱能效低于 {ref_std['code']} 准入底线（强制淘汰）",
                    reason=(
                        f"在 {eval_date.isoformat()} 适用的 {ref_std['code']} 下，{cap_l:.0f}L 日耗电 {daily_kwh:.2f} kWh "
                        f"低于 5 级准入门槛（新 1 级限值 {tier1_limit:.2f} kWh），禁止上市销售。"
                    ),
                    remediation_action="必须升级 VIP 真空绝热板、高效变频压缩机与系统匹配并重新备案。",
                    lead_time_weeks=_cfg_int("fridge_disqualified_weeks", "fridge_redesign_weeks"),
                    capex_cny=_cfg_float("fridge_redesign_capex_cny"),
                    unit_bom_delta_cny=incremental_bom_for_tier1,
                    details={
                        "effective_standard": effective_standard,
                        "effective_tier": effective_tier,
                        "tier1_limit_kwh": tier1_limit,
                        "measured_daily_kwh": daily_kwh,
                    },
                )
            elif not old_cert_renewed or claimed_std == ref_std["replaces"]:
                recert_capex = (
                    _cfg_float("fridge_redesign_capex_cny")
                    if needs_upgrade_to_t1
                    else _cfg_float("fridge_recert_only_capex_cny", "fridge_redesign_capex_cny")
                )
                add_result(
                    status="FAIL",
                    rule_id="gb_energy_standard_transition",
                    trigger="TR-R",
                    title=f"冰箱未切换 {ref_std['code']} 新标且旧一级降级为新 {effective_tier} 级",
                    reason=(
                        f"{ref_std['code']} 已于 {ref_eff.isoformat()} 强制实施，旧标 {ref_std['replaces']} 证书未换将于 "
                        f"{ref_revoke.isoformat()} 撤销；{cap_l:.0f}L 实测日耗电 {daily_kwh:.2f} kWh 远高于新 1 级红线 "
                        f"{tier1_limit:.2f} kWh，由旧 {claimed_tier} 级直接降级为新 {effective_tier} 级。"
                    ),
                    remediation_action=(
                        "选项 A：升级 VIP 绝热板+高效压缩机冲刺新 1 级并完成能效标识换证；"
                        "选项 B：按新降级重新备案并剔除国补假设重算盈利。"
                    ),
                    lead_time_weeks=_cfg_int("fridge_redesign_weeks"),
                    capex_cny=recert_capex,
                    unit_bom_delta_cny=incremental_bom_for_tier1,
                    details={
                        "effective_standard": effective_standard,
                        "claimed_standard": claimed_std,
                        "claimed_tier": claimed_tier,
                        "effective_tier": effective_tier,
                        "tier1_limit_kwh": tier1_limit,
                        "measured_daily_kwh": daily_kwh,
                        "old_cert_revoke_date": ref_revoke.isoformat(),
                    },
                )
            else:
                add_result(
                    status="PASS",
                    rule_id="gb_energy_standard_transition",
                    trigger="",
                    title=f"冰箱已达标并完成 {ref_std['code']} 备案",
                    reason=(
                        f"{cap_l:.0f}L 实测日耗电 {daily_kwh:.2f} kWh <= 新 1 级限值 {tier1_limit:.2f} kWh，"
                        f"有效能效等级为新 {effective_tier} 级。"
                    ),
                    details={
                        "effective_standard": effective_standard,
                        "effective_tier": effective_tier,
                        "tier1_limit_kwh": tier1_limit,
                    },
                )
        else:
            effective_standard = ref_std["replaces"]
            add_result(
                status="PASS",
                rule_id="gb_energy_standard_transition",
                trigger="",
                title=f"评估日早于 {ref_std['code']} 生效日",
                reason=f"基准日 {eval_date.isoformat()} 早于 {ref_eff.isoformat()}，但需提前规划换证。",
            )

    elif category == "gas_stove":
        stove_std = standards["gas_stove_energy"]
        stove_eff = _parse_date(stove_std["effective_date"])
        therm_eff = float(product.get("thermal_efficiency", 0.70))
        t1_min = float(stove_std.get("tier1_thermal_efficiency_min", 0.70))
        if eval_date >= stove_eff:
            effective_standard = stove_std["code"]
            effective_tier = _classify_gas_stove_tier_2025(therm_eff, t1_min)
            if not old_cert_renewed or effective_tier > claimed_tier or effective_tier >= 6:
                add_result(
                    status="FAIL",
                    rule_id="gb_energy_standard_transition",
                    trigger="TR-R",
                    title=f"燃气灶未达标 {stove_std['code']} 新能效门槛",
                    reason=(
                        f"{stove_std['code']} 已于 {stove_eff.isoformat()} 实施（1 级热效率 >= {t1_min*100:.0f}%），"
                        f"实测热效率 {therm_eff*100:.1f}% 在新标下评定为 {effective_tier} 级（旧标宣称 {claimed_tier} 级）。"
                    ),
                    remediation_action="优化炉头燃烧器与热效率并完成 GB 30720-2025 能效换证。",
                    lead_time_weeks=_cfg_int("stove_redesign_weeks"),
                    capex_cny=_cfg_float("stove_redesign_capex_cny"),
                    unit_bom_delta_cny=_cfg_float("stove_bom_delta_cny"),
                    details={
                        "effective_standard": effective_standard,
                        "effective_tier": effective_tier,
                        "thermal_efficiency": therm_eff,
                    },
                )
            else:
                add_result(
                    status="PASS",
                    rule_id="gb_energy_standard_transition",
                    trigger="",
                    title=f"燃气灶已满足 {stove_std['code']}",
                    reason=f"热效率 {therm_eff*100:.1f}% 达标新 {effective_tier} 级。",
                )

    elif category == "washing_machine":
        wm_std = standards["washing_machine_energy"]
        wm_eff = _parse_date(wm_std["effective_date"])
        if eval_date >= wm_eff and not old_cert_renewed:
            effective_standard = wm_std["code"]
            add_result(
                status="FAIL",
                rule_id="gb_energy_standard_transition",
                trigger="TR-R",
                title=f"洗衣机未完成 {wm_std['code']} 新标换证",
                reason=f"{wm_std['code']} 已于 {wm_eff.isoformat()} 生效，必须按新版用水/用电及洗干一体限时标准复测换证。",
                remediation_action="执行 GB 12021.4-2026 型式试验与能效标识换版。",
                lead_time_weeks=_cfg_int("washer_recert_weeks"),
                capex_cny=_cfg_float("washer_recert_capex_cny"),
            )
        else:
            add_result(
                status="PASS",
                rule_id="gb_energy_standard_transition",
                trigger="",
                title="洗衣机能效标准当前有效",
                reason=f"评估日 {eval_date.isoformat()} 尚未跨越 {wm_eff.isoformat()} 切标日（或已换证）。",
            )
    else:
        add_result(
            status="PASS",
            rule_id="gb_energy_standard_transition",
            trigger="",
            title="现行能效/水效标准状态记录",
            reason=f"品类 {category} 按宣称标准 {effective_standard}（{effective_tier} 级）登记。",
        )

    # 4. SRRC Radio Type Approval
    raw_modules = product.get("wireless_modules", []) or []
    missing_srrc: List[Dict[str, Any]] = []
    default_srrc_capex = _cfg_float("srrc_default_capex_cny")
    default_srrc_weeks = _cfg_int("srrc_default_weeks")
    for mod in raw_modules:
        if isinstance(mod, str):
            m_type = mod.strip().lower()
            has_srrc = False
            cmiit_id = ""
        else:
            m_type = str(mod.get("type", "")).strip().lower()
            has_srrc = bool(mod.get("has_srrc", False))
            cmiit_id = str(mod.get("cmiit_id", "")).strip()
        if not m_type:
            continue
        meta = srrc_modules_cfg.get(
            m_type,
            {"capex_cny": default_srrc_capex, "weeks": default_srrc_weeks, "label": m_type},
        )
        if not has_srrc or not cmiit_id:
            missing_srrc.append(
                {
                    "type": m_type,
                    "label": meta.get("label", m_type),
                    "capex_cny": float(
                        remediation_overrides.get(
                            f"srrc_{m_type}_capex_cny", meta.get("capex_cny", default_srrc_capex)
                        )
                    ),
                    "weeks": int(
                        remediation_overrides.get(
                            f"srrc_{m_type}_weeks", meta.get("weeks", default_srrc_weeks)
                        )
                    ),
                }
            )

    if missing_srrc:
        labels = "、".join(m["label"] for m in missing_srrc)
        add_result(
            status="FAIL",
            rule_id="srrc_radio_type_approval",
            trigger="TR-R",
            title=f"缺失工信部 SRRC 型号核准 ({labels})",
            reason=(
                f"智能家电搭载 {labels} 不享微功率豁免，未取得有效 SRRC 型号核准证 (CMIIT ID) "
                "上市销售触碰《无线电管理条例》法定红线，属于一票否决项。"
            ),
            remediation_action="方案 A：向工信部认可检测机构补做整机/模组 SRRC 型号核准；方案 B：硬件降配砍除未核准射频模组。",
            lead_time_weeks=max(m["weeks"] for m in missing_srrc),
            capex_cny=sum(m["capex_cny"] for m in missing_srrc),
            details={"missing_modules": missing_srrc},
        )
    else:
        add_result(
            status="PASS",
            rule_id="srrc_radio_type_approval",
            trigger="",
            title="无线射频 SRRC 型号核准完备",
            reason="所有已声明无线/雷达模组均已核验具备有效 CMIIT ID（或无无线发射模块）。",
        )

    # 5. 2026 National Trade-In Subsidy & Provincial Whitelist Check
    eligible_cats = [str(c).lower() for c in subsidy_cfg.get("eligible_categories", [])]
    eligible_tiers = [int(t) for t in subsidy_cfg.get("eligible_energy_tiers", [1])]
    cat_eligible = category in eligible_cats
    tier_eligible = effective_tier in eligible_tiers
    subsidy_eligible = cat_eligible and tier_eligible
    subsidy_rate = float(subsidy_cfg.get("subsidy_rate", 0.15)) if subsidy_eligible else 0.0
    subsidy_cap = float(subsidy_cfg.get("subsidy_cap_cny", 1500.0)) if subsidy_eligible else 0.0

    assumes_subsidy = bool(product.get("assumes_national_subsidy", False))
    if assumes_subsidy and not subsidy_eligible:
        reasons = []
        if not cat_eligible:
            reasons.append(f"品类 {category} 不在 2026 年 6 类核心国补大家电目录内")
        if not tier_eligible:
            reasons.append(
                f"生效标准 {effective_standard} 下有效能效为 {effective_tier} 级，不满足 2026 国补仅限 1 级能效硬门槛"
            )
        add_result(
            status="FAIL",
            rule_id="national_subsidy_2026_eligibility",
            trigger="TR-R",
            title="丧失 2026 国补资格（商业假设与法定门槛冲突）",
            reason="；".join(reasons) + "。禁止继续按享受 15% 国补口径测算销量与到手价。",
            remediation_action="要么投入改型冲刺新国标 1 级能效，要么在经济模型中按 0 国补及降价折让重算 ROI。",
            details={
                "category_eligible": cat_eligible,
                "effective_energy_tier": effective_tier,
                "eligible_energy_tiers": eligible_tiers,
                "subsidy_2026_eligible": False,
            },
        )
    elif subsidy_eligible:
        add_result(
            status="PASS",
            rule_id="national_subsidy_2026_eligibility",
            trigger="",
            title="满足 2026 国补 6 类 + 新 1 级能效资格",
            reason=f"可按扣除优惠后最终售价享受 {subsidy_rate*100:.0f}% 补贴（单件上限 {subsidy_cap:.0f} 元）。",
            details={
                "subsidy_2026_eligible": True,
                "subsidy_rate": subsidy_rate,
                "subsidy_cap_cny": subsidy_cap,
            },
        )
    else:
        add_result(
            status="PASS",
            rule_id="national_subsidy_2026_eligibility",
            trigger="",
            title="未依赖 2026 国补资格",
            reason="产品不享有 2026 国补，且商业计划未假设国补。",
        )

    if assumes_subsidy:
        missing_wl = []
        if not bool(product.get("provincial_whitelist_ready", False)):
            missing_wl.append("省商务厅商户白名单未备案")
        if not bool(product.get("three_consistencies_invoice_ready", False)):
            missing_wl.append("三一致实名数电发票/SN核销接口未打通")
        if not bool(product.get("no_price_hike_pledge_signed", False)):
            missing_wl.append("未签署禁先涨后补及审计承诺书")
        if missing_wl:
            add_result(
                status="CONDITIONAL_WAIT",
                rule_id="provincial_whitelist_three_consistencies",
                trigger="TR-R",
                title="省级国补白名单与三一致核销前置未齐备",
                reason="缺失项：" + "；".join(missing_wl) + "。需财务与渠道法务 TR-R 签发后方可上线核销。",
                remediation_action="完成省级商务厅白名单公示、三一致开票与 SN 码回传联调，并签署价格承诺。",
                lead_time_weeks=_cfg_int("whitelist_weeks"),
                capex_cny=_cfg_float("whitelist_capex_cny"),
                details={"missing_whitelist_items": missing_wl},
            )
        else:
            add_result(
                status="PASS",
                rule_id="provincial_whitelist_three_consistencies",
                trigger="",
                title="省级白名单与三一致核销就绪",
                reason="白名单备案、三一致开票及禁先涨后补承诺均齐备。",
            )

    # 6. Delivery & Installation Service Coverage + Platform DSR Check
    city_cov = float(product.get("prefecture_city_coverage_pct", 100.0))
    county_cov = float(product.get("key_county_coverage_pct", 100.0))
    city_min = float(service_cfg.get("prefecture_city_coverage_min_pct", 100.0))
    county_min = float(service_cfg.get("key_county_coverage_min_pct", 85.0))

    if city_cov < city_min or county_cov < county_min:
        city_gap = max(0.0, city_min - city_cov)
        county_gap = max(0.0, county_min - county_cov)
        net_capex = float(
            remediation_overrides.get(
                "service_network_capex_cny",
                round(
                    (city_gap * _cfg_float("city_gap_capex_per_pct_cny"))
                    + (county_gap * _cfg_float("county_gap_capex_per_pct_cny")),
                    2,
                ),
            )
        )
        net_weeks = int(
            remediation_overrides.get(
                "service_network_weeks",
                _cfg_int("service_network_weeks_large_gap")
                if county_gap >= 15
                else _cfg_int("service_network_weeks_small_gap"),
            )
        )
        cov_status = "FAIL" if city_cov < city_min else "CONDITIONAL_WAIT"
        add_result(
            status=cov_status,
            rule_id="service_network_coverage_guard",
            trigger="TR-K",
            title="送装一体售后网点覆盖不足（触发平台体验分熔断高风险）",
            reason=(
                f"地级市覆盖 {city_cov:.1f}%（底线 {city_min:.0f}%），目标重点县城覆盖 {county_cov:.1f}% "
                f"（低于 >= {county_min:.0f}% 硬门槛，缺口 {county_gap:.1f} 个百分点），全国全渠道强推将引发履约延误与平台 DSR 熔断。"
            ),
            remediation_action="方案 A：签约第三方送装网点补齐县域覆盖至 >=85%；方案 B：收缩首发区域至覆盖率 >=90% 省份。",
            lead_time_weeks=net_weeks,
            capex_cny=net_capex,
            details={
                "prefecture_city_coverage_pct": city_cov,
                "key_county_coverage_pct": county_cov,
                "key_county_min_pct": county_min,
                "county_gap_pct_pts": round(county_gap, 2),
            },
        )
    else:
        add_result(
            status="PASS",
            rule_id="service_network_coverage_guard",
            trigger="",
            title="地市与重点县城送装覆盖达标",
            reason=f"地级市 {city_cov:.1f}% >= {city_min:.0f}%，重点县城 {county_cov:.1f}% >= {county_min:.0f}%。",
        )

    if "target_channel_dispute_rate" in product and product["target_channel_dispute_rate"] is not None:
        dispute_rate = float(product["target_channel_dispute_rate"])
        max_dispute = float(service_cfg.get("platform_30d_dispute_rate_max", 0.008))
        if dispute_rate > max_dispute:
            add_result(
                status="CONDITIONAL_WAIT",
                rule_id="platform_dsr_circuit_breaker",
                trigger="TR-K",
                title="平台 30 天纠纷退款率突破熔断警戒线",
                reason=f"当前纠纷率 {dispute_rate*100:.2f}% > 平台警戒线 {max_dispute*100:.2f}%。",
                remediation_action="整改物流包装与预约安装 SLA 后再提报新品大促。",
                lead_time_weeks=_cfg_int("platform_dsr_weeks"),
                capex_cny=_cfg_float("platform_dsr_capex_cny"),
            )

    # 7. Aggregate Verdict & Actionable Options
    if red_cards:
        overall_status = "FAIL"
    elif conditional_waits:
        overall_status = "CONDITIONAL_WAIT"
    else:
        overall_status = "PASS"

    blocking_items = red_cards + conditional_waits
    total_capex = round(sum(item["capex_cny"] for item in blocking_items), 2)
    critical_path_weeks = max((item["lead_time_weeks"] for item in blocking_items), default=0)
    unique_triggers = sorted(set(triggers))

    options: List[str] = []
    if overall_status != "PASS":
        options = [
            "Option A (延期改型吃满国补): 完成新版国标 1 级能效改型、补齐 SRRC 核准与县域送装补网，按重算 CAPEX 与周期延期首发。",
            "Option B (降配缩区止血): 砍除未过审射频/雷达模组避开 SRRC 周期，收缩至送装覆盖 >=90% 区域或走精装工程/非补细分渠道。",
            "Option C (Kill 止损): 若下游 unit_access_economics.py 重算后回收期破线或首年 ROI 为负，立即立项终止止损。",
        ]
    else:
        options = ["Go: 全部二元强制合规与履约硬规则通过，可进入单品经济性与渠道排期审批。"]

    return {
        "schema_version": "cama.hard_rules.v1.2",
        "product_id": product.get("product_id", "UNKNOWN"),
        "product_name": product.get("product_name", ""),
        "category": category,
        "evaluation_date": eval_date.isoformat(),
        "overall_status": overall_status,
        "non_compensatory_notice": "二元法规/国标/SRRC/覆盖硬规则禁止混入连续加权总分；FAIL 状态下即使 ROI 为正亦不可放行。",
        "red_cards": red_cards,
        "conditional_waits": conditional_waits,
        "passed_rules": passed_rules,
        "compliance_summary": {
            "red_card_count": len(red_cards),
            "conditional_wait_count": len(conditional_waits),
            "passed_count": len(passed_rules),
            "effective_energy_standard": effective_standard,
            "effective_energy_tier": effective_tier,
            "subsidy_2026_eligible": subsidy_eligible,
            "subsidy_rate": subsidy_rate,
            "subsidy_cap_cny": subsidy_cap,
            "total_mandatory_capex_cny": total_capex,
            "critical_path_lead_time_weeks": critical_path_weeks,
            "incremental_bom_for_tier1_cny": round(incremental_bom_for_tier1, 2),
            "tri_triggers_activated": unique_triggers,
            "recommended_decision_options": options,
        },
    }


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="中国家电国内市场准入 L0 二元硬规则前置裁决引擎 (Pure Python stdlib)"
    )
    parser.add_argument("--product", help="产品规格 JSON 文件路径")
    parser.add_argument("--eval-date", help="评估基准日期 YYYY-MM-DD（默认取产品 planned_launch_date）")
    parser.add_argument("--version-lock", help="可选外部版本锁 YAML/JSON 文件路径（如 pack.yaml）")
    parser.add_argument("--out", help="输出裁决结果 JSON 路径")
    parser.add_argument(
        "--strict",
        action="store_true",
        help="严格门禁模式：当 overall_status == FAIL 时返回 exit code 1",
    )
    parser.add_argument(
        "--demo-st4",
        action="store_true",
        help="运行内置 ST-4 经典压测用例（2026-07 500L 含 60GHz 雷达冰箱）",
    )
    args = parser.parse_args(argv)

    if args.demo_st4:
        product = dict(ST4_DEMO_PRODUCT)
    elif args.product:
        product = json.loads(Path(args.product).read_text(encoding="utf-8"))
    else:
        parser.error("请提供 --product <product.json> 或使用 --demo-st4。")

    version_lock = None
    if args.version_lock:
        version_lock = _load_structured(Path(args.version_lock))

    result = evaluate_product(product, eval_date_str=args.eval_date, version_lock=version_lock)
    payload = json.dumps(result, ensure_ascii=False, indent=2)

    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(payload + "\n", encoding="utf-8")

    print(payload)
    if args.strict and result["overall_status"] == "FAIL":
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
