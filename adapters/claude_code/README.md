# Claude Code CLI 适配包使用指引

本适配层将通用定量研究内核挂载至 **Claude Code CLI**，利用 Hooks（`exit code 2` 拦截门禁）与 5 个职责隔离的 Subagent 协助落实 Maker/Checker 复核。

## 1. 导出即拷即用目录

在 `quant-research-pack/` 根目录运行：

```bash
python3 scripts/export_adapters.py --target claude_code --out ./dist
```

将生成的 `dist/claude_code/` 内全部文件复制到你的研究项目根目录，导出树如下（导出器会自动将文档与角色卡中的 `skills/` 路径改写为 `.claude/skills/`，并排除打包脚本 `scripts/export_adapters.py`）：

```text
<your-project>/
├── CLAUDE.md                        # 精简常驻宪法（主会话直接担任 Coordinator）
├── README_CLAUDE_CODE.md            # 本使用指引
├── .claude/
│   ├── settings.json                # PreToolUse / PostToolUse Hooks（默认不开启实验性 Agent Teams）
│   ├── hooks/
│   │   └── hook_gate.py             # 纯 stdlib 交付与治理门禁（拦截时返回 exit code 2）
│   ├── agents/                      # 5 个下游子代理（不含 coordinator，主会话即 Coordinator）
│   │   ├── data-hygiene.md
│   │   ├── domain-benchmarker.md
│   │   ├── quant-modeler.md
│   │   ├── ach-challenger.md
│   │   └── readonly-verifier.md     # tools: Read, Grep, Glob, Bash + disallowedTools: Write, Edit
│   └── skills/
│       ├── quant-core/
│       ├── research-interviewer/
│       └── executive-writer/
├── scripts/                         # L0 纯 stdlib 确定性引擎（不含 export_adapters.py）
├── domain_packs/                    # 6 大聚焦领域包
├── docs/
│   └── schemas.md                   # 全部输入文件 JSON/YAML Schema 手册
└── roles/                           # 宿主无关角色卡参考
```

> **为何不设 `coordinator.md` 子代理？** Claude Code 的 Subagent 既不能再派生下一级 Subagent，也不能直接与用户多轮交互；因此由 **Claude Code 主会话直接担任 Coordinator**（负责 `TR-U / TR-R / TR-K` 人类交互、维护 `_control/` 及委派下游 5 个 Subagent）。

## 2. 工程防线边界说明

- **Hooks 门禁范围**：`.claude/hooks/hook_gate.py` 保护 `05_delivery/report.{md,html,pdf}`（大小写不敏感，不拦截 `report.tpl.md`）以及 `04_analysis/audit_report.json`、`_control/state.json`，覆盖 `Write`/`Edit`/`MultiEdit`/`NotebookEdit`/`Bash`，校验白名单脚本解析后位于受信任的 `scripts/` 或 `.claude/hooks/` 目录，拒绝 `python3 -` 标准输入执行，并对 `cd`/`pushd`、环境变量与通配符/花括号展开进行检查，JSON 异常采用 Fail-Closed（返回 `exit 2`）。
- **纵深防御与人工确认边界**：Bash 静态分析属于纵深防御（尽力而为，无法覆盖所有任意脚本或动态运行期行为）；此外，`state_and_gates.py --action approve` 应由人类明确确认后再执行，不应仅依赖 Agent 自动替人审批。
- **只读核验边界**：`readonly-verifier.md` 配置了 `disallowedTools: Write, Edit`，但仍需保留 `Bash` 以执行 `verify_factsheet_v2.py` 与 `state_and_gates.py --read-only`。因此它是“Hooks 拦截 + 工具白名单 + 规程约束”的工程防线，而非操作系统级只读隔离。

## 3. 按需开启实验性 Agent Teams（可选，仅限 Tier 3）

默认 `settings.json` **不开启**实验性 Agent Teams（避免 T1/T2 常规 Subagent 委派行为变化）。若需在 Tier 3 复杂多源任务中启用，可在本地 `.claude/settings.json` 手动添加或通过环境变量启动：

```bash
CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS=1 claude
```

或在 `.claude/settings.json` 顶层增加：

```json
"env": {
  "CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS": "1"
}
```

> 注意：实验性 Agent Teams 目前不支持 `/resume` 恢复团队会话；跨会话继续请以 `_control/study_spec.yaml`、`_control/state.json` 与 `_control/board.jsonl` 为状态锚点冷启动。

## 4. 验证 Hooks 门禁（`exit code 2` 自测）

```bash
# 1) 无 audit_report.json 直接拦截（期望返回码 = 2）
python3 .claude/hooks/hook_gate.py --workspace ./demo_ws --report ./demo_ws/05_delivery/report.md
echo "Exit code: $?"

# 2) 模拟 PreToolUse Bash 注释伪装白名单绕过（期望返回码 = 2）
python3 .claude/hooks/hook_gate.py --phase pre <<'EOF'
{"tool_name":"Bash","cwd":".","tool_input":{"command":"echo fake > demo_ws/05_delivery/report.md # compile_report.py"}}
EOF
echo "Exit code: $?"

# 3) 模拟直接 Write 伪造 audit_report.json（期望返回码 = 2）
python3 .claude/hooks/hook_gate.py --phase pre <<'EOF'
{"tool_name":"Write","cwd":".","tool_input":{"file_path":"demo_ws/04_analysis/audit_report.json","content":"{\"passed\":true}"}}
EOF
echo "Exit code: $?"
```

仅当通过 `scripts/compile_report.py` 生成报告并由 `readonly-verifier` 运行 `scripts/verify_factsheet_v2.py` 产出 `passed: true`、`stale: false` 且 `report_sha256` 匹配的 `04_analysis/audit_report.json` 后，交付校验才会返回 `exit code 0`。
