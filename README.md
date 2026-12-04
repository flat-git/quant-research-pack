# Quant Research Pack

一套无定制前端、仅依赖 Python 3.9+ 标准库的定量研究工作流与人机协作脚手架，面向通用 Agent 运行环境（豆包工作 / 扣子空间、Claude Code CLI、腾讯 WorkBuddy / CodeBuddy Code、OpenAI Codex CLI）提供可复用的规则文件、确定性校验脚本、领域配置包和宿主适配层。

- **开源仓库**：`https://github.com/flat-git/quant-research-pack`
- **架构与设计说明**：[docs/architecture-blueprint.md](docs/architecture-blueprint.md)（含实现边界与已知局限）
- **输入格式与 Schema 手册**：[docs/schemas.md](docs/schemas.md)（6 类核心 JSON/YAML 完整字段与最小样例）
- **端到端可运行示例**：[examples/appliance_orders/run_demo.py](examples/appliance_orders/run_demo.py)
- **开源协议**：[MIT License](LICENSE)（零第三方运行依赖，CI 覆盖 Python 3.9 / 3.11 / 3.12）

本包将研究流程收束为“文件控制面 + 双轨状态机（S0–S5）+ 确定性脚本校验 + 可插拔领域配置 + 薄宿主适配层”，适用于需要数据可追溯、多口径稳健性检验与模板化报告编译的商业定量研究任务。

### 独立克隆、一键跑示例与自测（无需 `pip install`）

```bash
git clone https://github.com/flat-git/quant-research-pack.git
cd quant-research-pack

# 1. 一键跑通完整端到端家电订单演示（初始化 -> 探针 -> 规则对齐 -> 守恒 -> 抽检 -> 审批/门禁 -> 编译 -> 校验 -> 中继）
python3 examples/appliance_orders/run_demo.py

# 2. 运行标准库单元测试套件（纯标准库隔离、回归、域包门禁与多宿主导出/Hook 验证）
python3 -m unittest discover -s tests -v
```

---

## 一、五项设计原则

| 原则 | 核心约定 | 对应工程约束 |
| :--- | :--- | :--- |
| **1. 计算、语义与决策分离** | 数值计算、集合关联、守恒核对和硬规则判定交给代码；语义梳理、澄清访谈与文稿起草交给 LLM；业务目标、权重权衡与最终签发由人负责。 | 业务数字由脚本产出并模板绑定；战略多目标权重不由算法代定；二元合规条件不混入连续加权分。 |
| **2. 控制打扰成本，防范顺从** | 脚本可直接查明的事实不问人；高风险节点保留显式确认并呈现反证，拦截敷衍放行（清单见 `scripts/constants.py`）。 | 先跑探针再用单张 G0+G1 批卡（≤4 题）收敛；按 `TR-U / TR-R / TR-K` 分级介入；紧急或 T1 任务走 `2-Gate Fast-Track`。 |
| **3. 可逆清洗、守恒对账与证据封顶** | 保留不可变原始数据，坏行隔离到暂存层，外置对齐规则与人工覆写；关键变换可回溯、可核对。 | `00_raw/` 只读；S2 经 `align_apply.py` 与 `conservation_bridge.py` 验平（失败 `exit 1`）；`not_found != 0`；按最弱证据限制断言强度。 |
| **4. 区分富数据与贫数据轨道** | 有历史数据的分析走统计与对账轨道，无历史数据的新品或前沿立项走假设验证轨道。 | 并立 **Track A**（有效样本 $N_{\text{eff}}<15$ 转向低样本 `M-Audit`）与 **Track B**（假设台账与最小实验），支持 `hybrid`。 |
| **5. 最小公共原语优先** | 核心流程不绑定特定前端、常驻数据库或重型依赖，宿主特有能力收口在适配层。 | L0 核心仅依赖文件系统、Python 3.9+ 标准库与多轮对话；受限云沙箱提供 `Compact Mode`（`workspace.sqlite`，核心固定产物 7–8 文件）。 |

---

## 二、目录结构

