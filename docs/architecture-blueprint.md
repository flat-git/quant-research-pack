# 跨领域通用人机协同定量研究范式 · 第一性原理架构白皮书（v1.2）

> **设计定位**：彻底剥离重型定制前端、常驻后端服务与厂商私有协议，从第一性原理出发，融合生产级 Agent 工程、统计与因果严谨方法论、可逆数据清理对齐体系、`grill-me` 式人机协同访谈与受控 Swarm 多智能体拓扑，构建一套**100% Python 3.9+ 标准库零外部依赖、可直接迁移至豆包工作/扣子空间、Claude Code CLI、腾讯 WorkBuddy、OpenAI Codex CLI、Manus 与 Antigravity 等通用 Agent Harness**，并聚焦 **6 大核心企业域（竞品与对标分析、企业战略与经营、企业舆情、中国家电国内市场准入、ESG、创新管理）** 的通用定量研究脚手架（采购与供应链域本期不内置，保留可插拔 `domain_packs/` 扩展口）。

---

## 一、第一性问题诊断：为何传统 AI 分析脚手架与“数字袋校验”会系统性失灵

在进入架构设计前，我们对早期重型定制工作台架构与多组早期低样本/单表负样本对照实验进行了冷启动代码审计，识别出三类极具普遍性的结构性病灶：

### 1.1 重型定制壳的维护税与“三张皮”割裂
当团队试图用独立 Web 前端 + FastAPI 后端 + 私有 SQLite 状态库 + 数十个强约束 Pydantic 载荷模型去封装定量研究时，往往陷入两难：
- **前端只是受限投影**：定制 UI 实质只承担“防越界状态机展示 + 审批表单 + 原件预览”，却制造了高昂的契约维护税、单文件上传体积墙与宿主绑定（锁死单一 CLI 运行时）；
- **核心引擎与治理层割裂**：真正产出高情报密度洞察的研究任务，往往绕开定制后端，直接在通用 Agent Harness 上通过“对话 + Python 沙箱 + 文件系统契约 + 人工判断”跑通——将定制壳降维为**通用 Harness 原生的极简文件控制面 + 确定性脚本门禁 + 离线自包含 HTML**，不会损失任何研究严谨性，反而卸掉 80% 的耦合维护税。

### 1.2 正向实战标杆的 5 条底层哲学与隐性人工判断点
拆解高管社媒矩阵正向标杆案例（34 个观测主体、5,003 条跨期原始记录，全链路脱离定制 UI 跑通）提炼出“高商业情报密度研究”的 5 条核心规律：
1. **探针先行、严禁空想**：先跑只读数据探针输出客观事实画像，绝不凭猜测定口径；
2. **以主动淘汰证明严谨**：百行以内 Pilot 原型试跑后，主动淘汰高噪裸分词与受曝光时长污染的互动量 OLS；
3. **混杂显性掩码而非静默删行**：构建 26/34 人核心平衡面板与 119 个脉冲活动掩码，并行展示四口径稳健性矩阵与负向噪声对照；
4. **异常峰值原文钻取 + 指标冲突主动降级**：实查峰值剥离代言人与促销活动伪装混杂；在 Louvain 社区模块度 $Q=0.07$ 时主动否决“山头割据”故事，转为证实单核轴辐广播；
5. **证据厚在底稿、叙事薄在正文**：方法台账与底表下沉附录，正文聚焦管理层决策问题与高信噪比复合图。

同时暴露出传统脚本未制度化的 5 类隐性人工裁定：① 组织/业务层级本体划分；② 异常峰值原帖语义判读（二次去混杂）；③ 统计指标冲突时的叙事降级仲裁；④ 弱信号跨源三角印证；⑤ 受众与组织政治边界裁切（若未在 S0 冻结，极易在终稿末期被迫整节删除）。

### 1.3 传统事后防幻觉方案的 4 项致命漏洞（本包已 100% 机械封堵）
早期低样本与多表负样本对照实验的内存级红队实测，揭露了传统“数字袋事后匹配”防幻觉脚本的 4 项叠加漏洞：
1. **组合爆炸池导致 100% 假通过**：将 12–15 张结果表的单元格、行列合计、均值、中位数及各类四舍五入变体塞进单一 `truth_pool`，轻松膨胀至 **32 万–47 万个合法数字变体**——实测在 `13–1,000` 全部整数与 `0.0%–100.0%` 全部百分比（±0.1）上命中率均达 **100.0%**，哪怕往正文瞎填任意百分比仍报告“0 幻觉”；
2. **正文 Markdown 表格自白名单**：扫描器把报告正文里的 Markdown 表格数字先加入白名单，再拿正文去比对白名单，形成循环自证；
3. **反引号内联代码绕过**：扫描前先剥离反引号内容，直接放行 `` `99.9%` `` 等代码样式的捏造数字；
4. **静默放行退出码**：即便检出未匹配项仍返回 `exit code 0`，无法接入 Hooks 或 CI 物理阻断。

连带暴露的另外三项实战缺陷同样在本架构中一次性根治：
- **伪人工抽检**：分类规则脚本缺少正则负向先行断言与阴性样本 Recall 抽样，部分分类甚至无条件放行；
- **非数字实体属性错写逃逸**：仅校验数字无法拦截“将某彩电/视听高管误写为厨电产线/某区域负责人”的张冠李戴；
- **云端 Linux 弱沙箱崩溃**：脚本顶层强导入第三方库（如 `PIL`/`pandas`/`PyYAML`）或依赖本地桌面操作系统专属字体与 Office 路径，迁入封闭 Linux 云沙箱必崩。

