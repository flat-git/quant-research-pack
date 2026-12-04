# 架构设计与方法说明

本文档说明 `quant-research-pack` 的设计背景、核心机制、目录与状态机约定、领域配置方式、多宿主适配方案，以及当前版本（v1.2）的实现边界与已知局限。

本项目定位为一套**无定制前端、仅依赖 Python 3.9+ 标准库**的定量研究工作流与人机协作脚手架，目标是让同一套研究规程、控制文件和校验脚本能够直接复制到不同的通用 Agent 运行环境（如豆包工作/扣子空间、Claude Code CLI、腾讯 WorkBuddy / CodeBuddy Code、OpenAI Codex CLI 等）中复用。完整输入格式见 [docs/schemas.md](schemas.md)，端到端可运行样例见 [examples/appliance_orders/run_demo.py](../examples/appliance_orders/run_demo.py)。

---

## 1. 背景与待解决的问题

在实际推进 AI 辅助定量研究的过程中，我们观察到三类反复出现的工程与方法问题，这也是本仓库拆解和重构的直接动因。

### 1.1 定制工作台与研究流程耦合过重

如果将定量研究封装为独立的 Web 前端、后端服务、专用状态数据库和大量强校验 API 模型，会带来两类问题：
- **维护成本高、难以迁移**：前端主要承担状态展示、表单审批和原件预览，但会把工作流绑定在特定后端、文件上传大小限制以及单一 Agent 客户端上；
- **实际工作流绕开平台**：复杂分析任务往往更依赖通用 Agent 的对话、代码执行与本地文件读写能力，导致定制应用与实际脚本逐渐分叉。

因此，本项目放弃独立 Web 工作台，改为用**纯文件系统控制面 + 确定性 Python 校验脚本 + 离线 HTML 报告**承载相同的状态管理、审批记录和审计需求。

### 1.2 从社媒矩阵实战案例中提炼的可复用做法

在早期一项高管社媒矩阵研究（34 个观测主体、5,003 条跨期原始记录，全程未依赖定制 UI）中，真正决定分析质量的做法集中在五个方面：
1. **先做只读数据探针，再定口径**：先用脚本统计字段分布、时间覆盖、缺失与偏度，再和业务方确认分析口径；
2. **先做小样本试跑（Pilot），主动淘汰低信噪比方法**：例如在试跑后放弃噪声过高的裸分词共现和受曝光时长干扰的互动量回归，并把淘汰理由记录下来；
3. **显式标记混杂项而非静默删除**：保留原始记录，通过掩码列区分平衡面板（26/34 个体）和活动脉冲（119 个集中话题），并输出多口径对照与负向样本；
4. **对异常峰值回查原始记录，指标不支持时及时降级结论**：在复查峰值时剔除代言人与大促活动干扰；当社区划分模块度 $Q=0.07$ 偏低时，放弃“多圈层协同”假设，改回有数据支撑的中心辐射解释；
5. **底表进附录，正文只讲结论与边界**：将过程表和方法细节放进底稿与附录，正文聚焦管理决策问题。

同时，该案例也暴露出几个容易停留在口头、尚未固化为流程的人工判断环节：角色与业务层级划分、异常峰值原文核查、统计指标冲突时的结论降级、跨来源交叉核验，以及在立项初期就明确受众范围和汇报边界。

### 1.3 旧版事后数字对账脚本的四类缺陷

在复查早期“数字袋事后匹配”式校验脚本时，我们在对照测试中发现了四个导致校验失效的具体问题：
1. **候选数字池膨胀引发假通过**：将十余张结果表的原始值、合计值、均值及不同舍入格式合并进单一匹配池后，候选池膨胀至 32 万–47 万个变体，测试中 `13–1,000` 区间整数与 `0.0%–100.0%` 百分比（±0.1 容差）几乎全部偶然命中，使校验失去过滤作用；
2. **正文表格自白名单**：脚本先将报告正文里的 Markdown 表格数字加入合法池，再拿正文比对合法池，形成循环验证；
3. **跳过反引号内联代码**：扫描前剥离反引号文本，导致写在代码样式中的错误数字（如 `` `99.9%` ``）被放过；
4. **失败仍返回 `exit 0`**：即使发现未匹配数字，脚本退出码仍为 `0`，无法在 Hooks 或 CI 中阻断交付。

此外，早期脚本还存在三类局限：分类抽检脚本用 `re.escape` 破坏了正则规则且缺少阴性样本召回率检查；纯数字核对无法发现“将某业务线高管误写成另一业务线”这类实体属性错误；脚本硬依赖第三方包或特定操作系统字体路径，迁移到受限 Linux 云沙箱时容易报错。

---

## 2. 外部实践参考与运行环境约束

### 2.1 吸收的外部方法与工程实践

本仓库结合以下五个方向的公开工程与方法实践做了裁剪整合：

