# S2 四层可逆清洗对齐、PDF 算术守恒与三守恒桥规范

本文件是 `skills/quant-core/SKILL.md` 的 L3 清洗与对齐规范。核心公理：**`00_raw/` 绝对不可变，主观业务裁定与客观确定性变换物理分离，未经三道数学守恒桥的对齐数据严禁进入建模。**

---

## 一、四层可逆清洗对齐目录（Standard / Compact 1:1 同构）

| 层级 | Standard Mode 物理路径 | Compact Mode（`workspace.sqlite` 对应表） | 核心职责与不可变规则 |
| :--- | :--- | :--- | :--- |
| **L0 原始层** | `00_raw/<files>` + `raw_manifest.json` + `[按需] quarantine_rejects.csv` | `00_raw/<part_01..k>`（`state.json` 记分片哈希）+ `quarantine_rejects` 表 | **绝对只读不可变**；`eda_probe_v2.py` 探测 UTF-8/UTF-8-SIG/GB18030，坏行（列数错/解码错）隔离入 `quarantine_rejects`，不崩溃不静默吞行 |
| **L1 标准化暂存** | `01_staged/` | `staged_*` 表（含 `staged_manual`） | 仅做格式标准化：编码转 UTF-8、日期 ISO-8601、数字去千分位与括号负数转负号、PDF 抽取附单元格溯源坐标 |
| **L2 显性映射与裁定** | `02_mappings/crosswalk.csv`、`rules_and_masks.yaml`、`exceptions_and_overrides.csv` | `crosswalk`、`exceptions_and_overrides` 表（规则存 `_control/` 或库表） | **所有主观业务裁定独占此层**：实体归并映射、混杂脉冲/水军掩码、人工覆写判定与抽检 `human_verdict`，绝不硬编码进清洗脚本 |
| **L3 对齐分析底座** | `03_aligned/`（含 `reconciliation_bridge.json`） | `aligned_*` + `reconciliation_bridge` 表 | 由 `01_staged` + `02_mappings` 确定性重放生成，必须附通过 `conservation_bridge.py` 的三守恒桥回执 |

---

## 二、PDF 防失真抽取与大扫描件 `Abstain-to-Human` 兜底

1. **单元格级强制溯源**：每条从年报、ESG 报告、标书或补贴细则抽取的数值记录，必须携带最小溯源元组 `(source_file, sha256, page_no, table_id, bbox)`（无 `bbox` 时至少保留物理页码与表序号）。
2. **机械算术与符号防错**：
   - 必须把财务/审计报表中的括号数字（如 `(1,234.5)`）规范解析为负数 `-1234.5`，严禁丢负号；
   - 抽取完毕立即校验表内行合计、列合计与三表恒等式（如资产 = 负债 + 所有者权益），算术不平立即标红拦截。
3. **无 OCR 云沙箱的扫描件 PDF 最小人工补救接口**：
   - 当遇到无文本层的扫描 PDF（或 >16MB 大年报）且宿主缺少 L2 增强工具（`Docling` / `MinerU` 需 10–20GB 权重，严禁在 1GB 云沙箱硬装）时，**严禁猜测或编造数字**；
   - Agent 先定位目标物理页码并触发 `Abstain-to-Human`，请人类用预览器仅誊录**核心三表或关键附表**为极简 CSV/Markdown 注入 `staged_manual`（显式打标 `extraction_mode: human_transcribed`），随即自动跑行/列算术守恒与三表恒等式校验（不平 `exit 1`），兼顾 100% 保真与零死锁。

---

## 三、实体解析漏斗与家电“型号马甲/一机多码”归一

跨渠道/跨平台合表必须按四级漏斗推进，严禁直接按未清洗名称字符串 `JOIN`：
1. **Stage 1 · 确定性文本规范化与指纹聚类（L0 纯 Python）**：
   - 调用 `scripts/common.py` 内嵌的 **OpenRefine Fingerprint / N-Gram Fingerprint** 聚类（大小写/全半角/标点/空格/停用词折叠），零 Java 依赖快速收拢拼写变体。
2. **Stage 2 · 权威外部唯一键硬锚定**：
   - **企业主体**：优先对齐统一社会信用代码、证券代码或 **GLEIF LEI**；
   - **中国家电渠道型号马甲（一机多码）**：同一物理机型在京东、天猫、拼多多、线下常换后缀型号（如 `-J` / `-T` / 专供尾缀）。**禁止仅按型号字符串分组**，必须优先以 **中国能效/水效备案号 + 核心硬件指纹（容积/能效等级/制冷量/洗净比/外形尺寸）** 归并为唯一 `canonical_sku_id`，映射关系落盘 `crosswalk.csv`。
