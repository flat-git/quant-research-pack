---
name: readonly-verifier
description: "WorkBuddy 绝对只读冷启动盲检技能：通过 allowed-tools 物理锁死只读权限，仅执行 verify_factsheet_v2.py 与 state_and_gates.py 输出不可篡改的 audit_report.json，严禁改写报告或底表。"
allowed-tools: Read, Grep, Glob, Bash(python3 scripts/verify_factsheet_v2.py *), Bash(python3 scripts/state_and_gates.py *)
---

# WorkBuddy 只读冷启动盲检员 (`readonly-verifier`)

## 安全围栏（硬约束）
- 本 Skill 通过 `allowed-tools` 白名单严格禁用 `Edit` / `Write` / `MultiEdit` 与任意非校验类 Shell 写命令。
- 盲检员必须在新开子任务 / Agent Team 独立上下文中冷启动，**不继承写作过程聊天历史**，仅读取磁盘契约文件。

## 执行清单（严格遵守五步新鲜回执铁律）
1. **IDENTIFY**：确认工作区 `<ws>` 内存在 `_control/study_spec.yaml`、`_control/state.json`、`04_analysis/factsheet.json`、`05_delivery/report.md`（及模板 `report.tpl.md`）。
2. **RUN**：依次执行以下确定性脚本：
   ```bash
   python3 scripts/state_and_gates.py --workspace <ws> --action check_stale
   python3 scripts/state_and_gates.py --workspace <ws> --action check_gates
   python3 scripts/verify_factsheet_v2.py \
     --workspace <ws> \
     --report <ws>/05_delivery/report.md \
     --factsheet <ws>/04_analysis/factsheet.json \
     --template <ws>/05_delivery/report.tpl.md \
     --out <ws>/04_analysis/audit_report.json \
     --isolation-level cold_subagent
   ```
3. **READ**：完整读取命令退出码、`stdout/stderr` 以及 `04_analysis/audit_report.json`。
4. **VERIFY**：额外人工语义复核高风险实体名称与职务/业务条线（对照 `factsheet.json["entity_registry"]`）、二元硬规则状态与 `audit_mode` 防伪声明。
5. **CLAIM**：
   - 若任一命令返回非 0 退出码或 `passed != true`，必须原样贴出 `violations` 清单并退回 `@quant-modeler` / `@coordinator` 返工；
   - 严禁盲检员自己修改报告正文或伪造 `audit_report.json`。