| 方向 | 主要参考 | 本仓库采纳的做法 | 裁剪与取舍 |
| :--- | :--- | :--- | :--- |
| **Agent 技能与长程任务** | `agentskills.io`、`AGENTS.md`、Anthropic *Multi-Agent Research* / *Long-Running Harnesses*、`obra/superpowers`、Databricks Genie、Hex | ① 三层渐进加载（元数据 → `SKILL.md` → `references/`）；<br>② 用结构化 JSON 管理状态与检查项；<br>③ 认证指标口径优先于模型临时推断；<br>④ 交付前重跑验证命令并核对原始退出码 | 不引入 Temporal/LangGraph 等常驻编排服务，保持纯本地文件驱动 |
| **分析工程与统计方法** | DuckDB、`ODCS`、`Pandera`、`DVC`/`Dagster`、CIA **ACH**、Simonsohn **SCA**、Nosek **Preregistration**、DoWhy、Spetzler **DQ**、**FAST**、Hebbia Matrix、**IBCS (ISO 24896)** | ① 借鉴内容哈希判断下游产物是否陈旧（`STALE`）；<br>② 模板编译期绑定指标与实体属性（`{{ metric.<id> }}`），替代纯事后数字袋匹配；<br>③ 引入竞争性假设对照表；<br>④ 按有效样本量核查声明的方法，避免低样本套用重型因果推断 | 多数云沙箱无 Pandoc/LaTeX/Node.js，默认用纯 Python 编译离线 HTML 与内联 SVG；Quarto/DoWhy 作为可选外部扩展 |
| **数据清理与多源对齐** | `pdfplumber`、`Docling`/`MinerU`、DuckDB (`store_rejects`/`ASOF JOIN`)、OpenRefine Clustering、`Cleanlab`、`Splink`、GLEIF LEI、`Pint`、`dbt-audit-helper` | ① 保留 `(file, sha256, page, bbox)` 溯源与表格算术核对；<br>② 在 `units.py` / `io_utils.py` 中用标准库实现 OpenRefine Fingerprint 聚类、`Qty` 量纲对象与 `bisect` 时间点挂接；<br>③ 引入不可变原始层、外置规则对齐（`align_apply.py`）与三项守恒检查 | `Docling`/`MinerU` 等大模型解析工具对内存、磁盘和 GPU 要求高，不纳入 L0 默认主干，仅作为外部可选工具（L2） |
| **人-AI 交互模式** | 决策树依赖澄清实践、即时规格落盘、Pre-Mortem 实践、Horvitz Mixed-Initiative、Buçinca CFF | ① 先查探针再发问，用单张合并批卡减少往返并附推荐选项；<br>② 限定提问上限，答完即回写规格文件；<br>③ 低风险给默认选项，高风险节点要求显式确认并呈现反证 | 针对紧急或简单任务提供 `2-Gate Fast-Track`，避免过多交互轮次打断节奏 |
| **多 Agent 协作与成本边界** | Blackboard 架构、Google AI Co-Scientist、Claude Code Agent Teams、Codex Subagents、WorkBuddy Agent Teams、Magentic-One、UC Berkeley MAST、Google/MIT Scaling 研究 | ① 用独立子上下文做冷启动复核，减少生成与审核的同源偏差；<br>② 明确单写者目录分工，避免并发覆写；<br>③ 用文件与指针减少跨上下文抄送 | 多 Agent 会显著放大 Token 成本，在强串行任务上可能带来负收益，且无约束辩论易出现从众偏差，因此按任务复杂度分 `T1/T2/T3` 三档启用 |

### 2.2 目标运行环境的典型约束

设计时重点兼容两类差异较大的环境：一类是本地工程环境（如 Claude Code CLI、Codex CLI、WorkBuddy / CodeBuddy Code），另一类是受限云端办公沙箱（如豆包工作/扣子空间）。针对云沙箱常见限制，做了四项适配：
- **单文件体积限制（常见 16–20MB）**：支持分片上传（`Chunked Ingest`），在 `state.json` 中记录相对路径、分片哈希与合并哈希；
- **单项目文件数量限制（如 ≤20 个文件）**：提供 **Compact Mode**，将中间表与映射表合并进单个 `workspace.sqlite`（使用 `journal_mode=DELETE` 避免 `-wal/-shm` 附属文件）。核心状态 + `workspace.sqlite` + `factsheet.json`/`audit_report.json` + 离线 HTML 为 **7–8 个固定产物**；若连同外置规则 JSON、模板与输入分片全部放在同一工作区目录，总计约 **13–17 个文件**（低于 20 上限；如需更宽裕配额可将临时规则/模板放 `/tmp/`）；分发包解压至 `/tmp/qpack` 以尽量避开工作区计数（具体配额统计规则需在目标平台实测确认）；
- **依赖与硬件限制（无 GPU、不便 `pip install`、无外网）**：L0 层核心脚本、领域求解器与 Hook 均只使用 Python 3.9+ 标准库；
- **会话回收与目录不持久（如闲置 1 小时回收）**：提供 [pack_relay.py](../scripts/pack_relay.py)，可将关键状态和产物打包为 `relay_snapshot.zip` 或 `≤2KB` 文本胶囊，便于在新会话中继续执行或独立复核。

---

## 3. 设计原则与文件系统约定

### 3.1 五项核心设计原则

