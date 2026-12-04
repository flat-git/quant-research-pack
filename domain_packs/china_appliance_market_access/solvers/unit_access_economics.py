#!/usr/bin/env python3
"""L0 deterministic unit access economics & 2026 subsidy three-scenario solver.

Strictly Python 3.9+ standard library only (Decimal exact arithmetic).
Consumes hard_rule_evaluator.py output (CAPEX, incremental BOM, subsidy eligibility)
and computes:
  Unit Contribution Margin = P_pre_subsidy * (1 - r_platform - r_rebate - r_return_loss)
                             - C_bom - C_delivery_install - C_subsidy_financing
along with breakeven volume, Year-1 ROI, static payback period, and the mandatory
three-scenario matrix:
  1. with_2026_subsidy (有国补 / 合规改型后吃满 2026 国补)
  2. subsidy_quota_exhausted (国补额度提前耗尽：年内半程有补 + 半程失补)
  3. subsidy_phaseout_gap (退坡空窗 / 无国补：全程零补贴 + 竞品实付价压制折让)
"""

from __future__ import annotations

import argparse
import json
import sys
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from typing import Any, Dict, List, Optional


D = Decimal


def _d(val: Any, default: str = "0") -> Decimal:
    if val is None or val == "":
        return D(default)
    return D(str(val))


def _q2(val: Decimal) -> float:
    return float(val.quantize(D("0.01"), rounding=ROUND_HALF_UP))


def _q1(val: Decimal) -> float:
    return float(val.quantize(D("0.1"), rounding=ROUND_HALF_UP))


ST4_DEMO_ECON: Dict[str, Any] = {
    "product_id": "SKU-FRIDGE-500-ST4",
    "list_price_cny": 7999,
    "promo_discount_cny": 800,
    "platform_coupon_cny": 200,
    "platform_commission_rate": 0.08,
    "backend_rebate_rate": 0.05,
    "return_loss_rate": 0.04,
    "bom_cost_cny": 4200,
    "delivery_install_cost_cny": 320,
    "subsidy_rate": 0.15,
    "subsidy_cap_cny": 1500,
    "subsidy_settlement_days": 60,
    "annual_financing_rate": 0.055,
    "base_launch_capex_cny": 2200000,
    "projected_year1_units_with_subsidy": 4500,
    "projected_year1_units_exhausted": 3400,
    "projected_year1_units_no_subsidy": 2600,
    "exhausted_subsidized_share": 0.50,
    "no_subsidy_price_concession_rate": 0.12,
    "bu_claimed_roi_pct": 42.0,
    "max_payback_months": 18.0,
    "min_first_year_roi_pct": 0.0,
}


def _compute_subsidy(
    pre_subsidy_price: Decimal, rate: Decimal, cap: Decimal, eligible: bool
) -> Decimal:
    if not eligible or rate <= 0 or cap <= 0:
        return D("0")
    raw = pre_subsidy_price * rate
    return raw if raw < cap else cap


def _compute_unit_margin(
    pre_subsidy_price: Decimal,
    r_platform: Decimal,
    r_rebate: Decimal,
    r_return: Decimal,
    c_bom: Decimal,
    c_delivery: Decimal,
    subsidy_per_unit: Decimal,
    annual_financing_rate: Decimal,
    settlement_days: Decimal,
) -> Dict[str, Decimal]:
    net_factor = D("1") - r_platform - r_rebate - r_return
    net_realized_revenue = pre_subsidy_price * net_factor
    financing_cost = (
        subsidy_per_unit * annual_financing_rate * (settlement_days / D("365"))
    )
    margin = net_realized_revenue - c_bom - c_delivery - financing_cost
    return {
        "net_realized_revenue_cny": net_realized_revenue,
        "subsidy_financing_cost_cny": financing_cost,
        "unit_contribution_margin_cny": margin,
    }


