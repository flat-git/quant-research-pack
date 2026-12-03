# Claude Code CLI 适配包使用指引

本适配层将通用定量研究内核无痛挂载至 **Claude Code CLI**，通过原生 **Hooks (`exit code 2` 硬阻断)** 与 **只读 Subagent / Agent Teams** 实现工业级 Maker/Checker 隔离。

## 1. 一键导出即拷即用目录

在 `quant-research-pack/` 根目录运行：

```bash
python3 scripts/export_adapters.py --target claude_code --out ./dist
```

将生成的 `dist/claude_code/` 内全部文件复制到你的研究项目根目录，目录结构如下：

```text
<your-project>/
├── CLAUDE.md                        # 极薄常驻宪法（60-90 行）
├── .claude/
│   ├── settings.json                # PreToolUse / PostToolUse Hooks + Agent Teams 开关
│   ├── hooks/
│   │   └── hook_gate.py             # 纯 stdlib 硬门禁拦截器（未过检/改稿未重检严格 exit 2）
│   ├── agents/
│   │   ├── coordinator.md
│   │   ├── data-hygiene.md
│   │   ├── domain-benchmarker.md
│   │   ├── quant-modeler.md
│   │   ├── ach-challenger.md
│   │   └── readonly-verifier.md     # 工具白名单严格锁死 [Read, Grep, Glob, Bash]
│   └── skills/
│       ├── quant-core/
│       ├── research-interviewer/
│       └── executive-writer/
├── scripts/                         # L0 纯 stdlib 确定性引擎
└── domain_packs/                    # 6 大聚焦领域包
```

## 2. 启用 Agent Teams（可选，适用于 Tier 3 复杂研究）

`.claude/settings.json` 中已预置环境变量：

```json
"env": {
  "CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS": "1"
}
```

> **注意**：Claude Code 实验性 Agent Teams 当前不支持 `/resume` 恢复团队上下文；若需跨会话继续，请以 `_control/study_spec.yaml` + `_control/state.json` + `_control/board.jsonl` 为状态锚点冷启动新团队。对于 Tier 1/2 任务，直接使用 Subagents 即可，无需强开 Agent Teams。

## 3. 验证 Hooks 硬拦截（`exit code 2` 自测）

在项目目录中可用以下两条命令直接验证 `hook_gate.py` 生效：

```bash
# 1) 模拟无 audit_report.json 直接拦截（期望 stderr 报错且返回码 = 2）
python3 .claude/hooks/hook_gate.py --workspace ./demo_ws --report ./demo_ws/05_delivery/report.md
echo "Exit code: $?"

# 2) 模拟 Claude Code PreToolUse stdin 载荷拦截直接手改 report.md（期望返回码 = 2）
printf '{"tool_name":"Write","cwd":"%s","tool_input":{"file_path":"demo_ws/05_delivery/report.md","content":"# fake 99.9%%"}}' "$(pwd)" \
  | python3 .claude/hooks/hook_gate.py --phase pre
echo "Exit code: $?"
```

当且仅当通过 `compile_report.py` 生成报告并由 `readonly-verifier` 运行 `verify_factsheet_v2.py` 产出 `passed: true` 且 `report_sha256` 匹配的 `04_analysis/audit_report.json` 后，门禁才会返回 `exit code 0` 放行交付。