1. **计算、语义与决策职责分离**：数值计算、集合关联、守恒核对、硬规则判定交给确定性代码；语义整理、问题澄清、假设列举和文稿起草交给 LLM；业务目标、错判代价、价值权衡和最终签发由人负责。
2. **控制打扰成本，防范顺从与敷衍确认**：脚本能从数据中直接查明的事实不问人；提问给推荐选项以降低阅读负担；但在关键口径、合规红线和承重假设处保留显式确认，拦截空泛的敷衍放行。
3. **保留原始数据，关键变换可回溯、可对账**：`00_raw/` 只读不改，坏行隔离写至 `01_staged/quarantine_rejects.csv`（或 SQLite 库表）；映射和人工覆盖写进外置文件；数据对齐须通过防扇出、行数和金额三项守恒核对；区分“确认为 0”与“缺失未披露”（`not_found != 0`）；报告数字和实体属性由底表编译生成。
4. **区分历史数据充分与缺乏历史数据两类任务**：数据充分的分析走 **Track A**（探针、清洗对齐、试跑、统计与核验，低样本时转向口径桥与敏感性对照）；缺乏历史数据的新品或前沿立项走 **Track B**（围绕假设台账、逆向盈亏测算、外部参考基率和最小验证实验展开）。
5. **以最小公共原语做核心，宿主特有能力放适配层**：核心层仅依赖本地文件系统、Python 标准库与多轮对话；Hooks 拦截、多 Agent 并发、交互控件和外部重型工具全部收口到可选适配层。

### 3.2 控制面与双模存储布局

为避免状态文件过多、彼此漂移，工作区控制面收束为 **3 个常驻文件 + 1 个按需通信文件**，并按宿主限制切换 Standard / Compact 两种模式：

| 层级 | Standard Mode（本地 CLI / 桌面端） | Compact Mode（受限云沙箱） | Compact 文件数 | 默认写者 |
| :--- | :--- | :--- | :---: | :--- |
| **控制面** | `_control/study_spec.yaml`（目标、口径、版本锁）<br>`_control/state.json`（阶段状态、哈希锁、门禁结果、`audit_mode`）<br>`_control/abandoned_and_decisions.md`（淘汰记录、决策与签发日志）<br>`[按需] _control/board.jsonl`（多 Agent 通信记录） | 仅 3 文件（原始文件清单并入 `state.json`；单 Agent 任务不建 `board.jsonl`） | 3 | Coordinator / 脚本 |
| **原始数据** | `00_raw/<files>`（清单存 `_control/raw_manifest.json`） | `00_raw/<part_01..k>`（支持分片登记） | 1–4 *(输入)* | 只读 |
| **中间表与映射** | `01_staged/`（含 `quarantine_rejects.csv`）+ `02_mappings/` + `03_aligned/` + `04_analysis/tables/` | 合并为单文件 `workspace.sqlite`（表名与 Standard 层级一一对应） | 1 | Data-Hygiene / Modeler |
| **事实与校验结果** | `04_analysis/factsheet.json` + `04_analysis/audit_report.json` | `04_analysis/factsheet.json` + `04_analysis/audit_report.json` | 2 | Modeler / Verifier |
| **交付产物** | `05_delivery/figures/` + `report.tpl.md` + `report.md` + `report.html` | 单文件离线 `report.html`（内联 SVG）+ `[可选] report.md` | 1–2 | Coordinator / Writer |
| **合计** | 随任务规模展开 | 核心固定产物 7–8 文件；连同规则/模板/分片同目录约 13–17 个（低于 20 上限，临时规则可放 `/tmp/`） | 约 13–17 | — |

---

## 4. 工作流阶段与确定性校验机制

```mermaid
flowchart LR
    S0["S0-S1 草稿初始化 -> 只读探针 -> G0+G1合并澄清"]
    S0 -->|"Track A: 有历史数据"| S2["S2 规则对齐 align_apply + 三项守恒 conservation_bridge"]
    S2 --> S3A["S3-A Pilot 试跑淘汰 + approve 冻结"]
    S3A -->|"N_eff >= 30"| S4AF["S4-A 常规统计分析 (硬规则 -> 多口径/基线/反证)"]
    S3A -->|"N_eff < 15"| S4AL["S4-A 低样本模式 (硬规则 -> 口径桥 + 敏感性表)"]
    S0 -->|"Track B: 无历史数据"| S1B["S1-B 抽取假设 + 外部参考基率 + 版本锁"]
    S1B --> S3B["S3-B 冻结假设台账与止损条件"]
    S3B --> S4B["S4-B 逆向测算 + 基率对照 + 最小验证实验"]
    S4AF --> S5["S5 模板编译 + 独立复核 + 签发"]
    S4AL --> S5
    S4B --> S5
    S2 -.->|"守恒失败 exit 1"| S2
    S5 -.->|"校验未过退回"| S4AF
    S5 -.->|"校验未过退回"| S4B
```

完整步骤规程见 [quant-core/SKILL.md](../skills/quant-core/SKILL.md)、[state_machine_and_gates.md](../skills/quant-core/references/state_machine_and_gates.md) 与 [reversible_alignment.md](../skills/quant-core/references/reversible_alignment.md)；底层公共代码已按职责拆分为 [constants.py](../scripts/constants.py)、[yaml_lite.py](../scripts/yaml_lite.py)、[units.py](../scripts/units.py)、[io_utils.py](../scripts/io_utils.py) 与门面 [common.py](../scripts/common.py)。四个核心工程机制如下：

