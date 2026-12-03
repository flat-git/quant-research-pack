# 状态机、8 大声明式门禁与低 N / Track B 旁路细则

本文件是 `skills/quant-core/SKILL.md` 的 L3 深度规范，覆盖 S0–S5 状态转移、8 大声明式门禁原语、低 $N$ 统计开关与 Track B 旁路执行细则。

---

## 一、S0–S5 状态转移与出口门禁全表

| 阶段 | 入口条件 | 必做动作与脚本 | 强制出口门禁（不满足禁止推进） | 回退触发条件 |
| :--- | :--- | :--- | :--- | :--- |
| **S0 决策立项** | 收到研究命题 | 加载 `research-interviewer` 执行 **G0 `Decision-Grill`**；运行 `init_study.py` 锁定 `mode / track / tier / domain / urgency` | `_control/study_spec.yaml` 写明决策动作、受众边界、错判不对称代价、执行轨道与 `acquisition_scope` | 命题变更或受众边界重大调整 |
| **S1-A 探针定界** *(Track A)* | S0 完成 | 对 `00_raw/` 只读运行 `eda_probe_v2.py`；加载对应 `domain_packs/<domain>/pack.yaml` 写入 `reference_version_lock`；执行 **G1 `Scope Grill`** | 产出探针事实卡与 `N_eff`；6 维歧义已扫清；外部国标/政策/因子/准则版本全部锁死 | 新源超出 `acquisition_scope` 须重批 |
| **S1-B 假设基率** *(Track B)* | S0 定轨 `B` | 从商业计划/方案抽取 Top 5–8 承重假设；检索外部参考类基率（Reference Class Base Rate）；写入版本锁 | 形成结构化 `assumption_ledger` 初表，每条含“若失败将推翻决策”标记 | 发现隐藏历史明细时切 `hybrid` |
| **S2 可逆对齐** *(Track A)* | S1-A 完成 | 四层可逆清洗对齐、实体解析、Pareto Top ≤10 灰区裁决（**G2**）、运行 `conservation_bridge.py` | **防扇出 + 行数 + 总量/实付价三守恒桥 `exit 0`**，未解释差额严格为 `0`（容差内） | 守恒失败 `exit 1` 退回修正映射 |
| **S3-A Pilot 冻结** *(Track A)* | S2 全绿 | 写百行内 `pilot_*.py` 试跑候选方法；按 `N_eff` 自动定档；提交 **G3 `Kill-Gate Review`**；跑 `state_and_gates.py --action approve` | 输出《能支撑/有限支撑/淘汰方法表》；淘汰项记入 `abandoned_and_decisions.md`；非敷衍审批冻结 `spec_sha256` | 敷衍词审批被拦截 `exit 1`；全线方法淘汰则触发 T3 止损 |
| **S3-B 止损冻结** *(Track B)* | S1-B 完成 | 冻结 `assumption_ledger` 与预设量化 **`Kill Criteria`**；执行 `state_and_gates.py --action approve` | 决策者书面确认“若最小实验未达某阈值则立即 `Kill/Pivot`” | 拒绝设定止损线则记录风险豁免 |
| **S4-A 确定性深算** *(Track A)* | S3-A 冻结 | 先跑领域二元硬规则（如 `hard_rule_evaluator.py`）；再按档位跑模型/四口径/零模型/峰值 Top-5 钻取；规则分类跑 `stratified_audit_v2.py`；物化 `04_analysis/factsheet.json`；跑 `check_gates` | `factsheet.json` 含 `metrics + entity_registry + pk_index`；`check_gates` 无 blocker 失败；`check_stale` 通过 | 触发 T2 高置信度地雷（如隐含分母差 >5%）或硬规则红牌时停机上报 |
| **S4-B 逆向测算** *(Track B)* | S3-B 冻结 | 构建 Discovery-Driven 逆向利润表（从目标 ROI 反推必成转化率/单价/留存）、对比外部基率、设计 5%–10% 成本最小证伪实验、物化 `factsheet.json` | 严禁输出无历史支撑的伪精密单点 NPV；必须附带基率区间与实验里程碑表 | 逆向必成条件远超行业 P90 时触发 T3 反顺从警示 |
| **S5 盲检与交付** | S4 完成 | `executive-writer` 写 `report.tpl.md` → `compile_report.py` 编译 → 独立冷启动 Verifier 跑 `verify_factsheet_v2.py` → **G4 Pre-mortem CFF** → **G5 签发** | `audit_report.json` 新鲜 `passed == true`（`exit 0`）；`STALE == false`；人工签发写入 `abandoned_and_decisions.md` | 盲检发现任一孤立数字/主键缺失/实体冲突/伪人工宣称立即退回 Maker |