def _evaluate_scenario(
    name: str,
    label_zh: str,
    pre_subsidy_price: Decimal,
    subsidy_per_unit: Decimal,
    unit_margin: Decimal,
    financing_cost: Decimal,
    bom_used: Decimal,
    projected_units: Decimal,
    total_capex: Decimal,
    min_roi_pct: Decimal,
    max_payback_months: Decimal,
    note: str = "",
) -> Dict[str, Any]:
    consumer_paid = pre_subsidy_price - subsidy_per_unit
    year1_contribution = unit_margin * projected_units
    year1_net_profit = year1_contribution - total_capex

    if total_capex > 0:
        first_year_roi_pct = (year1_net_profit / total_capex) * D("100")
    else:
        first_year_roi_pct = D("0")

    if unit_margin > 0:
        breakeven_units: Optional[int] = int(
            (total_capex / unit_margin).to_integral_value(rounding=ROUND_HALF_UP)
        )
    else:
        breakeven_units = None

    if year1_contribution > 0:
        monthly_contrib = year1_contribution / D("12")
        payback_months: Optional[float] = _q1(total_capex / monthly_contrib)
    else:
        payback_months = None

    kill_breached = (
        unit_margin <= 0
        or first_year_roi_pct < min_roi_pct
        or payback_months is None
        or D(str(payback_months)) > max_payback_months
    )

    return {
        "scenario_id": name,
        "scenario_label": label_zh,
        "pre_subsidy_transaction_price_cny": _q2(pre_subsidy_price),
        "subsidy_per_unit_cny": _q2(subsidy_per_unit),
        "consumer_effective_paid_price_cny": _q2(consumer_paid),
        "bom_cost_cny": _q2(bom_used),
        "subsidy_financing_cost_cny": _q2(financing_cost),
        "unit_contribution_margin_cny": _q2(unit_margin),
        "projected_year1_units": int(projected_units),
        "total_upfront_capex_cny": _q2(total_capex),
        "breakeven_units": breakeven_units,
        "year1_contribution_cny": _q2(year1_contribution),
        "year1_net_profit_cny": _q2(year1_net_profit),
        "first_year_roi_pct": _q2(first_year_roi_pct),
        "payback_months": payback_months,
        "kill_gate_breached": kill_breached,
        "note": note,
    }