3. **Stage 3 · 概率/模糊匹配辅助**：
   - L0 用标准库 `difflib` 分块比对；本地 L1 环境可叠加 `Splink`（Fellegi-Sunter）或 `RapidFuzz`。
4. **Stage 4 · Pareto 灰区人工裁决（G2 `Exception-Triage`）**：
   - 置信度处于灰区的候选映射，按**业务权重（金额 / 销量 / 声量）降序**取 **Top ≤10** 写入 `exceptions_and_overrides.csv` 交人类单批裁决；人类裁定永久沉淀在映射表，重跑可 100% 复现。

---

## 四、五维口径对齐标准

1. **防前视时间挂接（`ASOF JOIN`）**：挂接汇率、税率、国补政策窗口、排放因子或生效国标版本时，调用 `common.py` 的 `asof_join_bisect`（或 L1 DuckDB `ASOF JOIN`），严格匹配 `effective_date <= record_date` 的最新生效记录，杜绝未来信息穿越。
2. **防混加量纲保护（`Qty(Decimal, dim)`）**：所有物理量与货币量经 `Decimal` + 量纲标签运算，异量纲加减直接抛 `UnitMismatchError`（防止把 `kg` 与 `t`、`kWh` 与 `MWh`、元与万元直接相加）。
3. **实付价与价格带四段拆解**（家电及零售关键口径）：
   - 明确拆清 **`吊牌价 → 平台券后价 → 国补前成交价 → 消费者实付价`**，所有价差（满减券、以旧换新国补、返利、逆向退货冲销）单独成列进入金额守恒桥，严禁用吊牌价伪装到手价。
4. **四元缺失语义（严禁 `not_found = 0`）**：
   - 所有缺值必须显式编码为四选一：`explicit_zero`（明确披露为零）、`missing_unreported`（未披露/未找到）、`not_applicable`（不适用）、`redacted`（脱敏/保密）。计算均值、渗透率与集中度时仅 `explicit_zero` 可参与数值零运算。
5. **行业/国际分类对照桥**：AVC 与 GfK 渠道口径差异、IPC/CPC 与 WIPO Schmoch 产业对照表、多平台内容标签均须在 `crosswalk` 显式映射并保留原字段。

---

## 五、三道数学守恒桥（`conservation_bridge.py`，任一失败 `exit 1`）

```bash
python3 scripts/conservation_bridge.py --workspace <dir> --raw <path|table> --aligned <path|table> --spec <bridge_json>
```

1. **守恒桥 1 · 防扇出基数断言（Anti-Fan-Out）**：
   - Crosswalk `JOIN` 必须显式声明 `join_cardinality` 为 `1:1` 或 `N:1`；校验关联前后主键基数与行数无多对多静默膨胀（根治马甲机归并或跨表合表导致的双倍计数）。
2. **守恒桥 2 · 行数守恒方程**：
   $$N_{\text{raw}} = N_{\text{aligned}} + N_{\text{quarantined}} + N_{\text{dedup}} + N_{\text{masked}} - N_{\text{splits}}$$
   任何删行、去重、坏行隔离或掩码剔除都必须在桥接项中精确记账，未解释行数差必须严格等于 `0`。
3. **守恒桥 3 · 总量 / 金额与实付价守恒方程（`Decimal` 精确算术）**：
   $$\sum V_{\text{raw}} = \sum V_{\text{aligned}} + \sum \Delta_{\text{FX/unit/deflator}} + \sum V_{\text{coupon/subsidy/rebate}} + \sum V_{\text{reversals\_masked}} + \sum V_{\text{excluded}}$$
   未解释金额/总量差额超过容差（默认 `0.01`）即判定失败并 **`exit 1`**，阻断进入 S3。

---

## 六、真实双盲分层抽检（`stratified_audit_v2.py`）

彻底杜绝旧版“仅字面 `re.escape` + 6/12 类无条件 `return True` + 无阴性 Recall”的伪抽检：
```bash
# 抽样：产出含空 human_verdict (TP/FP/TN/FN) 与 human_note 的审阅表
python3 scripts/stratified_audit_v2.py --workspace <dir> --mode sample --input <path|table> --rules <rules_file> --seed 20261104

# 打分：校验是否真实人工回填，计算每类 Precision / Recall / F1
python3 scripts/stratified_audit_v2.py --workspace <dir> --mode score --input <path|table> --rules <rules_file> --seed 20261104
```
- 规则文件支持完整正则表达式与负向先行断言 `(?!...)`；
- 同时抽取**命中阳性样本（检 Precision）**与**未命中阴性样本（检 Recall）**；
- 若人工判定列 `human_verdict` 全空或未达覆盖要求，脚本强制将 `state.json` 锁为 **`audit_mode: "rule_only"`**，S5 的 `verify_factsheet_v2.py` 会机械拦截报告中任何“人工语义复核 / 人工逐条核验”的越界宣称。
