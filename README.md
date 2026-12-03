# Quant Research Pack · 跨宿主通用人机协同定量研究脚手架包

> **完全独立开源 · 零定制前端 · 100% Python 3.9+ 标准库 L0 内核 · MIT License · 直接复制进 豆包工作 / Claude Code CLI / 腾讯 WorkBuddy / OpenAI Codex CLI 开箱即用。**

- **开源仓库**：`https://github.com/flat-git/quant-research-pack`
- **完整设计推导与红队压测详解**：阅读 [第一性原理架构白皮书](docs/architecture-blueprint.md)
- **开源协议**：[MIT License](LICENSE)（零第三方运行依赖，GitHub Actions 持续验证 Python 3.9 / 3.11 / 3.12）

本包从第一性原理出发，将企业定量研究收束为**“5 条公理 + 3+1 控制面 + S0–S5 双轨状态机 + 编译期数字/实体双绑定 + 6 大聚焦领域包 + 10% 多宿主薄适配层”**。  
在内部实践经验提炼上，**`weibo-haier-2026-11` 是唯一正向流程参照**（并在本包机械根治了其伪抽检与实体职务错写两项瑕疵）；历史其余反面案例（如假通过数字袋对账、低 $N$ 伪精密、机械填表缺洞见）仅作毒化防错教训，已通过确定性校验与门禁原语彻底封堵。

### 独立克隆与一键自测（零 `pip install`）

```bash
git clone https://github.com/flat-git/quant-research-pack.git
cd quant-research-pack

# 一键运行全套零依赖端到端、毒化回归、六域门禁与多宿主 Hook/导出自测
python3 -m unittest discover -s tests -v
```

---

## 一、五条第一性原理公理

| 公理 | 核心陈述 | 不可妥协的工程红线 |
| :--- | :--- | :--- |
| **A1 · 三引擎物理分工** | **确定性代码**独占算术、关联、守恒校验、硬规则与求解；**LLM** 独占语义解析、访谈、假说、反证与叙事；**人类**独占目标函数、价值权衡与最终问责。 | 禁 LLM 心算或手抄业务数字；禁算法代定战略权重；禁将二元法定硬红线混入连续加权总分。 |
| **A2 · 注意力稀缺与反顺从** | 人类深度认知带宽最稀缺，但 LLM 天生迎合、长报告诱发橡皮图章。 | 先跑探针再发问；低风险给推荐默认一键过；高风险强制 Buçinca `Update` CFF 禁一键同意；危机/T1 走 `2-Gate Fast-Track`。 |
| **A3 · 可逆性、守恒律与最弱木桶** | 原地篡改摧毁审计链，无守恒对齐必致丢行或双倍计数，缺失当零与数字袋匹配是伪精密根源。 | `00_raw/` 绝对只读；S2 必过防扇出+行数+总量/实付价三守恒桥（`exit 1`）；`not_found != 0`、三元分离、最弱证据封顶与模板双绑定。 |
| **A4 · 双轨现实** | 企业命题横跨富数据历史态与极贫数据未来创造态。 | 原生并立 **Track A**（$N_{\text{eff}}<15$ 自动切低 $N$ `M-Audit`）与 **Track B**（假设-知识台账旁路），支持 `hybrid`。 |
| **A5 · 最小公分母可移植** | 绑定私有 UI、常驻库或 GPU 权重必然死于维护税。 | L0 仅依赖文件系统 + Python 3.9+ 标准库 + 对话；弱云沙箱自动切 `Compact Mode`（`workspace.sqlite`，框架 ≤8 文件，总计 ≤14/20）。 |

---

## 二、目录结构一览

