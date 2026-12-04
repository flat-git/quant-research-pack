# Quant Research Pack · 规则文件（AGENTS.md）

> 面向 OpenAI Codex CLI 与通用 Agent 宿主的常驻规则。保持精简以降低常驻上下文开销；完整流程、参数与输入 Schema 按阶段加载对应技能与文档。

## 1. 五项核心约束
1. **计算、语义与决策分离**：数值计算、集合关联、守恒核对和硬规则判定必须由确定性 Python 脚本完成；LLM 负责语义解析、澄清访谈、假设梳理与文稿撰写；业务目标、战略权重与最终签发归人负责。禁止心算或手抄业务数字，禁止用算法代定多目标战略权重，禁止把二元法定合规条件混入连续加权分。
2. **先探针再发问，控制打扰**：脚本能查明的事实不问人；高风险节点保留显式确认并呈现反证，紧急或 T1 轻量任务使用 `2-Gate Fast-Track`。
3. **可逆清洗与守恒对账**：`00_raw/` 只读不改，坏行隔离到 `01_staged/quarantine_rejects.csv`（Compact 写库表）；S2 必须通过防扇出、行数与金额三项守恒检查；坚持 `not_found != 0`、三元分离、最弱证据封顶（弱于 `B` 不标 `holds`）与模板编译绑定。
4. **双轨执行**：有历史数据走 `Track A`（有效样本量 $N_{\text{eff}} < 15$ 转向低样本 `M-Audit`，并在 `gates_input.json` 如实声明 `requested_methods` 接受 `low_n_guard` 校验）；无历史数据的新品或前沿提案走 `Track B` 假设台账旁路；支持 `hybrid`。
5. **纯标准库与双模存储**：核心脚本仅依赖 Python 3.9+ 标准库；受限云沙箱（≤20 文件）使用 `compact` 模式（中间表收拢进 `workspace.sqlite`）。

## 2. 控制面、审批与触发器约定
- **控制面（3+1 文件）**：`_control/study_spec.yaml`（目标、口径与 `reference_version_lock`）、`_control/state.json`（状态、哈希陈旧锁、`audit_mode`）、`_control/abandoned_and_decisions.md`（淘汰与签发日志）、`[T2/T3 按需] _control/board.jsonl`（多 Agent 指针通信）。
- **审批校验（需协作遵守）**：`state_and_gates.py --action approve --statement "<人类原话>"` 按 `scripts/constants.py` 中的 `RUBBER_STAMP_PHRASES` 拦截敷衍确认并检查占位符；Agent 必须原样转述人类给出的实质确认，禁止代填或虚构。仅 `acquisition_scope` 白名单内补采不破坏 `spec_sha256`。
- **三类人工触发器（与任务档位 `T1/T2/T3` 区分）**：
  - `TR-U`（不确定性灰区）：按影响降序取 Pareto Top ≤10 交人批裁；
  - `TR-R`（法定与实质性红线）：涉及强制法规、安全/合规、隐含分母偏差 >5%、高杠杆权衡或橙红危机时，即使置信度高也暂停等人工签发；
  - `TR-K`（预设止损质询）：触及预设 `Kill Criteria` 时暂停并记录书面决策或豁免理由。

## 3. 流程路由与脚本索引
- **核心阶段**：`S0–S1`（草稿初始化 → 只读探针 `eda_probe_v2.py` → G0+G1 合并批卡确认口径）→ `S2`（规则对齐 `align_apply.py` → 三项守恒 `conservation_bridge.py`）→ `S3`（Pilot 试跑淘汰 → `state_and_gates.py` 冻结）→ `S4`（确定性建模、抽检 `stratified_audit_v2.py`、8 类门禁 `check_gates`、生成 `factsheet.json`）→ `S5`（模板编译 `compile_report.py` → 独立复核 `verify_factsheet_v2.py` → 签发；跨会话交接用 `pack_relay.py`）。
- **按阶段加载技能（按技能名调用，避免写死路径）**：
  - 核心状态机、守恒核对、完整 CLI 参数与输入契约：`quant-core`（含 `references/io_contracts.md`）
  - 范围澄清、歧义梳理与反顺从访谈：`research-interviewer`
  - 商业文稿撰写、删除测试与模板编译：`executive-writer`
- **参考文档与领域配置**：完整输入字段见 `docs/schemas.md`，完整 CLI 参数见 `quant-core` 技能，端到端示例见 `examples/appliance_orders/run_demo.py`（仅源码仓库提供），6 个领域配置位于 `domain_packs/{competitive_benchmarking,strategy_management,public_opinion,china_appliance_market_access,esg_sustainability,innovation_management}/`，角色分工见 `roles/01_coordinator.md` 至 `roles/06_readonly_verifier.md`。

## 4. 交付前五步新鲜核验（`verification-before-completion`）
声明阶段完成或成果可交付前，必须在最新产物上依次执行：
1. **IDENTIFY** 明确待检脚本与目标文件路径；
2. **RUN** 现场重跑 `state_and_gates.py --action check_stale` 与 `verify_factsheet_v2.py --isolation-level <level>`（单会话务必传 `degraded_single_session`，改稿后旧回执即作废）；
3. **READ** 完整读取退出码与 `04_analysis/audit_report.json`；
4. **VERIFY** 确认 `exit_code == 0`、`passed == true`、`stale == false`、`violations == []`；
5. **CLAIM** 仅依据刚读取的新鲜回执作结论。

## 5. Codex CLI 运行提示
- 默认按断网沙箱假设执行，运行期间不执行 `pip install`，全部核心流程使用标准库脚本与离线内联 SVG HTML。
- 项目级 `.codex/config.toml` 仅在 Codex 受信任项目下生效；多 Agent 配置项（如 `multi_agent`、`max_threads`）及子代理沙箱继承规则因 Codex CLI 版本而异，复核命令建议加 `--read-only` 并由主会话落盘最终 `audit_report.json`。
