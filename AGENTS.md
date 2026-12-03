# Quant Research Pack · 根宪法（AGENTS.md）

> 跨宿主通用定量研究常驻宪法（Codex CLI / 通用 Agent Harness 入口）。保持极薄以防上下文腐烂；完整方法、清洗守恒与交互细则按需从 `skills/`、`domain_packs/` 与 `roles/` 渐进加载。

## 1. 五条第一性原理红线（不可妥协）
1. **A1 三引擎物理分工**：确定性代码独占算术、集合关联、守恒校验、硬规则与求解；LLM 独占语义解析、苏格拉底访谈、假说、反证与叙事；人类独占目标函数（错判不对称代价）、价值权衡与最终问责。**严禁 LLM 心算或手抄任何业务数字；严禁算法代定战略权重；严禁将二元法定硬红线混入连续加权总分。**
2. **A2 注意力稀缺与反顺从**：探针绝对前置（代码/数据可自证之事严禁问人）；低风险给出推荐默认一键过，高风险与承重假设必须启用建设性摩擦（Buçinca `Update` CFF 禁一键同意、先 Steelman 再反证）；危机或 T1 轻量任务走 `2-Gate Fast-Track`。
3. **A3 可逆性、守恒律与最弱木桶**：`00_raw/` 绝对只读不可变；S2 对齐必须过防扇出、行数、总量/实付价三守恒桥（任一失败 `exit 1`）；强制四元缺失（`not_found != 0`）、三元分离（`quantity/maturity/evidence`）与最弱证据封顶（`weakest_grade < B` 禁标 `holds`）。
4. **A4 双轨现实**：富数据命题走 `Track A`（有效样本量 $N_{\text{eff}} < 15$ 自动切低 $N$ `M-Audit`，代码级禁用 `Split-Sample/DoWhy`）；零历史前沿提案走 `Track B` 假设-知识台账旁路；允许单项目 `hybrid` 混用。
5. **A5 最小公分母可移植**：L0 核心严守文件系统 + Python 3.9+ 标准库 + 多轮对话；弱云沙箱（≤20 文件，如豆包工作）强制启用 `compact` 模式（中间表收拢至单文件 `workspace.sqlite`，框架自产 ≤8 文件、含分片原件总计 ≤14/20）。

## 2. 控制面、防敷衍审批与 Tri-Trigger 停机规则
- **3 核心控制文件 + 1 按需黑板**：
  - `_control/study_spec.yaml`：业务目标、口径、外部版本锁（`reference_version_lock`）与冻结单一源（仅 Coordinator 回写）。
  - `_control/state.json`：S0–S5 状态、内容哈希陈旧锁（`STALE`）、`audit_mode` 与门禁回执（核心脚本/Coordinator 维护）。
  - `_control/abandoned_and_decisions.md`：追加式淘汰、红队反证与人工签发日志（只追加不篡改）。
  - `[按需] _control/board.jsonl`：仅 Tier 2/3 多智能体协作启用，引用产物仅传 `#seq` 与路径指针，禁贴整表。
- **禁敷衍审批**：门禁审批仅输入 `继续/好的/是/可以/ok/yes/continue/go` 等空洞确认词时，`state_and_gates.py --action approve` 强制 `exit 1` 拦截；须给出实质口径/取舍/签发说明。
- **范围内自由补采**：仅 `acquisition_scope` 预批白名单内补采资料不破坏冻结 `spec_sha256`；越界必须重批。
- **Tri-Trigger 停机三触点**：`T1` 不确定灰区按业务权重取 Pareto Top ≤10 批量人裁；`T2` 法定/安全/合规/橙红危机/高杠杆权重哪怕 AI 置信度 99% 也无条件停机等人工签发；`T3` 触及预设 `Kill Criteria` 强停并书面签发 `Kill/Pivot` 或豁免理由。