---

## 二、外部一流标杆横向对标与云端弱沙箱物理约束

### 2.1 五大外部生产级标杆精华吸收矩阵

| 借鉴维度 | 外部一流标杆与来源 | 吸收的核心工程机制 | 严防“纸上谈兵”的诚实取舍 |
| :--- | :--- | :--- | :--- |
| **Agent 工程与技能标准** | `agentskills.io`、`AGENTS.md`、Anthropic *Multi-Agent Research* & *Long-Running Harnesses*、`obra/superpowers`、Databricks Genie、Hex Context Studio | ① 三层渐进披露（L1 元数据 → L2 `SKILL.md` → L3 `references/` + `scripts/`）抗 Context Rot；<br>② JSON 状态机防漂移；<br>③ Certified Metrics 优先裁决权与 `Abstain-to-Human`；<br>④ `verification-before-completion` 五步新鲜铁律（`IDENTIFY→RUN→READ→VERIFY→CLAIM`）+ 冷启动盲检 | 放弃常驻工作流服务（Temporal/LangGraph）与私有协议依赖；核心零外部服务运行 |
| **分析工程与科学方法论** | DuckDB、`ODCS`、`Pandera`、`DVC`/`Dagster`、CIA **ACH**（& `AgentCDM`）、Simonsohn **SCA**、Nosek **Preregistration**、DoWhy、Spetzler **DQ**、**FAST**、Hebbia Matrix、**IBCS (ISO 24896:2026)** | ① 吸收 DVC/Dagster 内容哈希陈旧锁（`STALE`）；<br>② 编译期模板插值（`{{ metric.<id> }}` / `{{ ent.<id>.<attr> }}` / `{{ table.<id> }}`）从源头消灭手抄数字；<br>③ ACH 竞争假设反证矩阵；<br>④ 低 $N$ 自动关闭重型因果与多口径网格 | 云沙箱无 Pandoc/LaTeX/Node.js，L0 默认走纯 Python 编译离线内联 SVG HTML；DoWhy/Quarto 列为 L1/L2 可选增强 |
| **数据清理与多源对齐** | `pdfplumber`/`Docling`/`MinerU`、DuckDB (`store_rejects`/`ASOF JOIN`)、OpenRefine Clustering、`Cleanlab`、`Splink`、GLEIF LEI、`Pint`、`dbt-audit-helper` | ① 单元格级 `(file, sha256, page, bbox)` 溯源 + PDF 表格算术守恒；<br>② 纯 Python 内嵌 OpenRefine Fingerprint 聚类；<br>③ 四层可逆目录 + 防扇出/行数/实付价三守恒桥；<br>④ `ASOF JOIN` 防前视时间关联 | `Docling`/`MinerU`（10–20GB 权重 + 16–32GB RAM/GPU）严禁混入 1GB 云沙箱主干，隔离为 L2 外部增强；L0 用 `sqlite3`/`bisect`/`Decimal` 提供 100% 等价保底 |
| **顶尖人-AI 交互协议** | `mattpocock/skills` (**`grill-me`**)、`github/spec-kit` (`/speckit.clarify`)、Pre-Mortem Skills、Horvitz Mixed-Initiative、Buçinca **Cognitive Forcing Functions (CFF)** | ① `grill-me` 决策树 Frontier 推进 + 先查证后发问 + 推荐答案；<br>② `/speckit.clarify` 题数硬上限 + 6 维歧义表 + 每答即时落盘；<br>③ 低风险一键默认 vs 高风险 Buçinca `Update` CFF（禁一键同意 + Steelman/Pre-Mortem） | 按档位与紧急度提供 `2-Gate Fast-Track`，防止 6 节点变成冗长官僚问卷，始终保持 `信息价值 > 打扰成本` |
| **Swarm / Blackboard 拓扑** | Blackboard（`arXiv:2507.01701` / `2510.01285`）、Google **AI Co-Scientist**、Claude Code Agent Teams、Codex Subagents、WorkBuddy Agent Teams、Microsoft **Magentic-One**、UC Berkeley **MAST**、Google/MIT **Scaling Law**（`arXiv:2512.08296`） | ① 上下文隔离（打破 Maker/Checker 同源盲检）+ 人类注意力单点聚合（$O(K) \to O(1)$）；<br>② 单写者目录锁 + `#seq` 指针引用防覆写与上下文膨胀 | 严守实证反例：无中心化误差放大 **17.2×**、强串行任务倒退 **39%–70%**、同源圆桌迎合坍塌 **>80%**、多 Agent Token 达 **~15×**——采用三档动态路由 + 90%/10% 适配 + `Ephemeral Relay` |

### 2.2 云端弱沙箱四重物理上限审计
面向豆包工作/扣子空间等通用云办公 Agent 沙箱的真实配额红线：
- **单文件体积上限 20MB（部署态 16MB）** → 大文件走 `Chunked Ingest` 分片上传并在 `state.json` 登记 `part_sha256[] + merged_sha256`；
- **单项目物理文件上限 20 个** → 启用 **Compact Mode** 将全部中间表收拢为单文件 `workspace.sqlite`（禁用 WAL/SHM 边车），框架自产 ≤8 文件，叠加用户原件总计 ≤14 < 20；
- **基础沙箱磁盘 1GB、无 GPU、限制 `pip install`** → L0 全部 10 个核心脚本、领域求解器与 Hook 严格 **100% Python 3.9+ 标准库零第三方依赖**；
- **1 小时闲置容器回收与跨会话磁盘隔离** → 提供 [pack_relay.py](../scripts/pack_relay.py) 一键打包 `relay_snapshot.zip` 或 `≤2KB` 纯文本状态胶囊实现跨会话冷启动盲检。

