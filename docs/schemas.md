# 六类核心输入文件 Schema 手册（`docs/schemas.md`）

本手册完整记录 `quant-research-pack` 全部 6 类结构化输入文件的字段语义、合法取值与最小可复制样例，与 `scripts/` 真实解析逻辑保持同步。完整可运行样本见 `examples/appliance_orders/run_demo.py`（仅源码仓库提供）。

> **YAML 解析约定**：内置纯标准库解析器 [yaml_lite.py](../scripts/yaml_lite.py) 支持标准缩进映射、列表、行内注释、单/双引号标量、数字与布尔值（空列表写 `[]`，空字典写 `{}`）；不支持 YAML 锚点（`&a`/`*a`）和自定义 tag。JSON 文件天然合法且无解析歧义。

---

## 1. `_control/study_spec.yaml`（立项规格、口径与外部版本锁）

由 `scripts/init_study.py` 生成草稿；在调用 `state_and_gates.py --action approve --statement "<人类原话>"` 前必须填清 `decision_question`、`audience`、`decision_use` 与 `reference_version_lock`（不得残留 `TBD` 或 `YYYY-MM-DD` 占位符）。

| 字段 | 类型 | 必填 | 说明 |
| :--- | :--- | :---: | :--- |
| `schema_version` | string | 是 | 当前为 `"1.2"` |
| `study_id` / `title` | string | 是 | 研究标识与可读标题 |
| `domain` | string | 是 | 域包目录名（如 `china_appliance_market_access`、`public_opinion` 等） |
| `mode` | enum | 是 | `standard` 或 `compact` |
| `track` / `tier` / `urgency` | enum | 是 | `A\|B\|hybrid`；`T1\|T2\|T3`；`normal\|crisis` |
| `decision_question` / `audience` / `decision_use` | string | 审批前必填 | 具体决策问题、目标读者与决策用途（审批时禁止残留 `TBD`） |
| `acquisition_scope` | object | 是 | 范围内补采白名单：`allowed_categories`、`allowed_domains`（**空列表 `[]` 表示默认不限制域名；如需限制补采域名必须显式填入白名单**）、`allowed_path_prefixes` |
| `reference_version_lock` | object | 审批前必填 | 锁定的外部标准、政策期次、排放因子或对标组快照（变化触发 `STALE`） |
| `metrics` / `hard_rules` | list | 推荐 | 认证指标名清单与二元硬规则清单 |
| `gates` | object | 可选 | 默认门禁阈值（`cross_period_jump_threshold`、`implied_denominator_tolerance`、`min_coverage`） |

### 最小可复制样例
```yaml
schema_version: "1.2"
study_id: "appliance_orders_demo"
title: "2026 Q1 家电渠道订单净实付额与国补折让诊断"
domain: "china_appliance_market_access"
mode: "compact"
track: "A"
tier: "T1"
urgency: "normal"
fast_track: true
decision_question: "评估 2026 Q1 剔除测试单、重复单与退款冲销后的各渠道真实净实付营收与国补占比"
audience: "家电事业部渠道与财务评审组"
decision_use: "核定 2026 Q2 渠道促销折让上限与主推机型配额"
acquisition_scope:
  allowed_categories:
    - "primary_dataset"
    - "official_filing"
    - "regulatory_standard"
  allowed_domains:
    - "www.ndrc.gov.cn"
    - "std.samr.gov.cn"
  allowed_path_prefixes:
    - "00_raw/"
reference_version_lock:
  gb_refrigerator: "GB 12021.2-2025 (effective 2026-06-01)"
  subsidy_policy: "CN_2026_6CAT_L1_ONLY_15PCT_CAP1500"
metrics:
  - "net_paid_total"
  - "gov_subsidy_total"
  - "refund_rate"
hard_rules:
  - "ccc_and_gb_12021_2_2025"
gates:
  cross_period_jump_threshold: 3.0
  implied_denominator_tolerance: 0.05
  min_coverage: 0.85
  require_explicit_missing_semantics: true
```