### 4.1 外部版本锁与范围内补采（[state_and_gates.py](../scripts/state_and_gates.py)）
- `_control/study_spec.yaml` 除记录输入文件哈希外，还通过 `reference_version_lock` 记录外部标准、政策期次、排放因子年份、会计准则或对标组版本。上游原件、对齐产物、规则、`factsheet.json`、`report.md` 或版本锁变化后，`--action check_stale` 会将下游产物及旧版 `audit_report.json` 标记为 `STALE` 并返回 `exit 1`。
- 方案中预批准 `acquisition_scope` 后，范围内补充公开资料可通过 `--action record_acquisition` 登记，不会破坏已冻结的 `spec_sha256`；超出范围则拦截并要求重新确认。

### 4.2 数据探针、规则对齐与三项守恒核对（[eda_probe_v2.py](../scripts/eda_probe_v2.py)、[align_apply.py](../scripts/align_apply.py)、[conservation_bridge.py](../scripts/conservation_bridge.py)、[stratified_audit_v2.py](../scripts/stratified_audit_v2.py)）
- **编码探测与坏行隔离**：`eda_probe_v2.py` 采用增量 UTF-8 解码与多段扫描识别 UTF-8 / UTF-8-SIG / GB18030，检测日期列、重复主键（`--pk-col`）与负数金额列，并将坏行写入 `01_staged/quarantine_rejects.csv`（或 SQLite `quarantine_rejects` 表），不修改 `00_raw/`；加 `--stage-table` 可将干净行写入暂存表供下游消费。
- **外置规则对齐**：`align_apply.py` 按 `02_mappings/align_rules.json` 确定性执行主键去重、退款/脉冲掩码、显式剔除与 Crosswalk 映射，输出对齐表并自动生成精确的 `bridge_spec.json`。
- **三项守恒校验**（任一不平返回 `exit 1`，调整科目受白名单约束、容差受范围校验）：
  1. **防扇出基数核对**：显式声明 `1:1` 或 `N:1` 关联，检测跨表关联是否引入多对多重复计数；
  2. **行数守恒**：$N_{\text{raw}} = N_{\text{aligned}} + N_{\text{quarantined}} + N_{\text{dedup}} + N_{\text{masked}} - N_{\text{splits}}$；
  3. **金额/总量守恒（`Decimal` 算术）**：$\sum V_{\text{raw}} = \sum V_{\text{aligned}} + \sum \Delta_{\text{FX/unit/deflator}} + \sum V_{\text{coupon/subsidy/rebate}} + \sum V_{\text{reversals\_masked}} + \sum V_{\text{excluded}}$。
- **规则抽检与 `audit_mode` 防冒充**：`stratified_audit_v2.py` 原生支持正则及负向先行断言 `(?!...)`，同时抽取命中样本（估 Precision）与未命中样本（估 Recall）。未真实填写 `human_verdict` 时，状态强制记为 `rule_only`，避免成稿误称为人工语义复核。

### 4.3 8 类声明式门禁与低样本校验（[state_and_gates.py](../scripts/state_and_gates.py)）
- `check_gates` 实现了 `constants.py` 中定义的 8 类可配置门禁：`schema_and_pk_guard`、`missing_semantics_guard`、`denominator_and_coverage_guard`（含同比变动 >3× 阻断 CAGR 的 `cross_period_jump_guard`，以及总量/强度反推隐含分母偏差 >5% 触发 `TR-R` 的 `implied_denominator_reconciler`）、`weakest_evidence_cap`（依据 `S–Z` 证据等级与 `E0–E6` 经营验证阶梯限制结论上限）、`hard_rule_before_opt_guard`、`sample_audit_and_pii_guard`（手机号/身份证/邮箱扫描）、`low_n_guard`、`conservation_and_freshness_guard`。未配置输入的门禁返回 `skipped` 而非假通过 `passed`。
- **样本量校验**：当有效样本量 $N_{\text{eff}} < 15$ 时，`low_n_guard` 依据 `gates_input.json` 中声明的 `requested_methods` 拦截样本切分、置换检验、DoWhy 等重型方法，引导转向口径桥与敏感性对照；$15 \le N_{\text{eff}} < 30$ 允许非参数与多口径对照；$N_{\text{eff}} \ge 30$ 放开常规 Track A 方法。