---

## 三、五条第一性原理公理与极简双模控制面

### 3.1 五条第一性原理公理（First-Principles Axioms）

**企业定量研究的本质**：在**有限人类注意力**与**有限算力/时间预算**双重约束下，将肮脏、异构、口径冲突的经验现实，转化为**可证伪、可审计、面向具体行动的决策级信念更新（Decision-Grade Belief Update）**。

| 公理 | 核心陈述 | 不可妥协的工程红线 |
| :--- | :--- | :--- |
| **A1 · 三引擎物理分工公理** | **确定性代码**独占算术、集合关联、守恒校验、硬规则判定与求解；**LLM** 独占语义解析、苏格拉底访谈、假说生成、反证质询与叙事综合；**人类**独占目标函数（错判不对称代价）、价值权衡、表外隐性上下文与最终问责权。 | ① 禁 LLM 心算或手抄数字；<br>② 禁算法代定战略权重（规模 vs 利润、短期毛利 vs 减碳）；<br>③ 禁将二元法定硬红线（CCC/SRRC/新国标/反漂绿）混入连续加权总分。 |
| **A2 · 人类注意力稀缺与反顺从公理** | 人类深度注意力是系统最稀缺资源（仅在 `信息价值 > 打扰成本` 或触及不可逆红线时发问）；但 RLHF 致 LLM 天生迎合，单向长报告则诱发橡皮图章。 | ① 探针绝对前置（可代码自证之事严禁问人）；<br>② 低风险用 `grill-me` 推荐默认一键过，高风险强制 CFF 建设性摩擦（禁一键同意、先 Steelman 再反证）；<br>③ 危机/轻量任务支持 `2-Gate Fast-Track`。 |
| **A3 · 可逆性、守恒律与最弱木桶公理** | 原地破坏性修改摧毁审计链；无守恒约束的对齐必致静默丢行或双倍计数；缺失当零、伪综合总分与数字袋匹配是“工业级伪精密”总根源。 | ① `00_raw/` 只读不可变，主观裁定与客观变换分离；<br>② 对齐必过防扇出 + 行数 + 总量/实付价三守恒桥；<br>③ 强制四元缺失（`not_found != 0`）、三元分离、最弱证据封顶与编译期数字+实体双绑定。 |
| **A4 · 双轨现实公理** | 企业命题横跨**富数据历史可观测态（Data-Rich）**与**极贫数据未来创造态（Assumption-Rich）**，单轨统计范式必然在创新管理或低 $N$ 对标中失灵。 | 原生并立 **Track A（富数据统计轨，含低 $N$ `M-Audit` 自动切换）** 与 **Track B（贫数据假设-知识台账旁路）**，允许单项目 `hybrid` 混用。 |
| **A5 · 最小公分母宿主可移植公理** | 绑定定制前端、常驻数据库、GPU 权重或私有协议的范式必死于维护税；生命力取决于最小公约数原语上的零依赖存活率。 | Core Kernel（L0）仅依赖**文件系统 + Python 3.9+ 标准库 + 多轮对话**；按宿主配额自动切 Standard / Compact Mode（≤14/20 文件）；Hooks 与各平台 Swarm 全收口为 10% 薄适配层。 |

### 3.2 奥卡姆剃刀控制面（3 核心文件 + 1 按需黑板）与双模存储

| 逻辑层 | Standard Mode（Claude Code / Codex / WorkBuddy / Antigravity） | Compact Mode（≤20 文件弱云沙箱：豆包工作 / 扣子空间） | Compact 物理文件数 | 唯一写者 |
| :--- | :--- | :--- | :---: | :--- |
| **控制面** | `_control/study_spec.yaml`（业务/口径/边界/版本锁单一源）<br>`_control/state.json`（状态机/哈希陈旧锁/门禁回执/`audit_mode`）<br>`_control/abandoned_and_decisions.md`（追加式淘汰/红队/签发日志）<br>`[按需] _control/board.jsonl`（T2/T3 黑板） | 仅 3 文件（`raw_manifest` 折叠入 `state.json`；T1 不建 `board.jsonl`） | **3** | Coordinator / 核心脚本 |
| **原始输入与分片** | `00_raw/<files>` + `raw_manifest.json` + `[按需] quarantine_rejects.csv` | `00_raw/<part_01..k>`（Chunked Ingest：>16MB 分片上传，`state.json` 记分片与合并哈希） | **1–4** *(用户自带)* | 只读不可变 |
| **解析 / 映射 / 对齐 / 底表** | `01_staged/` + `02_mappings/` + `03_aligned/` + `04_analysis/tables/` | **单文件收拢至 `workspace.sqlite`**（纯 stdlib `sqlite3`，零 WAL/SHM 边车，表结构 1:1 同构） | **1** | Data-Hygiene / Modeler |
| **事实库与盲检回执** | `04_analysis/factsheet.json` + `04_analysis/audit_report.json` | `04_analysis/factsheet.json` + `04_analysis/audit_report.json` | **2** | Modeler / 只读 Verifier |
| **数字绑定型交付** | `05_delivery/figures/*.png` + `report.tpl.md` + `report.md/.html` | 内存流式编译单文件离线 `report.html`（图表全部内联 SVG，零散落 PNG）+ `[可选] report.md` | **1–2** | Executive Writer |
| **物理文件总计** | 随项目规模展开 | **框架自产 ≤8（硬上限 ≤10）；含用户分片原件总计 ≤14 < 20 红线** | **≤14 / 20** | — |

