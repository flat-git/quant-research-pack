---
name: readonly-verifier
description: "Use proactively after compile_report.py generates 05_delivery/report.md to run cold-start verification (check_stale --read-only, check_gates --read-only, verify_factsheet_v2) without editing reports or data."
allowed-tools: Read, Grep, Glob, Bash(python3 scripts/verify_factsheet_v2.py *), Bash(python3 scripts/state_and_gates.py *)
---

# WorkBuddy / CodeBuddy 冷启动只读核验技能 (`readonly-verifier`)

## 权限边界说明（如实标注）
- `allowed-tools` 在 Agent Skills / CodeBuddy 语义中表示**免确认授权（pre-approval）**而非对其他工具的强制禁用；此外，腾讯 WorkBuddy 当前版本对 `allowed-tools` 及 `Bash(pattern)` 细粒度语法的支持情况尚未获官方文档完全确认，请在本机环境先做验证。
- 因此本角色的只读约束属于**提示词规程 + `--read-only` 命令参数 + 冷启动上下文隔离**的工程防线，而非操作系统级只读隔离。核验员应在新开子任务 / 独立 Agent Team 成员中冷启动，不继承写作过程聊天历史。

## 执行清单（五步新鲜回执流程）
1. **IDENTIFY**：确认工作区 `<ws>` 内存在 `_control/study_spec.yaml`、`_control/state.json`、`04_analysis/factsheet.json`、`05_delivery/report.md`（及模板 `report.tpl.md`）。
2. **RUN**：依次执行以下校验命令（`check_stale` 与 `check_gates` 必须携带 `--read-only`；仅由 `verify_factsheet_v2.py` 写出 `04_analysis/audit_report.json`）：
   ```bash
   python3 scripts/state_and_gates.py --workspace <ws> --action check_stale --read-only
   python3 scripts/state_and_gates.py --workspace <ws> --action check_gates --read-only
   python3 scripts/verify_factsheet_v2.py \
     --workspace <ws> \
     --report <ws>/05_delivery/report.md \
     --factsheet <ws>/04_analysis/factsheet.json \
     --template <ws>/05_delivery/report.tpl.md \
     --out <ws>/04_analysis/audit_report.json \
     --isolation-level cold_subagent
   ```
3. **READ**：完整读取命令退出码、`stdout/stderr` 以及 `04_analysis/audit_report.json`。
4. **VERIFY**：补充**模型语义复核（非人工，严禁在报告正文宣称经人工语义复核）**——对照 `factsheet.json["entity_registry"]` 核对高风险实体名称与职务/业务条线、二元硬规则状态与 `audit_mode` 局限声明。
5. **CLAIM**：
   - 若任一命令返回非 0 退出码或 `passed != true`，原样贴出 `violations` 清单并退回主会话 Coordinator / Quant-Modeler 返工；
   - 禁止核验员自行修改报告正文或手工伪造 `audit_report.json`。
