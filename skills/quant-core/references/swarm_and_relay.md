# Swarm 多智能体动态路由、1+4+2 单写者契约与 Ephemeral Relay

本文件是 `skills/quant-core/SKILL.md` 的 L3 协同与跨宿主移植规范。核心原则：**不迷信多智能体，按实证 Token 经济学动态定档；用“90% 共享纯文件内核 + 10% 宿主薄适配层”实现跨平台零重写复用。**

---

## 一、为何严禁无脑开 Swarm（实证失效红线）

外部生产级评测（UC Berkeley MAST、Google/MIT Scaling Law `arXiv:2512.08296`、多智能体辩论迎合研究 `arXiv:2509.23055`）证明四条反直觉硬边界：
1. **无中心化多 Agent 误差放大高达 `17.2×`** → 必须中心化单入口协调（Coordinator），禁止自由网状互聊。
2. **强串行耦合任务强开多 Agent 反倒退 `39%–70%`** → 强串行脚本排错、单表快速 EDA 必须锁死 Tier 1 单 Agent。
3. **同源模型自由圆桌辩论迎合坍塌 `>80%`** → 禁止同源自由辩论；反证红军必须携带结构化反方任务与代码/底表证据，Verifier 必须零历史冷启动。
4. **多 Agent Token 消耗约 `~15×`** → 仅在上下文隔离收益或并行采集收益远大于协调开销时升级 Tier 2 / Tier 3。

---

## 二、Tier 1 / Tier 2 / Tier 3 动态路由决策表

| 执行档位 | 触发判据 | 拓扑与预算 | 启用角色与防退化约束 |
| :--- | :--- | :--- | :--- |
| **Tier 1 · 单 Agent 线性流** | 单表/单域、强串行耦合、快速 EDA、危机突发（2h 响应）、低中风险 | Single Agent + 沙箱文件（**1×–4×**） | **绝不强开 Swarm**；通过 `state.json` 摘要防遗忘；交付前跑 `verify_factsheet_v2.py` + `Phase-Reset` 或 `Ephemeral Relay` 冷启动盲检 |
| **Tier 2 · Orchestrator-Subagents** | 多文档/多主体/多平台广度采集或同构切片解析（Map-Reduce 扇出） | Hub-and-Spoke（**6×–10×**） | Subagent 充当压缩引擎仅写各自切片并回传路径与短指针；Coordinator 统一汇合跑 S2 三守恒桥与 S5 只读盲检 |
| **Tier 3 · Blackboard Swarm + 盲检/红军** | 多源异构融合 + 外部硬标准对标 + 高杠杆资本/法定合规决策 + 需人类中途动态纠偏 | 中心化 Coordinator + `_control/board.jsonl` + **1+4+2 标准编制**（**12×–20×**） | **未过 G0 `Decision-Grill` 严禁 spawn**；严格单写者目录锁；仅由 Coordinator 对接人类（注意力开销 $O(K) \to O(1)$）；S5 强制冷启动只读 Verifier |

---

## 三、1+4+2 标准角色编制与单写者目录锁契约

六张标准宿主无关角色卡存放在 `roles/01_coordinator.md` 至 `roles/06_readonly_verifier.md`；在 Tier 3 全编制（1+4+2）中，Executive Writer 可独立拆分（加载 `skills/executive-writer/SKILL.md`），在 Tier 1/2 中由 Coordinator 兼任执行：

| 编制定位 | 角色卡路径 | 唯一可写路径（Single-Writer Lock） | 绝对禁止项 |
| :--- | :--- | :--- | :--- |
| **1 · 中枢协调** | `roles/01_coordinator.md` | `_control/`（T1/T2 兼写 `05_delivery/report.*`） | 禁亲自写重度 ETL/深算脚本导致主窗 Context Rot；禁绕过门禁私自放行 |
| **4 · 生产①** | `roles/02_data_hygiene.md` | `01_staged/`、`02_mappings/`、`03_aligned/`（Compact 写 `workspace.sqlite` 清洗表） | **绝对禁改 `00_raw/`**；禁静默吞坏行或绕过 `conservation_bridge.py` |
| **4 · 生产②** | `roles/03_domain_benchmarker.md` | `00_raw/external_*`（仅追加登记）与外部版本锁草案 | 禁改内部已清洗数据；禁引入无来源、无版本日期的外部数字 |
| **4 · 生产③** | `roles/04_quant_modeler.md` | `04_analysis/scripts/`、`04_analysis/tables/`、`04_analysis/factsheet.json`、`05_delivery/figures/` | 禁篡改 `03_aligned/`；禁在 `factsheet.json` 外私传自由 KPI |
| **4 · 生产④** | `skills/executive-writer/SKILL.md` *(T3 独立位；T1/T2 由 Coordinator 兼)* | `05_delivery/report.tpl.md`、`05_delivery/report.md`、`05_delivery/report.html`、`05_delivery/archive/` | 禁二次心算或手抄数字，所有 KPI/实体/底表必须用模板占位符编译 |
| **2 · 风控①** | `roles/05_ach_challenger.md` | `04_analysis/tables/ach_matrix.csv`（仅反证栏）及红军简报 | 禁直接改写上游代码与底表；禁无证据情绪化抬杠或同源迎合 |
| **2 · 风控②** | `roles/06_readonly_verifier.md` | **仅写 `04_analysis/audit_report.json`** | **绝对只读全盘**；零继承 Maker 对话历史；只开具退回工单，严禁代改终稿 |

