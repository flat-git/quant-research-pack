---
name: quant-core
description: >
  定量研究与多表数据分析主工作流。Use when 用户提供 CSV、TSV、SQLite、JSON 或业务导出明细，要求开展竞品对标、企业战略拆解、舆情/社媒监测、中国家电国内市场准入、ESG 审计或零历史新品假设验证，并需要可追溯数据对账、多口径检验与结构化报告；Do NOT use for 纯文字润色、概念问答、一次性简单算术或无数据核验需求的常规代码开发。
---

# Quant Core · 通用定量研究工作流内核

> **定位**：基于纯文件系统控制面与 Python 3.9+ 标准库脚本，驱动从只读数据探针、可逆清洗对齐、Pilot 方法筛选到模板编译复核的端到端研究流程。

## 一、按阶段加载参考文档（避免一次全量加载）

1. **S0–S5 状态转移、8 类声明式门禁、低样本开关与 Track B 旁路**：[state_machine_and_gates.md](references/state_machine_and_gates.md)
2. **S2 四层可逆清洗、规则对齐、PDF 算术核对与三项守恒桥**：[reversible_alignment.md](references/reversible_alignment.md)
3. **输入契约速查（6 类 JSON/YAML 最小样例）**：[io_contracts.md](references/io_contracts.md)（完整字段表见 `docs/schemas.md`；端到端演示 `examples/appliance_orders/run_demo.py` 仅源码仓库提供）
4. **T1/T2/T3 多 Agent 动态路由、单写者分工与跨会话中继**：[swarm_and_relay.md](references/swarm_and_relay.md)
5. **协作技能（按技能名调用）**：范围澄清与反顺从访谈加载 `research-interviewer`；商业文稿与模板编译加载 `executive-writer`。
6. **六个可插拔领域配置（`domain_packs/`）**：
   - `competitive_benchmarking`、`strategy_management`、`public_opinion`、`esg_sustainability`、`innovation_management`：当前提供声明式 YAML 规则、混杂清单与评估用例，复用 `scripts/` 通用门禁；
   - `china_appliance_market_access`：除声明式 YAML 外，另内置可运行 L0 求解器 `solvers/hard_rule_evaluator.py` 与 `solvers/unit_access_economics.py`。

---

## 二、标准执行顺序（理顺初始化与探针先后）

```text
① 准备与探针：用推荐默认值/草稿参数运行 init_study.py（或先对原件跑只读探针）
             → 运行 eda_probe_v2.py（加 --stage-table 暂存干净行，坏行隔离到 01_staged/ 或 sqlite）
② 合并澄清：加载 research-interviewer，带探针事实卡用单张 G0+G1 批卡（≤4 题）一次确认决策目标、
           受众边界、Track A/B、档位 T1/T2/T3 与核心口径 → 即时回写 _control/study_spec.yaml
           （若轨道/档位调整，可改 spec 或 init_study.py --force 重建）
③ Track A 主路径：
   S2 清洗对齐：编写 02_mappings/align_rules.json → 运行 align_apply.py 自动生成对齐表与 bridge_spec.json
               → 运行 conservation_bridge.py（防扇出 + 行数 + 金额守恒，失败返回 exit 1）
   S3 Pilot 冻结：百行内试跑候选方法并淘汰低信噪比项 → 按 N_eff 锁定统计档位
               → 调用 state_and_gates.py --action approve --statement "<人类原话>" 冻结 spec_sha256
   S4 确定性深算：先跑领域二元硬规则 → 按 N_eff 档位计算模型/多口径/零模型 → 规则分类跑 stratified_audit_v2.py
               → 物化 04_analysis/factsheet.json → 跑 state_and_gates.py --action check_gates
③' Track B 旁路（零历史前沿提案）：跳过 S2 与统计 Pilot，执行 S1-B 假设/参考基率 → S3-B 冻结 Kill Criteria
                               → S4-B 逆向利润表 + 最小验证实验 → 物化 factsheet.json
④ S5 编译与独立复核：executive-writer 编写 report.tpl.md → compile_report.py 编译 MD 与离线 HTML
                   → 独立冷启动（或单会话显式降级）运行 verify_factsheet_v2.py --isolation-level <level>
                   → 必要时执行 G4 压力检视 → G5 签发并记入 _control/abandoned_and_decisions.md
```