---

## 四、端到端双轨研究状态机（S0–S5：清洗守恒 + 声明式门禁 + 反幻觉双绑定）

```mermaid
flowchart LR
    S0["S0 决策立项 Decision-Grill (定轨/定档/Fast-Track)"]
    S0 -->|"Track A: Data-Rich"| S1A["S1-A 只读探针 + 外部版本锁 + Scope Grill"]
    S1A --> S2["S2 可逆清洗对齐 (三守恒桥 + Pareto分诊)"]
    S2 --> S3A["S3-A 前置Pilot淘汰 + 规格冻结 (按N_eff定档)"]
    S3A -->|"N_eff >= 30"| S4AF["S4-A Full: 硬规则 -> 零模型/四口径/反驳/ACH"]
    S3A -->|"N_eff < 15 低N"| S4AL["S4-A Low-N: 硬规则 -> M-Audit口径桥 + 双口径敏感性"]
    S0 -->|"Track B: Assumption-Rich 旁路"| S1B["S1-B BP假设抽取 + 外部参考类基率 + 版本锁"]
    S1B --> S3B["S3-B 冻结 assumption_ledger + 预设 Kill Criteria"]
    S3B --> S4B["S4-B Discovery-Driven逆向利润表 + 基率对比 + 最小实验"]
    S4AF --> S5["S5 模板编译 + 冷启动盲检(verify_v2) + Pre-mortem签发"]
    S4AL --> S5
    S4B --> S5
    S2 -.->|"守恒失败 exit 1"| S2
    S5 -.->|"盲检退回"| S4AF
    S5 -.->|"盲检退回"| S4B
```

详细操作规程参见 [quant-core/SKILL.md](../skills/quant-core/SKILL.md)、[state_machine_and_gates.md](../skills/quant-core/references/state_machine_and_gates.md) 与 [reversible_alignment.md](../skills/quant-core/references/reversible_alignment.md)。四大关键深水区设计如下：

### 4.1 S1 外部标准版本锁与范围内自由补采
- `_control/study_spec.yaml` 同时锁定输入文件哈希与外部强制标准生效/换证截止日、政策补贴窗口、排放因子年份、会计准则及对标组快照（`reference_version_lock`）；由 [state_and_gates.py](../scripts/state_and_gates.py) 检测陈旧漂移，上游任一变动自动将下游产物标为 `STALE` 并 `exit 1`。
- 预批 `acquisition_scope` 白名单内补采公开资料通过 `--action record_acquisition` 登记，不破坏已冻结 `spec_sha256`；越界直接 `exit 1` 要求重批。

### 4.2 S2 四层可逆清洗对齐与三道数学守恒桥
- **PDF 算术守恒与大扫描件兜底**：单元格级 `(source_file, sha256, page_no, table_id, bbox)` 溯源、括号负数自动转负号、行/列与三表恒等校验；遇无 OCR 的大扫描 PDF 触发 `Abstain-to-Human`，仅人工誊录核心三表入 `staged_manual`（标 `human_transcribed`）并跑恒等校验。
- **实体解析漏斗**：[common.py](../scripts/common.py) 内嵌纯 Python OpenRefine Fingerprint/N-Gram 聚类 → 权威编码锚定（如**中国能效备案号 + 硬件指纹归并家电“型号马甲/一机多码”**、GLEIF LEI / 统一社会信用代码）→ 灰区按金额/销量/声量降序取 Pareto Top ≤10 交人类批裁。
- **三道数学守恒硬门禁（[conservation_bridge.py](../scripts/conservation_bridge.py)，任一失败 `exit 1`）**：
  1. **防扇出基数断言**：声明 `1:1` 或 `N:1`，校验关联前后无多对多静默膨胀；
  2. **行数守恒方程**：$N_{\text{raw}} = N_{\text{aligned}} + N_{\text{quarantined}} + N_{\text{dedup}} + N_{\text{masked}} - N_{\text{splits}}$；
  3. **总量/实付价金额守恒方程（`Decimal` 精确算术）**：$\sum V_{\text{raw}} = \sum V_{\text{aligned}} + \sum \Delta_{\text{FX/unit/deflator}} + \sum V_{\text{coupon/subsidy/rebate}} + \sum V_{\text{reversals\_masked}} + \sum V_{\text{excluded}}$（天然拆清 `吊牌价 → 平台券后价 → 国补前成交价 → 消费者实付价`）。
- **真实双盲分层抽检（[stratified_audit_v2.py](../scripts/stratified_audit_v2.py)）**：支持完整正则与负向先行断言 `(?!...)` + 阳性/阴性 Recall 双抽样；未真实回填 `human_verdict` 时强制锁定 `audit_mode: "rule_only"`，阻断正文冒充人工语义复核。

