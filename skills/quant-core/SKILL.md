---
name: quant-core
description: >
  跨领域通用定量研究核心内核。统筹 S0–S5 双轨研究状态机（Track A 富数据统计轨含低 N 自动切换 + Track B 贫数据假设-知识台账旁路）、
  Standard/Compact 双模存储（支持豆包工作 ≤20 文件弱沙箱）、四层可逆清洗对齐与三守恒桥、8 大声明式门禁原语、
  以及 Tier 1/2/3 多智能体与 Ephemeral Relay 跨会话交接协议。适用于竞品对标、企业战略、企业舆情、中国家电国内市场准入、
  ESG 与创新管理等全部决策级定量研究任务。
---

# Quant Core · 通用定量研究核心内核

> **第一性原理定位**：在有限人类注意力与算力约束下，将异构、脏乱、口径冲突的经验现实转化为**可证伪、可审计、面向具体行动的决策级信念更新**。
> 仓库历史演进中，仅 `weibo-haier-2026-11` 为有效正向流程参照（并已在 v1.2 根治其伪抽检与实体职务错写两项瑕疵）；其余旧案例仅作反面教训（防假对账池、防机械填表缺洞见、防低 $N$ 伪精密），严禁沿用旧版数字袋校验或弱产出模板。

## 一、渐进披露参考索引（按阶段按需读取，防 Context Rot）

执行对应阶段前，只读取所需参考文件，不要一次性全量灌入上下文：
1. **S0–S1 / S3–S4 门禁、低 $N$ 开关与 Track B 旁路**：[state_machine_and_gates.md](references/state_machine_and_gates.md)
2. **S2 四层可逆清洗对齐、PDF 算术守恒、马甲归一与三守恒桥**：[reversible_alignment.md](references/reversible_alignment.md)
3. **Tier 1/2/3 动态路由、1+4+2 单写者锁与 `Ephemeral Relay`**：[swarm_and_relay.md](references/swarm_and_relay.md)
4. **人机访谈与反顺从拷问（S0/S1/S2/S3/S5 门禁节点）**：`skills/research-interviewer/SKILL.md`
5. **去 AI 腔商业写作、删除测试与模板编译（S5）**：`skills/executive-writer/SKILL.md`
6. **六大聚焦 Domain Pack**（按课题择一加载 `pack.yaml` + `confounders_and_rules.yaml`）：
   - `domain_packs/competitive_benchmarking/`（竞品与对标分析）
   - `domain_packs/strategy_management/`（企业战略与经营分析）
   - `domain_packs/public_opinion/`（企业舆情与社媒情报）
   - `domain_packs/china_appliance_market_access/`（中国家电国内市场准入）
   - `domain_packs/esg_sustainability/`（ESG 与可持续发展）
   - `domain_packs/innovation_management/`（创新管理与研发组合）

---

## 二、S0–S5 双轨端到端研究流程

```text
S0 决策立项 Decision-Grill（定轨 A/B/hybrid · 定档 T1/T2/T3 · 定模式 standard/compact · urgency）
 ├─ Track A（富数据历史可观测态）
 │    S1-A 只读探针 eda_probe_v2 + 外部版本锁 reference_version_lock + Scope Grill
 │      ↓
 │    S2   四层可逆清洗对齐 + Pareto 灰区裁决 + conservation_bridge 三守恒桥（失败 exit 1）
 │      ↓
 │    S3-A 前置 Pilot 试跑淘汰 + 按 N_eff 自动锁定统计档位 + approve 冻结 spec_sha256
 │      ↓
 │    S4-A 确定性深算（硬规则优先 → N_eff>=30 零模型/多口径/反驳；N_eff<15 Low-N M-Audit）+ 抽检打分
 │
 └─ Track B（零历史/极贫数据前沿提案旁路，跳过 S2 清洗与统计 Pilot）
      S1-B BP 核心假设抽取 + 外部参考类基率检索 + 版本锁
        ↓
      S3-B 冻结 assumption_ledger 与预设 Kill Criteria
        ↓
      S4-B Discovery-Driven 逆向利润表 + 基率镜像对比 + 5%–10% 最小证伪实验设计
 ↓
S5 源头模板编译（compile_report）→ 独立冷启动盲检（verify_factsheet_v2）→ Pre-mortem CFF → 签发交付
```

