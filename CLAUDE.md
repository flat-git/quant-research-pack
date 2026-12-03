# Quant Research Pack · Claude Code 根宪法（CLAUDE.md）

> Claude Code CLI 常驻项目宪法。保持极薄以防 Context Rot；完整流程、清洗守恒与写作细则按阶段渐进读取 `skills/`、`domain_packs/` 与 `roles/`。

## 1. 五条不可妥协公理红线
1. **A1 三引擎分工**：确定性 Python 代码独占算术、关联、守恒校验、二元硬规则与求解；LLM 独占语义解析、访谈、假说、反证与叙事；人类独占目标函数、价值权衡与最终问责。**严禁 LLM 心算或手抄业务数字；严禁算法代定战略权重；严禁把二元法定硬红线混入连续加权总分。**
2. **A2 探针前置与反顺从**：先跑 `eda_probe_v2.py` 亮事实卡再发问；低风险给推荐默认一键过，高风险与承重假设必须开建设性摩擦（Buçinca `Update` CFF 禁一键同意、先 Steelman 再反证）；危机或 T1 轻量任务走 `2-Gate Fast-Track`。
3. **A3 可逆与三守恒**：`00_raw/` 只读不可变；S2 对齐必须过防扇出、行数、总量/实付价三守恒桥（`exit 1` 阻断）；坚持四元缺失（`not_found != 0`）、三元分离、最弱证据封顶（弱于 `B` 禁标 `holds`）与数字+实体双绑定。
4. **A4 双轨现实**：富数据走 `Track A`（$N_{\text{eff}} < 15$ 自动切换低 $N$ `M-Audit`，禁重型因果/拆分）；零历史提案走 `Track B` 假设-知识台账旁路；支持单项目 `hybrid`。
5. **A5 零依赖可移植**：核心脚本严守 Python 3.9+ 标准库；需交付豆包工作等 ≤20 文件弱云沙箱时，切 `--mode compact`（`workspace.sqlite`，框架 ≤8 文件、总计 ≤14/20）并配合 `pack_relay.py`。

## 2. 控制面、防敷衍审批与 S0–S5 关键门禁
- **控制面（3+1 极简结构）**：`_control/study_spec.yaml`（边界、口径与 `reference_version_lock` 单一源）、`_control/state.json`（状态、哈希陈旧锁与 `audit_mode`）、`_control/abandoned_and_decisions.md`（追加日志）、`[按需] _control/board.jsonl`（T2/T3 黑板）。
- **禁敷衍审批与范围补采**：`state_and_gates.py --action approve` 拦截空洞口头同意（`继续/好的/是/可以/ok/yes/continue/go`）；仅 `acquisition_scope` 白名单内补采不破坏冻结 `spec_sha256`。
- **Tri-Trigger 停机**：`T1` 灰区取 Pareto Top ≤10 批量人裁；`T2` 法定/合规/橙红危机哪怕 AI 置信度 99% 也无条件停机等人工签发；`T3` 触及 `Kill Criteria` 强停并书面签发。
- **源头编译禁手抄**：`report.tpl.md` 中所有 KPI、实体规范属性与底表必须写为 `{{ metric.<id> }}`、`{{ ent.<id>.<attr> }}`、`{{ table.<id> }}`，经 `scripts/compile_report.py` 确定性编译，严禁手写自由 KPI。
- **防伪抽检与机械盲检**：`state.json` 标为 `audit_mode: "rule_only"` 时，正文严禁出现“人工语义复核”字样；`verify_factsheet_v2.py` 扫描含反引号全文、主键 `pk_index`、实体 ±20 字互斥属性冲突与 `STALE` 资产，任错 `exit 1`。

| 阶段 | 核心动作 | 必过门禁 / 关键产物 |
| :--- | :--- | :--- |
| **S0 决策立项** | `Decision-Grill`（定轨/定档/Fast-Track） | `init_study.py` + `study_spec.yaml` 初稿 |
| **S1 探针定界** | 只读探针 + 外部版本锁（Track B 抽 BP 假设） | `eda_probe_v2.py` + 6 维歧义扫盲 |
| **S2 可逆对齐** | 四层清洗、马甲/实体归一与灰区批裁（Track B 跳过） | `conservation_bridge.py` 三守恒桥 `exit 0` |
| **S3 Pilot 冻结** | 试跑淘汰 + 按 $N_{\text{eff}}$ 定统计档位与方案冻结 | `state_and_gates.py --action approve` 冻结哈希 |
| **S4 双轨深算** | Track A 硬规则→零模型/多口径；Track B 逆向测算 | `stratified_audit_v2.py` + `factsheet.json` |
| **S5 盲检交付** | 模板编译 + 冷启动盲检 + Pre-mortem 签发 | `compile_report.py` + `verify_factsheet_v2.py` + Hook 放行 |
- **跨端换班交接**：本地换阶段用 `/clear` 读 `_control/` 3 件套；需将任务交付或同步至豆包工作等非持久云沙箱时，用 `pack_relay.py` 生成单文件 `relay_snapshot.zip` 或 `≤2KB` 状态胶囊。

