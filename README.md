# Quant Research Pack

一套无定制前端、仅依赖 Python 3.9+ 标准库的定量研究工作流与人机协作脚手架，面向通用 Agent 运行环境（豆包工作 / 扣子空间、Claude Code CLI、腾讯 WorkBuddy、OpenAI Codex CLI）提供可复用的规则文件、确定性校验脚本、领域配置包和宿主适配层。

- **开源仓库**：`https://github.com/flat-git/quant-research-pack`
- **架构与设计说明**：[docs/architecture-blueprint.md](docs/architecture-blueprint.md)（含设计边界与已知局限）
- **开源协议**：[MIT License](LICENSE)（零第三方运行依赖，CI 覆盖 Python 3.9 / 3.11 / 3.12）

本包将研究流程收束为“文件控制面 + 双轨状态机（S0–S5）+ 确定性脚本校验 + 可插拔领域配置 + 薄宿主适配层”。在早期内部实践复盘中，仅 `weibo-haier-2026-11` 的人机协作流程作为正向参考，并在此基础上补齐了分类抽检和实体属性核验机制；其余早期不成熟尝试作为负面教训用于设计回归测试。

### 独立克隆与自测（无需 `pip install`）

```bash
git clone https://github.com/flat-git/quant-research-pack.git
cd quant-research-pack

# 运行 4 组共 17 项标准库单元测试（含纯标准库隔离、回归与多宿主导出验证）
python3 -m unittest discover -s tests -v
```

---

## 一、五项设计原则

| 原则 | 核心约定 | 对应工程约束 |
| :--- | :--- | :--- |
| **1. 计算、语义与决策分离** | 数值计算、集合关联、守恒核对和硬规则判定交给代码；语义梳理、澄清访谈与文稿起草交给 LLM；业务目标、权重权衡与最终签发由人负责。 | 业务数字由脚本产出并模板绑定；战略多目标权重不由算法代定；二元合规条件不混入连续加权分。 |
| **2. 控制打扰成本，防范顺从** | 脚本可直接查明的事实不问人；高风险节点保留显式确认并呈现反证，避免“继续/好的”式敷衍放行。 | 先跑探针再发问；低风险给默认推荐项；高风险节点采用显式确认；紧急或简单任务支持 `2-Gate Fast-Track`。 |
| **3. 可逆清洗、守恒对账与证据封顶** | 保留不可变原始数据，外置映射与人工覆写；关键变换可回溯、可核对；区分缺失与零值。 | `00_raw/` 只读；S2 执行防扇出、行数与金额守恒检查（失败返回 `exit 1`）；`not_found != 0`；按最弱证据限制结论表述。 |
| **4. 区分富数据与贫数据轨道** | 有历史数据的分析走统计与对账轨道，无历史数据的新品或前沿立项走假设验证轨道。 | 并立 **Track A**（有效样本 $N_{\text{eff}}<15$ 自动切低样本 `M-Audit`）与 **Track B**（假设台账与最小实验），支持 `hybrid`。 |
| **5. 最小公共原语优先** | 核心流程不绑定特定前端、常驻数据库或重型依赖，宿主特有能力收口在适配层。 | L0 核心仅依赖文件系统、Python 3.9+ 标准库与多轮对话；受限云沙箱提供 `Compact Mode`（`workspace.sqlite`，框架 ≤8 文件，总计 ≤14/20）。 |

---

## 二、目录结构

