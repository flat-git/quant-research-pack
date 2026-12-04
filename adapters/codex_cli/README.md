# OpenAI Codex CLI 适配包使用指引

本适配层将通用定量研究内核挂载至 **OpenAI Codex CLI**（`AGENTS.md` + `.agents/skills/` + `.codex/agents/*.toml` 多代理配置），适配 Codex 默认断网沙箱（全部核心脚本仅依赖 Python 3.9+ 标准库，不触发运行时 `pip install`）。

## 1. 导出即拷即用目录

```bash
python3 scripts/export_adapters.py --target codex_cli --out ./dist
```

将 `dist/codex_cli/` 复制到目标研究项目根目录，并按需将 `.codex/config.toml.example` 复制为 `.codex/config.toml`（导出器会自动把文档与角色卡里的 `skills/` 改写为 `.agents/skills/`，并排除打包脚本 `scripts/export_adapters.py`）：

```text
<your-project>/
├── AGENTS.md                        # 精简常驻宪法
├── README_CODEX_CLI.md              # 本使用指引
├── .agents/
│   └── skills/
│       ├── quant-core/
│       ├── research-interviewer/
│       └── executive-writer/
├── .codex/
│   ├── config.toml.example          # 多代理配置示例（不含重复 [agents.x] 表）
│   └── agents/                      # 带 name 与 description 的 6 个自动发现角色文件
│       ├── coordinator.toml
│       ├── data_hygiene.toml
│       ├── domain_benchmarker.toml
│       ├── quant_modeler.toml
│       ├── ach_challenger.toml
│       └── verifier.toml            # 声明 sandbox_mode = "read-only" + --read-only 命令
├── scripts/                         # L0 纯 stdlib 引擎（不含 export_adapters.py）
├── domain_packs/                    # 6 大聚焦领域包
├── docs/
│   └── schemas.md                   # 全部输入文件 JSON/YAML Schema 手册
└── roles/                           # 宿主无关角色卡参考
```

## 2. Codex CLI 配置与权限边界说明

1. **受信任项目生效**：项目级 `.codex/config.toml` 仅在 Codex CLI **受信任项目（trusted project）**中生效；未信任目录会忽略项目配置。
2. **版本差异提示**：`[features] multi_agent = true` 与 `[agents] max_threads = 6` 在不同 Codex CLI 版本中键名可能存在差异（部分版本使用 `agents.max_concurrent_threads_per_session` 等新键名），启用前请对照本机 `codex --version` 文档核对。
3. **自动发现与避免重复注册**：`.codex/agents/*.toml` 已补齐官方要求的 `name` 与 `description` 字段供 Codex 自动发现，`config.toml.example` 不再重复声明 `[agents.<name>].config_file`，避免重复注册冲突。
4. **子代理权限与核验落盘分工**：Codex 子代理在部分版本/策略下可能继承父会话权限，因此 `verifier.toml` 除声明 `sandbox_mode = "read-only"` 外，还要求全部校验命令显式携带 `--read-only`，专注独立校验与模型语义复核（非人工）；若需在工作区落盘 `04_analysis/audit_report.json`，由主会话直接运行 `scripts/verify_factsheet_v2.py --out 04_analysis/audit_report.json` 写出，禁止手工改写回执。
5. **触发器命名**：统一使用 `TR-U`（不确定性灰区）/ `TR-R`（法定与实质性红线）/ `TR-K`（预设止损质询），`T1/T2/T3` 仅代表任务档位。