## 3. S0–S5 双轨状态机速览
| 阶段 | 核心动作 | 必过机械门禁 / 关键产物 |
| :--- | :--- | :--- |
| **S0 决策立项** | `Decision-Grill`（定轨/定档/Fast-Track） | `init_study.py` + `study_spec.yaml` 初稿 |
| **S1 探针定界** | 只读探针 + 外部版本锁（Track B 抽 BP 假设） | `eda_probe_v2.py` + 6 维歧义扫盲 |
| **S2 可逆对齐** | 清洗、实体归一、五维口径对齐（Track B 跳过） | `conservation_bridge.py` 三守恒桥 `exit 0` |
| **S3 Pilot 冻结** | 试跑淘汰 + 按 $N_{\text{eff}}$ 锁定统计档位与方案 | `state_and_gates.py --action approve` 冻结哈希 |
| **S4 双轨深算** | Track A 硬规则→零模型/多口径；Track B 逆向测算 | `stratified_audit_v2.py` + `factsheet.json` |
| **S5 盲检交付** | 模板编译 + 冷启动盲检 + Pre-mortem 签发 | `compile_report.py` + `verify_factsheet_v2.py` 全绿 |

## 4. 防幻觉源头编译与 `verification-before-completion` 五步新鲜铁律
- **编译期数字+实体双绑定**：`report.tpl.md` 中所有 KPI、实体规范属性与底表必须使用 `{{ metric.<id> }}`、`{{ ent.<id>.<attr> }}` 与 `{{ table.<id> }}`，经 `scripts/compile_report.py` 确定性渲染，严禁自由手抄数字。
- **机械盲检零容忍**：成稿后必须运行 `scripts/verify_factsheet_v2.py` 核验孤立数字（含反引号内代码）、未解析占位符、主键 `pk_index`、实体 ±20 字互斥属性冲突、伪人工抽检宣称与上游 `STALE` 资产；任一违规强制 `exit 1`，严禁带红灯交付。
- **五步新鲜回执（缺一不可）**：在宣称“已完成/通过/可交付”前，必须对最新文件严格执行并贴出原始终端输出：
  1. **IDENTIFY**：明确待验脚本命令与目标产物路径；
  2. **RUN**：现场重新运行对应校验（任何微调编辑均使旧回执立即作废）；
  3. **READ**：完整读取退出码与 `audit_report.json` / `reconciliation_bridge.json`；
  4. **VERIFY**：确认 `exit_code == 0`、`passed == true`、`stale == false`、`violations == []`；
  5. **CLAIM**：仅依据本次新鲜回执作结论，严禁凭记忆或口头保证宣称通过。

## 5. 渐进披露路由索引（按阶段按需读取）
- **核心引擎（状态机/清洗守恒/Swarm/Relay）**：`skills/quant-core/SKILL.md`
- **人机访谈（`grill-me`/歧义扫盲/CFF 反顺从）**：`skills/research-interviewer/SKILL.md`
- **商业写作（去 AI 腔/删除测试/IBCS 模板编译）**：`skills/executive-writer/SKILL.md`
- **六大聚焦 Domain Pack**：`domain_packs/{competitive_benchmarking,strategy_management,public_opinion,china_appliance_market_access,esg_sustainability,innovation_management}/pack.yaml`
- **六张标准角色卡**：`roles/01_coordinator.md` 至 `roles/06_readonly_verifier.md`

## 6. 标准 L0 确定性脚本速查（严禁编造未定义参数）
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

## 7. Codex CLI / 断网沙箱与多 Agent 补充约束
- 默认无外网，严禁运行时执行 `pip install`；全部核心分析与离线 HTML/SVG 导出均走 L0 纯 Python 标准库。
- 启用多智能体时加载 `.codex/agents/*.toml`（`multi_agent = true`），采用 Hub-and-Spoke 调度：Root 负责聚合 `_control/board.jsonl` 并在 S5 拉起只读 `verifier` 冷启动盲检；非持久云沙箱或无法隔离上下文时，用 `pack_relay.py` 打包交接或显式标注 `degraded_single_session`。