```text
quant-research-pack/
├── README.md                          # 使用说明与多宿主快速上手
├── LICENSE                            # MIT License
├── .gitignore                         # Python / SQLite / 临时工作区忽略规则
├── .github/workflows/ci.yml           # Python 3.9 / 3.11 / 3.12 零依赖 CI
├── docs/
│   ├── architecture-blueprint.md      # 架构设计与方法说明（含实现边界与局限）
│   └── schemas.md                     # 6 类输入文件完整字段表与最小可复制样例
├── examples/
│   └── appliance_orders/              # 完整端到端可运行样本（CSV/规则/门禁/模板与 run_demo.py）
├── AGENTS.md                          # 通用 / OpenAI Codex CLI 规则文件
├── CLAUDE.md                          # Claude Code CLI 规则文件（主会话 Coordinator + Hooks exit 2）
├── CODEBUDDY.md                       # 腾讯 WorkBuddy / CodeBuddy Code 规则文件
├── skills/                            # agentskills.io 规范三层渐进技能包
│   ├── quant-core/                    # S0–S5 状态机、守恒核对、IO 契约、多 Agent 与中继
│   ├── research-interviewer/          # 探针后批卡澄清、6 维歧义梳理、TR-U/TR-R/TR-K 与反顺从指引
│   └── executive-writer/              # 商业文稿写作、删除测试、IBCS 图表约定与 report_template.tpl.md
├── roles/                             # 6 张宿主无关标准角色卡（单一事实源，单写者目录分工）
│   ├── 01_coordinator.md              # 主会话承担：人类交互入口与控制面维护
│   ├── 02_data_hygiene.md             # S1/S2 探针、规则对齐与守恒核对
│   ├── 03_domain_benchmarker.md       # 外部标准、版本锁与参考基率整理
│   ├── 04_quant_modeler.md            # S3/S4 Pilot 试跑、硬规则求解、建模与 factsheet.json 生成
│   ├── 05_ach_challenger.md           # 竞争性假设反证与事前验尸检视
│   └── 06_readonly_verifier.md        # 冷启动独立复核（--read-only + 仅写 audit_report.json）
├── domain_packs/                      # 6 个可插拔领域配置包（5 个声明式 YAML + 1 个含 L0 求解器）
│   ├── competitive_benchmarking/      # [声明式配置] 竞品与对标分析（Peer 锁、E0–E6/S–Z、低 N M-Audit）
│   ├── strategy_management/           # [声明式配置] 企业战略与经营分析（Issue-Tree、ROIC、PVM）
│   ├── public_opinion/                # [声明式配置] 企业舆情与社媒情报（AMEC/DISARM、脱敏用例）
│   ├── china_appliance_market_access/ # [配置 + L0 求解器] 中国家电国内市场准入（硬规则与单品经济引擎）
│   ├── esg_sustainability/            # [声明式配置] ESG 与可持续发展（3× 跃变、5% 隐含分母、反漂绿）
│   └── innovation_management/         # [声明式配置] 创新管理与研发组合（默认 Track B + Kill Criteria）
├── scripts/                           # Python 3.9+ 纯标准库脚本集合
│   ├── constants.py                   # 常量、门禁名 ALL_GATE_NAMES、敷衍词清单与 TR-U/TR-R/TR-K
│   ├── yaml_lite.py / units.py / io_utils.py / common.py  # YAML/量纲/IO/聚类/ASOF 工具与兼容门面
│   ├── gates_engine.py                # 8 类声明式门禁实现引擎
│   ├── init_study.py                  # Standard / Compact 双模工作区初始化
│   ├── eda_probe_v2.py                # 只读探针、坏行隔离至 01_staged/、Chunked Ingest、N_eff 定档
│   ├── align_apply.py                 # 按外置规则去重/掩码/剔除/Crosswalk 并自动产出 bridge_spec.json
│   ├── conservation_bridge.py         # 防扇出、行数与精确 Decimal 金额守恒检查（失败 exit 1）
│   ├── stratified_audit_v2.py         # 完整正则与阴性样本 Recall 分层抽检及 audit_mode 标记
│   ├── state_and_gates.py             # 审批校验、范围内补采、陈旧锁检查与门禁 CLI
│   ├── compile_report.py              # {{ metric }}/{{ ent }}/{{ table }}/{{ chart }} 编译与离线 HTML
│   ├── verify_factsheet_v2.py         # 6 项确定性复核（含 --isolation-level 与 --read-only）
│   ├── pack_relay.py                  # relay_snapshot.zip 与 ≤2KB 胶囊跨会话交接
│   └── export_adapters.py             # 四宿主分发包导出器（带路径重叠守卫与自动技能路径重写）
├── adapters/                          # 各宿主薄配置适配层
│   ├── claude_code/                   # settings.json + hook_gate.py (exit 2) + 5 个下游 agents/*.md
│   ├── doubao_work/                   # Compact 运行提示词与云沙箱操作指引
│   ├── workbuddy/                     # WorkBuddy / CodeBuddy 复核技能模板与配置说明
│   └── codex_cli/                     # config.toml.example + 6 个 agents/*.toml
└── tests/                             # 标准库 unittest 端到端、回归、域包门禁与 Hook 验证套件
```