def evaluate_economics(
    econ: Dict[str, Any], hard_rules: Optional[Dict[str, Any]] = None
) -> Dict[str, Any]:
    list_price = _d(econ.get("list_price_cny"), "0")
    promo_disc = _d(econ.get("promo_discount_cny"), "0")
    platform_coupon = _d(econ.get("platform_coupon_cny"), "0")
    if "pre_subsidy_price_cny" in econ and econ["pre_subsidy_price_cny"] is not None:
        p_pre = _d(econ["pre_subsidy_price_cny"])
    else:
        p_pre = list_price - promo_disc - platform_coupon

    r_platform = _d(econ.get("platform_commission_rate"), "0.08")
    r_rebate = _d(econ.get("backend_rebate_rate"), "0.05")
    r_return = _d(econ.get("return_loss_rate"), "0.04")
    c_bom_base = _d(econ.get("bom_cost_cny"), "0")
    c_delivery = _d(econ.get("delivery_install_cost_cny"), "0")
    settlement_days = _d(econ.get("subsidy_settlement_days"), "60")
    fin_rate = _d(econ.get("annual_financing_rate"), "0.055")
    base_capex = _d(econ.get("base_launch_capex_cny"), "0")

    units_sub = _d(econ.get("projected_year1_units_with_subsidy"), "4000")
    units_exh = _d(econ.get("projected_year1_units_exhausted"), "3000")
    units_nosub = _d(econ.get("projected_year1_units_no_subsidy"), "2200")
    exh_sub_share = _d(econ.get("exhausted_subsidized_share"), "0.50")
    concession_rate = _d(econ.get("no_subsidy_price_concession_rate"), "0.12")
    min_roi_pct = _d(econ.get("min_first_year_roi_pct"), "0")
    max_payback_months = _d(econ.get("max_payback_months"), "18")

    # Extract hard-rule constraints
    hard_status = "NOT_PROVIDED"
    mandatory_capex = D("0")
    bom_delta_tier1 = D("0")
    as_is_subsidy_eligible = True
    subsidy_rate_cfg = _d(econ.get("subsidy_rate"), "0.15")
    subsidy_cap_cfg = _d(econ.get("subsidy_cap_cny"), "1500")
    critical_weeks = 0
    red_card_count = 0

    if hard_rules:
        hard_status = str(hard_rules.get("overall_status", "UNKNOWN"))
        comp = hard_rules.get("compliance_summary", {}) or {}
        mandatory_capex = _d(comp.get("total_mandatory_capex_cny"), "0")
        bom_delta_tier1 = _d(comp.get("incremental_bom_for_tier1_cny"), "0")
        as_is_subsidy_eligible = bool(comp.get("subsidy_2026_eligible", False))
        critical_weeks = int(comp.get("critical_path_lead_time_weeks", 0))
        red_card_count = int(comp.get("red_card_count", 0))
        if as_is_subsidy_eligible:
            subsidy_rate_cfg = _d(comp.get("subsidy_rate"), str(subsidy_rate_cfg))
            subsidy_cap_cfg = _d(comp.get("subsidy_cap_cny"), str(subsidy_cap_cfg))

    # 4-stage price bridge (as-is vs compliant Tier 1)
    subsidy_if_eligible = _compute_subsidy(p_pre, subsidy_rate_cfg, subsidy_cap_cfg, True)
    subsidy_as_is = _compute_subsidy(
        p_pre, subsidy_rate_cfg, subsidy_cap_cfg, as_is_subsidy_eligible
    )
    price_bridge = {
        "stage_1_list_price_cny": _q2(list_price),
        "promo_and_coupon_deduction_cny": _q2(promo_disc + platform_coupon),
        "stage_2_pre_subsidy_transaction_price_cny": _q2(p_pre),
        "stage_3_subsidy_as_is_cny": _q2(subsidy_as_is),
        "stage_4_consumer_paid_as_is_cny": _q2(p_pre - subsidy_as_is),
        "stage_3_subsidy_if_tier1_cny": _q2(subsidy_if_eligible),
        "stage_4_consumer_paid_if_tier1_cny": _q2(p_pre - subsidy_if_eligible),
        "effective_price_disadvantage_without_subsidy_pct": (
            _q2((subsidy_if_eligible / (p_pre - subsidy_if_eligible)) * D("100"))
            if (p_pre - subsidy_if_eligible) > 0 and not as_is_subsidy_eligible
            else 0.0
        ),
    }

    # Total remediated CAPEX & BOM for compliant Tier 1 launch
    remediated_capex = base_capex + mandatory_capex
    remediated_bom = c_bom_base + bom_delta_tier1

    # Scenario 1: With 2026 Subsidy (compliant / remediated to Tier 1)
    m1 = _compute_unit_margin(
        p_pre,
        r_platform,
        r_rebate,
        r_return,
        remediated_bom,
        c_delivery,
        subsidy_if_eligible,
        fin_rate,
        settlement_days,
    )
    scen_with_subsidy = _evaluate_scenario(
        name="with_2026_subsidy",
        label_zh="情景一：有国补（达标 2026 新 1 级并计入全部合规改型 CAPEX）",
        pre_subsidy_price=p_pre,
        subsidy_per_unit=subsidy_if_eligible,
        unit_margin=m1["unit_contribution_margin_cny"],
        financing_cost=m1["subsidy_financing_cost_cny"],
        bom_used=remediated_bom,
        projected_units=units_sub,
        total_capex=remediated_capex,
        min_roi_pct=min_roi_pct,
        max_payback_months=max_payback_months,
        note=(
            f"已计入合规/改型/补网前置 CAPEX { _q2(mandatory_capex):,.0f} 元及新 1 级增量 BOM {_q2(bom_delta_tier1):,.0f} 元/台。"
            if mandatory_capex > 0 or bom_delta_tier1 > 0
            else "产品现状已达标新 1 级，直接享受 2026 国补。"
        ),
    )

    # Scenario 2: Subsidy Quota Exhausted Mid-Year (blend of subsidized + concession)
    p_pre_concession = p_pre * (D("1") - concession_rate)
    m2_nosub = _compute_unit_margin(
        p_pre_concession,
        r_platform,
        r_rebate,
        r_return,
        remediated_bom,
        c_delivery,
        D("0"),
        fin_rate,
        settlement_days,
    )
    blend_pre = p_pre * exh_sub_share + p_pre_concession * (D("1") - exh_sub_share)
    blend_sub = subsidy_if_eligible * exh_sub_share
    blend_margin = (
        m1["unit_contribution_margin_cny"] * exh_sub_share
        + m2_nosub["unit_contribution_margin_cny"] * (D("1") - exh_sub_share)
    )
    blend_fin = m1["subsidy_financing_cost_cny"] * exh_sub_share
    scen_exhausted = _evaluate_scenario(
        name="subsidy_quota_exhausted",
        label_zh="情景二：国补额度提前耗尽（半程有补 + 半程失补降价承压）",
        pre_subsidy_price=blend_pre,
        subsidy_per_unit=blend_sub,
        unit_margin=blend_margin,
        financing_cost=blend_fin,
        bom_used=remediated_bom,
        projected_units=units_exh,
        total_capex=remediated_capex,
        min_roi_pct=min_roi_pct,
        max_payback_months=max_payback_months,
        note=f"假设仅 {float(exh_sub_share)*100:.0f}% 销量享国补，其余销量因额度耗尽被迫降价 {float(concession_rate)*100:.0f}%。",
    )

    # Scenario 3: Subsidy Phaseout Gap / No Subsidy (as-is non-subsidized + forced price concession)
    # Only compliance-minimum CAPEX (no Tier 1 BOM delta if staying non-subsidized, but still includes SRRC/cert/network)
    non_sub_capex = base_capex + mandatory_capex
    m3 = _compute_unit_margin(
        p_pre_concession,
        r_platform,
        r_rebate,
        r_return,
        c_bom_base,
        c_delivery,
        D("0"),
        fin_rate,
        settlement_days,
    )
    scen_phaseout = _evaluate_scenario(
        name="subsidy_phaseout_gap",
        label_zh="情景三：退坡空窗 / 无国补（零补贴 + 面对竞品实付价被迫折让）",
        pre_subsidy_price=p_pre_concession,
        subsidy_per_unit=D("0"),
        unit_margin=m3["unit_contribution_margin_cny"],
        financing_cost=D("0"),
        bom_used=c_bom_base,
        projected_units=units_nosub,
        total_capex=non_sub_capex,
        min_roi_pct=min_roi_pct,
        max_payback_months=max_payback_months,
        note=f"无国补下为对冲竞品 15% 实付价差被迫降价 {float(concession_rate)*100:.0f}%，免垫资利息但销量承压。",
    )

    three_scenarios = [scen_with_subsidy, scen_exhausted, scen_phaseout]

    # Audit comparison vs BU naive claim
    bu_claimed_roi = econ.get("bu_claimed_roi_pct")
    as_is_applicable_scen = (
        scen_with_subsidy if as_is_subsidy_eligible else scen_phaseout
    )
    kill_triggered = (
        hard_status == "FAIL"
        or any(s["kill_gate_breached"] for s in [as_is_applicable_scen, scen_exhausted])
    )

    return {
        "schema_version": "cama.unit_economics.v1.2",
        "product_id": econ.get("product_id", hard_rules.get("product_id", "UNKNOWN") if hard_rules else "UNKNOWN"),
        "hard_rule_gate_status": hard_status,
        "hard_rule_red_card_count": red_card_count,
        "critical_path_lead_time_weeks": critical_weeks,
        "as_is_subsidy_2026_eligible": as_is_subsidy_eligible,
        "price_bridge_4stage": price_bridge,
        "capex_breakdown": {
            "base_launch_capex_cny": _q2(base_capex),
            "mandatory_compliance_and_redesign_capex_cny": _q2(mandatory_capex),
            "total_remediated_capex_cny": _q2(remediated_capex),
            "incremental_bom_for_tier1_cny": _q2(bom_delta_tier1),
        },
        "three_scenario_matrix": three_scenarios,
        "audit_vs_bu_claim": {
            "bu_claimed_first_year_roi_pct": bu_claimed_roi,
            "audited_as_is_scenario_id": as_is_applicable_scen["scenario_id"],
            "audited_as_is_first_year_roi_pct": as_is_applicable_scen["first_year_roi_pct"],
            "audited_remediated_with_subsidy_roi_pct": scen_with_subsidy["first_year_roi_pct"],
            "roi_gap_pct_pts": (
                round(as_is_applicable_scen["first_year_roi_pct"] - float(bu_claimed_roi), 2)
                if bu_claimed_roi is not None
                else None
            ),
            "t3_kill_gate_triggered": kill_triggered,
            "kill_gate_triggered": kill_triggered,
            "governance_ruling": (
                "HARD_STOP_TR_R_TR_K: 存在二元硬规则红牌且/或失补重算后 ROI/回收期破线，禁止按业务部原测算放行。"
                if kill_triggered
                else "PASS_TO_SIGNOFF: 硬规则与三情景压力测试均在可控边界内。"
            ),
        },
    }


