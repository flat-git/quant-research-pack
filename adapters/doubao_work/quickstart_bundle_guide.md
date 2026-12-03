# 豆包工作 / 扣子空间 手把手落地操作手册

本手册面向云端弱沙箱物理限制（单项目 `<= 20` 文件、部署态单文件 `<= 16MB`、1GB 磁盘、1 小时闲置自动回收容器、零外网 `pip install`），一步步演示如何零报错跑通定量研究与冷启动盲检。

---

## 第一步：本地一键打包精简上传包

在仓库 `quant-research-pack/` 下运行：

```bash
python3 scripts/export_adapters.py --target doubao_work --out ./dist
```

执行完成后会在 `dist/doubao_work/` 生成：
- `doubao_quant_starter.zip`（**单文件压缩包**，仅占豆包项目 **1 个上传文件槽位**，内含 L0 纯 stdlib 脚本、精简 `skills/` 与 6 大领域 `domain_packs/`）
- `system_prompt_compact.md`（粘贴进指令框的运行宪法）
- `COMPACT_UPLOAD_MANIFEST.txt`（精确物理文件数预算清单）

### 为什么打包成单个 zip？
豆包工作/扣子空间对项目文件数有硬顶（20 文件）。直接上传散落的脚本和 YAML 会瞬间占满配额；上传单文件 `doubao_quant_starter.zip` 后，在沙箱内解压至 `/tmp/qpack`（或独立运行目录），**研究工作区 `ws/` 内框架自产文件仅 7–8 个，留足 4–6 个槽位给你的原始数据文件，总计严格 `<= 14 / 20`**！

---

## 第二步：初始化工作区与粘贴指令

1. 打开豆包工作 / 扣子空间新建项目，将 `system_prompt_compact.md` 全文粘贴到专家系统指令中。
2. 上传 `doubao_quant_starter.zip` 与你的原始数据文件（单个文件 `< 16MB`）。
3. 对 Agent 发送开局指令（以中国家电国内准入为例）：

```text
请先解压 doubao_quant_starter.zip 到 ./qpack，然后以 Compact Mode 初始化工作区 ./ws：
python3 qpack/scripts/init_study.py --workspace ./ws --mode compact --track A --tier T2 --domain china_appliance_market_access
随后把上传的原始文件移入 ./ws/00_raw/（只读不动原件），运行 eda_probe_v2.py 输出探针事实卡，再开始 S0 Decision-Grill。
```

---

## 第三步：如何处理 `> 16MB` 大 CSV 与扫描 PDF

### 场景 A：CSV 超过 16MB（例如 ST-1 的 45MB 舆情大表）
在本地先用 3 行 Python 按行数切成每片 10–14MB（保留表头），依次上传 `part_01.csv`、`part_02.csv`、`part_03.csv`、`part_04.csv`：

```bash
# 本地切片示例（每片约 12MB，保留首行表头）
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

上传 4 个分片后，在豆包沙箱中运行 Chunked Ingest：

```bash
python3 qpack/scripts/eda_probe_v2.py --workspace ./ws \
  --input ./ws/00_raw/part_01.csv ./ws/00_raw/part_02.csv ./ws/00_raw/part_03.csv ./ws/00_raw/part_04.csv \
  --chunk-parent raw_45mb
```

探针会自动探测 GB18030/UTF-8 编码、隔离坏行到 `workspace.sqlite` 的 `quarantine_rejects` 表、写入 `part_sha256[] + merged_sha256` 到 `_control/state.json`，绝不撑爆 1GB 盘或 20 文件墙。

### 场景 B：`> 16MB` 扫描 PDF 年报（无 Docling/MinerU OCR）
1. 切勿强行让弱沙箱跑大模型 OCR 或让 LLM 凭印象编造表格。
2. 定位目标财务三表物理页码后，用本地/预览器将核心三表转成极简 CSV 片段上传或粘贴，由 Agent 写入 `workspace.sqlite` 的 `staged_manual` 表（标注 `extraction_mode: human_transcribed` + 物理页码），并立即校验资产=负债+权益恒等式与行列守恒。

---

## 第四步：防 1 小时容器回收与跨会话冷启动盲检（`Ephemeral Relay`）

豆包/扣子沙箱闲置约 **1 小时自动回收容器**，且新会话可能隔离旧磁盘。严禁在同一长会话末尾由写报告的同一个上下文“自己查自己”！

### 标准交接操作（约 60 秒）
1. **在主分析会话末尾（编译完 `report.md`/`report.html` 后）打包交接胶囊**：
   ```bash
   python3 qpack/scripts/pack_relay.py --workspace ./ws --action pack --out ./relay_snapshot.zip
   ```
   立即将 `relay_snapshot.zip` 下载到本地留存（既是断点防丢备份，也是盲检输入）。
2. **新开一个完全干净的豆包会话（冷启动盲检员）**：
   - 上传 `doubao_quant_starter.zip` 和刚下载的 `relay_snapshot.zip`；
   - 发送如下盲检指令：
     ```text
     你现在是绝对只读冷启动盲检员，严禁修改报告正文或 factsheet。
     请解压 doubao_quant_starter.zip 到 ./qpack，并执行：
     python3 qpack/scripts/pack_relay.py --workspace ./audit_ws --action unpack --bundle ./relay_snapshot.zip
     python3 qpack/scripts/state_and_gates.py --workspace ./audit_ws --action check_stale
     python3 qpack/scripts/verify_factsheet_v2.py --workspace ./audit_ws \
       --report ./audit_ws/05_delivery/report.md \
       --factsheet ./audit_ws/04_analysis/factsheet.json \
       --out ./audit_ws/04_analysis/audit_report.json \
       --isolation-level ephemeral_relay
     请原样贴出命令退出码、violations 清单及实体属性抽核结论。
     ```
3. **Track B 轻量任务（如创新管理 H3 提案）无文件交接方案**：
   ```bash
   python3 qpack/scripts/pack_relay.py --workspace ./ws --action capsule
   ```
   直接复制终端输出的 **`<= 2,000` 字节紧凑状态胶囊**，粘贴到新会话中开展冷启动红军质询与盲检。

---

## 第五步：文件配额自查清单（Compact Mode 硬约束）

| 工作区层级 | 物理文件 | 数量 |
| :--- | :--- | :---: |
| `_control/` | `study_spec.yaml`, `state.json`, `abandoned_and_decisions.md` | 3 |
| 数据中间层 | `workspace.sqlite`（收拢 staged/mappings/aligned/tables/quarantine） | 1 |
| 事实与盲检 | `04_analysis/factsheet.json`, `04_analysis/audit_report.json` | 2 |
| 最终交付 | `05_delivery/report.html`（内联 SVG）+ `[可选] report.md` | 1–2 |
| 用户原件分片 | `00_raw/part_01..k` | 1–4 |
| 工具包压缩包 | `doubao_quant_starter.zip` | 1 |
| **合计** | **严格低于 20 文件硬上限** | **9–13 / 20** |
