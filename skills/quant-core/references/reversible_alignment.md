# S2 四层可逆清洗、规则对齐与三项守恒核对规程

本文件是 `quant-core` 的 S2 数据治理规范。核心约定：**`00_raw/` 只读不改，坏行隔离与主观业务规则外置，对齐结果须通过防扇出、行数与金额三项守恒检查后再进入建模。**

---

## 一、四层可逆目录与 Compact SQLite 对应表

| 层级 | Standard Mode 物理路径 | Compact Mode（`workspace.sqlite`） | 职责与边界 |
| :--- | :--- | :--- | :--- |
| **L0 原始层** | `00_raw/<files>`（清单写至 `_control/raw_manifest.json`） | `00_raw/<part_01..k>`（分片哈希记入 `state.json`） | **只读不改**；`raw_manifest.json` 与 `state.json` 统一保存相对工作区路径，不往 `00_raw/` 写任何文件 |
| **L1 暂存与坏行隔离** | `01_staged/`（含 `01_staged/quarantine_rejects.csv`） | `staged_*` 表 + `quarantine_rejects` 表 | `eda_probe_v2.py` 自动识别 UTF-8 / UTF-8-SIG / GB18030，将解码错或列数错的坏行写入隔离区，不写回 `00_raw/`；加 `--stage-table <name>` 可直接产出干净暂存表供下游消费 |
| **L2 显性映射与规则** | `02_mappings/align_rules.json`、`crosswalk.csv`、`audit_rules.yaml`、`exceptions_and_overrides.csv`、`bridge_spec.json` | 映射表（`crosswalk`、`exceptions_and_overrides`）与规则文件 | 所有主观业务裁定（去重规则、退款/脉冲掩码、马甲映射、人工抽检判定）外置管理，不写死进业务脚本 |
| **L3 对齐底座** | `03_aligned/`（含 `reconciliation_bridge.json`） | `aligned_*` + `reconciliation_bridge` 表 | 由 `align_apply.py` 按 `L1 + L2` 确定性重放生成，并经 `conservation_bridge.py` 验平 |

---

## 二、标准无死胡同执行链路（同时适用 Compact 与 Standard）

当原始 CSV 含坏行（如列数异常或乱码金额）时，如果直接把未清洗的原始 CSV 传给 `conservation_bridge.py --raw`，坏行中的非法金额会触发 `VALUE_DECIMAL_PARSE_ERROR`。标准做法如下：

```bash
# 1. 只读探针 + 暂存干净行（坏行自动写入 01_staged/quarantine_rejects.csv 或 sqlite quarantine_rejects）
python3 scripts/eda_probe_v2.py --workspace <ws> --input <ws>/00_raw/orders.csv --pk-col order_id --date-col order_date --stage-table orders

# 2. 按外置规则执行主键去重、退款掩码、显式剔除与 Crosswalk，并自动生成 bridge_spec.json
python3 scripts/align_apply.py --workspace <ws> --input sqlite://staged_orders --rules <ws>/02_mappings/align_rules.json --out-table aligned_orders --out-bridge-spec <ws>/02_mappings/bridge_spec.json

# 3. 跑三项数学守恒校验（raw 指向干净暂存表，与 align_apply 自动产出的 bridge_spec 严丝合缝）
python3 scripts/conservation_bridge.py --workspace <ws> --raw sqlite://staged_orders --aligned sqlite://aligned_orders --spec <ws>/02_mappings/bridge_spec.json
```

> 若在 Standard 模式下希望以 CSV 落地对齐表，可将 `--out-table aligned_orders` 替换为 `--out-csv <ws>/03_aligned/aligned_orders.csv`，并将 `conservation_bridge.py --aligned` 指向该 CSV 路径。

---

## 三、PDF 表格核对、实体归并与五维口径对齐

1. **PDF 抽取与大扫描件兜底**：
   - 从年报、ESG 报告或政策细则抽取的表格单元格，须保留 `(source_file, sha256, page_no, table_id, bbox)`（至少保留物理页码与表序号），把财务括号数字 `(1,234.5)` 规范解析为负数 `-1234.5`，并核对行/列合计与三表恒等式。
   - 受限沙箱缺少 L2 OCR 工具（如 `Docling`/`MinerU`）且遇到大扫描件 PDF 时，不臆测数字：定位目标物理页码后触发 `Abstain-to-Human`，请人仅誊录核心三表注入 `staged_manual`（标 `extraction_mode: human_transcribed`）并跑算术守恒核对。