---

## 三、快速上手（按宿主）

### 路径 A · 豆包工作 / 扣子空间（Compact Mode，实测总文件数低于 20 上限）

> **Compact 文件数口径**：核心状态（`_control/` 3 文件）+ `workspace.sqlite` + `factsheet.json` / `audit_report.json` + 离线 `report.html` 为 **7–8 个固定产物**；若连同外置规则 JSON/模板/输入分片全部放在同一工作区目录，总计约 **13–17 个文件**（仍低于 20 上限；如需更宽裕配额，可将临时规则 JSON 与模板放在 `/tmp/`）。

1. **本地导出紧凑包**（生成 `doubao_quant_starter.zip`，内含豆包专用提示词、脚本与 `docs/schemas.md`，不含 Codex 章节）：
   ```bash
   python3 scripts/export_adapters.py --target doubao_work --out ./dist
   ```
2. **配置指令、上传并解压脚本包**：
   - 将 `./dist/doubao_work/system_prompt_compact.md` 粘贴至豆包工作/扣子空间的专家指令框；
   - 上传 `doubao_quant_starter.zip` 与原始数据（单文件 >16MB 时分片为 `part_01.csv, part_02.csv` 上传），并在沙箱中解压脚本包至 `/tmp/qpack`（解压到 `/tmp` 以尽量避开工作区 20 文件配额；具体是否计入配额随平台沙箱实现而异，需实测确认）：
   ```bash
   unzip -q doubao_quant_starter.zip -d /tmp/qpack
   ```
3. **以 Compact Mode 跑通 S0–S2 主链**：
   - 先初始化工作区并跑探针（加 `--stage-table` 隔离坏行并暂存干净行）；
   - **在运行 `align_apply.py` 前**，先参照 `/tmp/qpack/docs/schemas.md`（或源码仓库的 `examples/appliance_orders/align_rules.json`）编写规则文件（建议放 `/tmp/align_rules.json` 不占用工作区文件配额），再执行对齐与守恒：
   ```bash
   python3 /tmp/qpack/scripts/init_study.py --workspace ./ws --mode compact --track A --tier T1 --domain china_appliance_market_access --urgency crisis
   python3 /tmp/qpack/scripts/eda_probe_v2.py --workspace ./ws --input ./ws/00_raw/part_01.csv ./ws/00_raw/part_02.csv --chunk-parent raw_main --stage-table orders
   # 先按 /tmp/qpack/docs/schemas.md 编写 /tmp/align_rules.json，再执行对齐与守恒：
   python3 /tmp/qpack/scripts/align_apply.py --workspace ./ws --input sqlite://staged_orders --rules /tmp/align_rules.json --out-table aligned_orders --out-bridge-spec /tmp/bridge_spec.json
   python3 /tmp/qpack/scripts/conservation_bridge.py --workspace ./ws --raw sqlite://staged_orders --aligned sqlite://aligned_orders --spec /tmp/bridge_spec.json
   ```
   - 中间表统一存于 `workspace.sqlite`（无 `-wal/-shm` 边车），成稿通过 `compile_report.py` 输出内联 SVG 单文件离线 `report.html`。
4. **跨会话交接与冷启动复核（应对容器回收）**：
   ```bash
   # 旧会话收口打包，记录输出 JSON 中的 bundle_sha256（轻量任务可用 --action capsule 导出 ≤2KB 文本胶囊）
   python3 /tmp/qpack/scripts/pack_relay.py --workspace ./ws --action pack --out ./relay_snapshot.zip
   ```
   在新会话中**同时上传 `doubao_quant_starter.zip`（解压到 `/tmp/qpack`）与 `relay_snapshot.zip`**，传入带外 `bundle_sha256`（若省略则须显式加 `--allow-unverified`）并在复核时加 `--relay-mode`：
   ```bash
   python3 /tmp/qpack/scripts/pack_relay.py --workspace ./ws_verify --action unpack --bundle ./relay_snapshot.zip --expected-bundle-sha256 <bundle_sha256> --out ./ws_verify
   python3 /tmp/qpack/scripts/state_and_gates.py --workspace ./ws_verify --action check_stale --read-only --relay-mode
   python3 /tmp/qpack/scripts/verify_factsheet_v2.py --workspace ./ws_verify --report ./ws_verify/05_delivery/report.md --factsheet ./ws_verify/04_analysis/factsheet.json --isolation-level ephemeral_relay --relay-mode --out ./ws_verify/04_analysis/audit_report.json
   ```