---

## 2. `02_mappings/align_rules.json`（S2 `align_apply.py` 外置对齐规则）

`scripts/align_apply.py` 严格按 **① 显式剔除 → ② 退款/红冲掩码 → ③ 主键去重 → ④ 实体 Crosswalk 归并 → ⑤ 券/补/返利扣减** 五步确定性执行，输出对齐表并自动生成无残差的 `bridge_spec.json`。

| 字段 | 类型 | 必填 | 说明 |
| :--- | :--- | :---: | :--- |
| `bridge_id` | string | 推荐 | 守恒桥标识（默认取规则文件名） |
| `pk`（或 `pk_columns`） | list/str | 去重时必填 | 主键列名（复合主键用列表或逗号分隔） |
| `join_cardinality` | enum | 推荐 | `"1:1"` 或 `"N:1"`（默认 `"1:1"`） |
| `value_col_raw`（或 `value_col`） | string | 可选 | 原始金额/总量列名 |
| `value_col_aligned` | string | 可选 | 对齐后净金额列名（若配置了券补扣减则自动写入 `gross - deductions`） |
| `value_tolerance` | str/num | 可选 | 金额守恒容差，范围 `[0, 1e6]`，默认 `"0.01"` |
| `exclude_filters`（或 `exclusions`） | list | 可选 | 显式剔除条件列表，每项含 `column`、`op`（`== / != / in / not_in / contains / regex / < / <= / > / >=`）、`value` 或 `values`；剔除行计入 `n_masked`，金额计入 `v_excluded` |
| `mask_reversals` | bool/object | 可选 | 退款/红冲掩码：`enabled`、`column`、`lt_zero`（默认 `true`）、`status_col`、`status_values`；掩码行计入 `n_masked`，金额计入 `v_reversals_masked` |
| `dedup` | bool/object | 可选 | 主键去重：`enabled`、`keys`（默认继承 `pk`）、`keep`（`"first"` 或 `"last"`）；丢弃重复行计入 `n_dedup`，金额计入 `v_excluded` |
| `crosswalk` | object/list | 可选 | 实体规范化映射：`column`、`target_column`（默认同原列）、内联 `mapping` 字典或外部 `file`（配 `source_col`、`target_col`） |
| `coupon_subsidy_cols` | list | 可选 | 扣减列名列表（亦支持单列 `coupon_col`/`rebate_col`/`subsidy_col`），扣减额自动汇总入 `v_coupon_subsidy_rebate` |
| `value_adjustments` | object | 可选 | 额外常量调整项（仅接受 `constants.BRIDGE_CANONICAL_VALUE_ADJUSTMENTS` 白名单键） |

### 最小可复制样例
```json
{
  "bridge_id": "appliance_orders_q1",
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
  "dedup": {
    "enabled": true,
    "keep": "first"
  },
  "crosswalk": [
    {
      "column": "raw_sku",
      "target_column": "canonical_sku",
      "mapping": {
        "RF500-JD": "RF500-L1",
        "RF500-TM": "RF500-L1",
        "WM10-JD": "WM10-L1",
        "WM10-DY": "WM10-L1"
      }
    }
  ],
  "coupon_subsidy_cols": ["coupon_discount", "gov_subsidy"]
}
```

---

## 3. `02_mappings/bridge_spec.json`（S2 `conservation_bridge.py` 守恒配置）

通常由 `align_apply.py --out-bridge-spec` 自动产出，也可独立编写供 `conservation_bridge.py --spec` 读取。

