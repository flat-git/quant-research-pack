# OpenAI Codex CLI 适配包使用指引

本适配层将通用定量研究内核挂载至 **OpenAI Codex CLI**（原生 `AGENTS.md` + `.agents/skills/` + `.codex/config.toml` Multi-Agent Subagents），完美兼容 Codex 默认断网沙箱（100% L0 纯 Python 标准库零 `pip install`）。

## 1. 一键导出即拷即用目录

```bash
python3 scripts/export_adapters.py --target codex_cli --out ./dist
```

将 `dist/codex_cli/` 复制到目标研究项目根目录，并把 `.codex/config.toml.example` 拷贝/重命名为 `.codex/config.toml`：

```text
<your-project>/
├── AGENTS.md                        # 极薄常驻宪法
├── .agents/
│   └── skills/
│       ├── quant-core/
│       ├── research-interviewer/
│       └── executive-writer/
├── .codex/
│   ├── config.toml.example          # multi_agent = true, max_threads = 6, max_depth = 1
│   └── agents/
│       ├── coordinator.toml
│       ├── data_hygiene.toml
│       ├── domain_benchmarker.toml
│       ├── quant_modeler.toml
│       ├── ach_challenger.toml
│       └── verifier.toml            # 物理级 sandbox_mode = "read-only"
├── scripts/                         # L0 纯 stdlib 引擎（断网沙箱 100% 必通）
└── domain_packs/                    # 6 大聚焦领域包
```

## 2. 离线沙箱与只读盲检说明

- **断网零依赖**：Codex CLI 沙箱默认无外网访问。本包所有核心脚本与 `china_appliance_market_access` 求解器均为纯 Python 3.9+ 标准库实现，绝不触发 `pip install`。
- **物理只读盲检**：`agents/verifier.toml` 将 `sandbox_mode` 锁死为 `"read-only"`，确保盲检 Subagent 从操作系统沙箱层无法改写报告或底表；验证完成后由 Root Coordinator 将盲检核验结果与新鲜命令回执一并归档，若 `verify_factsheet_v2.py` 返回 `exit code 1` 必须打回返工。
- **Hub-and-Spoke 路由**：`max_depth = 1` 防止子 Agent 无限套娃；所有阶段交接均通过 `_control/board.jsonl` 与 `_control/state.json` 短指针推进。