2. **实体解析与家电“型号马甲/一机多码”归并**：
   - 先用 `common.py` 内置的标准库 OpenRefine Fingerprint / N-Gram 聚类收拢拼写变体；
   - 再按权威唯一键锚定：企业优先用统一社会信用代码/证券代码/GLEIF LEI；国内家电跨渠道型号马甲优先以**中国能效/水效备案号 + 核心硬件指纹（容积/能效等级/关键规格）**归并为唯一 `canonical_sku_id`；
   - 灰区候选按金额/销量/声量降序取 **Pareto Top ≤10** 写入 `exceptions_and_overrides.csv` 交人类确认（触发 `TR-U`）。
3. **五维口径对齐要点**：
   - **防前视时间挂接**：使用 `common.py` 的 `asof_join_bisect`（`effective_date <= record_date`）挂接汇率、税率、国补窗口、排放因子或生效国标版本；
   - **量纲保护**：使用 `Qty(Decimal, dim)` 防止把 `kg` 与 `t`、`kWh` 与 `MWh`、元与万元直接混加；
   - **四段实付价拆解**：明确区分 `吊牌价 → 平台券后价 → 国补前成交价 → 消费者实付价`，所有券/补/返利/退货冲销单列进入守恒桥；
   - **四元缺失语义**：显式区分 `explicit_zero`、`missing_unreported`、`not_applicable`、`redacted`，不把未披露填成 `0`；
   - **跨平台分类对照**：AVC/GfK 渠道口径与 IPC/WIPO Schmoch 对照关系保存在 `02_mappings/` 并保留原字段。

---

## 四、三项数学守恒桥（`conservation_bridge.py`）与白名单约束

1. **防扇出基数核对**：`join_cardinality` 显式声明 `1:1` 或 `N:1`，检测跨表关联是否引入多对多重复计数；
2. **行数守恒方程**：
   $$N_{\text{raw}} = N_{\text{aligned}} + N_{\text{quarantined}} + N_{\text{dedup}} + N_{\text{masked}} - N_{\text{splits}}$$
3. **金额/总量守恒方程（精确 `Decimal` 算术）**：
   $$\sum V_{\text{raw}} = \sum V_{\text{aligned}} + \sum \Delta_{\text{FX/unit/deflator}} + \sum V_{\text{coupon/subsidy/rebate}} + \sum V_{\text{reversals\_masked}} + \sum V_{\text{excluded}}$$
   - `value_tolerance` 受合法范围校验（非负且不超过上限，默认 `0.01`）；
   - `value_adjustments` 仅接受脚本白名单内的标准调整科目，禁止通过随意自定义差额科目强行配平。

---

## 五、分层规则抽检与 `audit_mode`（`stratified_audit_v2.py`）

```bash
# 1. 抽样：生成含空 human_verdict (TP/FP/TN/FN) 与 human_note 的审阅表
python3 scripts/stratified_audit_v2.py --workspace <ws> --mode sample --input <src> --rules <audit_rules.yaml> --text-col <col> --id-col <id_col> --seed 20261104

# 2. 打分：核查人工回填并计算每类与宏平均 Precision / Recall / F1
python3 scripts/stratified_audit_v2.py --workspace <ws> --mode score --input <src> --rules <audit_rules.yaml> --seed 20261104 [--min-precision 0.9] [--min-recall 0.85] [--require-human]
```
- 原生支持完整 Python 正则与负向先行断言 `(?!...)`，不再调用 `re.escape`；
- 同时抽取命中阳性样本（估 Precision）与未命中阴性样本（估 Recall）；
- 若 `human_verdict` 未真实回填或未达门槛，`state.json` 中 `audit_mode` 保持 `"rule_only"`，下游 `verify_factsheet_v2.py` 将拦截报告中任何“人工语义复核 / 人工逐条核验”表述。
