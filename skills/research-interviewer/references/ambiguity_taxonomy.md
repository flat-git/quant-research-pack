# 六维定量研究歧义分类表与即答回写格式

本文件供 `research-interviewer` 在 **G0+G1 合并批卡** 中使用，帮助在建模前扫清最容易导致返工或口径漂移的 6 类歧义，并在收到答复后立即回写 `_control/study_spec.yaml`。

---

## 一、六维定量研究歧义分类表

按表自上而下排查；**仅对探针与领域配置无法自动判定、且会影响下游结论的维度发问**：

| 维度 | 需澄清的核心歧义 | 常见返工风险 | 对应 `study_spec.yaml` 键 |
| :--- | :--- | :--- | :--- |
| **1. 决策动作与错判代价** | 报告服务于什么具体决策（Go/No-Go、预算重配、危机响应、竞品跟踪）？假阳性（盲目投入）与假阴性（错失机会）哪个代价更高？ | 仅“分析数据”却无决策阈值，产出大量描述表但无法拍板 | `decision_question`、`decision_use`、`track / tier / urgency` |
| **2. 受众与汇报边界** | 目标读者是谁（董事会、产研评审组、外部客户或独立竞品观察附件）？哪些敏感议题不写入正文？ | 社媒或竞品观察报告若未在立项时明确“独立竞品观察附件”边界，常在终稿阶段被迫整节删改 | `audience`、交付形态与排除章节说明 |
| **3. 主体池与层级本体** | 观测主体名单如何锁定（Peer Group、组织层级分类、运营控制权 vs 股权比例并表、家电 SKU 马甲归并粒度）？ | 对标名单中途增删、并表口径混用或层级划分标准前后不一 | `entities` / `domain_packs/<domain>/pack.yaml` |
| **4. 时间窗口与外部版本锁** | 评估基准日、起止周期、首尾残月剔除还是单列、跨财年对齐方式（LTM vs CY），以及强制国标/国补政策/排放因子/会计准则锁哪一版？ | 跨政策切换日误用旧国标或旧国补口径；首尾残月直接算环比下跌 | `reference_version_lock`、时间窗说明 |
| **5. 分母口径、实付价与补采范围** | 占比/强度分母用全盘还是已知子集？零售价看吊牌价还是国补后实付价？哪些公开来源允许在白名单内自主补采？ | 把未披露项当 `0` 拉低均值；覆盖率不足却宣称全市场 CR4；每次补资料都打断审批 | `metrics`、`acquisition_scope` |
| **6. 混杂掩码、硬红线与止损线** | 哪些已知噪音须建显性掩码（大促/抽奖/代言/水军/退款冲销）？哪些是不可折中的二元法定红线？预设 `Kill Criteria` 是什么？ | 未剥离代言人或促销脉冲误判趋势；未事前设定止损线导致沉没成本失控 | `hard_rules`、`gates`、`kill_criteria` |

---

## 二、即答回写格式示范（简洁标准缩进 YAML）

收到用户确认后当回合立即回写 `_control/study_spec.yaml`（采用简洁标准缩进 YAML，不使用锚点/别名，兼容标准库 `yaml_lite.py` 解析器）：

```yaml
schema_version: "1.2"
study_id: "fridge_500l_2026q3"
title: "500L 智能冰箱 2026-07 上市准入评估"
domain: "china_appliance_market_access"
mode: "standard"
track: "A"
tier: "T2"
urgency: "normal"
decision_question: "判定 500L 智能冰箱 2026-07 全国上市 Go / Conditional-Go / No-Go"
audience: "家电事业部产研与渠道评审委员会"
decision_use: "决定是否按期上市、延期改型或收缩区域"
acquisition_scope:
  allowed_categories:
    - "primary_dataset"
    - "official_filing"
    - "regulatory_standard"
  allowed_domains:
    - "std.samr.gov.cn"
    - "cx.cnca.cn"
    - "www.ndrc.gov.cn"
  allowed_path_prefixes:
    - "00_raw/"
reference_version_lock:
  gb_refrigerator: "GB 12021.2-2025 (effective 2026-06-01, old_cert_revoke 2026-09-01)"
  gb_emc: "GB 4343.1-2024 (effective 2026-06-01)"
  gb_safety: "GB 4706.1-2024 (effective 2026-08-01)"
  subsidy_policy: "CN_2026_6CAT_L1_ONLY_15PCT_CAP1500"
metrics:
  - "unit_contribution_margin_cny"
  - "payback_months_with_subsidy"
hard_rules:
  - "ccc_mandatory_cert"
  - "gb_12021_2_2025_tier1"
  - "srrc_radar_cmiit"
  - "county_delivery_coverage_gte_85pct"
```

同时在 `_control/abandoned_and_decisions.md` 追加一行决策记录：
```markdown
- [2026-07-01T09:15:00Z] [G0+G1-Writeback] 锁定评估基准日 2026-07-01、2026 国补仅限 1 级口径及 GB 12021.2-2025 版本锁；评审组确认无证合规代价高于延期机会成本。
```