```text
quant-research-pack/
├── README.md                          # 使用说明与多宿主快速上手
├── LICENSE                            # MIT License
├── .gitignore                         # Python / SQLite / 临时工作区忽略规则
├── .github/workflows/ci.yml           # Python 3.9 / 3.11 / 3.12 零依赖 CI
├── docs/
│   └── architecture-blueprint.md      # 架构设计与方法说明（含实现边界与局限）
├── AGENTS.md                          # 通用 / OpenAI Codex CLI 规则文件
├── CLAUDE.md                          # Claude Code CLI 规则文件（Hooks exit 2 + 冷启动复核）
├── CODEBUDDY.md                       # 腾讯 WorkBuddy 规则文件（目录围栏 + Agent Teams）
├── skills/                            # agentskills.io 规范三层渐进技能包
│   ├── quant-core/                    # S0–S5 双轨状态机、守恒检查、8 类门禁、多 Agent 与中继
│   ├── research-interviewer/          # grill-me 式访谈、6 维歧义梳理、Tri-Trigger 与反顺从指引
│   └── executive-writer/              # 商业文稿写作规范、IBCS 图表约定与可编译 report_template.tpl.md
├── roles/                             # 6 张宿主无关标准角色卡（单写者目录分工）
│   ├── 01_coordinator.md              # 人类交互入口与控制面维护
│   ├── 02_data_hygiene.md             # S1/S2 数据探针、清洗对齐与守恒核对
│   ├── 03_domain_benchmarker.md       # 外部标准、版本锁与参考基率整理
│   ├── 04_quant_modeler.md            # S3/S4 Pilot 试跑、定量计算与 factsheet.json 生成
│   ├── 05_ach_challenger.md           # 竞争性假设反证与事前验尸检视
│   └── 06_readonly_verifier.md        # 只读冷启动复核角色（仅写 audit_report.json）
├── domain_packs/                      # 6 个可插拔领域配置包
│   ├── competitive_benchmarking/      # 竞品与对标分析（Peer 锁、E0–E6/S–Z、低 N M-Audit）
│   ├── strategy_management/           # 企业战略与经营分析（Issue-Tree、ROIC、PVM、资本配置）
│   ├── public_opinion/                # 企业舆情与社媒情报（AMEC/DISARM、多口径、危机熔断）
│   ├── china_appliance_market_access/ # 中国家电国内市场准入（含 L0 硬规则与单品经济求解脚本）
│   ├── esg_sustainability/            # ESG 与可持续发展（3× 跨期跃变、5% 隐含分母、碳抵消规则）
│   └── innovation_management/         # 创新管理与研发组合（默认 Track B + 参考基率 + Kill Criteria）
├── scripts/                           # Python 3.9+ 纯标准库脚本集合
│   ├── common.py                      # 标准库 YAML/SQLite/Qty/OpenRefine 聚类/ASOF/证据等级工具
│   ├── init_study.py                  # Standard / Compact 双模工作区初始化
│   ├── eda_probe_v2.py                # 只读探针、坏行隔离、Chunked Ingest、N_eff 定档
│   ├── conservation_bridge.py         # 防扇出、行数与金额守恒检查（失败返回 exit 1）
│   ├── stratified_audit_v2.py         # 正则与阴性样本 Recall 分层抽检及 audit_mode 标记
│   ├── state_and_gates.py             # 审批校验、范围内补采、陈旧锁检查与 8 类声明式门禁
│   ├── compile_report.py              # {{ metric }}/{{ ent }}/{{ table }} 编译与离线内联 SVG HTML
│   ├── verify_factsheet_v2.py         # 6 项确定性校验（数字绑定、主键、实体属性窗口、STALE）
│   ├── pack_relay.py                  # relay_snapshot.zip 与 ≤2KB 胶囊跨会话交接
│   └── export_adapters.py             # 四宿主分发包导出器
├── adapters/                          # 各宿主薄配置适配层
│   ├── claude_code/                   # settings.json + hook_gate.py (exit 2) + 6 个 agents/*.md
│   ├── doubao_work/                   # Compact 运行提示词与云沙箱操作指引
│   ├── workbuddy/                     # 只读 Verifier allowed-tools 技能模板与团队配置
│   └── codex_cli/                     # config.toml.example + 6 个 agents/*.toml
└── tests/                             # 标准库 unittest 端到端、回归、域包门禁与 Hook 验证套件
```

