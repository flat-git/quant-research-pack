# S0–S5 状态机、8 类声明式门禁与低样本 / Track B 规程

本文件是 `quant-core` 的状态转移与门禁参考（S0–S5 完整表格的单一事实源）。

---

## 一、S0–S5 状态转移与出口检查

| 阶段 | 入口条件 | 核心动作与脚本 | 出口门禁（未达标不推进） | 回退条件 |
| :--- | :--- | :--- | :--- | :--- |
| **S0–S1 准备、探针与合并澄清** | 收到研究命题与数据（或 Track B 提案） | ① 默认/草稿参数运行 `init_study.py`（或先只读探针）；② Track A 跑 `eda_probe_v2.py`（建议 `--stage-table`）并检查编码、坏行、残月、重复主键与 `N_eff`；Track B 抽取承重假设与参考基率；③ 加载 `research-interviewer` 用 **G0+G1 合并批卡（≤4 题）** 确认决策目标、受众、轨道/档位、口径与 `reference_version_lock` | `_control/study_spec.yaml` 无 `TBD`/占位符；`reference_version_lock` 与 `acquisition_scope` 明确 | 轨道或档位变更时更新 spec（或 `init_study.py --force`）；越界补采须重批 |
| **S2 可逆清洗与对齐** *(Track A)* | S1 完成 | 编写 `02_mappings/align_rules.json` → 跑 `align_apply.py` 输出对齐表与 `bridge_spec.json` → 必要时就灰区 Pareto Top ≤10 做 **G2** 批裁 → 跑 `conservation_bridge.py` | 防扇出 + 行数 + 精确 `Decimal` 金额三项守恒全部 `exit 0` | 残差超容差或主键扇出返回 `exit 1`，退回修正映射规则 |
| **S3 Pilot 筛选与方案冻结** | Track A 过 S2；Track B 过 S1-B | Track A：短脚本试跑候选方法并淘汰低信噪比项，按 `N_eff` 定统计档位；Track B：整理 `assumption_ledger` 与预设 `Kill Criteria`；**G3** 确认后跑 `state_and_gates.py --action approve --statement "<人类原话>"` | 输出《能支撑/有限支撑/淘汰》清单或止损线；`spec_sha256` 冻结（无敷衍词与占位符） | 审批含敷衍词或 `TBD` 返回 `exit 1`；全线方法淘汰触发 `TR-K` |
| **S4 双轨建模与门禁核查** | S3 冻结 | Track A：先跑领域二元硬规则（如 `hard_rule_evaluator.py`），再按 `N_eff` 档位执行统计/多口径/零模型计算，规则分类跑 `stratified_audit_v2.py`；Track B：逆向利润表 + 基率对比 + 5%–10% 最小实验；物化 `04_analysis/factsheet.json`；跑 `state_and_gates.py --action check_gates --gates-input <file>` | `factsheet.json` 齐全；已配置门禁均为 `passed`（注意未配置门禁报 `skipped`，不等价于通过）；`check_stale` 返回 `exit 0` | 命中 `TR-R`（如隐含分母偏差 >5% 或合规红牌）暂停上报人工裁决 |
| **S5 模板编译、冷启动复核与签发** | S4 通过 | `executive-writer` 编写 `report.tpl.md` → `compile_report.py` 编译 `report.md` 与离线 `report.html` → 独立复核跑 `verify_factsheet_v2.py --isolation-level <level>` → 仅在 `T3` 或命中 `TR-R` 时执行 **G4** 压力检视 → **G5** 签发（记入 `abandoned_and_decisions.md`，不重复调 `approve`） | 新鲜 `audit_report.json` 中 `passed == true`（`exit 0`）、`stale == false`；签发记录落盘 | 复核检出未登记数字、无效主键、实体冲突、伪人工声明或 `STALE`，退回对应责任人修复 |

---

## 二、8 类声明式门禁（与 `scripts/constants.py` 中 `ALL_GATE_NAMES` 严格一致）

调用 `python3 scripts/state_and_gates.py --workspace <dir> --action check_gates [--data <src>] [--gates-input <file>] [--only <names>] [--read-only]`。所有门禁仅对显式配置的输入项执行校验；未提供输入配置的门禁输出 `skipped`（若全部 8 项均未配置且未传 `--data`，将产生告警或返回非零退出码，防止“空跑假绿”）。

