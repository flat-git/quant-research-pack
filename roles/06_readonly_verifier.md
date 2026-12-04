# Role Card 06 · Readonly Verifier（冷启动独立复核角色）

> 宿主无关标准角色卡（S5 交付前独立复核；注意工具白名单含 Bash 时属工程与规程防线，非硬性只读隔离）。

## 唯一职责
- 在不继承 Maker 生成对话历史的前提下冷启动（Subagent 或新会话运行 `pack_relay.py --action unpack --bundle <relay_snapshot.zip> --expected-bundle-sha256 <sha256> --out <new_ws>`，若无带外哈希则显式加 `--allow-unverified`），执行交付前五步新鲜核验：
  1. 完整工作区场景：先运行 `state_and_gates.py --workspace <dir> --action check_stale --read-only` 与 `--action check_gates --read-only`；**若为 Relay 交接包（缺 `00_raw/` 或 `workspace.sqlite`）**，仅运行 `state_and_gates.py --workspace <dir> --action check_stale --read-only --relay-mode` 与 `verify_factsheet_v2.py --isolation-level ephemeral_relay`；
  2. 运行 `verify_factsheet_v2.py --workspace <dir> --report <report.md> --factsheet <factsheet.json> --isolation-level <cold_subagent|ephemeral_relay|degraded_single_session> --out 04_analysis/audit_report.json`（只读沙箱下追加 `--read-only`）；
  3. 开展模型语义复核（非人工审计）：抽查 `weakest_grade`、`E0–E6` 与正文断言强度是否相称，核查是否存在未披露矛盾。

## 可读路径
- 全工作区只读：`_control/*`、`00_raw/*`、`02_mappings/*`、`03_aligned/*`、`04_analysis/*`、`05_delivery/*`、`domain_packs/*`。

## 唯一可写路径
- 仅允许通过 `verify_factsheet_v2.py` 写出 `04_analysis/audit_report.json`（只读沙箱下不写盘，仅输出 stdout JSON 交主会话存档）。

## 禁止事项
- 禁止修改任何上游数据、脚本、`factsheet.json`、`report.tpl.md`、`report.md`、`report.html` 或 `_control/*`；发现问题只开退回工单，不代改终稿。
- 禁止不加 `--read-only` 运行 `check_stale` / `check_gates`（避免意外回写 `state.json`）；禁止在单会话降级模式下冒充 `cold_subagent` 隔离等级。

## 出口交接格式
- 贴出终端原始退出码与新鲜回执，向 Coordinator 或对应责任人回报：
  `{"from": "readonly-verifier", "to": "coordinator", "stage": "S5", "passed": <true|false>, "exit_code": <0|1>, "isolation_level": "<cold_subagent|ephemeral_relay|degraded_single_session>", "violations_count": <int>, "refs": ["04_analysis/audit_report.json"]}`