---

## 三、快速上手（按宿主）

### 路径 A · 豆包工作 / 扣子空间（Compact Mode，≤14/20 文件）

1. **本地导出紧凑包**（生成 `doubao_quant_starter.zip`）：
   ```bash
   python3 scripts/export_adapters.py --target doubao_work --out ./dist
   ```
2. **配置指令与上传**：
   - 将 `./dist/doubao_work/system_prompt_compact.md` 粘贴至豆包工作/扣子空间的专家指令框；
   - 上传 `doubao_quant_starter.zip` 与原始数据（单文件 >16MB 时可分片 `part_01.csv, part_02.csv` 上传）。
3. **以 Compact Mode 初始化并运行探针**（框架产出 ≤8 文件，含分片输入总计 ≤14 < 20）：
   ```bash
   python3 scripts/init_study.py --workspace ./ws --mode compact --track A --tier T1 --domain public_opinion --urgency crisis
   python3 scripts/eda_probe_v2.py --workspace ./ws --input ./ws/00_raw/part_01.csv ./ws/00_raw/part_02.csv --chunk-parent raw_main
   ```
   - 紧急或 T1 任务走 `2-Gate Fast-Track`（探针后 ≤3 题确认口径，终审带回执签发）；
   - 中间表统一存于 `workspace.sqlite`，成稿通过 `compile_report.py` 输出内联 SVG 的单文件离线 `report.html`。
4. **跨会话交接与冷启动复核（应对容器回收）**：
   ```bash
   # 打包交接文件（轻量任务可用 --action capsule 导出 ≤2KB 文本胶囊）
   python3 scripts/pack_relay.py --workspace ./ws --action pack --out ./relay_snapshot.zip
   ```
   在新会话中上传 `relay_snapshot.zip`，运行 `--action unpack` 后按 `roles/06_readonly_verifier.md` 执行 `verify_factsheet_v2.py`。

---

### 路径 B · Claude Code CLI（Hooks `exit 2` + 冷启动 Subagent 复核）

1. **导出并复制到目标研究目录**：
   ```bash
   python3 scripts/export_adapters.py --target claude_code --out ./dist
   cp -R ./dist/claude_code/. /path/to/your-study-repo/
   cd /path/to/your-study-repo
   ```
   导出目录包含 `CLAUDE.md`、`.claude/settings.json`（挂载 `PreToolUse/PostToolUse` 钩子 `.claude/hooks/hook_gate.py`）、`.claude/agents/*.md`（6 个角色，其中 `readonly-verifier.md` 仅开放 `[Read, Grep, Glob, Bash]`）、`skills/`、`scripts/` 与 `domain_packs/`。
2. **启动 Claude Code**：
   ```bash
   claude
   ```
   - 说明研究问题和数据路径后，按 `CLAUDE.md` 启动 S0 范围澄清并回写 `_control/study_spec.yaml`；
   - 若在缺少有效 `04_analysis/audit_report.json` 时尝试直接写入或交付 `05_delivery/report.md` / `report.html`，`hook_gate.py` 会返回 `exit 2` 阻断；
   - S5 可由独立冷启动 Subagent `readonly-verifier` 运行 `verify_factsheet_v2.py`；若需多成员并行，可在环境中设置 `CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS=1`（实验特性不支持 `/resume`，换阶段前请确认 `state.json` 已落盘）。

---

### 路径 C · 腾讯 WorkBuddy 与 OpenAI Codex CLI