### 4.3 S3/S4 八大声明式门禁原语与低 N 硬开关
- **8 大声明式原语**（零硬编码表名，由 `state_and_gates.py` 驱动）：`schema_and_pk_guard`、`anti_fanout_and_conservation_bridge`、`missing_semantics_guard`、`denominator_and_coverage_guard`（内置 `cross_period_jump_guard` **同比跃变 >3× 阻断 CAGR** 与 `implied_denominator_reconciler` **总量/强度反推隐含分母偏差 >5% 无视 99% 置信度触发 `TRIGGER_T2_REQUIRED`**）、`weakest_evidence_cap`（`S–Z` 最弱木桶封顶 + `E0–E6` 经营验证阶梯 + 三元分离）、`hard_rule_before_opt_guard`、`sample_audit_and_pii_guard`、`freshness_and_staleness_guard`。
- **低 $N$ 统计门槛开关**：$N_{\text{eff}} < 15$ 代码级禁用 `Split-Sample` / 置换检验 / `DoWhy` / 高维 SCA，切入 `M-Audit` 口径桥 + 确定性双口径敏感性并标 `non_causal_descriptive`；$15 \le N_{\text{eff}} < 30$ 允许非参/自助法但禁渐近因果；$N_{\text{eff}} \ge 30$ 解锁全量统计与反驳引擎。

### 4.4 S5 编译期数字/实体双绑定与 `verify_factsheet_v2.py` 六重封堵
- **源头编译（[compile_report.py](../scripts/compile_report.py)）**：结合 [executive-writer/SKILL.md](../skills/executive-writer/SKILL.md) 的金字塔结论先行、“删除测试”与 IBCS (ISO 24896:2026) 视觉契约，正文模板 [report_template.tpl.md](../skills/executive-writer/references/report_template.tpl.md) 中所有指标、实体规范属性、底表与内联矢量图均以 `{{ metric.<id> }}`、`{{ ent.<id>.<attr> }}`、`{{ table.<id> }}`、`{{ chart.<id> }}` 确定性渲染，输出单文件离线 `report.html`。
- **六重机械盲检（[verify_factsheet_v2.py](../scripts/verify_factsheet_v2.py)，任错 `exit 1`，并原生兼容 `--read-only` 只读文件系统降级）**：
  1. 彻底废除组合爆炸数字袋与正文表格自白名单，扫描含反引号内联代码的全文实质数字；
  2. 零残留未解析占位符 `{{ ... }}`；
  3. 正文引用的记录 ID/备案号 100% 命中 `factsheet.json["pk_index"]`；
  4. **实体属性冲突扫描（±20 字窗口 + 自身子串豁免 + 并列括号精确归属消歧）**，100% 拦截张冠李戴且不误杀真实多主体对照句；
  5. `audit_mode != "human_verified"` 时拦截“人工语义复核”等越界宣称；
  6. 校验 `state.json` 无上游 `STALE` 依赖。

---

## 五、人-AI 协同协议与 Swarm 多智能体三档动态调度

### 5.1 Tri-Trigger 人工门禁与 `research-interviewer`
详见 [research-interviewer/SKILL.md](../skills/research-interviewer/SKILL.md) 与 [cff_and_anti_sycophancy.md](../skills/research-interviewer/references/cff_and_anti_sycophancy.md)：
- **Tri-Trigger 三类联合触发**：`T1` 不确定性灰区取 Pareto Top ≤10 批裁；`T2` 法定/安全/合规/橙红危机/隐含分母偏差 >5% **无视 99% AI 置信度无条件停机等人工签发**；`T3` 触及预设 `Kill Criteria` 拉停强制书面签发 `Kill / Pivot` 或问责豁免。
- **标准 6 节点（G0–G5）vs 危机/轻量 `2-Gate Fast-Track`**：融合 `grill-me` Frontier 决策树 + 先查证后发问 + 推荐选项 + `/speckit.clarify` 每答即时落盘；紧急或 T1 任务自动折叠为 ≤2 轮交互（保留 T2 熔断权）；高风险 G4 启用 **Buçinca `Update` CFF（禁一键同意）** 及针对强立场高管的**非对抗反顺从四步法**（Steelman 逆向必成条件 → 外部参考类基率镜像 → 5%–10% 最小证伪实验 → 问责豁免书面落盘）。

### 5.2 Swarm 三档动态路由与 90%/10% 跨宿主移植层
详见 [swarm_and_relay.md](../skills/quant-core/references/swarm_and_relay.md) 与 6 张标准角色卡（[01_coordinator.md](../roles/01_coordinator.md) 至 [06_readonly_verifier.md](../roles/06_readonly_verifier.md)）：
- **Tier 1（单 Agent 线性流，1×–4×）**：单表/强串行/危机突发，绝不强开 Swarm；
- **Tier 2（Hub-and-Spoke Subagents，6×–10×）**：广度多源切片解析与压缩；
- **Tier 3（Blackboard Swarm + 1+4+2 单写者目录锁，12×–20×）**：未过 G0 严禁 spawn；1 Coordinator + 4 专职生产（Data-Hygiene / Domain Benchmarker / Quant Modeler / Executive Writer）+ 2 独立风控（有限红军 ACH Challenger + 绝对只读冷启动 Verifier）；
- **90%/10% 跨宿主复用**：同一份纯文件内核经 [export_adapters.py](../scripts/export_adapters.py) 一键导出四宿主薄适配包；非持久 1 小时回收云沙箱通过 [pack_relay.py](../scripts/pack_relay.py) 走 `Ephemeral Relay`（`relay_snapshot.zip` / `≤2KB` 胶囊）实现零历史冷启动盲检。

---

## 六、六大聚焦可插拔 Domain Pack 全景矩阵

