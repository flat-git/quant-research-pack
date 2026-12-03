# Quant Research Pack · WorkBuddy 根宪法（CODEBUDDY.md）

> 腾讯 WorkBuddy / CodeBuddy 常驻项目宪法。保持极薄以防 Context Rot；按阶段渐进读取 `.workbuddy/skills/`（即 `skills/`）、`domain_packs/` 与 `roles/`。

## 1. 五条第一性原理红线
1. **A1 三引擎分工**：确定性 Python 代码独占算术、集合关联、守恒校验、二元硬规则与求解；LLM 独占语义解析、访谈、假说、反证与叙事；人类独占目标函数、价值权衡与最终问责。**严禁 LLM 心算或手抄业务数字；严禁算法代定战略权重；严禁将二元法定硬红线混入连续加权总分。**
2. **A2 探针前置与反顺从**：先跑 `eda_probe_v2.py` 亮事实卡再发问；低风险给推荐默认一键过，高风险与承重假设必须开建设性摩擦（Buçinca `Update` CFF 禁一键同意、先 Steelman 再反证）；紧急或轻量任务走 `2-Gate Fast-Track`。
3. **A3 可逆与三守恒**：`00_raw/` 绝对只读不可变；S2 对齐必须过防扇出、行数、总量/实付价三守恒桥（`exit 1` 阻断）；坚持四元缺失（`not_found != 0`）、三元分离、最弱证据封顶（弱于 `B` 禁标 `holds`）与数字+实体双绑定。
4. **A4 双轨现实**：富数据走 `Track A`（$N_{\text{eff}} < 15$ 自动切换低 $N$ `M-Audit`）；零历史提案走 `Track B` 假设-知识台账旁路；支持单项目 `hybrid`。
5. **A5 最小公分母可移植**：核心脚本严守 Python 3.9+ 纯标准库；跨端交接至云沙箱时支持 `compact` 模式（`workspace.sqlite`，框架 ≤8 文件、总计 ≤14/20）与 `pack_relay.py`。

## 2. WorkBuddy 专属目录安全围栏与 Agent Teams 规则
- **目录安全围栏（Workspace Fence）**：
  - 所有读写严格限定在当前研究工作区（`--workspace <dir>`）内，严禁越界触碰宿主机其他目录、企微本地缓存或未登记共享盘；原始输入须先放入 `00_raw/` 并设为只读基准。
  - 对外交付企微/Office 报告前，必跑 `state_and_gates.py --action check_gates`（内置 `sample_audit_and_pii_guard`），拦截手机号、身份证号、邮箱等 PII 泄漏。
- **只读 Verifier 权限锁（`allowed-tools`）**：
  - S5 盲检必须加载 `adapters/workbuddy/verifier_readonly_skill.md`（配置 `allowed-tools` 只读白名单），严禁 Verifier 修改上游清洗表、分析脚本或 `report.tpl.md`；仅允许生成 `04_analysis/audit_report.json` 并开具退回工单。
- **Agent Teams 单写者协同铁律**：
  - 启用 WorkBuddy Agent Teams（Tier 2/3）前，必须先通过 G0 `Decision-Grill` 并冻结 `_control/study_spec.yaml`。
  - 严格按 `roles/01_coordinator.md` 至 `roles/06_readonly_verifier.md` 执行单写者目录锁，严禁两成员并发写同一文件；共享任务面板仅同步 `#seq` 与产物路径指针，全部人机门禁提问统一收口至 Coordinator（$O(K) \to O(1)$）。

## 3. 控制面、S0–S5 门禁与源头编译
- **控制面**：`_control/study_spec.yaml`、`_control/state.json`、`_control/abandoned_and_decisions.md`、`[按需] _control/board.jsonl`。
- **禁敷衍审批与 Tri-Trigger**：审批仅输入 `继续/好的/是/可以/ok/yes/continue/go` 时 `state_and_gates.py --action approve` 强制 `exit 1` 拦截；`T1` 灰区取 Pareto Top ≤10、`T2` 法定/橙红危机哪怕 99% 置信度也强制停机、`T3` 触及 `Kill Criteria` 强停书面签发。
- **源头编译禁手抄**：`report.tpl.md` 全部 KPI、实体属性与底表须写为 `{{ metric.<id> }}`、`{{ ent.<id>.<attr> }}`、`{{ table.<id> }}`，由 `compile_report.py` 确定性编译生成 `report.md` 与单文件离线 `report.html`。
- **防伪抽检与机械盲检**：`state.json` 标为 `audit_mode: "rule_only"` 时，正文严禁出现“人工语义复核”字样；`verify_factsheet_v2.py` 扫描含反引号全文、主键 `pk_index`、实体 ±20 字互斥属性冲突与 `STALE` 资产，任错 `exit 1`。

| 阶段 | 核心动作 | 必过门禁 / 关键产物 |
| :--- | :--- | :--- |
| **S0 决策立项** | `Decision-Grill`（定轨/定档/Fast-Track） | `init_study.py` + `study_spec.yaml` 初稿 |
| **S1 探针定界** | 只读探针 + 外部版本锁（Track B 抽 BP 假设） | `eda_probe_v2.py` + 6 维歧义扫盲 |
| **S2 可逆对齐** | 四层清洗、马甲/实体归一与灰区批裁（Track B 跳过） | `conservation_bridge.py` 三守恒桥 `exit 0` |
| **S3 Pilot 冻结** | 试跑淘汰 + 按 $N_{\text{eff}}$ 定统计档位与方案冻结 | `state_and_gates.py --action approve` 冻结哈希 |
| **S4 双轨深算** | Track A 硬规则→零模型/多口径；Track B 逆向测算 | `stratified_audit_v2.py` + `factsheet.json` |
| **S5 盲检交付** | 模板编译 + 只读盲检 + Pre-mortem 签发 | `compile_report.py` + `verify_factsheet_v2.py` 全绿 |
- **跨端换班交接**：阶段切换前确保 `_control/state.json` 已落盘；需移交豆包工作等非持久云沙箱或归档复核时，调用 `pack_relay.py` 输出单文件 `relay_snapshot.zip` 或 `≤2KB` 文本胶囊。

## 4. `verification-before-completion` 五步新鲜回执铁律
任何里程碑或企微/HTML 终稿交付前，必须对最新文件按序完成并贴出终端回执：
1. **IDENTIFY** 明确待检脚本与目标产物路径；
2. **RUN** 现场重跑 `verify_factsheet_v2.py` 与 `state_and_gates.py --action check_stale`；
3. **READ** 完整读取退出码与 `audit_report.json`；
4. **VERIFY** 确认 `exit 0`、`passed: true`、`stale: false`、`violations: []`；
5. **CLAIM** 仅引用刚读到的新鲜回执作结论，严禁口头保证。

## 5. 渐进技能索引与标准 CLI
- 技能包：`skills/quant-core/SKILL.md` | `skills/research-interviewer/SKILL.md` | `skills/executive-writer/SKILL.md`
- 六大聚焦域：`domain_packs/{competitive_benchmarking,strategy_management,public_opinion,china_appliance_market_access,esg_sustainability,innovation_management}/pack.yaml`
- 标准角色卡：`roles/01_coordinator.md` ~ `roles/06_readonly_verifier.md`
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