---

### 路径 B · Claude Code CLI（主会话 Coordinator + Hooks `exit 2` + 5 个下游 Subagent）

1. **导出并复制到目标研究目录**（导出器会自动把技能引用重写至 `.claude/skills/` 并排除 `export_adapters.py`）：
   ```bash
   python3 scripts/export_adapters.py --target claude_code --out ./dist
   cp -R ./dist/claude_code/. /path/to/your-study-repo/
   cd /path/to/your-study-repo
   ```
   导出目录包含 `CLAUDE.md`、`.claude/settings.json`（挂载 `PreToolUse/PostToolUse` 钩子 `.claude/hooks/hook_gate.py`，默认不启用实验性 `Agent Teams`）、`.claude/skills/`、5 个下游 `.claude/agents/*.md`（主会话直接担任 Coordinator，不作 subagent）、`scripts/` 与 `domain_packs/`。
2. **启动 Claude Code**：
   ```bash
   claude
   ```
   - 主会话在跑完探针后使用 `AskUserQuestion` 呈交合并批卡，将用户确认回写 `_control/study_spec.yaml`；
   - `hook_gate.py` 使用 `shlex` 命令拆解、保护 `audit_report.json` 与 `state.json` 并默认 fail-closed，未通过校验直接写 `05_delivery/report.md` / `report.html` 时返回 `exit 2`；
   - S5 委派 `readonly-verifier`（配置 `disallowedTools: Write, Edit`，跑 `check_stale`/`check_gates` 加 `--read-only`；注意其工具白名单仍含 `Bash`，属尽力而为的工程与规程防线，而非硬性只读隔离）；如需 `T3` 多成员协同，可自行设置 `CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS=1`（实验特性不支持 `/resume`）。

---

### 路径 C · 腾讯 WorkBuddy / CodeBuddy Code 与 OpenAI Codex CLI

一次导出全部四个宿主的分发包：
```bash
python3 scripts/export_adapters.py --target all --out ./dist
```
- **腾讯 WorkBuddy / CodeBuddy Code**：将 `./dist/workbuddy/` 复制到工作区根目录。导出包同时包含 `.workbuddy/skills/`（腾讯 WorkBuddy）与 `.codebuddy/skills/` + `CODEBUDDY.md`（CodeBuddy Code）。复核技能做确定性脚本（`--read-only`）与模型语义复核（非人工审计）；注意 `allowed-tools` 在主流 CLI 语义下是免确认授权而非工具限制。
- **OpenAI Codex CLI**：将 `./dist/codex_cli/` 复制到工作区根目录（含 `AGENTS.md`、`.agents/skills/`、`.codex/config.toml.example`、`.codex/agents/*.toml`、`scripts/`、`domain_packs/`）。注意项目级 `.codex/config.toml` 仅在受信任项目中生效，多 Agent 键名（如 `multi_agent`/`max_threads`）视 Codex CLI 版本而定，复核命令加 `--read-only` 并由主会话存档最终 `audit_report.json`。

---

## 四、控制面与完整 CLI 速查

所有研究共享统一控制面：3 个常驻文件（`_control/study_spec.yaml`、`_control/state.json`、`_control/abandoned_and_decisions.md`）+ 1 个按需黑板（`[T2/T3] _control/board.jsonl`）。6 类输入文件完整字段见 [docs/schemas.md](docs/schemas.md)。