---

## 二、8 大声明式门禁原语（`state_and_gates.py --action check_gates`）

彻底取代硬编码具体文件名的旧门禁脚本，所有域包通过 YAML 声明式调用以下 8 个原语，任一 `blocker` 失败强制 `exit 1`：

| 序号 | 原语标识 | 机械校验内容与数学阈值 | 触发动作 |
| :---: | :--- | :--- | :--- |
| **1** | `schema_and_pk_guard` | 校验必填字段、主键唯一性、类型/枚举合法性与时间窗口范围 | 缺列或主键冲突直接 `exit 1` |
| **2** | `anti_fanout_and_conservation_bridge` | 核对 `reconciliation_bridge.json`（或 SQLite 对应表）已存在、非陈旧且三守恒全绿 | 缺桥或未通过 `exit 1` |
| **3** | `missing_semantics_guard` | 严查四元缺失枚举（`explicit_zero / missing_unreported / not_applicable / redacted`），拦截把 `not_found` 静默填 `0` 或拼入连续均值 | 发现静默填零 `exit 1` |
| **4** | `denominator_and_coverage_guard` | ① 覆盖不全禁称全盘 `CRn/HHI`；分母 $\le 0$ 禁算比率；<br>② **`cross_period_jump_guard`**：核心指标同比跃变 **$>3\times$** 机械阻断 CAGR，强要求边界重述；<br>③ **`implied_denominator_reconciler`**：由总量 $A$ 与强度 $I$ 反推隐含分母 $\hat{D}=A/I$，与主分母偏差 **$>5\%$** 时无视 AI 99% 置信度强制抛出 `TRIGGER_T2_REQUIRED` | 阻断或强停等人工 T2 裁决 |
| **5** | `weakest_evidence_cap` | 依 `S(5) > A(4) > B(3) > C(2) > D(1) > Z(0)` 计算 `weakest_grade`：① 弱于 `B` 禁标 `holds`（`C` 最高 `conditional`，`D/Z` 仅 `undetermined/not_holds`）；② 校验经营阶梯 `E0–E6` 最低证据门槛（`E0≥D, E1/E2≥C, E3≥B, E4/E5≥A, E6≥S`）；③ 强制三元分离（数量/成熟度/证据不混算伪总分） | 越级强断言 `exit 1` |
| **6** | `hard_rule_before_opt_guard` | 确认领域二元法定/合规硬规则（如 CCC/SRRC/新国标/2026 国补门槛/反漂绿 `anti_greenwashing_claim_guard`）已先于连续 ROI 或加权排序执行；存在 `FAIL` 红牌时禁直接输出“推荐上线” | 绕过硬规则或带红牌强推 `exit 1` |
| **7** | `sample_audit_and_pii_guard` | ① 校验规则分类是否跑过 `stratified_audit_v2.py` 并核对 `audit_mode`；② 正则扫描报告与导表中的中国大陆手机号、18 位身份证号、个人邮箱等 PII 泄漏 | PII 命中或伪人工审计 `exit 1` |
| **8** | `freshness_and_staleness_guard` | 重算输入原件、脚本、规则文件与 `reference_version_lock` 哈希；任一上游变动即自动把下游产物与旧 `audit_report.json` 标为 `STALE` | 存在 `STALE` 资产 `exit 1` |

---

## 三、低 N 统计硬开关（`low_n_guard`，代码级防伪精密）