所有域包严格遵守统一 4 资产极简规范（`pack.yaml` + `confounders_and_rules.yaml` + `[可选] solvers/` + `golden_eval.yaml`），零侵入 Core Kernel：

| 企业域包 | 默认轨与核心本体 / 认证指标 | 核心混杂掩码与二元硬规则 | 外部版本锁 (`reference_version_lock`) | 核心算子与标志性防线 |
| :--- | :--- | :--- | :--- | :--- |
| **1. [competitive_benchmarking](../domain_packs/competitive_benchmarking/pack.yaml)**<br>*(竞品与对标分析 — 独立一等域)* | **Track A（常触发低 $N$ `M-Audit`）**；Peer Group 能力矩阵、份额/集中度 `Decimal` 复算、经营验证阶梯 `E0–E6` 绑定最低证据 `S–Z` | **混杂**：CAS/IFRS/US GAAP 跨准则、财年错位、M&A 并表；<br>**硬规则**：覆盖不全禁称全盘 `CRn/HHI`、`not_found != 0`、三元分离禁伪综合总分、分母 $\le 0$ 禁算比率 | Peer List 快照、会计准则版次、财报基准期 | L0 低 $N$ `M-Audit` 口径桥 + 三表恒等配平 + PDF 物理页码溯源（立足 FAST / IBCS / Hebbia） |
| **2. [strategy_management](../domain_packs/strategy_management/pack.yaml)**<br>*(企业战略与经营分析)* | **Track A（支持低 $N$ `M-Audit`）**；MECE Issue-Tree、ROIC Driver Tree、EBITDA/PVM 价值桥、Shift-Share（行业 $\beta$ vs 自身 $\alpha$） | **混杂**：一次性损益、价格/销量/结构耦合、行业周期混入自身 $\alpha$；<br>**硬规则**：FAST 三层隔离、禁算法代定多目标战略权重 | 经营基准期、会计准则、行业基准指数版本 | L0 PVM 守恒桥 + 确定性资本配置情景表 + 承重假设 Pre-mortem |
| **3. [public_opinion](../domain_packs/public_opinion/pack.yaml)**<br>*(企业舆情与社媒情报)* | **Track A**；AMEC 7 层 + 三层矩阵（Hub/Spoke/KOS vs UGC）；Buzz / SoV / NSS / 深度 / 半衰期 | **混杂**：水军 CIB、大促/代言/抽奖脉冲、算法曝光偏置；<br>**硬规则**：DISARM 战术定性、隐私/匿名主体禁猜实名 | 抓取时间窗、DISARM 版次、营销活动日历 | L0 均匀随机零模型 + 四口径稳健性 + 异常峰值 Top-5 原帖钻取 + 橙/红危机 T2 熔断 |
| **4. [china_appliance_market_access](../domain_packs/china_appliance_market_access/pack.yaml)**<br>*(中国家电国内市场准入)* | **Track A**；三层准入（强制法规 → 国补/政采白名单 → 渠道与送装履约）；去马甲实付价带、单台贡献毛利与回收期 | **混杂**：AVC vs GfK 断层、渠道**型号马甲/一机多码**、吊牌价 vs 国补实付价、南北气候水质、逆向退换与垫资利息；<br>**硬规则（一票否决）**：CCC + 新版强制 GB 能效/安全/EMC + **SRRC（Wi-Fi/蓝牙/24&60GHz 雷达）** + **2026 国补 6 类/仅 1 级** + 重点县 ≥85% 覆盖 | 2026–2027 强标切换断崖（`GB 12021.2-2025` 2026-06-01/旧证 09-01 撤、`GB 30720-2025`、`GB 4343.1-2024`、`GB 4706.1-2024`、`GB 12021.4-2026`）、2026 国补政策（6 类/仅 1 级/15%/上限 1500 元） | L0 实跑引擎 [hard_rule_evaluator.py](../domain_packs/china_appliance_market_access/solvers/hard_rule_evaluator.py) + [unit_access_economics.py](../domain_packs/china_appliance_market_access/solvers/unit_access_economics.py)（单台贡献毛利与国补退坡三情景） |
| **5. [esg_sustainability](../domain_packs/esg_sustainability/pack.yaml)**<br>*(ESG 与可持续发展)* | **Track A（低 $N$ 为主）**；GHG Protocol Scope 1/2/3 + ISSB S1/S2 + CSRD 双重实质性 + ISSA 5000；总量/强度/成熟度三元分离 | **混杂**：运营控制权 vs 股权比例漂移、Spend vs Activity 混算、**>3× 扩围跃变与 >5% 隐含分母错位**；<br>**硬规则**：`anti_greenwashing_claim_guard`（一票否决碳抵消宣称产品零碳） | IPCC AR6 GWP、排放因子年份、并表边界快照 | L0 `cross_period_jump_guard` + `implied_denominator_reconciler`（无视 99% 置信度触发 T2）+ 碳单位防混加 |
| **6. [innovation_management](../domain_packs/innovation_management/pack.yaml)**<br>*(创新管理与研发组合)* | **Track B（主旁路）+ Track A（专利辅）**；ISO 56002 + Stage-Gate + H1/H2/H3（70-20-10）+ TRL | **混杂**：幸存者偏差、内部乐观偏差、专利件数“创新剧场”；<br>**硬规则**：禁无历史数据硬算单点 NPV，必须附外部参考类基率区间 | IPC/CPC 与 WIPO Schmoch 对照表、参考类基率快照 | L0 Discovery-Driven 逆向利润表 + 外部基率校准 + 预设 `Kill Criteria` 与强立场反顺从四步法 |