### 4.4 模板编译与确定性校验（[compile_report.py](../scripts/compile_report.py)、[verify_factsheet_v2.py](../scripts/verify_factsheet_v2.py)）
- **模板渲染**：结合 [executive-writer/SKILL.md](../skills/executive-writer/SKILL.md) 与 [report_template.tpl.md](../skills/executive-writer/references/report_template.tpl.md)，正文通过 `{{ metric.<id> }}`、`{{ ent.<id>.<attr> }}`、`{{ table.<id> }}`、`{{ chart.<id> }}` 从 `factsheet.json` 编译生成 Markdown 与离线单文件 HTML（内置纯 Python SVG 图表与跨平台中文字体栈）。
- **六项机械核查**（发现问题返回 `exit 1`，默认 `--isolation-level degraded_single_session`，支持 `--read-only` 降级）：
  1. 废弃组合数字池与正文表格自白名单，扫描含反引号文本在内的正文实质数字，仅匹配 `factsheet.json` 显式登记的指标值与 `authorized_constants`；
  2. 检查无残留未解析的 `{{ ... }}` 占位符；
  3. 检查正文引用的记录主键（按 `pk_patterns` 提取）存在于 `pk_index`；
  4. 按 `entity_registry` 对正文各实体名称 ±20 字符窗口做互斥属性词扫描（排除自身属性子串，并对并列括号结构做归属消歧）；
  5. 当 `audit_mode != "human_verified"` 时拦截“人工语义复核”类表述；
  6. 复查 `state.json` 中是否存在未更新的 `STALE` 依赖。

---

## 5. 人机交互节点与多 Agent 协作模式

### 5.1 人工介入触发条件与访谈规程

详见 [research-interviewer/SKILL.md](../skills/research-interviewer/SKILL.md) 与 [cff_and_anti_sycophancy.md](../skills/research-interviewer/references/cff_and_anti_sycophancy.md)：
- **三类触发器（与任务档位 `T1/T2/T3` 明确区分）**：
  - `TR-U`（不确定性灰区）：清洗对齐或分类灰区样本按影响降序取前 10 条人工确认；
  - `TR-R`（法定与实质性红线）：涉及强制法规、安全认证、价格/补贴合规、重大危机定级或隐含分母偏差超阈值时，即使模型置信度很高也暂停等待人工签发；
  - `TR-K`（预设止损质询）：触及事先约定的淘汰或止损条件时，要求书面确认继续、调整或豁免理由。
- **提问节奏控制**：常规研究将探针后的立项与口径澄清合并为单张 **G0+G1 批卡（≤4 题）**，G4 压力检视仅在 `T3` 或命中 `TR-R` 时触发，G5 签发仅落盘决策日志不再重复调用 `approve`；简单或紧急任务通过 `2-Gate Fast-Track` 压缩至最多 2 轮主确认（保留 `TR-R` 熔断）。

### 5.2 多 Agent 分档启用与跨宿主复用

详见 [swarm_and_relay.md](../skills/quant-core/references/swarm_and_relay.md) 与 [roles/](../roles/01_coordinator.md) 下的 6 张角色卡：
- **T1（单 Agent）**：单表、紧耦合或时间紧迫任务，直接线性执行，不开多 Agent；
- **T2（主控 + 并行子代理）**：适合多文档抽取或独立资料检索等可拆分切片任务；
- **T3（中心化协调 + 共享文件黑板 + 独立复核）**：适合多源异构、跨领域或高决策风险项目。由主会话担任 Coordinator，各角色按目录划分单一写权限（`data-hygiene` 写 `01–03`、`domain-benchmarker` 写 `00_raw/external_*` 与 `external_benchmarks.*`、`quant-modeler` 写 `04_analysis/` 与 `figures/`、`ach-challenger` 写 `ach_matrix.csv` 与 `redteam_notes.md`、`readonly-verifier` 仅通过 `verify_factsheet_v2.py` 写 `audit_report.json`）。
- **宿主解耦**：核心规则、脚本与角色定义保持跨平台一致，通过 [export_adapters.py](../scripts/export_adapters.py) 导出各宿主对应的薄配置层并自动改写技能路径；在不支持持久化目录或多 Agent 的云沙箱中，用 [pack_relay.py](../scripts/pack_relay.py) 打包交接文件，在新会话中配合 starter 脚本包实现冷启动复核。

---

## 6. 领域配置包（Domain Packs）

`domain_packs/` 下每个域包均采用统一结构（`pack.yaml`、`confounders_and_rules.yaml`、`golden_eval.yaml` 及可选 `solvers/`），核心脚本不硬编码具体领域表名：