`eda_probe_v2.py` 计算有效样本量 $N_{\text{eff}}$（独立观测主体数或独立完整周期数，取约束更严者）并写入 `state.json`，后续分析强制服从三档锁：

| 档位 | $N_{\text{eff}}$ 判定 | 允许方法 | 代码级强制禁用（防“低 N 装精密”） | 必加结论标定 |
| :--- | :--- | :--- | :--- | :--- |
| **Low-N (`M-Audit`)** | **$N_{\text{eff}} < 15$**（常见于竞品对标、战略财务、ESG 跨企审计） | `M-Audit` 跨准则/财年/并购口径桥 + 三表恒等配平 + 确定性双口径敏感性表 + 单元格溯源矩阵 | **禁用** `Split-Sample`、置换检验、Granger 因果、`DoWhy/EconML`、高维 SCA、显著性 $p$ 值推断 | `non_causal_descriptive` |
| **Mid-N（非参档）** | **$15 \le N_{\text{eff}} < 30$** | 非参数检验（Mann-Whitney / Wilcoxon / Spearman）、自助法（Bootstrap CI）、四口径稳健性对比 | **禁用** 渐近参数因果推断与高维多元回归 | `exploratory_non_parametric` |
| **Full Track A** | **$N_{\text{eff}} \ge 30$** | 解锁全部六大方法簇、零模型随机基线、系统多口径网格（`spec_curve.csv`）、L1/L2 因果反驳引擎 | 仍受偏度比 `>2.0` 禁普通 OLS、月度点 `<12` 禁季节分解/Granger 等 Pilot 门禁约束 | 依证据等级标定 |

---

## 四、Track B 显式旁路与 Hybrid 混用规范

面对零历史经营数据的新品孵化、H2/H3 前沿技术商业化或全新商业模式提案，严禁生造历史表格跑 Track A：
1. **显式定轨**：S0 通过 `init_study.py --track B`（或部分子问题有专利/外部行业数据、主问题无内部交易数据时选 `--track hybrid`）。
2. **Track B 核心四件套**：
   - **假设-知识台账（`assumption_ledger`）**：按“破坏力 × 不确定度”降序排列全部承重假设，区分 `已证事实 / 行业类比 / 未验假设`。
   - **Discovery-Driven 逆向利润表**：从决策要求的目标回报倒推所需渗透率、转化率、客单价、获客成本与留存率。
   - **外部参考类基率镜像**：拉取同行业/同阶段历史项目的成功率、爬坡周期与毛利 P25/P50/P75 区间，直击内部乐观偏差。
   - **最小证伪实验与预设 `Kill Criteria`**：设计耗资为总预算 **5%–10%**、周期 ≤4–8 周的验证实验，并事前冻结 `Kill / Pivot / Persevere` 量化触发线。

---

## 五、防敷衍审批、范围内补采与版本锁变更规则

- **防敷衍审批（`state_and_gates.py --action approve`）**：
  - 审批意见仅含 `继续 / 好的 / 是 / 可以 / 同意 / 确认 / ok / yes / y / continue / go / lgtm` 且无具体边界、口径取舍或风险确认内容时，脚本机械拒绝并 `exit 1`。
  - 合法审批将当前 `_control/study_spec.yaml` 的 SHA-256（`spec_sha256`）、审批原话与时间戳写入 `state.json` 并追加至 `_control/abandoned_and_decisions.md`。
- **范围内自由补采（`state_and_gates.py --action record_acquisition`）**：
  - 只要新采集数据/文件符合 `study_spec.yaml` 中预批的 `acquisition_scope` 白名单（来源类型、时间窗、主体池范围），登记后不破坏已冻结的 `spec_sha256`（仅触发增量哈希重算）；超出白名单则 `exit 1` 要求重走审批。
- **外部标准版本锁（`reference_version_lock`）**：
  - 强制锁定强制国标生效与换证截止日（如 2026–2027 家电强标切换断崖）、政策补贴窗口（2025 vs 2026 国补）、排放因子年份（IPCC AR6 / Climatiq）、会计准则与对标组快照；若评估基准日跨越切换日或上游版本改动，自动触发 `STALE` 并阻断沿用旧口径。