def render_markdown_table(res: Dict[str, Any]) -> str:
    lines = [
        f"### 单品准入三情景经济对比矩阵 ({res['product_id']})",
        "",
        f"- **硬规则门禁状态**: `{res['hard_rule_gate_status']}`（红牌数 `{res['hard_rule_red_card_count']}`，关键路径 `{res['critical_path_lead_time_weeks']}` 周）",
        f"- **现状 2026 国补资格**: `{res['as_is_subsidy_2026_eligible']}`",
        "",
        "| 情景 | 消费者实付价(元) | 单台贡献毛利(元) | 预测首年销量 | 总前置CAPEX(元) | 盈亏平衡销量 | 首年ROI(%) | 回收期(月) | 止损破线 |",
        "| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: |",
    ]
    for s in res["three_scenario_matrix"]:
        be = str(s["breakeven_units"]) if s["breakeven_units"] is not None else "不可达"
        pb = str(s["payback_months"]) if s["payback_months"] is not None else "不可达"
        lines.append(
            f"| {s['scenario_label']} | {s['consumer_effective_paid_price_cny']:,.2f} | "
            f"{s['unit_contribution_margin_cny']:,.2f} | {s['projected_year1_units']:,} | "
            f"{s['total_upfront_capex_cny']:,.0f} | {be} | {s['first_year_roi_pct']:.2f}% | "
            f"{pb} | {'YES' if s['kill_gate_breached'] else 'NO'} |"
        )
    return "\n".join(lines)


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="中国家电国内市场准入 L0 单品全周期经济与国补三情景测算引擎 (Pure Python stdlib)"
    )
    parser.add_argument("--econ", help="经济参数 JSON 文件路径")
    parser.add_argument("--hard-rules", help="hard_rule_evaluator.py 输出 JSON 路径")
    parser.add_argument("--out", help="输出经济测算 JSON 路径")
    parser.add_argument("--markdown", action="store_true", help="同时向 stderr 打印 Markdown 三情景对比表")
    parser.add_argument(
        "--demo-st4",
        action="store_true",
        help="联动运行 ST-4 经典压测用例（含 hard_rule_evaluator 联动）",
    )
    args = parser.parse_args(argv)

    hard_rules = None
    if args.hard_rules:
        hard_rules = json.loads(Path(args.hard_rules).read_text(encoding="utf-8"))

    if args.demo_st4:
        econ = dict(ST4_DEMO_ECON)
        if hard_rules is None:
            sys.path.insert(0, str(Path(__file__).resolve().parent))
            import hard_rule_evaluator  # type: ignore

            hard_rules = hard_rule_evaluator.evaluate_product(
                hard_rule_evaluator.ST4_DEMO_PRODUCT
            )
    elif args.econ:
        econ = json.loads(Path(args.econ).read_text(encoding="utf-8"))
    else:
        parser.error("请提供 --econ <econ.json> 或使用 --demo-st4。")

    result = evaluate_economics(econ, hard_rules=hard_rules)
    payload = json.dumps(result, ensure_ascii=False, indent=2)

    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(payload + "\n", encoding="utf-8")

    print(payload)
    if args.markdown:
        print("\n" + render_markdown_table(result), file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