| 域包 | 默认轨道与关注指标 | 主要混杂项与硬规则 | 需锁定的外部版本 (`reference_version_lock`) | 当前仓库内置实现状态 |
| :--- | :--- | :--- | :--- | :--- |
| **[competitive_benchmarking](../domain_packs/competitive_benchmarking/pack.yaml)**<br>*(竞品与对标分析)* | Track A（低 $N$ 切 `M-Audit`）；对标组能力矩阵、份额与集中度、经营验证等级 `E0–E6` | 会计准则与财年差异、并购并表；覆盖不足禁称全市场 `CRn/HHI`、`not_found != 0`、禁主观加权总分、分母 $\le 0$ 禁算比率 | 对标组名单、会计准则、财报基准期 | 声明式 YAML 配置与评估用例（复用通用门禁脚本） |
| **[strategy_management](../domain_packs/strategy_management/pack.yaml)**<br>*(企业战略与经营分析)* | Track A；Issue-Tree、ROIC 驱动树、EBITDA/PVM 桥、行业 $\beta$ 与自身 $\alpha$ 拆解 | 一次性损益、量价结构混杂；输入/计算/输出分层、多目标权重由人拍板 | 经营基准期、会计准则、行业指数口径 | 声明式 YAML 配置与评估用例 |
| **[public_opinion](../domain_packs/public_opinion/pack.yaml)**<br>*(企业舆情与社媒情报)* | Track A；AMEC 层级、三层账号矩阵（Hub/Spoke/KOS vs UGC）、声量与情感净值 | 水军协同、大促/代言/抽奖脉冲、平台曝光偏置；DISARM 分类、匿名主体不臆测实名 | 抓取时间窗、DISARM 版本、活动日历 | 声明式 YAML 配置与脱敏回归用例 |
| **[china_appliance_market_access](../domain_packs/china_appliance_market_access/pack.yaml)**<br>*(中国家电国内市场准入)* | Track A；强制法规、以旧换新补贴资质、渠道与送装覆盖、实付价带与单台贡献毛利 | 监测口径差异、跨渠道型号马甲（一机多码）、吊牌价与补贴实付价错位、区域气候/水质、逆向退换与垫资成本；CCC/新版 GB 能效/SRRC 核准/重点县送装覆盖不达标先置硬校验 | 强制国标切换日（如冰箱 `GB 12021.2-2025`、灶具 `GB 30720-2025`、EMC `GB 4343.1-2024`、安全 `GB 4706.1-2024`、洗衣机 `GB 12021.4-2026`）、国补品类与能效档位 | **声明式配置 + 内置 L0 求解器**：[hard_rule_evaluator.py](../domain_packs/china_appliance_market_access/solvers/hard_rule_evaluator.py) + [unit_access_economics.py](../domain_packs/china_appliance_market_access/solvers/unit_access_economics.py) |
| **[esg_sustainability](../domain_packs/esg_sustainability/pack.yaml)**<br>*(ESG 与可持续发展)* | Track A（常为低 $N$）；GHG Scope 1/2/3、ISSB S1/S2、CSRD 双重实质性、总量/强度/成熟度分离 | 运营控制权与股权边界切换、支出法与活动法混算、>3× 跨期扩围、>5% 隐含分母偏差；限制仅靠碳抵消宣称产品零碳 | IPCC GWP 版本、排放因子年份、并表边界 | 声明式 YAML 配置 + 复用核心跃变/隐含分母门禁 |
| **[innovation_management](../domain_packs/innovation_management/pack.yaml)**<br>*(创新管理与研发组合)* | Track B（主）+ Track A（专利辅）；ISO 56002、Stage-Gate、H1–H3、TRL | 幸存者偏差、内部乐观偏差、专利数量虚荣指标；无历史数据时不输出单点伪精确 NPV，须附外部基率区间 | 专利分类表版本、参考类基率库快照 | 声明式 YAML 配置与 Track B 旁路用例 |

> 国内家电单品贡献毛利计算口径（见 [unit_access_economics.py](../domain_packs/china_appliance_market_access/solvers/unit_access_economics.py)）：
> $$\text{单台贡献毛利} = P_{\text{国补前成交}} \times \left(1 - r_{\text{平台扣点}} - r_{\text{后台返利}} - r_{\text{退货折损}}\right) - C_{\text{BOM}} - C_{\text{送装一体}} - C_{\text{国补垫资利息}}$$
> 并结合硬规则引擎输出的前置认证、改型或建网投入，测算有国补、额度提前耗尽与政策退坡三种情景下的盈亏平衡销量与回收期。

---

## 7. 宿主适配与自动化测试覆盖

### 7.1 多宿主适配对照

| 维度 | **豆包工作 / 扣子空间** | **Claude Code CLI** | **腾讯 WorkBuddy / CodeBuddy Code** | **OpenAI Codex CLI** | **L0 公共底座** |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **指令与技能** | [system_prompt_compact.md](../adapters/doubao_work/system_prompt_compact.md) + 解压至 `/tmp/qpack` 的技能包 | [CLAUDE.md](../CLAUDE.md) + `.claude/skills/` + 5 个下游 `.claude/agents/*.md` | [CODEBUDDY.md](../CODEBUDDY.md) + `.workbuddy/skills/` 与 `.codebuddy/skills/` | [AGENTS.md](../AGENTS.md) + `.agents/skills/` + `.codex/agents/*.toml` | `AGENTS.md` + `SKILL.md` |
| **存储与依赖** | Compact Mode（`workspace.sqlite`，核心固定产物 7–8 文件，含规则/模板/分片同目录约 13–17 < 20，临时规则可放 `/tmp/`；`/tmp/qpack` 计入与否需按平台实测） | Standard Mode，本地 Python | Standard Mode，目录围栏 | Standard Mode，兼容默认断网环境（项目级配置需受信任项目） | Python 3.9+ 标准库 + 内联 SVG |
| **门禁拦截** | 脚本非零退出码 + 贴出完整回执 | `PreToolUse/PostToolUse` Hooks（[hook_gate.py](../adapters/claude_code/hook_gate.py) 采用 `shlex` 拆解与 fail-closed，返回 `exit 2`） | `allowed-tools`（免确认授权语义，非硬限制）+ `--read-only` + `exit 1` | `--read-only` 降级 + `exit 1` | `verify_factsheet_v2.py` 失败返回 `exit 1` |
| **多 Agent / 复核** | 单会话或并行流；跨会话复核走 `pack_relay.py`（新会话需同步上传 starter zip） | 主会话 Coordinator + 5 个 Subagent（`Agent Teams` 默认关闭，按需开启） | Subagent + Agent Teams（复核为确定性脚本 + 模型语义复核） | Multi-Agent Subagents（键名视版本而定，主会话落盘 `audit_report.json`） | 单写者目录分工 + `_control/board.jsonl` |

