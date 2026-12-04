# 六类核心输入契约速查（IO Contracts）

本文件提供 6 类核心输入文件的最小可复制样例，供 Agent 在执行 S0–S5 时直接参照；完整字段说明与校验边界见 `docs/schemas.md`，完整可运行样本见 `examples/appliance_orders/`（仅源码仓库提供）。

---

## 1. `_control/study_spec.yaml`（S0/S1 规格与版本锁）
由 `init_study.py` 生成草稿；调用 `state_and_gates.py --action approve --statement "<人类原话>"` 前必须填清 `decision_question`、`audience`、`decision_use` 与 `reference_version_lock`（无 `TBD` 或 `YYYY-MM-DD` 占位符）：
```yaml
schema_version: "1.2"
study_id: "appliance_q1_2026"
title: "2026 Q1 冰箱渠道实付价与国补影响分析"
domain: "china_appliance_market_access"
mode: "compact"
track: "A"
tier: "T1"
urgency: "normal"
decision_question: "评估国补折让与退款冲销后的真实净营收与毛利表现"
audience: "事业部产研与渠道评审组"
decision_use: "决定 Q2 促销折让上限与型号投放节奏"
acquisition_scope:
  allowed_categories: ["primary_dataset", "official_filing", "regulatory_standard"]
  allowed_domains: ["www.ndrc.gov.cn", "std.samr.gov.cn"]
  allowed_path_prefixes: ["00_raw/"]
reference_version_lock:
  gb_refrigerator: "GB 12021.2-2025 (effective 2026-06-01)"
  subsidy_policy: "CN_2026_6CAT_L1_ONLY_15PCT_CAP1500"
```

---

## 2. `02_mappings/align_rules.json`（S2 `align_apply.py` 对齐规则）
按顺序执行显式剔除（`exclude_filters`）、退款/红冲掩码（`mask_reversals`）、主键去重（`dedup`）、实体归并（`crosswalk`）与券补扣减（`coupon_subsidy_cols`），自动输出对齐表与精确的 `bridge_spec.json`：
```json
{
  "bridge_id": "orders_q1_bridge",
  "pk": ["order_id"],
  "join_cardinality": "1:1",
  "value_col_raw": "gross_amount",
  "value_col_aligned": "net_paid_amount",
  "value_tolerance": "0.01",
  "exclude_filters": [
    {"column": "channel", "op": "==", "value": "internal_test"}
  ],
  "mask_reversals": {
    "enabled": true,
    "column": "gross_amount",
    "lt_zero": true,
    "status_col": "order_status",
    "status_values": ["refunded", "cancelled"]
  },
  "dedup": {"enabled": true, "keep": "first"},
  "crosswalk": [
    {
      "column": "raw_sku",
      "target_column": "canonical_sku",
      "mapping": {"RF500-JD": "RF500-BASE", "RF500-TM": "RF500-BASE"}
    }
  ],
  "coupon_subsidy_cols": ["coupon_discount", "gov_subsidy"]
}
```

---

## 3. `02_mappings/bridge_spec.json`（S2 `conservation_bridge.py` 守恒配置）
可由 `align_apply.py --out-bridge-spec` 自动生成，也可手工维护：
```json
{
  "bridge_id": "orders_q1_bridge",
  "join_cardinality": "1:1",
  "pk": ["order_id"],
  "value_col_raw": "gross_amount",
  "value_col_aligned": "net_paid_amount",
  "value_tolerance": "0.01",
  "row_adjustments": {
    "n_quarantined": 0,
    "n_dedup": 2,
    "n_masked": 3,
    "n_splits": 0
  },
  "value_adjustments": {
    "v_coupon_subsidy_rebate": "1200.00",
    "v_reversals_masked": "-899.00",
    "v_excluded": "0.00"
  }
}
```

---

## 4. `02_mappings/audit_rules.yaml`（S2/S4 `stratified_audit_v2.py` 正则规则）
支持完整 Python 正则与负向先行断言 `(?!...)`（绝不 `re.escape`）：
```yaml
categories:
  subsidy_policy:
    patterns:
      - "国补|以旧换新|一级能效"
    exclude_patterns:
      - "内部测试|作废"
  smart_feature:
    patterns:
      - "变频|零嵌|智能(?!测试)"
```

---

## 5. `04_analysis/gates_input.json`（S4 `state_and_gates.py --action check_gates` 输入）
仅已配置的门禁会执行校验，未配置的门禁报 `skipped`：
```json
{
  "required_columns": ["order_id", "order_date", "sku_canonical", "net_paid_amount"],
  "pk_columns": ["order_id"],
  "missing_check_columns": ["net_paid_amount", "sku_canonical"],
  "max_null_rate": 0.05,
  "coverage_checks": [
    {"metric": "sample_coverage", "coverage_ratio": 0.96, "min_coverage": 0.85, "claims_crn_or_hhi": false}
  ],
  "period_series": [
    {"metric": "net_sales", "period": "2026-01", "value": 100000},
    {"metric": "net_sales", "period": "2026-02", "value": 115000}
  ],
  "claims": [
    {"id": "C1", "evidence_grades": ["A", "B"], "operating_level": "E3", "conclusion_status": "holds"}
  ],
  "requested_methods": ["descriptive_bridge", "multi_scope_comparison"],
  "require_conservation_bridge": true
}
```

---

## 6. `04_analysis/factsheet.json`（S5 `compile_report.py` 与 `verify_factsheet_v2.py` 权威事实库）
```json
{
  "metrics": {
    "net_paid_total": {"value": 125000.0, "format": "cny_wan"},
    "refund_rate": {"value": 0.062, "format": "pct1"},
    "sample_n_eff": {"value": 42, "display": "42"}
  },
  "entity_registry": {
    "sku_a": {
      "name": "型号A（500L零嵌冰箱）",
      "aliases": ["型号A"],
      "attrs": {"role": "制冷产线", "grade": "新一级能效"},
      "exclusive_conflict_terms": ["厨电产线", "燃气灶"]
    }
  },
  "pk_patterns": ["\\bORD-\\d{4}\\b"],
  "pk_index": ["ORD-1001", "ORD-1002"],
  "authorized_constants": ["2026", "1", "2", "3", "4", "6"],
  "tables": {
    "exec_summary": {
      "columns": ["指标", "数值"],
      "rows": [["净实付总额", "12.50万元"], ["退款率", "6.2%"]]
    }
  },
  "charts": {
    "fig_channel": {
      "type": "bar",
      "title": "各渠道净实付额",
      "subtitle": "2026 Q1 剔除退款与测试单",
      "unit": "元",
      "labels": ["京东", "天猫", "线下"],
      "values": [58000, 42000, 25000],
      "highlight": ["京东"]
    }
  }
}
```