> **中国家电国内市场准入 L0 认证单台贡献毛利公式**（见 [unit_access_economics.py](../domain_packs/china_appliance_market_access/solvers/unit_access_economics.py)）：
> $$\text{单台贡献毛利} = P_{\text{国补前成交}} \times \left(1 - r_{\text{平台扣点}} - r_{\text{后台返利}} - r_{\text{退货折损}}\right) - C_{\text{BOM}} - C_{\text{送装一体}} - C_{\text{国补垫资利息}}$$
> 同步叠加硬规则输出的认证/改型/网点前置 CAPEX 与刚性周期，输出“有国补 / 额度耗尽 / 退坡空窗”三情景回收期。

---

## 七、六大通用 Harness 适配矩阵与极限红队压测闭环

### 7.1 六大通用 Agent Harness 适配矩阵

| 维度 | **豆包工作 / 扣子空间** | **Claude Code CLI** | **腾讯 WorkBuddy** | **OpenAI Codex CLI** | **Manus / Antigravity** | **L0 保底内核** |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **规则与技能加载** | [system_prompt_compact.md](../adapters/doubao_work/system_prompt_compact.md) + `SKILL.md` | [CLAUDE.md](../CLAUDE.md) + `.claude/agents/*.md` + `SKILL.md` | [CODEBUDDY.md](../CODEBUDDY.md) + `.workbuddy/skills/` | [AGENTS.md](../AGENTS.md) + `.codex/agents/*.toml` + `SKILL.md` | 原生 `SKILL.md` + Workspace Rules | 薄 `AGENTS.md` + `agentskills.io` 三层渐进技能 |
| **存储与沙箱现实** | **Compact Mode（≤14/20 文件、`workspace.sqlite`、分片 <16MB、1h 回收）** | Standard Mode，全权本地 Python | Standard Mode，目录安全围栏 | Standard Mode，默认断网（禁运行时 `pip install`） | Standard / Compact 按需切换 | Python 3.9+ 纯标准库 + 内联 SVG，零外网/零 GPU |
| **门禁硬拦截** | `GATE_FAILED` + 强贴完整回执 | **`PreToolUse/PostToolUse` Hooks（[hook_gate.py](../adapters/claude_code/hook_gate.py) 严返 `exit 2`）** | `allowed-tools` 只读锁 + `exit 1` | 只读沙箱 `--read-only` 优雅降级 + `exit 1` | `exit 1` + Verifier 审核门 | `verify_factsheet_v2.py` 任错 `exit 1` + 五步新鲜回执 |
| **多智能体与盲检** | T1/T2 线性或并行；T3/盲检走 **`Ephemeral Relay`（`pack_relay.py`）** | Subagent 冷启动盲检 + Agent Teams（实验态不支持 `/resume`） | 原生 Subagent + Agent Teams | Multi-Agent Subagents（`multi_agent = true`）+ 只读 `verifier.toml` | Wide Research / 原生 Blackboard Swarm | 单写者目录锁 + `_control/board.jsonl` + 跨会话冷启动 |

### 7.2 极限红队压力测试与零依赖自动化验证闭环（`ST-1` 至 `ST-5`）

本仓库 `tests/` 已将全部核心压测、纯标准库隔离验证与 8 项毒化攻击沉淀为可重复执行的零依赖 `unittest` 套件（在仓库根目录执行 `python3 -m unittest discover -s tests -v` 即可复现）：

| 压测代号 | 极端业务与宿主场景 | 机械防线与闭环验证结果 | 终态 |
| :--- | :--- | :--- | :---: |
| **ST-1 · 舆情 × 豆包弱沙箱** | 大体积 GB18030 混杂 CSV + 坏行 + 20 文件上限 + 2 小时突发危机 | Compact Mode（框架 ≤8、总计 ≤14 < 20、零 WAL/SHM）+ Chunked Ingest + `2-Gate Fast-Track` + `stratified_audit_v2` 负向先行断言与防伪 `audit_mode` | **`PASS`** |
| **ST-2 · 竞品对标与战略 × 低 $N=4$** | 4 家跨准则/跨财年主体 + 高风险实体属性错写与 8 项数字毒化攻击 | $N_{\text{eff}}<15$ 自动禁用 `split_sample/dowhy` 切入 `M-Audit` + `verify_factsheet_v2` 100% 拦截自由数/表格自白名单/反引号/假主键/实体属性错写/STALE | **`PASS`** |
| **ST-3 · ESG × 99% 高置信度地雷** | 数字 99% 忠于原件，但暗藏 Scope 3 扩围 39×、隐含分母差 18%、碳抵消宣称“产品零碳” | `cross_period_jump_guard`（>3× 阻 CAGR）+ `implied_denominator_reconciler`（>5% 抛 `TRIGGER_T2_REQUIRED`）+ `anti_greenwashing_claim_guard` 一票否决 | **`PASS`** |
| **ST-4 · 家电准入 × 2026 强标/国补断崖** | 2026-07 拟上市 500L 含 60GHz 雷达冰箱（旧标 `0.85 kWh`、县城覆盖 62%），业务部按 2025 旧国补+吊牌价报 42% 虚高 ROI | `reference_version_lock` 拦截版本穿越 + `hard_rule_evaluator.py` 亮 4 枚红牌 `FAIL` (`exit 1`) + `unit_access_economics.py` 重算 ROI 转负触发 T3 止损（合规 `0.52 kWh` 版返 `PASS`） | **`PASS`** |
| **ST-5 · 创新管理 × 零历史 + 强立场高管 + 非持久沙箱** | 已投入巨额沉没成本的 H3 项目零历史营收，要求论证追加投入；云沙箱 1h 回收 | Track B 显式旁路 + 非对抗反顺从四步法 + `pack_relay.py` 输出 `relay_snapshot.zip` / `≤2KB` 状态胶囊跨会话冷启动盲检 | **`PASS`** |

