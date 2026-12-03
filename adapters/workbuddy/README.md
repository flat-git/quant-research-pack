# 腾讯 WorkBuddy 适配包使用指引

本适配层将通用定量研究内核挂载至 **腾讯 WorkBuddy**（`.workbuddy/skills/` + `CODEBUDDY.md` + 原生 Subagent / Agent Teams + 企微/Office 交付链路）。

## 1. 一键导出即拷即用目录

```bash
python3 scripts/export_adapters.py --target workbuddy --out ./dist
```

将 `dist/workbuddy/` 复制至目标项目目录，生成结构如下：

```text
<your-project>/
├── CODEBUDDY.md                                # 极薄常驻规则与安全围栏宪法
├── .workbuddy/
│   └── skills/
│       ├── quant-core/SKILL.md                 # 核心状态机与脚本契约
│       ├── research-interviewer/SKILL.md       # grill-me 决策访谈
│       ├── executive-writer/SKILL.md           # 模板绑定与去 AI 腔写作
│       └── readonly-verifier/SKILL.md          # 带 allowed-tools 只读白名单的盲检 Skill
├── scripts/                                    # L0 纯 Python stdlib 确定性引擎
└── domain_packs/                               # 6 大聚焦领域包
```

## 2. 安全围栏与目录单写者配置

1. **只读盲检围栏**：`.workbuddy/skills/readonly-verifier/SKILL.md` 已通过 `allowed-tools` 将盲检角色锁死为只读检视 + 白名单校验命令（`verify_factsheet_v2.py` 与 `state_and_gates.py`），物理杜绝“既当作者又当裁判”。
2. **禁止越权目录写操作**：在 WorkBuddy 桌面端安全设置中锁定 `00_raw/` 为只读原始区，严禁任何子 Agent 覆写原始数据。
3. **终稿强制贴回执**：导出至企微文档 / Word / PDF 前，必须由主控先向用户展示最新一次 `04_analysis/audit_report.json` 全绿回执（`passed: true` + `exit code 0`）。

## 3. Agent Teams 推荐组队话术（适用于 Tier 3 复杂研究）

在 WorkBuddy 对话框中直接粘贴以下自然语言组队指令即可启动 1+4+2 分工：

```text
请严格遵循 CODEBUDDY.md 与 .workbuddy/skills/quant-core/SKILL.md，为当前项目组建一个定量研究 Agent Team（采用单写者目录锁，严禁同源自由圆桌辩论）：
1. Coordinator（你本人）：作为我唯一对话入口，执行 S0 grill-me 访谈并维护 _control/ 控制面；
2. Data-Hygiene 成员：负责对 00_raw/ 跑只读 eda_probe_v2.py、可逆清洗对齐与 conservation_bridge.py 三守恒桥（仅写 01_staged/、02_mappings/、03_aligned/）；
3. Domain-Benchmarker 成员：加载 domain_packs/<domain>/ 锁定 reference_version_lock 并执行二元硬规则前置裁决；
4. Quant-Modeler 成员：完成 Pilot 淘汰、低 N M-Audit 或全量建模，产出 04_analysis/factsheet.json 并通过 compile_report.py 编译 05_delivery/report.md 与 report.html；
5. ACH-Challenger 成员：对 Top 2-3 承重假设执行 1 轮竞争假设反证与 Pre-mortem，仅追加至 _control/abandoned_and_decisions.md；
6. Readonly-Verifier 成员：加载 readonly-verifier Skill 零历史冷启动盲检，仅执行 verify_factsheet_v2.py 与 state_and_gates.py，严禁修改任何报告文件。
```

> **提示**：对于 Tier 1 单表快速分析或紧急任务，直接单 Agent 线性执行（无需组建 Agent Team），避免强串行任务多 Agent 效率倒退。