### 7.2 自动化测试与可运行示例

仓库 `tests/` 包含纯标准库 `unittest` 套件，CI 在 Python 3.9 / 3.11 / 3.12 上自动执行 `python3 -m unittest discover -s tests -v`，同时提供开箱即用的端到端示例 [examples/appliance_orders/run_demo.py](../examples/appliance_orders/run_demo.py)：

| 测试套件 | 验证内容 |
| :--- | :--- |
| `tests/test_l0_stdlib_pipeline.py` | 拦截常见第三方库验证全脚本纯标准库运行；覆盖 Standard 与 Compact 全链路（GB18030 与坏行隔离到 `01_staged/`、`align_apply` 规则对齐与自动 `bridge_spec`、三守恒桥正反例、正则负向先行断言抽检、审批/陈旧锁/门禁防假绿、模板编译与离线 HTML、中继打包与篡改检测）。 |
| `tests/test_haier_regression_and_poison.py` | 基于脱敏高管矩阵夹具（嵌套且存在原表时可兼测原表）验证：正常多实体并列句不误报、实体属性错配触发 `ENTITY_ATTR_CONFLICT` (`exit 1`)、以及多类数字/主键/占位符/伪人工/`STALE` 负面注入全部返回 `exit 1`。 |
| `tests/test_domain_gates_and_st4.py` | 验证 6 个域包共 18 份 YAML 可由标准库解析器读取并载入 `reference_version_lock`；验证 ESG 39× 跨期跃变、18% 隐含分母偏差与碳抵消规则；验证国内家电准入案例（2026-07 冰箱旧标降级/缺 SRRC/失补/覆盖 62% 触发 4 项红牌与 `FAIL`，重算 ROI 转负；合规新一级版返回 `PASS`）；验证低样本 $N=4$ 开关与创新管理 Track B 旁路。 |
| `tests/test_adapters_and_claude_hook.py` | 验证 `hook_gate.py` 各类拦截与 Bash 绕过加固（返回 `exit 2`）；验证 `export_adapters.py` 路径重叠守卫与四宿主分发包导出；模拟只读目录验证 `--read-only` 降级；检查文档 CLI 参数、相对链接与本地路径泄露。 |

---

## 8. 当前实现边界与已知局限

为了避免误用，以下边界需要明确：

1. **机械校验不能替代语义审查**：`verify_factsheet_v2.py` 依赖模板绑定、数字提取、主键白名单和实体 ±20 字符窗口互斥词扫描。它能拦截未登记数字、无效主键和明显实体错配，但无法判断同义改写后的语义曲解、统计解释是否过度外推，无法识别原始数据源本身的造假，且**中文大写或汉字数字（如“叁点伍亿”“三千五百万”）不在自动数字审计范围内**。
2. **协作型门禁依赖人类与 Agent 诚实配合**：`state_and_gates.py --action approve --statement` 能拦住敷衍短语与 `TBD` 占位符，但 Hook 不拦截 Bash 直接调用 `approve`，因此 **`approve` 必须由人类确认执行**；`low_n_guard` 依赖在 `gates_input.json` 中如实声明 `requested_methods`；`acquisition_scope.allowed_domains: []` 表示默认不限制域名，需限制补采域名时必须显式填写白名单。
3. **只读复核与 Bash 静态 Hook 属于尽力而为的纵深防御**：`hook_gate.py` 虽采用引号感知命令拆解、大小写归一与 fail-closed，但静态命令分析仍属尽力而为的纵深防御，不是内核级强制访问控制；Claude Code 的 `readonly-verifier` 虽配置 `disallowedTools: Write, Edit`，但仍需 `Bash` 执行校验脚本；WorkBuddy / CodeBuddy 的 `allowed-tools` 属免确认授权；Codex 子代理可能继承父会话权限。
4. **六个域包的实现深度与规则执行边界**：当前仅 `china_appliance_market_access` 内置了领域专用 L0 求解脚本（`hard_rule_evaluator.py`、`unit_access_economics.py`）；其余 5 个域包提供声明式 YAML 规则、混杂清单与评估用例，复用 `scripts/` 中的通用门禁脚本。注意域包 `confounders_and_rules.yaml` 中的 **`condition` 表达式仅供 Agent 阅读理解，脚本仅读取规则 ID 与数值阈值，不对表达式自动求值**。
5. **L1/L2 工具与法规时效性**：DuckDB、Splink、Cleanlab、DoWhy、Docling、MinerU、Quarto 等属外部可选工具，本仓库不负责安装封装；`domain_packs/` 中的国标实施日、国补范围与排放因子为示例基准，正式决策前必须核对最新官方公告并更新 `reference_version_lock`。
6. **非持久云沙箱的隔离与配额限制**：若云平台无法跨会话保留文件或重传 `relay_snapshot.zip`，只能退回单会话内复核（`--isolation-level degraded_single_session`），无法获得独立的跨会话上下文隔离；`doubao_quant_starter.zip` 解压至 `/tmp/qpack` 后是否计入平台文件配额需按具体平台实测确认。