---

## 八、关键外部参考文献与权威标准索引

- **开放技能与多宿主 Agent Harness**：[Agent Skills (`agentskills.io`)](https://agentskills.io) | [AGENTS.md](https://agents.md) | [Anthropic Multi-Agent Research System](https://www.anthropic.com/engineering/multi-agent-research-system) | [Claude Code Agent Teams](https://code.claude.com/docs/en/agent-teams) | [OpenAI Codex CLI](https://github.com/openai/codex) | [腾讯 WorkBuddy](https://workbuddy.cn) | [扣子空间](https://space.coze.cn) | [obra/superpowers](https://github.com/obra/superpowers) | [Manus Context Engineering](https://manus.im/blog/Context-Engineering-for-AI-Agents-Lessons-from-Building-Manus)
- **人-AI 交互与认知强制**：[mattpocock/skills (`grill-me`)](https://github.com/mattpocock/skills) | [github/spec-kit (`/speckit.clarify`)](https://github.com/github/spec-kit) | [MADEVAL Pre-Mortem Skill](https://github.com/MADEVAL/Pre-Mortem-Skill) | [Data Formulator 2](https://github.com/microsoft/data-formulator) | [WaitGPT (`arXiv:2408.01703`)](https://arxiv.org/abs/2408.01703) | [Horvitz Mixed-Initiative](https://erichorvitz.com)
- **Swarm / 多智能体拓扑与实证边界**：[Google AI Co-Scientist (`arXiv:2502.18864`)](https://arxiv.org/abs/2502.18864) | [Microsoft Magentic-One (`arXiv:2411.04468`)](https://arxiv.org/abs/2411.04468) | [Blackboard LLM (`arXiv:2507.01701`)](https://arxiv.org/abs/2507.01701) | [Blackboard Data Science (`arXiv:2510.01285`)](https://arxiv.org/abs/2510.01285) | [UC Berkeley MAST (`arXiv:2503.13657`)](https://arxiv.org/abs/2503.13657) | [Scaling Agent Systems (`arXiv:2512.08296`)](https://arxiv.org/abs/2512.08296) | [Sycophancy in MAD (`arXiv:2509.23055`)](https://arxiv.org/abs/2509.23055)
- **数据契约、清理对齐与科学方法论**：[DuckDB](https://duckdb.org) | [ODCS (`datacontract.com`)](https://datacontract.com) | [Pandera](https://pandera.readthedocs.io) | [dbt-audit-helper](https://github.com/dbt-labs/dbt-audit-helper) | [DVC](https://dvc.org) | [Dagster SDAs](https://docs.dagster.io/concepts/assets/software-defined-assets) | [Splink](https://github.com/moj-analytical-services/splink) | [OpenRefine](https://openrefine.org) | [Cleanlab](https://github.com/cleanlab/cleanlab) | [pdfplumber](https://github.com/jsvine/pdfplumber) | [Pint](https://pint.readthedocs.io) | [Simonsohn et al. (2020) SCA](https://doi.org/10.1038/s41562-020-0912-z) | [Nosek et al. (2018) Preregistration](https://doi.org/10.1073/pnas.1708274114) | [PyWhy DoWhy](https://www.pywhy.org/dowhy/) | [AgentCDM (`arXiv:2508.11995`)](https://arxiv.org/abs/2508.11995)
- **六大聚焦企业域硬标准与权威公开平台**：
  - *竞品对标与战略*：[Spetzler DQ](https://www.sdg.com) | [FAST Standard](https://www.fast-standard.org) | [IBCS (ISO 24896)](https://www.ibcs.com) | [Hebbia](https://www.hebbia.com)
  - *舆情*：[AMEC](https://amecorg.com) | [DISARM](https://disarm.foundation)
  - *ESG*：[GHG Protocol](https://ghgprotocol.org) | [ISSB IFRS](https://www.ifrs.org) | [ISSA 5000](https://www.iaasb.org) | [Climatiq](https://www.climatiq.io)
  - *中国家电国内市场准入*：[全国标准信息公共服务平台](https://std.samr.gov.cn) | [国家标准全文公开系统](https://openstd.samr.gov.cn) | [全国认证认可信息公共服务平台 CNCA](https://cx.cnca.cn) | [中国能效标识网](https://www.energylabel.com.cn) | [中国水效标识网](https://www.waterlabel.org.cn) | [CQC](https://www.cqc.com.cn) | [威凯检测 CVC](https://www.cvc.com.cn) | [国家发改委 NDRC](https://www.ndrc.gov.cn) | [商务部 MOFCOM](https://www.mofcom.gov.cn) | [中国家用电器协会 CHEAA](https://www.cheaa.com) | [奥维云网 AVC](https://www.avc-mr.com)
  - *创新管理*：[ISO 56002](https://www.iso.org) | [Stage-Gate](https://www.stage-gate.com) | [PatentsView](https://patentsview.org) | [The Lens](https://www.lens.org) | [WIPO IP Statistics](https://www.wipo.int/ipstats/)