### 六类定量方法簇速配（Track A · S3 Pilot 筛选）
面对数据先依探针特征选候选方法，用短小 `pilot_*.py` 实测信噪比后输出《能支撑 / 有限支撑 / 淘汰》清单：
- **M-Net（关系网络与级联）**：有向中心性、Louvain 模块度 $Q$（$Q < 0.15$ 可作为单核广播、无明显圈层割据的证据）、共参与二分图 Jaccard、响应时延 CDF（缺中间跳链路不画多跳树）。
- **M-Panel（分层面板与角色分型）**：核心平衡面板（默认完整周期活跃 ≥80%）、双口径渗透率热力图（全量 vs 纯净/原创）、公开阈值角色分型（各组加总等于总主体数 $N$）。
- **M-Ops（节律与机制指纹）**：时/分/秒卡点率对照均匀随机零模型（如 `:00/:30` 基线 `3.3%`、`:00–:02` 基线 `5.0%`、周末 `28.6%`；时间戳被截断则直接淘汰）。
- **M-Time（时序与子语境漂移）**：显性脉冲活动掩码 + 四口径稳健性对照（核心面板 / 全量 / 纯净子集 / 剔除脉冲，四口径同向方可称稳健趋势）+ 异常峰值 Top-5 原文核查。
- **M-Signal（弱信号与五维评分卡）**：高层首提至扩散的提前期（Lead Time）+ 0–2 分 × 5 维评分 + 必配 2–3 个负向营销噪声对照。
- **M-Dist（集中度与非参数分布）**：总额-冲销-净额恒等桥 + CRn/HHI（覆盖不全不称全市场 CRn/HHI，匿名缺失须分报占比）+ 偏度比（均值/中位数）`> 2.0` 时改用中位数/IQR/P90 并淘汰普通 OLS。

---

## 三、Standard Mode 与 Compact Mode 存储契约

| 逻辑层 | Standard Mode（本地 CLI / 桌面端） | Compact Mode（≤20 文件云沙箱，如豆包工作） | Compact 物理文件数 |
| :--- | :--- | :--- | :---: |
| **控制面** | `_control/study_spec.yaml`、`_control/state.json`、`_control/abandoned_and_decisions.md`、`[T2/T3] _control/board.jsonl` | 仅 3 文件（原始清单并入 `state.json`，T1 不建 `board.jsonl`） | 3 |
| **原始输入** | `00_raw/<files>`（原始目录只读，清单存 `_control/raw_manifest.json`） | `00_raw/<part_01..k>`（>16MB 分片上传并记录分片与合并哈希） | 1–4 *(输入)* |
| **清洗与底表** | `01_staged/`（含 `quarantine_rejects.csv`）+ `02_mappings/` + `03_aligned/` + `04_analysis/tables/` | 统一存于单文件 `workspace.sqlite`（`journal_mode=DELETE`，无 `-wal/-shm`） | 1 |
| **事实与回执** | `04_analysis/factsheet.json` + `04_analysis/audit_report.json` | `04_analysis/factsheet.json` + `04_analysis/audit_report.json` | 2 |
| **交付产物** | `05_delivery/figures/` + `report.tpl.md` + `report.md` + `report.html` | 单文件离线 `report.html`（全内联 SVG）+ `[可选] report.md` | 1–2 |
| **物理文件合计** | 随规模展开 | 核心状态+库+HTML 为 7–8 固定产物；含外置规则/模板/分片同目录共约 13–17 个（低于 20 上限，临时规则可放 `/tmp/`） | 约 13–17 |

---

## 四、标准 L0 CLI 参数速查（单一参数事实源）

以下 10 条脚本均仅依赖 Python 3.9+ 标准库；完整输入结构见 [io_contracts.md](references/io_contracts.md) 与 `docs/schemas.md`：

