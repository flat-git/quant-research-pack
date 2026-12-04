# 豆包工作 / 扣子空间 手把手落地操作手册

本手册针对云端受限沙箱的常见配额（项目约 `<= 20` 文件、部署态单文件约 `<= 16MB`、1GB 磁盘、约 1 小时闲置回收容器、不依赖外网 `pip install`），一步步演示如何跑通 Compact Mode 定量研究与跨会话冷启动复核。

---

## 第一步：本地一键打包精简上传包

在仓库 `quant-research-pack/` 根目录运行：

```bash
python3 scripts/export_adapters.py --target doubao_work --out ./dist
```

执行完成后会在 `dist/doubao_work/` 生成 4 个文件：
- `doubao_quant_starter.zip`（单文件压缩包，内含 L0 纯 stdlib 脚本、3 套核心 `skills/`、6 大领域 `domain_packs/`、完整输入手册 `docs/schemas.md`、角色卡及豆包专用指引，已自动排除 `export_adapters.py` 与 Codex 专属 `AGENTS.md`）
- `system_prompt_compact.md`（粘贴进豆包指令框的运行宪法）
- `quickstart_bundle_guide.md`（本操作手册）
- `COMPACT_UPLOAD_MANIFEST.txt`（归档清单与文件配额预算表）

> **关于 `/tmp/qpack` 与 20 文件配额**：上传单个 `doubao_quant_starter.zip` 仅占工作区 1 个文件槽位，随后解压到 `/tmp/qpack` 以尽量避开工作区 20 文件配额限制。由于不同平台版本的沙箱实现可能存在差异，`/tmp` 目录是否计入文件总数上限建议在首次运行时先用简单测试验证。

---

## 第二步：初始化工作区与运行首轮探针

1. 在豆包工作 / 扣子空间新建项目，将 `system_prompt_compact.md` 全文粘贴到系统指令框。
2. 上传 `doubao_quant_starter.zip` 和你的原始数据文件（单文件建议 `< 16MB`）。
3. 发送开局指令（以中国家电国内市场准入为例）：

```text
请先执行 Step 0 解压工具包到 /tmp/qpack，并以 Compact Mode 初始化工作区 ./ws：
unzip -o doubao_quant_starter.zip -d /tmp/qpack
python3 /tmp/qpack/scripts/init_study.py --workspace ./ws --mode compact --track A --tier T2 --domain china_appliance_market_access
随后将上传原件移入 ./ws/00_raw/（只读保留），运行 eda_probe_v2.py --stage-table staged_main 输出探针事实卡，再和我开展 G0+G1 合并批卡确认。
```

确认业务目标与口径后，让 Agent 回写 `ws/_control/study_spec.yaml` 并冻结规格（必须带 `--statement` 原样转述你的批准内容）：

```bash
python3 /tmp/qpack/scripts/state_and_gates.py --workspace ./ws --action approve \
  --statement "批准 2026-07 冰箱国内准入口径与国标版本锁，按 Compact Mode 推进分析"
```

---

## 第三步：处理 `> 16MB` 大 CSV 与扫描 PDF

### 场景 A：CSV 超过 16MB（如 45MB 跨平台舆情 CSV）
在本地先用 3 行 Python 按行数切成每片 10–14MB（保留首行表头），依次上传 `part_01.csv` 至 `part_04.csv`：

```bash
python3 -c '
import pathlib
src = pathlib.Path("raw_45mb.csv")
lines = src.read_text(encoding="gb18030", errors="replace").splitlines(True)
hdr, body = lines[0], lines[1:]
n = 4
chunk = (len(body) + n - 1) // n
for i in range(n):
    pathlib.Path(f"part_{i+1:02d}.csv").write_text(hdr + "".join(body[i*chunk:(i+1)*chunk]), encoding="utf-8")
'
```

在豆包沙箱中运行 Chunked Ingest 并同步落盘至 `workspace.sqlite`：

```bash
python3 /tmp/qpack/scripts/eda_probe_v2.py --workspace ./ws \
  --input ./ws/00_raw/part_01.csv ./ws/00_raw/part_02.csv ./ws/00_raw/part_03.csv ./ws/00_raw/part_04.csv \
  --chunk-parent raw_45mb --stage-table staged_posts
```

探针会自动探测 UTF-8 / GB18030 编码、隔离坏行到 `workspace.sqlite` 的 `quarantine_rejects` 表，并在 `_control/state.json` 记录 `part_sha256[]` 与 `merged_sha256`。

随后先参照 `/tmp/qpack/docs/schemas.md` 创建 `/tmp/align_rules.json`（置于 `/tmp/` 不占用工作区文件配额），再运行清洗与三守恒桥：