```bash
# S0 初始化（standard 完整目录 | compact 单文件 workspace.sqlite）
python3 scripts/init_study.py --workspace <dir> --mode <standard|compact> --track <A|B|hybrid> --tier <T1|T2|T3> --domain <domain_name> [--urgency <normal|crisis>] [--title "<标题>"] [--force]

# S1 只读数据探针（编码探测、坏行隔离至 01_staged/ 或 sqlite、--pk-col 重复检查、--stage-table 暂存干净行）
python3 scripts/eda_probe_v2.py --workspace <dir> --input <path...> [--chunk-parent <id>] [--date-col <col>] [--entity-col <col>] [--pk-col <col>] [--stage-table <name>] [--format json|markdown]

# S2 按外置规则去重/掩码/剔除/Crosswalk 并自动生成 bridge_spec.json
python3 scripts/align_apply.py --workspace <dir> --input <path|sqlite://staged_name> --rules <align_rules.json> [--out-table <name> | --out-csv <path>] [--out-bridge-spec <bridge_spec.json>]

# S2 三项守恒检查（防扇出、行数、精确 Decimal 金额守恒，任一失败返回 exit 1）
python3 scripts/conservation_bridge.py --workspace <dir> --raw <path|sqlite://staged_name> --aligned <path|sqlite://aligned_name> --spec <bridge_spec.json> [--out <path>]

# S2/S4 分层抽检（完整正则/负向先行断言、阴性样本 Recall 与 audit_mode 检查）
python3 scripts/stratified_audit_v2.py --workspace <dir> --mode <sample|score> --input <path|sqlite://table> --rules <audit_rules.yaml> [--text-col <col>] [--id-col <col>] [--n-pos 30] [--n-neg 30] [--seed 20261104] [--require-human]

# S3/S4/S5 审批冻结（须由人类确认后原样传入 --statement）、范围内补采、陈旧检查与 8 类声明式门禁
python3 scripts/state_and_gates.py --workspace <dir> --action approve --statement "<人类原话>" [--approver <name>]
python3 scripts/state_and_gates.py --workspace <dir> --action record_acquisition --source-id <id> --category <cat> [--path <file>] [--url <url>] [--note "<说明>"]
python3 scripts/state_and_gates.py --workspace <dir> --action check_stale [--read-only] [--relay-mode]
python3 scripts/state_and_gates.py --workspace <dir> --action check_gates [--data <path|sqlite://table>] [--gates-input <gates_input.json>] [--only <gate_names>] [--read-only]

# S5 模板编译（{{ metric.<id> }} / {{ ent.<id>.<attr> }} / {{ table.<id> }} / {{ chart.<id> }} -> MD + 离线 HTML）
python3 scripts/compile_report.py --workspace <dir> --template <report.tpl.md> --factsheet <factsheet.json> --out-md <report.md> --out-html <report.html> [--charts-json <path>]

# S5 机械核查（必按真实环境传 --isolation-level；单会话务必传 degraded_single_session）
python3 scripts/verify_factsheet_v2.py --workspace <dir> --report <report.md> --factsheet <factsheet.json> [--template <report.tpl.md>] --isolation-level <cold_subagent|ephemeral_relay|degraded_single_session> [--relay-mode] [--out <audit_report.json>] [--read-only]

# 跨会话交接（unpack 须传 --bundle 与 --expected-bundle-sha256，或显式加 --allow-unverified）
python3 scripts/pack_relay.py --workspace <dir> --action pack --out <relay_snapshot.zip>
python3 scripts/pack_relay.py --workspace <dir> --action unpack --bundle <relay_snapshot.zip> --expected-bundle-sha256 <sha256> --out <new_ws>
python3 scripts/pack_relay.py --workspace <dir> --action capsule [--out <capsule.txt>]

# 多宿主分发包一键导出
python3 scripts/export_adapters.py --target <all|doubao_work|claude_code|workbuddy|codex_cli> --out <dist_dir>
```

---

## 五、交付前验证约定（`verification-before-completion`）

声明成果“已通过”或“可交付”前，应在最新产物上重新执行校验并核对原始输出：
1. **IDENTIFY**：明确本次要运行的校验命令和目标文件；
2. **RUN**：重新运行 `state_and_gates.py --action check_stale` 与 `verify_factsheet_v2.py --isolation-level <真实隔离等级>`（修改终稿或事实库后旧回执即作废）；
3. **READ**：读取完整退出码和 `04_analysis/audit_report.json`；
4. **VERIFY**：确认 `exit_code == 0`、`passed == true`、`stale == false`、`violations == []`；
5. **CLAIM**：仅依据本次最新回执给出结论。

---

## 六、开源许可（MIT License）

本项目采用 [MIT License](LICENSE)（`Copyright (c) 2026 flat-git`）。详细架构说明与已知局限参见 [docs/architecture-blueprint.md](docs/architecture-blueprint.md)。