```text
quant-research-pack/
├── README.md                          # 本说明与 3 分钟跨宿主上手指南
├── LICENSE                            # MIT License
├── .gitignore                         # Python / SQLite / 临时工作区忽略规则
├── .github/workflows/ci.yml           # Python 3.9 / 3.11 / 3.12 零依赖 CI
├── docs/
│   └── architecture-blueprint.md      # 第一性原理架构白皮书（v1.2）
├── AGENTS.md                          # 通用 / OpenAI Codex CLI 极薄根宪法
├── CLAUDE.md                          # Claude Code CLI 根宪法（Hooks exit 2 + 冷启动盲检）
├── CODEBUDDY.md                       # 腾讯 WorkBuddy 根宪法（目录围栏 + Agent Teams）
├── skills/                            # agentskills.io 标准三层渐进技能包
│   ├── quant-core/                    # S0–S5 双轨状态机、三守恒桥、8 大门禁、Swarm/Relay
│   ├── research-interviewer/          # grill-me 拷问、6 维歧义扫盲、Tri-Trigger 与 CFF 反顺从
│   └── executive-writer/              # 去 AI 腔、删除测试、IBCS 契约与可编译 report_template.tpl.md
├── roles/                             # 6 张宿主无关标准 Role Card（每张 ≤40 行，单写者目录锁）
│   ├── 01_coordinator.md              # 人类唯一入口与控制面总控
│   ├── 02_data_hygiene.md             # S1/S2 可逆清洗对齐与三守恒桥
│   ├── 03_domain_benchmarker.md       # 外部标准、版本锁与参考类基率专员
│   ├── 04_quant_modeler.md            # S3/S4 Pilot 淘汰、深算与 factsheet.json 物化
│   ├── 05_ach_challenger.md           # 有限红军：ACH 反证与 Pre-mortem 压力测试
│   └── 06_readonly_verifier.md        # 绝对只读冷启动盲检官（仅写 audit_report.json）
├── domain_packs/                      # 6 大聚焦企业域包（零侵入 Core Kernel）
│   ├── competitive_benchmarking/      # 竞品与对标分析（Peer 锁、E0–E6/S–Z、低 N M-Audit）
│   ├── strategy_management/           # 企业战略与经营分析（Issue-Tree、ROIC、PVM、资本配置）
│   ├── public_opinion/                # 企业舆情与社媒情报（AMEC/DISARM、四口径、危机熔断）
│   ├── china_appliance_market_access/ # 中国家电国内市场准入（2026 国标/国补硬规则 + 单品经济引擎）
│   ├── esg_sustainability/            # ESG 与可持续发展（3× 跃变/5% 隐含分母/反漂绿一票否决）
│   └── innovation_management/         # 创新管理与研发组合（默认 Track B 旁路 + 基率 + Kill Criteria）
├── scripts/                           # 100% Python 3.9+ 纯标准库确定性脚本引擎
│   ├── common.py                      # 纯 stdlib YAML/SQLite/Qty/OpenRefine 指纹/ASOF/weakest_grade
│   ├── init_study.py                  # Standard / Compact 双模工作区初始化
│   ├── eda_probe_v2.py                # 只读探针、坏行隔离、Chunked Ingest、N_eff 定档
│   ├── conservation_bridge.py         # 防扇出 + 行数 + 总量/实付价三守恒硬门禁（失败 exit 1）
│   ├── stratified_audit_v2.py         # 全正则 + 阴性 Recall 双盲抽检与防伪 audit_mode
│   ├── state_and_gates.py             # 防敷衍审批、范围补采、STALE 陈旧锁与 8 大门禁原语
│   ├── compile_report.py              # {{ metric }}/{{ ent }}/{{ table }} 编译 + 离线内联 SVG HTML
│   ├── verify_factsheet_v2.py         # 6 重机械盲检（封堵数字袋/自白名单/反引号/实体错写）
│   ├── pack_relay.py                  # relay_snapshot.zip 与 ≤2KB 胶囊跨会话冷启动交接
│   └── export_adapters.py             # 四宿主一键打包分发导出器
├── adapters/                          # 10% 多宿主薄调度层
│   ├── claude_code/                   # settings.json + hook_gate.py (exit 2) + 6 个 agents/*.md
│   ├── doubao_work/                   # Compact 运行指令 + 20 文件/1h 回收云沙箱操作手册
│   ├── workbuddy/                     # 只读 Verifier allowed-tools 技能模板与团队配置
│   └── codex_cli/                     # config.toml.example + 6 个 agents/*.toml
└── tests/                             # 零依赖 unittest 全链路、毒化回归、六域压测与 Hook 验证套件
```

---

## 三、3 分钟快速上手（分宿主即用路径）

### 路径 A · 豆包工作 / 扣子空间（重点跑通：Compact Mode ≤14/20 文件）