### 黑板通信规约（`_control/board.jsonl`，仅 T2/T3 启用）
- 每行一条紧凑 JSON：`{"seq": 12, "ts": "...", "from": "quant-modeler", "to": "coordinator", "kind": "deliverable|question|blocker", "refs": ["04_analysis/factsheet.json"], "summary": "..."}`。
- 引用既有消息与大表一律使用 `#seq` 与文件路径指针，严禁在黑板粘贴长表或大段代码，防止广播放大上下文成本。

---

## 四、90%/10% 跨宿主薄调度适配与 Phase-Reset / Ephemeral Relay

同一份 `AGENTS.md` + `skills/` + `roles/` + `scripts/` 构成 **90% 零修改共享内核**，通过 `python3 scripts/export_adapters.py --target <target> --out <dist_dir>` 一键导出各宿主 **10% 薄调度层**：

| 目标宿主 | 10% 薄适配产出 | 多智能体与只读盲检落地方式 |
| :--- | :--- | :--- |
| **Claude Code CLI** | `CLAUDE.md` + `.claude/settings.json` + `.claude/hooks/hook_gate.py`（`exit 2`）+ `.claude/agents/*.md` | Subagent 冷启动 `readonly-verifier`（工具锁死 `[Read, Grep, Glob, Bash]`）；T3 可选 `CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS=1`（实验态不支持 `/resume`，切换前必落盘 `state.json`） |
| **豆包工作 / 扣子空间** | `system_prompt_compact.md` + `doubao_quant_starter.zip` | 强制 `Compact Mode`（≤14/20 文件、`workspace.sqlite`）；T1/T2 走线性或并行流，T3/盲检走下方 **`Ephemeral Relay`** 跨会话冷启动 |
| **腾讯 WorkBuddy** | `CODEBUDDY.md` + `.workbuddy/skills/` + `verifier_readonly_skill.md` | 原生 Subagent + Agent Teams 协同，用 `allowed-tools` 为 Verifier 锁死只读围栏 |
| **OpenAI Codex CLI** | `AGENTS.md` + `.codex/config.toml.example` + `.codex/agents/*.toml` | 启用 `multi_agent = true` 走 Hub-and-Spoke，Root 消费 `board.jsonl` 并拉起只读 `verifier.toml` |
| **Antigravity** | 原生 `.agents/skills/` + `/swarm` Role Cards | 原生 Blackboard Swarm（`@name` + `#seq` + 独立 Monitor + 冷启动 Verifier） |

### 无 Swarm / 1 小时回收云沙箱：`Phase-Reset` 与 `Ephemeral Relay` 三级降级链
针对豆包工作/扣子空间/Manus **1 小时闲置自动回收容器、且新会话隔离旧磁盘**的物理限制，采用零冗余文件的三级降级协议：

1. **Level 1 · 持久目录宿主（Claude Code / Codex / WorkBuddy / Antigravity）——原生 `Phase-Reset`**：
   - 在 **S2 → S4**，特别是 **Maker（S4）→ Verifier（S5）** 边界执行 `/clear` 或新开子会话，冷启动仅读取对应 Role Card + `_control/study_spec.yaml` + `_control/state.json` + `board.jsonl` 末 5 条。
2. **Level 2 · 支持文件导入/导出的非持久云沙箱（豆包工作 / 扣子空间 / Manus）——`Ephemeral Relay`**：
   - 每阶段收口或距容器回收前执行：
     ```bash
     python3 scripts/pack_relay.py --workspace <dir> --action pack --out relay_snapshot.zip
     ```
     自动将 `_control/` + `04_analysis/factsheet.json` + `05_delivery/report.md` + `04_analysis/audit_report.json` 压成单文件交接包（附 SHA-256 校验）。
   - **新开空白会话**上传 `relay_snapshot.zip`，执行 `python3 scripts/pack_relay.py --workspace <new_dir> --action unpack` 后，按 `roles/06_readonly_verifier.md` 执行**真正零历史冷启动盲检**（隔离等级标为 `ephemeral_relay`）。
   - Track B 轻量任务或不便传 zip 时，执行 `python3 scripts/pack_relay.py --workspace <dir> --action capsule`，输出 **≤2KB 纯文本状态胶囊**，直接复制粘贴至新会话接续。
3. **Level 3 · 无法跨会话传文件的极限单会话宿主——`degraded_single_session_audit`**：
   - 先用确定性终端跑 `verify_factsheet_v2.py`（stdout 与退出码不可篡改）；
   - 再于当前会话末开启无记忆角色审核块，仅允许引用 `factsheet.json`、`report.md` 与校验 stdout；
   - 必须在 `audit_report.json` 显式写入 `"isolation_level": "degraded_single_session"`，并在报告附录透明声明“非物理隔离单会话审核”，绝不冒充独立冷启动盲检。