---

## 9. 参考资料

- **Agent 技能与工程实践**：[Agent Skills (`agentskills.io`)](https://agentskills.io) | [AGENTS.md](https://agents.md) | [Anthropic Multi-Agent Research System](https://www.anthropic.com/engineering/multi-agent-research-system) | [Claude Code Agent Teams](https://code.claude.com/docs/en/agent-teams) | [OpenAI Codex CLI](https://github.com/openai/codex) | [腾讯 WorkBuddy](https://workbuddy.cn) | [扣子空间](https://space.coze.cn) | [obra/superpowers](https://github.com/obra/superpowers) | [Manus Context Engineering](https://manus.im/blog/Context-Engineering-for-AI-Agents-Lessons-from-Building-Manus)
- **人-AI 交互与访谈方法**：[mattpocock/skills (`grill-me`)](https://github.com/mattpocock/skills) | [github/spec-kit (`/speckit.clarify`)](https://github.com/github/spec-kit) | [Data Formulator 2](https://github.com/microsoft/data-formulator) | [WaitGPT (`arXiv:2408.01703`)](https://arxiv.org/abs/2408.01703) | [Horvitz Mixed-Initiative](https://erichorvitz.com)
- **多 Agent 拓扑与实证研究**：[Google AI Co-Scientist (`arXiv:2502.18864`)](https://arxiv.org/abs/2502.18864) | [Microsoft Magentic-One (`arXiv:2411.04468`)](https://arxiv.org/abs/2411.04468) | [Blackboard LLM (`arXiv:2507.01701`)](https://arxiv.org/abs/2507.01701) | [Blackboard Data Science (`arXiv:2510.01285`)](https://arxiv.org/abs/2510.01285) | [UC Berkeley MAST (`arXiv:2503.13657`)](https://arxiv.org/abs/2503.13657) | [Scaling Agent Systems (`arXiv:2512.08296`)](https://arxiv.org/abs/2512.08296) | [Sycophancy in MAD (`arXiv:2509.23055`)](https://arxiv.org/abs/2509.23055)
- **数据契约、对齐与统计方法**：[DuckDB](https://duckdb.org) | [ODCS (`datacontract.com`)](https://datacontract.com) | [Pandera](https://pandera.readthedocs.io) | [dbt-audit-helper](https://github.com/dbt-labs/dbt-audit-helper) | [DVC](https://dvc.org) | [Dagster SDAs](https://docs.dagster.io/concepts/assets/software-defined-assets) | [Splink](https://github.com/moj-analytical-services/splink) | [OpenRefine](https://openrefine.org) | [Cleanlab](https://github.com/cleanlab/cleanlab) | [pdfplumber](https://github.com/jsvine/pdfplumber) | [Pint](https://pint.readthedocs.io) | [Simonsohn et al. (2020) SCA](https://doi.org/10.1038/s41562-020-0912-z) | [Nosek et al. (2018) Preregistration](https://doi.org/10.1073/pnas.1708274114) | [PyWhy DoWhy](https://www.pywhy.org/dowhy/) | [AgentCDM (`arXiv:2508.11995`)](https://arxiv.org/abs/2508.11995)
- **领域标准与公开数据源**：
  - *竞品对标与战略*：[Spetzler DQ](https://www.sdg.com) | [FAST Standard](https://www.fast-standard.org) | [IBCS (ISO 24896)](https://www.ibcs.com) | [Hebbia](https://www.hebbia.com)
  - *舆情*：[AMEC](https://amecorg.com) | [DISARM](https://disarm.foundation)
  - *ESG*：[GHG Protocol](https://ghgprotocol.org) | [ISSB IFRS](https://www.ifrs.org) | [ISSA 5000](https://www.iaasb.org) | [Climatiq](https://www.climatiq.io)
  - *中国家电国内市场准入*：[全国标准信息公共服务平台](https://std.samr.gov.cn) | [国家标准全文公开系统](https://openstd.samr.gov.cn) | [全国认证认可信息公共服务平台 CNCA](https://cx.cnca.cn) | [中国能效标识网](https://www.energylabel.com.cn) | [中国水效标识网](https://www.waterlabel.org.cn) | [CQC](https://www.cqc.com.cn) | [威凯检测 CVC](https://www.cvc.com.cn) | [国家发改委 NDRC](https://www.ndrc.gov.cn) | [商务部 MOFCOM](https://www.mofcom.gov.cn) | [中国家用电器协会 CHEAA](https://www.cheaa.com) | [奥维云网 AVC](https://www.avc-mr.com)
  - *创新管理*：[ISO 56002](https://www.iso.org) | [Stage-Gate](https://www.stage-gate.com) | [PatentsView](https://patentsview.org) | [The Lens](https://www.lens.org) | [WIPO IP Statistics](https://www.wipo.int/ipstats/)