1. **本地导出紧凑包**（或直接使用已导出的 `doubao_quant_starter.zip`）：
   ```bash
   python3 scripts/export_adapters.py --target doubao_work --out ./dist
   ```
2. **配置指令与上传**：
   - 将 `./dist/doubao_work/system_prompt_compact.md` 粘贴至豆包工作/扣子空间的专家系统指令框；
   - 上传单文件 `doubao_quant_starter.zip` 与待分析原始数据（单文件 >16MB 时按分片 `part_01.csv, part_02.csv` 上传，探针自动合并哈希）。
3. **以 Compact Mode 启动并跑通全链路**（框架自产 ≤8 文件，含分片原件总计 ≤14 < 20 物理上限）：
   ```bash
   python3 scripts/init_study.py --workspace ./ws --mode compact --track A --tier T1 --domain public_opinion --urgency crisis
   python3 scripts/eda_probe_v2.py --workspace ./ws --input ./ws/00_raw/part_01.csv ./ws/00_raw/part_02.csv --chunk-parent raw_main
   ```
   - 危机或 T1 任务自动启用 **`2-Gate Fast-Track`**（探针后 ≤3 题一次锁口径 → 终审新鲜回执 + 1 页行动卡）；
   - 中间清洗与底表全收拢于单文件 `workspace.sqlite`，成稿通过 `compile_report.py` 输出全内联 SVG 单文件离线 `report.html`（零散落 PNG）。
4. **1 小时回收容器前跨会话冷启动盲检（`Ephemeral Relay`）**：
   ```bash
   # 当前会话打包交接包（Track B 轻量任务可用 --action capsule 导出 ≤2KB 纯文本胶囊）
   python3 scripts/pack_relay.py --workspace ./ws --action pack --out ./relay_snapshot.zip
   ```
   新开空白会话上传 `relay_snapshot.zip`，运行 `--action unpack` 后按 `roles/06_readonly_verifier.md` 执行 `verify_factsheet_v2.py` 完成零历史冷启动盲检。

---

### 路径 B · Claude Code CLI（重点跑通：Hooks `exit 2` + 冷启动 Subagent 盲检）

1. **一键生成并复制进目标研究目录**：
   ```bash
   python3 scripts/export_adapters.py --target claude_code --out ./dist
   cp -R ./dist/claude_code/. /path/to/your-study-repo/
   cd /path/to/your-study-repo
   ```
   导出包已自带 `CLAUDE.md`、`.claude/settings.json`（挂载 `PreToolUse/PostToolUse` 拦截器 `.claude/hooks/hook_gate.py`）、`.claude/agents/*.md`（6 角色，其中 `readonly-verifier.md` 锁死 `[Read, Grep, Glob, Bash]` 禁改写）、`skills/`、`scripts/` 与 `domain_packs/`。
2. **启动 Claude Code 并跑通 S0–S5**：
   ```bash
   claude
   ```
   - 告诉 Claude 你的研究命题与数据位置，系统自动按 `CLAUDE.md` 启动 S0 `Decision-Grill`（调用原生 `AskUserQuestion` 逐题收敛并即时回写 `_control/study_spec.yaml`）；
   - 任何试图绕过新鲜 `04_analysis/audit_report.json` 直接写/交付 `05_delivery/report.md` 或 `report.html` 的行为，均会被 `hook_gate.py` 返回 **`exit 2`** 物理阻断；
   - S5 自动拉起独立冷启动 Subagent `readonly-verifier` 运行 `verify_factsheet_v2.py` 输出新鲜全绿回执；如需 Tier 3 多成员互审，可在环境中启用 `CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS=1`（实验态不支持 `/resume`，换阶段前确认 `state.json` 已落盘）。

---

### 路径 C · 腾讯 WorkBuddy 与 OpenAI Codex CLI（一键导出复制即用）