### 六大定量方法簇速配（Track A · S3 Pilot 筛选用）
面对具体数据，严禁机械套全套算法；先依探针特征从以下方法簇选候选，用百行内 `pilot_*.py` 实测信噪比后输出《能支撑 ✅ / 有限支撑 ⚠️ / 淘汰 ❌》清单：
- **M-Net（关系网络与级联）**：有向中心性、Louvain 模块度 $Q$（注意 $Q<0.15$ 往往证伪山头割据、证实单核广播）、共参与二分图 Jaccard、级联响应时延 CDF（缺中间跳链路禁画多跳树）。
- **M-Panel（分层面板与角色分型）**：核心平衡面板（默认完整期活跃 $\ge 80\%$）、双口径渗透率热力图（全量 vs 纯净/原创）、公开阈值角色分型（人数之和严格等于 $N$）。
- **M-Ops（节律与机制指纹）**：时/分/秒卡点率对比均匀随机零模型（如 `:00/:30` 基线 $3.3\%$、`:00–:02` 基线 $5.0\%$、周末 $28.6\%$；时间戳截断则立即淘汰）。
- **M-Time（时序与子语境漂移）**：自动识别脉冲事件掩码 + **四口径稳健性检验**（①核心面板 ②全量 ③纯净子集 ④剔除脉冲；四口径同向方可称稳健趋势）+ 异常峰值 Top-5 原文钻取。
- **M-Signal（弱信号与五维评分卡）**：高层首提至全网扩散提前期（Lead Time）+ 0–2 分 × 5 维（持续性、发起层级、跨层扩散、实质性、外部印证）+ 强制保留 2–3 个负向噪声对照。
- **M-Dist（集中度与非参数分布）**：总额-冲销-净额恒等桥接 + CRn/HHI（覆盖不全禁称全盘 CRn/HHI，匿名缺失须分报占比）+ 偏度比（均值/中位数）`> 2.0` 时强制改用中位数/IQR/P90 并淘汰普通 OLS。

---

## 三、Standard Mode 与 Compact Mode 存储契约

按目标宿主物理配额在 S0 `init_study.py --mode` 一次锁定，两模式共享 1:1 同构逻辑模型，脚本透明兼容 CSV 路径与 `sqlite://table_name`：

| 逻辑层 | Standard Mode（Claude Code / Codex / WorkBuddy / Antigravity） | Compact Mode（≤20 文件弱云沙箱：豆包工作 / 扣子空间） | Compact 物理文件数 |
| :--- | :--- | :--- | :---: |
| **控制面** | `_control/study_spec.yaml`、`_control/state.json`、`_control/abandoned_and_decisions.md`、`[T2/T3] _control/board.jsonl` | 仅 3 文件（`raw_manifest` 折叠入 `state.json`，T1 不建 `board.jsonl`） | **3** |
| **原始数据** | `00_raw/<files>` + `raw_manifest.json` + `[按需] quarantine_rejects.csv` | `00_raw/<part_01..k>`（>16MB 走 Chunked Ingest，`state.json` 记分片与合并哈希） | **1–4** *(用户自带)* |
| **清洗与底表** | `01_staged/` + `02_mappings/` + `03_aligned/` + `04_analysis/tables/` | **全部收拢进单文件 `workspace.sqlite`**（纯 stdlib `sqlite3`，零 DuckDB 依赖） | **1** |
| **事实与盲检** | `04_analysis/factsheet.json` + `04_analysis/audit_report.json` | `04_analysis/factsheet.json` + `04_analysis/audit_report.json` | **2** |
| **终稿交付** | `05_delivery/figures/*.png` + `report.tpl.md` + `report.md/.html` | 内存流式编译单文件 `report.html`（全内联 SVG，零散落 PNG）+ `[可选] report.md` | **1–2** |
| **物理文件总计** | 按项目展开 | **框架自产 ≤8（硬上限 ≤10），含分片原件总计 ≤14 < 20 物理红线** | **≤14 / 20** |

