# 多 Agent 分档路由、单写者分工与跨会话中继

本文件是 `quant-core` 的协同执行与跨宿主交接规范。原则：**按任务复杂度分档决定是否启用多 Agent，不在单表或强串行任务上无谓增加协调成本；明确各角色目录写权限边界；不夸大各宿主沙箱的隔离能力。**

---

## 一、T1 / T2 / T3 三档动态路由

外部实证研究（UC Berkeley MAST、Google/MIT 多 Agent 扩展研究、多智能体辩论迎合评测）表明：无中心化网状沟通会放大误差，强串行耦合任务强开多 Agent 往往效率倒退，同源自由辩论容易产生从众迎合，且多 Agent 的 Token 开销明显高于单会话。因此严格按三档路由：

| 任务档位 | 适用场景 | 拓扑与预算参考 | 启用约束 |
| :--- | :--- | :--- | :--- |
| **T1 · 单 Agent 线性流** | 单表/单域、强串行排错、快速 EDA、突发舆情（2h 响应）、低中风险 | 单会话 + 本地脚本（1×–4×） | 不开多 Agent；配合 `2-Gate Fast-Track`；单会话复核时 `verify_factsheet_v2.py` 必须传 `--isolation-level degraded_single_session` |
| **T2 · 主控 + 并行子代理** | 多文档抽取、多主体/多平台广度资料采集、独立切片解析 | Hub-and-Spoke（6×–10×） | 子代理只回写各自切片并返回短路径指针；主会话统一运行 S2 守恒桥与 S5 复核 |
| **T3 · 中心化协调 + 共享文件黑板 + 独立复核** | 多源异构融合、外部硬标准对标、高杠杆资本/合规决策 | 主会话 Coordinator + `_control/board.jsonl` + 专职角色（12×–20×） | 未完成 G0+G1 范围确认不启动并行角色；严格按角色卡执行单写者目录锁；S5 由冷启动复核角色独立核查 |

---

## 二、六张标准角色卡的单写者目录分工（与各宿主适配一致）

角色定义以 `roles/01_coordinator.md` 至 `roles/06_readonly_verifier.md` 为单一事实源（T3 如需拆分独立写手，可另加载 `executive-writer` 独占 `05_delivery/report.*`）：

| 角色卡 | 承担方式与定位 | 唯一可写路径 | 关键边界说明 |
| :--- | :--- | :--- | :--- |
| `roles/01_coordinator.md` | **主会话承担**（Claude Code 中不是 subagent）；人类唯一入口 | `_control/*`（T1/T2 无专职写手时可写 `05_delivery/report.tpl.md` 并调用 `compile_report.py`） | 不直接写重度清洗/建模脚本；不代填 `--statement` |
| `roles/02_data_hygiene.md` | S1/S2 探针、清洗对齐与守恒核对 | `01_staged/*`（含 `quarantine_rejects.csv`）、`02_mappings/*`、`03_aligned/*`（Compact 写 `workspace.sqlite` 清洗表） | 不改 `00_raw/`；不写 `04_analysis/` 或 `_control/` |
| `roles/03_domain_benchmarker.md` | 外部标准、版本锁与参考类基率整理 | `00_raw/external_*`（仅追加）、`04_analysis/tables/external_benchmarks.*` | 不写 `02_mappings/`；不跑 `hard_rule_evaluator.py` |
| `roles/04_quant_modeler.md` | Pilot 筛选、硬规则求解、建模与 `factsheet.json` 物化 | `04_analysis/scripts/*`、`04_analysis/tables/*`（含 `hard_rules_*`，排除 `external_benchmarks.*`、`ach_matrix.csv`、`redteam_notes.md`）、`04_analysis/factsheet.json`、`05_delivery/figures/*` | 不改 `03_aligned/`；不写 `05_delivery/report.md/.html` |
| `roles/05_ach_challenger.md` | 有限红军（T3 或命中 `TR-R` 时启用） | `04_analysis/tables/ach_matrix.csv`、`04_analysis/tables/redteam_notes.md` | 不写 `_control/*`；不改上游代码、底表或报告 |
| `roles/06_readonly_verifier.md` | S5 冷启动独立复核 | 仅通过 `verify_factsheet_v2.py` 写 `04_analysis/audit_report.json`（只读沙箱下不写盘） | 跑 `check_stale`/`check_gates` 必加 `--read-only`；不代改任何终稿 |

### 黑板指针规范（`_control/board.jsonl`，仅 T2/T3 启用）
- 每行一条紧凑 JSON，仅传递 `#seq`、路径指针与退出码，不粘贴整张底表或长代码，减少广播上下文开销。

---

## 三、跨宿主适配的诚实边界（90% 共享内核 + 10% 薄适配）