一次命令生成全部四宿主分发包：
```bash
python3 scripts/export_adapters.py --target all --out ./dist
```
- **腾讯 WorkBuddy**：将 `./dist/workbuddy/` 内容复制到工作区根目录（包含 `CODEBUDDY.md`、`.workbuddy/skills/`、`scripts/`、`domain_packs/`）。盲检时加载只读 Verifier 技能（`allowed-tools` 只读锁），多成员并行时按 `roles/01..06` 单写者锁配合 Agent Teams 运行。
- **OpenAI Codex CLI**：将 `./dist/codex_cli/` 内容复制到工作区根目录（包含 `AGENTS.md`、`.agents/skills/`、`.codex/config.toml.example`、`.codex/agents/*.toml`、`scripts/`、`domain_packs/`）；按需将 `config.toml.example` 启用为 `.codex/config.toml`（开启 `multi_agent = true`），断网沙箱全程零 `pip install` 稳定运行。

---

## 四、控制面与标准 L0 CLI 契约速查

所有研究共享统一控制面：**3 核心文件**（`_control/study_spec.yaml`、`_control/state.json`、`_control/abandoned_and_decisions.md`）+ **1 按需黑板**（`[T2/T3] _control/board.jsonl`）。全部脚本参数严格对齐如下：

```bash
# S0 初始化（standard 完整目录 | compact 单文件 workspace.sqlite）
python3 scripts/init_study.py --workspace <dir> --mode <standard|compact> --track <A|B|hybrid> --tier <T1|T2|T3> --domain <domain_name> [--urgency <normal|crisis>]

# S1 只读数据探针（编码探测、坏行隔离、残月提示、N_eff 自动定统计档位）
python3 scripts/eda_probe_v2.py --workspace <dir> --input <path...> [--chunk-parent <id>]

# S2 三守恒桥硬门禁（防扇出 + 行数守恒 + 总量/实付价守恒，任一失败 exit 1）
python3 scripts/conservation_bridge.py --workspace <dir> --raw <path|table> --aligned <path|table> --spec <bridge_json>

# S2/S4 真实双盲分层抽检（完整正则/负向先行断言 + 阳性/阴性 Recall + 防伪 audit_mode）
python3 scripts/stratified_audit_v2.py --workspace <dir> --mode <sample|score> --input <path|table> --rules <rules_file> [--seed 20261104]

# S3/S4/S5 防敷衍审批、范围内补采、陈旧锁检查与 8 大声明式门禁
python3 scripts/state_and_gates.py --workspace <dir> --action <approve|check_gates|check_stale|record_acquisition>

# S5 源头模板编译（{{ metric.<id> }} / {{ ent.<id>.<attr> }} / {{ table.<id> }} → MD + 离线 HTML）
python3 scripts/compile_report.py --workspace <dir> --template <report.tpl.md> --factsheet <factsheet.json> --out-md <report.md> --out-html <report.html>

# S5 六重机械盲检（零自白名单、含反引号扫描、pk_index、实体±20字冲突、伪人工拦截、STALE 检查）
python3 scripts/verify_factsheet_v2.py --workspace <dir> --report <report.md> --factsheet <factsheet.json> [--out <audit_report.json>]

# 跨会话冷启动交接（pack 输出 relay_snapshot.zip | unpack 还原校哈希 | capsule 导出 ≤2KB 文本胶囊）
python3 scripts/pack_relay.py --workspace <dir> --action <pack|unpack|capsule> [--out <path>]

# 多宿主薄适配包一键导出
python3 scripts/export_adapters.py --target <all|doubao_work|claude_code|workbuddy|codex_cli> --out <dist_dir>
```

---

## 五、交付放行铁律（`verification-before-completion`）

任何宣称“已完成 / 已通过 / 可交付”的结论，均须在最新文件上现场完成五步新鲜验证并贴出原始回执：
1. **IDENTIFY**：声明校验命令与目标产物；
2. **RUN**：现场重跑 `state_and_gates.py --action check_stale` 与 `verify_factsheet_v2.py`（改稿即令旧回执作废）；
3. **READ**：完整读取退出码与 `04_analysis/audit_report.json`；
4. **VERIFY**：确认 `exit_code == 0`、`passed == true`、`stale == false`、`violations == []`；
5. **CLAIM**：仅依据本次新鲜回执作结，绝不口头背书。

---

## 六、开源许可（MIT License）

本项目以 [MIT License](LICENSE) 开源发布（`Copyright (c) 2026 flat-git`），允许自由使用、复制、修改、合并、发布与商用，前提是在副本中保留版权与许可声明。更多架构推导请阅读 [第一性原理架构白皮书](docs/architecture-blueprint.md)。