---

## 四、标准 L0 确定性脚本 CLI 速查（严禁编造参数名）

全部脚本均基于 Python 3.9+ 纯标准库零依赖运行；任一门禁失败强制 `exit 1`：

```bash
# 1. S0 初始化工作区（自动按 mode 生成 Standard 目录或 Compact workspace.sqlite）
python3 scripts/init_study.py --workspace <dir> --mode <standard|compact> --track <A|B|hybrid> --tier <T1|T2|T3> --domain <domain_name> [--urgency <normal|crisis>]

# 2. S1 只读数据探针（编码探测、坏行隔离、残月检测、N_eff 档位判定、分片哈希登记）
python3 scripts/eda_probe_v2.py --workspace <dir> --input <path...> [--chunk-parent <id>]

# 3. S2 三道数学守恒桥（防扇出 + 行数守恒 + 总量/实付价守恒，未解释差额 != 0 则 exit 1）
python3 scripts/conservation_bridge.py --workspace <dir> --raw <path|table> --aligned <path|table> --spec <bridge_json>

# 4. S2/S4 真双盲分层抽检（完整正则/负向先行断言 + 阳性/阴性抽样 + 防伪 audit_mode 判定）
python3 scripts/stratified_audit_v2.py --workspace <dir> --mode <sample|score> --input <path|table> --rules <rules_file> [--seed 20261104]

# 5. S3/S4/S5 状态机与 8 大声明式门禁（防敷衍审批、范围补采、陈旧锁检查、核心规则校验）
python3 scripts/state_and_gates.py --workspace <dir> --action <approve|check_gates|check_stale|record_acquisition>

# 6. S5 源头模板编译（{{ metric.<id> }} / {{ ent.<id>.<attr> }} / {{ table.<id> }} → MD + 离线内联 SVG HTML）
python3 scripts/compile_report.py --workspace <dir> --template <report.tpl.md> --factsheet <factsheet.json> --out-md <report.md> --out-html <report.html>

# 7. S5 六重机械盲检（零自白名单、含反引号扫描、主键 pk_index、实体±20字冲突、防伪人工声明、STALE 检查）
python3 scripts/verify_factsheet_v2.py --workspace <dir> --report <report.md> --factsheet <factsheet.json> [--out <audit_report.json>]

# 8. 跨会话冷启动交接（豆包/扣子等 1h 回收容器打包 relay_snapshot.zip / 还原 / 导出 ≤2KB 状态胶囊）
python3 scripts/pack_relay.py --workspace <dir> --action <pack|unpack|capsule> [--out <path>]

# 9. 一键导出多宿主即拷即用适配包
python3 scripts/export_adapters.py --target <all|doubao_work|claude_code|workbuddy|codex_cli> --out <dist_dir>
```

---

## 五、交付前五步新鲜验证与放行清单

任何阶段宣称完成前，必须执行 `IDENTIFY → RUN → READ → VERIFY → CLAIM` 五步铁律并贴出终端新鲜回执：
- [ ] `_control/study_spec.yaml` 已通过非敷衍 `approve` 冻结，`reference_version_lock` 未过期，且 `state_and_gates.py --action check_stale` 返回 `exit 0`。
- [ ] Track A 课题已过 `conservation_bridge.py` 三守恒桥（`exit 0`），且已按 `N_eff` 正确启用对应统计档位；Track B 课题已冻结假设-知识台账、外部参考类基率与预设 `Kill Criteria`。
- [ ] 凡用规则/词典分类，已运行 `stratified_audit_v2.py`；若 `audit_mode == "rule_only"`，正文绝无“人工语义复核”字样。
- [ ] `state_and_gates.py --action check_gates` 全部 blocker 通过（无 `>3x` 未重述 CAGR、无 `>5%` 未停机隐含分母错位、无 PII 泄漏、无弱于 `B` 级证据强标 `holds`）。
- [ ] 终稿由 `compile_report.py` 从模板确定性编译，并经独立冷启动 `verify_factsheet_v2.py` 输出新鲜 `audit_report.json`（`passed: true`，`exit 0`）。
