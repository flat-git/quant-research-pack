# Quant Research Pack · Claude Code 规则文件（CLAUDE.md）

> 面向 Claude Code CLI 的常驻项目规则。保持精简以控制常驻上下文开销；完整流程、CLI 参数与 Schema 按阶段加载对应技能与文档。

## 1. 五项核心约束
1. **计算、语义与决策分离**：数值计算、集合关联、守恒核对和硬规则判定必须由确定性 Python 脚本完成；LLM 负责语义解析、访谈澄清、假设梳理与文稿撰写；业务目标、战略权重与最终签发归人负责。禁止心算或手抄业务数字，禁止用算法代定战略权重，禁止把二元法定合规条件混入连续加权分。
2. **先探针再发问，控制打扰**：脚本能查明的事实不问人；高风险节点保留显式确认并呈现反证，紧急或 T1 轻量任务走 `2-Gate Fast-Track`。
3. **可逆清洗与守恒对账**：`00_raw/` 只读不改，坏行隔离到 `01_staged/quarantine_rejects.csv`（Compact 写库表）；S2 必须通过防扇出、行数与金额守恒检查；坚持 `not_found != 0`、三元分离、最弱证据封顶与模板编译绑定。
4. **双轨执行**：有历史数据走 `Track A`（$N_{\text{eff}} < 15$ 转向低样本 `M-Audit`，并在 `gates_input.json` 如实声明 `requested_methods` 接受 `low_n_guard` 校验）；无历史数据的新品或前沿提案走 `Track B` 旁路；支持 `hybrid`。
5. **纯标准库与双模存储**：核心脚本仅依赖 Python 3.9+ 标准库；需要迁移至受限云沙箱时可使用 `compact` 模式（`workspace.sqlite`）与 `pack_relay.py`。

## 2. 控制面、审批与触发器约定
- **控制面（3+1 文件）**：`_control/study_spec.yaml`、`_control/state.json`、`_control/abandoned_and_decisions.md`、`[T2/T3 按需] _control/board.jsonl`。
- **审批校验（需协作遵守）**：`state_and_gates.py --action approve --statement "<人类原话>"` 按 `scripts/constants.py` 中的 `RUBBER_STAMP_PHRASES` 拦截敷衍确认并检查未填占位符；Agent 必须原样转述人类回复，禁止代填。仅 `acquisition_scope` 白名单内补采不破坏 `spec_sha256`。
- **三类触发器（区分档位 `T1/T2/T3`）**：`TR-U`（灰区取 Pareto Top ≤10 批裁）、`TR-R`（法定/合规/隐含分母偏差 >5%/高杠杆权衡/橙红危机，高置信度下仍暂停等人工签发）、`TR-K`（触及预设 `Kill Criteria` 暂停并书面记账）。

## 3. Claude Code 协作与工程防线
- **主会话担任 Coordinator（不作为 subagent）**：由于 Claude Code 的 subagent 不能再派生 subagent 且不直接与用户交互，主会话直接承担 `roles/01_coordinator.md` 职责，使用 `AskUserQuestion` 交互并按需委派 5 个下游子代理（`data-hygiene`、`domain-benchmarker`、`quant-modeler`、`ach-challenger`、`readonly-verifier`）。
- **Hooks 阻断（尽力而为的纵深防御）**：`.claude/settings.json` 通过 `PreToolUse` / `PostToolUse` 挂载 `.claude/hooks/hook_gate.py`。若在缺少有效 `04_analysis/audit_report.json`、报告哈希不一致或状态为 `STALE` 时直接写入 `05_delivery/report.md` / `report.html`，或试图绕过脚本直接改写 `audit_report.json` / `state.json`，Hook 返回 `exit 2` 拦截。`approve` 须由人类确认执行；禁止通过禁用或修改 Hook 绕过检查，触发 `exit 2` 必须回源修复后重跑编译与校验。
- **冷启动复核 Subagent**：S5 委派 `readonly-verifier` 执行复核（配置 `disallowedTools: Write, Edit`，跑 `check_stale`/`check_gates` 须带 `--read-only`，仅通过 `verify_factsheet_v2.py --isolation-level cold_subagent` 写出 `04_analysis/audit_report.json`）。注意其工具白名单仍含 `Bash`，只读约束属工程与规程防线。
- **Agent Teams（默认关闭）**：仅在 Tier 3 需要多成员协同互审时按需启用 `CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS=1`（实验特性不支持 `/resume`，阶段切换前须确认 `_control/state.json` 已落盘）。

## 4. 流程索引与五步新鲜核验
- **标准阶段与脚本**：`init_study.py` → `eda_probe_v2.py` → `align_apply.py` → `conservation_bridge.py` → `stratified_audit_v2.py` → `state_and_gates.py` → `compile_report.py` → `verify_factsheet_v2.py` → `pack_relay.py`（完整参数见 `quant-core` 技能，输入格式见 `docs/schemas.md`，端到端示例 `examples/appliance_orders/run_demo.py` 与 `README.md` 仅源码仓库提供）。
- **按技能名按需加载**：`quant-core` | `research-interviewer` | `executive-writer`；领域配置见 `domain_packs/`，角色单写者边界见 `roles/01_coordinator.md` 至 `roles/06_readonly_verifier.md`。
- **交付前五步新鲜核验（`verification-before-completion`）**：对最新产物依次执行 **IDENTIFY**（声明脚本与目标）→ **RUN**（重跑 `check_stale` 与 `verify_factsheet_v2.py --isolation-level <level>`，单会话务必用 `degraded_single_session`）→ **READ**（读退出码与 `audit_report.json`）→ **VERIFY**（`exit 0`、`passed: true`、`stale: false`、`violations: []`）→ **CLAIM**（仅依新鲜回执作结）。