## 3. Claude Code 专属硬防线：Hooks `exit 2` 与冷启动盲检
- **Hooks `exit 2` 物理阻断（`.claude/settings.json` + `.claude/hooks/hook_gate.py`）**：
  - `PreToolUse / PostToolUse` 自动触发 `hook_gate.py`：若试图写入或交付 `05_delivery/report.md` / `report.html`，而 `04_analysis/audit_report.json` 缺失、`passed != true` 或目标文件 SHA-256 与校验记录不一致（改稿未重检），Hook 向 stderr 输出诊断并**严格返回 `exit 2` 硬拦截**。
  - **严禁绕过、关闭或篡改 Hook 以强行通过**；触发 `exit 2` 必须回溯数据/模板/脚本根因修复并重跑编译与盲检。
- **Subagent 冷启动盲检与 Agent Teams**：
  - S5 必须通过 `.claude/agents/readonly-verifier.md` 启动**零历史冷启动 Subagent**（工具白名单锁死 `[Read, Grep, Glob, Bash]`，**严禁 `Edit/Write`**），仅读 `_control/`、`factsheet.json`、`report.md` 独立执行 `verify_factsheet_v2.py` 并产出 `04_analysis/audit_report.json`。
  - 开启实验性 Agent Teams（`CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS=1`）时严守 `roles/` 单写者目录锁；实验态 Teams 不支持 `/resume`，关键里程碑切换前须确保 `_control/state.json` 完整落盘。
  - 交互访谈优先走原生 `AskUserQuestion` 工具卡片，每答完一题立即回写 `_control/study_spec.yaml`。

## 4. `verification-before-completion` 五步新鲜回执铁律
宣称任何阶段完成或终稿可交付前，必须对最新文件按序执行并贴出原始终端回执：
1. **IDENTIFY** 明确校验命令与目标产物路径；
2. **RUN** 现场重新执行（任何微调编辑均使旧回执立即作废）；
3. **READ** 完整读取 stdout/stderr、退出码与 `audit_report.json`；
4. **VERIFY** 确认 `exit 0`、`passed: true`、`stale: false`、`violations: []`；
5. **CLAIM** 仅依据刚读到的新鲜回执陈述结果，严禁凭记忆宣称通过。

## 5. 渐进技能索引与标准 CLI
- 技能包：`skills/quant-core/SKILL.md` | `skills/research-interviewer/SKILL.md` | `skills/executive-writer/SKILL.md`
- 六大聚焦域：`domain_packs/{competitive_benchmarking,strategy_management,public_opinion,china_appliance_market_access,esg_sustainability,innovation_management}/pack.yaml`
- 标准角色卡：`roles/01_coordinator.md` ~ `roles/06_readonly_verifier.md`（映射 `.claude/agents/*.md`）
```bash
python3 scripts/init_study.py --workspace <dir> --mode <standard|compact> --track <A|B|hybrid> --tier <T1|T2|T3> --domain <domain_name> [--urgency <normal|crisis>]
python3 scripts/eda_probe_v2.py --workspace <dir> --input <path...> [--chunk-parent <id>]
python3 scripts/conservation_bridge.py --workspace <dir> --raw <path|table> --aligned <path|table> --spec <bridge_json>
python3 scripts/stratified_audit_v2.py --workspace <dir> --mode <sample|score> --input <path|table> --rules <rules_file> [--seed 20261104]
python3 scripts/state_and_gates.py --workspace <dir> --action <approve|check_gates|check_stale|record_acquisition>
python3 scripts/compile_report.py --workspace <dir> --template <report.tpl.md> --factsheet <factsheet.json> --out-md <report.md> --out-html <report.html>
python3 scripts/verify_factsheet_v2.py --workspace <dir> --report <report.md> --factsheet <factsheet.json> [--out <audit_report.json>]
python3 scripts/pack_relay.py --workspace <dir> --action <pack|unpack|capsule> [--out <path>]
python3 scripts/export_adapters.py --target <all|doubao_work|claude_code|workbuddy|codex_cli> --out <dist_dir>
```
