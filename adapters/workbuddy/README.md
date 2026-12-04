# 腾讯 WorkBuddy / CodeBuddy Code 适配包使用指引

本适配层同时兼顾两款产品目录约定，方便直接复制落地：
- **腾讯 WorkBuddy**（桌面办公与 Agent Teams）：读取 `.workbuddy/skills/`
- **CodeBuddy Code**（CLI / IDE 编码助手）：读取 `.codebuddy/skills/` 与根目录 `CODEBUDDY.md`

## 1. 导出即拷即用目录

```bash
python3 scripts/export_adapters.py --target workbuddy --out ./dist
```

导出器会**同时生成 `.workbuddy/skills/` 与 `.codebuddy/skills/` 两套技能目录**（并自动改写各自目录内的 `skills/` 引用前缀、排除打包脚本 `scripts/export_adapters.py`）。将 `dist/workbuddy/` 复制至目标项目根目录即可：

```text
<your-project>/
├── CODEBUDDY.md                                # CodeBuddy Code 根宪法（WorkBuddy 可同步参照）
├── README_WORKBUDDY.md                         # 本使用指引
├── .workbuddy/                                 # 腾讯 WorkBuddy 技能目录
│   └── skills/
│       ├── quant-core/SKILL.md
│       ├── research-interviewer/SKILL.md
│       ├── executive-writer/SKILL.md
│       └── readonly-verifier/SKILL.md
├── .codebuddy/                                 # CodeBuddy Code 技能目录（与上方同步）
│   └── skills/
│       ├── quant-core/SKILL.md
│       ├── research-interviewer/SKILL.md
│       ├── executive-writer/SKILL.md
│       └── readonly-verifier/SKILL.md
├── scripts/                                    # L0 纯 Python stdlib 确定性引擎（不含 export_adapters.py）
├── domain_packs/                               # 6 大聚焦领域包
├── docs/
│   └── schemas.md                              # 全部输入文件 JSON/YAML Schema 手册
└── roles/                                      # 宿主无关角色卡参考
```

## 2. 权限与安全围栏说明（如实标注）

1. **只读核验边界**：`readonly-verifier/SKILL.md` 声明了 `allowed-tools`，但需注意该字段在 Agent Skills / CodeBuddy 中表示**免确认授权**而非强制禁用其他工具，且 WorkBuddy 对 `allowed-tools` 及 `Bash(pattern)` 语法的支持尚未获官方文档完全确认。因此只读复核依赖“冷启动独立上下文 + `--read-only` 校验命令 + 规程约束”的工程防线，而非硬性权限隔离。
2. **原始数据保护**：建议在桌面端安全设置中将 `00_raw/` 设为只读目录，避免子代理误覆写原始文件。
3. **交付前必贴回执**：导出至企微文档 / Word / PDF 前，由主控向用户完整展示最新一次 `04_analysis/audit_report.json` 摘要（`passed: true` 且 `exit code 0`）。

## 3. Agent Teams 推荐组队话术（适用于 Tier 3 复杂研究）

在 WorkBuddy 对话框中可参考以下分工话术启动 1+4+1 团队（与 `roles/01..06` 单写者路径矩阵保持一致，触发器统一使用 `TR-U / TR-R / TR-K`）：

```text
请遵循 CODEBUDDY.md 与 .workbuddy/skills/quant-core/SKILL.md，为当前研究组建 Agent Team（按单写者目录锁分工，不开展多轮同源自由辩论）：
1. Coordinator（主控）：作为我唯一对话入口，执行 S0/S1 访谈与 TR-U/TR-R/TR-K 门禁控制，只写 _control/（T1/T2 无专职写手时可写 05_delivery/report.tpl.md 并调用 compile_report.py）；
2. Data-Hygiene 成员：对 00_raw/ 运行只读 eda_probe_v2.py、align_apply.py 与 conservation_bridge.py，只写 01_staged/、02_mappings/、03_aligned/；
3. Domain-Benchmarker 成员：核对 domain_packs/<domain>/ 版本锁与混杂清单并采集外部基准，只写 00_raw/external_* 与 04_analysis/tables/external_benchmarks.*；
4. Quant-Modeler 成员：完成 Pilot 淘汰、领域求解器（hard_rules_*）、低 N M-Audit 或建模，产出 04_analysis/factsheet.json 与图表，只写 04_analysis/scripts/、04_analysis/tables/（排除 external_benchmarks.*、ach_matrix.csv、redteam_notes.md）、04_analysis/factsheet.json、05_delivery/figures/（不写 report.md/.html）；
5. ACH-Challenger 成员：对 Top 2-3 承重假设输出 1 轮反证矩阵与 Pre-mortem，只写 04_analysis/tables/ach_matrix.csv 与 04_analysis/tables/redteam_notes.md（不写 _control/）；
6. Readonly-Verifier 成员：加载 readonly-verifier Skill 冷启动复核，跑 check_stale --read-only、check_gates --read-only 与 verify_factsheet_v2.py --isolation-level cold_subagent --out 04_analysis/audit_report.json，并做模型语义复核（非人工），不修改任何报告或底表。
```

> 提示：Tier 1 单表快速分析或紧急任务建议直接单 Agent 线性执行，避免强串行任务因多代理通信降低效率。