| 字段 | 类型 | 必填 | 说明 |
| :--- | :--- | :---: | :--- |
| `bridge_id` | string | 推荐 | 守恒桥标识 |
| `join_cardinality` | enum | 是 | `"1:1"` 或 `"N:1"`（防扇出断言） |
| `pk`（或 `raw_pk` / `aligned_pk`） | list/str | 推荐 | 主键列；可选 `expect_unique_aligned_pk`（默认 `true`）、`dim_source` / `dim_pk` |
| `row_adjustments` | object | 可选 | 行数桥接项：`n_quarantined`、`n_dedup`、`n_masked`、`n_splits`（亦支持顶层同名键） |
| `value_col_raw` / `value_col_aligned` | string | 金额校验时必填 | 原始侧与对齐侧数值列（同名可简写 `value_col`） |
| `value_tolerance` | str/num | 可选 | 允许残差上限，必须满足 `0 <= tol <= 1000000`（默认 `"0.01"`） |
| `allow_blank_as_zero` | bool | 可选 | 默认 `false`（空值报错，不静默按 0 算） |
| `value_adjustments` | object | 可选 | 仅允许 `constants.py` 白名单键：`delta_fx_unit_deflator`、`delta_fx`、`delta_unit_deflator`、`delta_commodity_pass_through`、`v_coupon_subsidy_rebate`、`v_volume_rebate_accrual`、`v_reversals_masked`、`v_excluded`（非白名单自定义科目直接报错） |

### 最小可复制样例
```json
{
  "bridge_id": "appliance_orders_q1",
  "join_cardinality": "1:1",
  "pk": ["order_id"],
  "row_adjustments": {
    "n_quarantined": 0,
    "n_dedup": 2,
    "n_masked": 5,
    "n_splits": 0
  },
  "value_col_raw": "gross_amount",
  "value_col_aligned": "net_paid_amount",
  "value_tolerance": "0.01",
  "value_adjustments": {
    "v_coupon_subsidy_rebate": "18450.00",
    "v_reversals_masked": "-11997.00",
    "v_excluded": "8998.00"
  }
}
```

---

## 4. `02_mappings/audit_rules.yaml`（S2/S4 `stratified_audit_v2.py` 规则抽检配置）

支持 YAML 或 JSON；底层采用完整 Python 正则（支持负向先行断言 `(?!...)`），不做 `re.escape` 破坏。

| 字段 | 类型 | 必填 | 说明 |
| :--- | :--- | :---: | :--- |
| `categories`（或 `themes` / `rules`） | object/list | 是 | 分类规则集合；键为分类名 |
| `categories.<cat>.patterns` | list[str] | 是 | 命中正则列表（任一匹配即命中阳性）；也兼容 `regexes`、`keywords`、`include`、`pattern` |
| `categories.<cat>.exclude_patterns` | list[str] | 可选 | 排除正则列表（任一命中则取消该类阳性判定）；也兼容 `exclude` |

### 最小可复制样例
```yaml
categories:
  gov_subsidy_order:
    patterns:
      - "以旧换新|国补(?!作废)|一级能效补贴"
    exclude_patterns:
      - "内部测试|测试单"
  smart_premium:
    patterns:
      - "零嵌|变频|洗烘一体|智能(?!测试)"
    exclude_patterns:
      - "配件|延保"
```

---

## 5. `04_analysis/gates_input.json`（S4 `state_and_gates.py --action check_gates` 门禁输入）

对应 `scripts/constants.py` 中 8 类声明式门禁（`ALL_GATE_NAMES`）。**仅显式配置了输入项的门禁会执行校验并输出 `passed`/`failed`，未配置的门禁输出 `skipped`（不会假绿）**。