```bash
python3 /tmp/qpack/scripts/align_apply.py --workspace ./ws --input sqlite://staged_posts \
  --rules /tmp/align_rules.json --out-table aligned_posts --out-bridge-spec /tmp/bridge_spec.json
python3 /tmp/qpack/scripts/conservation_bridge.py --workspace ./ws \
  --raw sqlite://staged_posts --aligned sqlite://aligned_posts --spec /tmp/bridge_spec.json
```

### 场景 B：`> 16MB` 扫描 PDF（无 Docling/MinerU OCR）
1. 切勿强行在弱沙箱跑大模型 OCR 或让模型凭记忆补写财务数字。
2. 定位核心三表物理页码后，用本地工具将核心三表转成极简 CSV 上传，由 Agent 写入 `workspace.sqlite` 的 `staged_manual` 表（注明 `extraction_mode: human_transcribed` 与页码），随后校验三表恒等式与行列守恒。

---

## 第四步：防 1 小时容器回收与跨会话冷启动复核（`Ephemeral Relay`）

豆包/扣子沙箱闲置约 1 小时会自动回收容器，且新会话通常隔离旧磁盘。建议在主分析会话编译出 `report.md` / `report.html` 后，立即打包交接并在新会话完成冷启动核验：

1. **在主会话末尾打包交接包（并记录输出的 `bundle_sha256`）**：
   ```bash
   python3 /tmp/qpack/scripts/pack_relay.py --workspace ./ws --action pack --out ./relay_snapshot.zip
   ```
   将 `relay_snapshot.zip` 下载到本地留存，并复制终端输出的 `bundle_sha256`（用于新会话带外完整性校验）。
2. **新开一个完全干净的豆包会话（冷启动复核）**：
   - **同时上传** `doubao_quant_starter.zip`（提供校验脚本）和刚下载的 `relay_snapshot.zip`（提供待检产物）；
   - 发送如下复核指令（将 `<bundle_sha256>` 替换为打包时记录的哈希；仅本地非对抗调试无带外哈希时可改用 `--allow-unverified`）：
     ```text
     你现在担任冷启动只读核验员，禁止修改报告正文或 factsheet.json。
     请执行以下命令完成核验（Relay 包不含 00_raw/ 原件与完整底层 sqlite，使用 --relay-mode / ephemeral_relay 核验包内全部产物）：
     unzip -o doubao_quant_starter.zip -d /tmp/qpack
     python3 /tmp/qpack/scripts/pack_relay.py --workspace ./audit_ws --action unpack \
       --bundle ./relay_snapshot.zip --expected-bundle-sha256 <bundle_sha256> --out ./audit_ws
     python3 /tmp/qpack/scripts/state_and_gates.py --workspace ./audit_ws --action check_stale --read-only --relay-mode
     python3 /tmp/qpack/scripts/verify_factsheet_v2.py --workspace ./audit_ws \
       --report ./audit_ws/05_delivery/report.md \
       --factsheet ./audit_ws/04_analysis/factsheet.json \
       --out ./audit_ws/04_analysis/audit_report.json \
       --isolation-level ephemeral_relay
     请原样贴出命令退出码、violations 清单，并做模型语义复核（非人工）核对实体属性与口径边界。
     ```
3. **Track B 轻量任务（如创新管理假设台账）无文件交接方案**：
   ```bash
   python3 /tmp/qpack/scripts/pack_relay.py --workspace ./ws --action capsule
   ```
   复制终端输出的 `<= 2,000` 字节状态胶囊，粘贴到新会话中开展冷启动质询。

---

## 第五步：工作区文件配额自查表（Compact Mode）

| 工作区层级 | 物理文件 | 数量 |
| :--- | :--- | :---: |
| `_control/` | `study_spec.yaml`, `state.json`, `abandoned_and_decisions.md` | 3 |
| 数据中间层 | `workspace.sqlite`（收拢 staged/mappings/aligned/tables/quarantine） | 1 |
| 事实与盲检 | `04_analysis/factsheet.json`, `04_analysis/audit_report.json` | 2 |
| 最终交付 | `05_delivery/report.html`（内联 SVG）+ `[可选] report.md` | 1–2 |
| 用户原件分片与工具包 | `00_raw/part_01..k` + `doubao_quant_starter.zip` | 2–5 |
| 外置规则与模板（建议放 `/tmp/`） | `align_rules.json`、`gates_input.json`、`report.tpl.md` 等 | 0–4 |
| **合计** | **核心固定产物 7–8 个；全放工作区约 13–17 个（仍低于 20 上限）** | **9–17 / 20** |