| 序号 | 门禁代码名（`--only` 可选值） | 核心检查内容 | 典型阻断与触发动作 |
| :---: | :--- | :--- | :--- |
| **1** | `schema_and_pk_guard` | 检查必填列 `required_columns` 与主键 `pk_columns` 唯一性、空值 | 缺列或主键重复返回 `exit 1` |
| **2** | `conservation_and_freshness_guard` | 核查 `reconciliation_bridge.json`（或 SQLite 守恒表）已通过，且上游输入、脚本、规则、版本锁、事实库与报告哈希均无 `STALE` 漂移 | 缺守恒记录或上游陈旧返回 `exit 1` |
| **3** | `missing_semantics_guard` | 校验四元缺失语义（`explicit_zero / missing_unreported / not_applicable / redacted`）与空值率上限 `max_null_rate`，拦截把 `not_found` 静默填 `0` | 静默填零或空值超限返回 `exit 1` |
| **4** | `denominator_and_coverage_guard` | ① 覆盖不足不称全市场 `CRn/HHI`，分母 $\le 0$ 禁算比率；<br>② **`cross_period_jump_guard`**：核心指标同比变动 `>3×` 阻断未重述 CAGR；<br>③ **`implied_denominator_reconciler`**：总量 $A$ 与强度 $I$ 反推隐含分母 $\hat{D}=A/I$，与主分母偏差 `>5%` 时即使模型置信度高也触发 **`TR-R`** 人工复核 | 阻断或标记 `TR-R` 暂停等人工签发 |
| **5** | `weakest_evidence_cap` | 按 `S(5) > A(4) > B(3) > C(2) > D(1) > Z(0)` 取 `weakest_grade`：① 弱于 `B` 不标 `holds`（`C` 最高 `conditional`，`D/Z` 仅 `undetermined/not_holds`）；② 核验经营验证阶梯 `E0–E6` 最低证据门槛（`E0≥D, E1/E2≥C, E3≥B, E4/E5≥A, E6≥S`） | 结论强度越界返回 `exit 1` |
| **6** | `hard_rule_before_opt_guard` | 检查二元法定/合规硬规则是否先于候选排序执行；存在一票否决 `FAIL` 候选仍被选入推荐时阻断 | 带合规红牌强推返回 `exit 1` |
| **7** | `sample_audit_and_pii_guard` | ① 检查分类抽检 `audit_mode` 与是否越界宣称人工复核；② 扫描文本/报告中的中国大陆手机号、18 位身份证号与个人邮箱等 PII | PII 命中或伪人工声明返回 `exit 1` |
| **8** | `low_n_guard` | 读取 `state.json`（或配置）中的 `n_eff` 与 `gates_input.json` 中声明的 `requested_methods`：当 $N_{\text{eff}} < 15$ 且声明了 `split_sample / dowhy / granger / high_dim_sca / permutation_test` 时拦截（**注**：此门禁依赖 Agent 在 `gates_input.json` 中如实声明所用方法） | 低样本误用重型方法返回 `exit 1` |

---

## 三、有效样本量 $N_{\text{eff}}$ 统计档位约定

`eda_probe_v2.py` 计算有效样本量 $N_{\text{eff}}$ 写入 `state.json`，建模阶段须按档位选方法并在 `gates_input.json` 中如实填写 `requested_methods`：

| 档位 | $N_{\text{eff}}$ 区间 | 适用方法 | 应避免的方法（在 `low_n_guard` 中校验） | 结论标签 |
| :--- | :--- | :--- | :--- | :--- |
| **Low-N (`M-Audit`)** | $N_{\text{eff}} < 15$ | 跨准则/财年/并购口径桥、三表恒等配平、确定性双口径敏感性表、单元格页码溯源 | 样本切分（`split_sample`）、置换检验、Granger 因果、`DoWhy/EconML`、高维多口径网格 | `non_causal_descriptive` |
| **Mid-N（非参档）** | $15 \le N_{\text{eff}} < 30$ | 非参数检验（Mann-Whitney / Wilcoxon / Spearman）、Bootstrap 区间、四口径稳健性对比 | 渐近参数因果推断与高维多元回归 | `exploratory_non_parametric` |
| **Full Track A** | $N_{\text{eff}} \ge 30$ | 六类定量方法簇、均匀随机零模型、多口径稳健性、可选 L1/L2 因果反驳 | 仍受偏度比 `>2.0` 不用普通 OLS、月度点 `<12` 不做季节分解等 Pilot 门禁限制 | 依 `weakest_grade` 标定 |

---

## 四、Track B 旁路与审批 / 版本锁协作边界

- **Track B（零历史前沿立项）**：跳过 S2 清洗与统计 Pilot，围绕四项产物展开：① 按“破坏力 × 不确定度”排序的 `assumption_ledger`；② 从目标回报反推必成转化/客单/留存的逆向利润表；③ 外部参考类历史基率区间（P25/P50/P75）；④ 耗资占总预算 5%–10%、周期 4–8 周的最小证伪实验与事前冻结 `Kill Criteria`。
- **防敷衍审批的诚实边界**：`state_and_gates.py --action approve --statement "<人类原话>"` 使用 `scripts/constants.py` 中的 `RUBBER_STAMP_PHRASES` 拦截空泛确认，并检查 `study_spec.yaml` 中是否仍残留 `TBD` 或 `YYYY-MM-DD` 等占位符。**该校验无法阻止 Agent 自行编造 `--statement`，因此依赖规程配合：必须原样转述人类给出的实质确认语句。**
- **范围内补采与版本锁**：符合 `acquisition_scope` 白名单的公开资料可通过 `--action record_acquisition` 登记而不破坏 `spec_sha256`；任何原始文件、对齐表、`bridge_spec.json`、`factsheet.json`、`report.md` 或 `reference_version_lock` 发生变更后，`check_stale` 均会识别漂移并标记 `STALE`。