| 所属门禁 | 输入字段 | 说明 |
| :--- | :--- | :--- |
| `schema_and_pk_guard` | `required_columns`、`pk_columns` | 配合 `--data` 校验必填列与主键唯一性/非空 |
| `missing_semantics_guard` | `missing_check_columns`、`max_null_rate`、`missing_checks` | `missing_checks` 每项含 `field`、`not_found_filled_as_zero`、`observed_null_rate`、`max_null_rate` |
| `denominator_and_coverage_guard` | `coverage_checks`、`ratio_checks`、`period_series`、`intensity_checks`、`cross_period_jump_threshold`、`implied_denominator_tolerance` | ① `coverage_checks`：`metric`、`coverage_ratio`、`min_coverage`、`claims_crn_or_hhi`；<br>② `ratio_checks`：`metric`、`denominator`（$\le 0$ 拦截）；<br>③ `period_series`：`metric`、`period`、`value`、`attempts_cagr`、`boundary_change_documented`、`dual_restated_series`（同比 `>3×` 阻断未重述 CAGR）；<br>④ `intensity_checks`：`metric`、`total_value`（或 `total`）、`intensity`、`reported_denominator`、`dual_denominator_reconciled`（反推分母偏差 `>5%` 触发 `TR-R`） |
| `weakest_evidence_cap` | `claims` | 每项含 `id`、`evidence_grades`（`S/A/B/C/D/Z` 列表）、`operating_level`（`E0–E6` 可选）、`conclusion_status`（`holds/conditional/not_holds/undetermined`） |
| `hard_rule_before_opt_guard` | `hard_rules`、`candidates`、`selected_candidates`（或 `ranked_or_selected_candidates`）、`fail_on_veto`、`bom_edges` | `hard_rules` 每项含 `id`、`field`/`op`/`threshold`（或 `all_conditions` + `forbidden`）；`candidates` 含候选 `id` 及属性，核查被一票否决的候选是否被选入推荐清单 |
| `sample_audit_and_pii_guard` | `claims_human_audit`、`scan_report_pii`、`texts` | 校验 `audit_mode` 防冒充及文本/报告 PII（手机号/身份证/邮箱）扫描 |
| `low_n_guard` | `requested_methods`（或 `methods`）、`n_eff`（可选，默认读 `state.json`） | 当 $N_{\text{eff}} < 15$ 或 $15\text{–}29$ 时，核查声明的方法是否落入 `constants.py` 禁限清单 |
| `conservation_and_freshness_guard` | `require_conservation_bridge`（bool） | 核查 `conservation_bridge` 已通过且上游/产物无 `STALE` 漂移 |

### 最小可复制样例
```json
{
  "required_columns": ["order_id", "order_date", "channel", "canonical_sku", "net_paid_amount"],
  "pk_columns": ["order_id"],
  "missing_check_columns": ["order_id", "canonical_sku", "net_paid_amount"],
  "max_null_rate": 0.05,
  "missing_checks": [
    {"field": "gov_subsidy", "not_found_filled_as_zero": false, "observed_null_rate": 0.0, "max_null_rate": 0.05}
  ],
  "coverage_checks": [
    {"metric": "q1_clean_order_coverage", "coverage_ratio": 0.96, "min_coverage": 0.85, "claims_crn_or_hhi": false}
  ],
  "ratio_checks": [
    {"metric": "refund_rate", "denominator": 45}
  ],
  "period_series": [
    {"metric": "monthly_net_paid", "period": "2026-01", "value": 46520},
    {"metric": "monthly_net_paid", "period": "2026-02", "value": 51280},
    {"metric": "monthly_net_paid", "period": "2026-03", "value": 54900}
  ],
  "claims": [
    {
      "id": "CLM-01",
      "evidence_grades": ["A", "B"],
      "operating_level": "E3",
      "conclusion_status": "holds"
    }
  ],
  "hard_rules": [
    {"id": "HR-CCC", "field": "ccc_certified", "op": "==", "threshold": true},
    {"id": "HR-TIER1", "field": "energy_tier", "op": "<=", "threshold": 1}
  ],
  "candidates": [
    {"id": "RF500-L1", "ccc_certified": true, "energy_tier": 1}
  ],
  "selected_candidates": ["RF500-L1"],
  "claims_human_audit": false,
  "scan_report_pii": true,
  "requested_methods": ["conservation_bridge", "multi_scope_descriptive"],
  "require_conservation_bridge": true
}
```

---

## 6. `04_analysis/factsheet.json`（S5 权威事实库、实体与图表定义）

由 `scripts/compile_report.py` 编译注入模板，并由 `scripts/verify_factsheet_v2.py` 作为唯一核验基准。