```bash
# 1. 初始化工作区（支持草稿参数先行初始化，后续可改 spec 或 --force 重建）
python3 scripts/init_study.py --workspace <dir> --mode <standard|compact> --track <A|B|hybrid> --tier <T1|T2|T3> --domain <domain_name> [--urgency <normal|crisis>] [--title "<标题>"] [--force]

# 2. 只读探针（自动探测 UTF-8/GB18030、坏行隔离至 01_staged/ 或 sqlite、建议加 --stage-table 供下游直接消费）
python3 scripts/eda_probe_v2.py --workspace <dir> --input <path...> [--chunk-parent <id>] [--date-col <col>] [--entity-col <col>] [--pk-col <col>] [--stage-table <name>] [--format json|markdown]

# 3. 按外置规则执行清洗对齐并自动生成 bridge_spec.json（去重、退款掩码、显式剔除、Crosswalk）
python3 scripts/align_apply.py --workspace <dir> --input <path|sqlite://staged_name> --rules <align_rules.json> [--out-table <name> | --out-csv <path>] [--out-bridge-spec <bridge_spec.json>]

# 4. S2 三项守恒校验（防扇出 + 行数 + 精确 Decimal 金额，未解释残差超容差返回 exit 1）
python3 scripts/conservation_bridge.py --workspace <dir> --raw <path|sqlite://staged_name> --aligned <path|sqlite://aligned_name> --spec <bridge_spec.json> [--out <path>]

# 5. 分层规则抽检（支持完整正则与负向先行断言 (?!...) + 阴性样本 Recall + audit_mode 判定）
python3 scripts/stratified_audit_v2.py --workspace <dir> --mode <sample|score> --input <path|sqlite://table> --rules <audit_rules.yaml> [--text-col <col>] [--id-col <col>] [--n-pos 30] [--n-neg 30] [--seed 20261104] [--require-human]

# 6. 审批冻结 / 范围内补采 / 陈旧检查 / 8 类声明式门禁（approve 须由人类确认后原样传入 --statement）
python3 scripts/state_and_gates.py --workspace <dir> --action approve --statement "<人类原话>" [--approver <name>]
python3 scripts/state_and_gates.py --workspace <dir> --action record_acquisition --source-id <id> --category <cat> [--path <file>] [--url <url>] [--note "<说明>"]
python3 scripts/state_and_gates.py --workspace <dir> --action check_stale [--read-only] [--relay-mode]
python3 scripts/state_and_gates.py --workspace <dir> --action check_gates [--data <path|sqlite://table>] [--gates-input <gates_input.json>] [--only <gate1,gate2>] [--read-only]

# 7. 模板编译（{{ metric.<id> }} / {{ ent.<id>.<attr> }} / {{ table.<id> }} / {{ chart.<id> }} -> MD + 离线内联 SVG HTML）
python3 scripts/compile_report.py --workspace <dir> --template <report.tpl.md> --factsheet <factsheet.json> --out-md <report.md> --out-html <report.html> [--charts-json <path>]

# 8. 六项确定性盲检（必须按真实隔离状态显式传 --isolation-level；单会话务必传 degraded_single_session）
python3 scripts/verify_factsheet_v2.py --workspace <dir> --report <report.md> --factsheet <factsheet.json> [--template <report.tpl.md>] --isolation-level <cold_subagent|ephemeral_relay|degraded_single_session> [--relay-mode] [--out <audit_report.json>] [--read-only]

# 9. 跨会话交接打包 / 还原 / ≤2KB 文本胶囊（unpack 须传 --bundle 与 --expected-bundle-sha256，或显式加 --allow-unverified）
python3 scripts/pack_relay.py --workspace <dir> --action pack --out <relay_snapshot.zip>
python3 scripts/pack_relay.py --workspace <dir> --action unpack --bundle <relay_snapshot.zip> --expected-bundle-sha256 <sha256> --out <new_ws>
python3 scripts/pack_relay.py --workspace <dir> --action capsule [--out <capsule.txt>]

# 10. 多宿主分发包一键导出
python3 scripts/export_adapters.py --target <all|doubao_work|claude_code|workbuddy|codex_cli> --out <dist_dir>
```

---

## 五、交付前五步新鲜核验清单

宣称任务完成或可交付前，必须在最新产物上执行 `IDENTIFY → RUN → READ → VERIFY → CLAIM`：
- [ ] `_control/study_spec.yaml` 已填清决策问题、受众与 `reference_version_lock`（无 `TBD` 或日期占位符），并已通过 `--action approve --statement "<人类原话>"` 冻结；`check_stale` 返回 `exit 0`。
- [ ] Track A 课题已通过 `align_apply.py` + `conservation_bridge.py`（`exit 0`）；Track B 课题已冻结假设台账、外部基率与预设 `Kill Criteria`。
- [ ] 使用规则分类时已运行 `stratified_audit_v2.py`；若 `audit_mode != "human_verified"`，正文不出现“人工语义复核”类措辞。
- [ ] `check_gates` 传入了对应 `gates_input.json`（确认核心门禁为 `passed` 而非 `skipped`），且无未处置的 `TR-R` 触发项。
- [ ] 终稿由 `compile_report.py` 编译，并经 `verify_factsheet_v2.py --isolation-level <真实隔离等级>` 输出新鲜 `audit_report.json`（`passed: true`，`exit 0`）。