通过 `python3 scripts/export_adapters.py --target <all|doubao_work|claude_code|workbuddy|codex_cli> --out <dist_dir>` 导出各宿主分发包（自动改写技能路径前缀，排除 `export_adapters.py`）：

| 宿主 | 协作与复核机制 | 必须诚实说明的工程边界 |
| :--- | :--- | :--- |
| **Claude Code CLI** | 主会话作 Coordinator + 5 个下游子代理（`.claude/agents/*.md`）；`PreToolUse/PostToolUse` 挂载 `hook_gate.py`（失败返回 `exit 2`）；`CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS` 默认关闭 | `readonly-verifier` 配置了 `disallowedTools: Write, Edit`，但仍需 `Bash` 跑脚本，因此属**工程与规程防线**而非硬性只读隔离；Hook 采用 `shlex` 命令拆解与 fail-closed，但仍依赖不禁用 Hook 的协作约定 |
| **豆包工作 / 扣子空间** | 解压 `doubao_quant_starter.zip` 到 `/tmp/qpack`，走 Compact Mode + `2-Gate Fast-Track` + `pack_relay.py` | 49 个框架脚本解压到 `/tmp/qpack` 以尽量避开工作区 20 文件上限，但具体是否计入配额随平台沙箱实现而异，需实测确认 |
| **腾讯 WorkBuddy / CodeBuddy Code** | 同时导出 `.workbuddy/skills/` 与 `.codebuddy/skills/` + `CODEBUDDY.md`；复核走 `readonly-verifier` 技能 | `allowed-tools` 在主流 CLI 语义下是免确认授权而非工具禁用，且 WorkBuddy 对该字段的支持尚未获官方完整确认；复核仅做确定性脚本 + 模型语义复核（非人工审计） |
| **OpenAI Codex CLI** | `.agents/skills/` + `.codex/agents/*.toml`（含 `name`/`description`）+ `.codex/config.toml.example` | 项目级 `.codex/config.toml` 仅在受信任项目中生效；`multi_agent`/`max_threads` 视 Codex CLI 版本而定；子代理权限可能继承父会话，复核命令加 `--read-only` 并由主会话存档 `audit_report.json` |

---

## 四、跨会话冷启动与 `Ephemeral Relay` 三级降级

针对非持久云沙箱（如闲置 1 小时回收容器、新会话隔离旧磁盘），按宿主能力分三级处理：

1. **Level 1 · 持久目录宿主（Claude Code / Codex / WorkBuddy / Antigravity）——`Phase-Reset`**：
   - 在 S4 → S5 边界通过独立子代理或新会话 `/clear` 冷启动，仅读取 `roles/06_readonly_verifier.md`、`_control/`、`factsheet.json` 与 `report.md`，运行 `verify_factsheet_v2.py --isolation-level cold_subagent`。
2. **Level 2 · 支持文件导入/导出的非持久云沙箱（豆包工作 / 扣子空间 / Manus）——`Ephemeral Relay`**：
   - 阶段收口或容器回收前打包：
     ```bash
     python3 scripts/pack_relay.py --workspace <dir> --action pack --out relay_snapshot.zip
     ```
   - **新开空白会话**：**同时上传 `doubao_quant_starter.zip`（解压到 `/tmp/qpack` 提供脚本）与 `relay_snapshot.zip`**，传入 `pack` 输出的带外 `bundle_sha256`（若无带外哈希须显式加 `--allow-unverified`），并加 `--relay-mode` 执行还原与复核：
     ```bash
     python3 /tmp/qpack/scripts/pack_relay.py --workspace <new_ws> --action unpack --bundle relay_snapshot.zip --expected-bundle-sha256 <bundle_sha256> --out <new_ws>
     python3 /tmp/qpack/scripts/state_and_gates.py --workspace <new_ws> --action check_stale --read-only --relay-mode
     python3 /tmp/qpack/scripts/verify_factsheet_v2.py --workspace <new_ws> --report <new_ws>/05_delivery/report.md --factsheet <new_ws>/04_analysis/factsheet.json --isolation-level ephemeral_relay --relay-mode --out <new_ws>/04_analysis/audit_report.json
     ```
   - **Relay 模式说明**：交接包不包含 `00_raw/` 原件或 `workspace.sqlite`；`--relay-mode`（或检测到 `_control/relay_manifest.json`）下，磁盘缺失的原件记为 `not_in_relay` 不误判陈旧，同时仍严格核验包内全部实际存在文件的 SHA-256。轻量 Track B 任务可用 `--action capsule` 导出 `≤2KB` 纯文本状态胶囊粘贴交接。
3. **Level 3 · 无法跨会话传文件的单会话宿主——`degraded_single_session`**：
   - 显式传入 `--isolation-level degraded_single_session` 运行 `verify_factsheet_v2.py`，如实在 `audit_report.json` 与报告附录中标明“单会话内复核，无独立上下文隔离”，不冒充 `cold_subagent`。