一次导出全部四个宿主的分发包：
```bash
python3 scripts/export_adapters.py --target all --out ./dist
```
- **腾讯 WorkBuddy**：将 `./dist/workbuddy/` 复制到工作区根目录（含 `CODEBUDDY.md`、`.workbuddy/skills/`、`scripts/`、`domain_packs/`），复核时加载带 `allowed-tools` 只读限制的 Verifier 技能，并按 `roles/01..06` 分工使用 Agent Teams。
- **OpenAI Codex CLI**：将 `./dist/codex_cli/` 复制到工作区根目录（含 `AGENTS.md`、`.agents/skills/`、`.codex/config.toml.example`、`.codex/agents/*.toml`、`scripts/`、`domain_packs/`）；按需启用 `.codex/config.toml` 中的 `multi_agent = true`，可在断网沙箱下无外部依赖运行。

---

## 四、控制面与 CLI 速查

所有研究共享统一控制面：3 个常驻文件（`_control/study_spec.yaml`、`_control/state.json`、`_control/abandoned_and_decisions.md`）+ 1 个按需黑板（`[T2/T3] _control/board.jsonl`）。

```bash
# S0 初始化（standard 完整目录 | compact 单文件 workspace.sqlite）
python3 scripts/init_study.py --workspace <dir> --mode <standard|compact> --track <A|B|hybrid> --tier <T1|T2|T3> --domain <domain_name> [--urgency <normal|crisis>]

# S1 只读数据探针（编码探测、坏行隔离、残月提示、N_eff 定档）
python3 scripts/eda_probe_v2.py --workspace <dir> --input <path...> [--chunk-parent <id>]

# S2 三项守恒检查（防扇出、行数、金额/实付价守恒，任一失败返回 exit 1）
python3 scripts/conservation_bridge.py --workspace <dir> --raw <path|table> --aligned <path|table> --spec <bridge_json>

# S2/S4 分层抽检（支持正则/负向先行断言、阴性样本 Recall 与 audit_mode 检查）
python3 scripts/stratified_audit_v2.py --workspace <dir> --mode <sample|score> --input <path|table> --rules <rules_file> [--seed 20261104]

# S3/S4/S5 审批校验、范围内补采、陈旧锁检查与 8 类声明式门禁
python3 scripts/state_and_gates.py --workspace <dir> --action <approve|check_gates|check_stale|record_acquisition>

# S5 模板编译（{{ metric.<id> }} / {{ ent.<id>.<attr> }} / {{ table.<id> }} -> MD + 离线 HTML）
python3 scripts/compile_report.py --workspace <dir> --template <report.tpl.md> --factsheet <factsheet.json> --out-md <report.md> --out-html <report.html>

# S5 机械核查（数字绑定、反引号扫描、pk_index、实体±20字窗口冲突、audit_mode 与 STALE 检查）
python3 scripts/verify_factsheet_v2.py --workspace <dir> --report <report.md> --factsheet <factsheet.json> [--out <audit_report.json>]

# 跨会话交接（pack 打包 zip | unpack 还原校哈希 | capsule 导出 ≤2KB 文本胶囊）
python3 scripts/pack_relay.py --workspace <dir> --action <pack|unpack|capsule> [--out <path>]

# 多宿主分发包一键导出
python3 scripts/export_adapters.py --target <all|doubao_work|claude_code|workbuddy|codex_cli> --out <dist_dir>
```

---

## 五、交付前验证约定（`verification-before-completion`）

声明成果“已通过”或“可交付”前，应在最新产物上重新执行校验并核对原始输出：
1. **IDENTIFY**：明确本次要运行的校验命令和目标文件；
2. **RUN**：重新运行 `state_and_gates.py --action check_stale` 与 `verify_factsheet_v2.py`（修改终稿后旧回执失效）；
3. **READ**：读取完整退出码和 `04_analysis/audit_report.json`；
4. **VERIFY**：确认 `exit_code == 0`、`passed == true`、`stale == false`、`violations == []`；
5. **CLAIM**：仅依据本次最新回执给出结论。

---

## 六、开源许可（MIT License）

本项目采用 [MIT License](LICENSE)（`Copyright (c) 2026 flat-git`）。详细架构说明与已知局限参见 [docs/architecture-blueprint.md](docs/architecture-blueprint.md)。