| 顶层键 | 类型 | 必填 | 说明 |
| :--- | :--- | :---: | :--- |
| `metrics` | object | 是 | 键为指标 ID（对应 `{{ metric.<id> }}`）；值可为标量或对象 `{"value": ..., "format": "int\|f1\|f2\|pct0\|pct1\|pct2\|sign_pct1\|cny\|cny_int\|cny_wan\|usd", "scale": "pct", "display": "覆写展示文本"}` |
| `tables` | object | 可选 | 键为表 ID（对应 `{{ table.<id> }}`）；值支持内联 `{"columns": [...], "rows": [[...]]}` 或外部源 `{"source": "04_analysis/tables/x.csv" \| "sqlite://tbl", "columns": [...], "max_rows": 200}` |
| `entity_registry` | object | 推荐 | 键为实体 ID（对应 `{{ ent.<id>.<attr> }}`）；值含 `name`、`aliases`（可选）、`attrs`（含 `role`/`segment` 等规范属性，也可顶层平铺）、`allowed_attrs`（可选）、`exclusive_conflict_terms`（互斥冲突词列表，在正文实体名 ±20 字窗口内触发 `ENTITY_ATTR_CONFLICT`） |
| `charts` | object | 可选 | 键为图表 ID（对应 `{{ chart.<id> }}`）；支持纯标准库内联 SVG：`type`（`bar \| hbar \| line \| bridge`）、`title`、`subtitle`、`unit`、`labels`、`values`（或 `bridge` 用的 `steps: [{"label", "value", "kind": "total\|delta"}]`）、`highlight`、`reference_line`、`reference_label` |
| `pk_patterns` / `pk_index` | list[str] | 可选 | `pk_patterns` 为提取正文记录 ID 的正则列表；命中的每个 ID 必须存在于 `pk_index` 集合中 |
| `authorized_constants` | list[str] | 可选 | 显式放行的正文合法常数（如年份、月份、政策档位编号），避免被 `verify_factsheet_v2.py` 误报为未登记自由数字（注：中文大写或汉字数字如“叁点伍亿”不在自动数字审计扫描范围内） |

### 最小可复制样例
```json
{
  "metrics": {
    "net_paid_total": {"value": 152700.0, "format": "cny_wan"},
    "gov_subsidy_total": {"value": 24800.0, "format": "cny_int"},
    "refund_rate": {"value": 0.068, "format": "pct1"},
    "sample_n_eff": {"value": 41, "display": "41"},
    "weakest_evidence_grade": {"value": "B", "display": "B"}
  },
  "entity_registry": {
    "sku_rf500": {
      "name": "RF500-L1 零嵌冰箱",
      "aliases": ["RF500-L1"],
      "attrs": {"role": "制冷产线主推机型", "segment": "新一级能效"},
      "exclusive_conflict_terms": ["洗衣机产线", "旧三级能效"]
    }
  },
  "pk_patterns": ["\\bORD-\\d{4}\\b"],
  "pk_index": ["ORD-1001", "ORD-1002"],
  "authorized_constants": ["2026", "1", "2", "3", "4", "6", "15"],
  "tables": {
    "exec_summary": {
      "columns": ["指标", "数值", "口径说明"],
      "rows": [
        ["净实付总额", "15.27万元", "剔除测试单、重复单与退款冲销"],
        ["国补折让合计", "¥24,800", "2026 仅限一级能效口径"],
        ["退款占比", "6.8%", "退款笔数 / 去重有效订单数"]
      ]
    }
  },
  "charts": {
    "fig_channel_net": {
      "type": "bar",
      "title": "各渠道净实付额对比",
      "subtitle": "2026 Q1 剔除测试单与退款冲销",
      "unit": "元",
      "labels": ["京东自营", "天猫旗舰", "线下专卖"],
      "values": [68500, 52400, 31800],
      "highlight": ["京东自营"]
    }
  }
}
```
