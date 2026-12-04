---
name: research-interviewer
description: >
  定量研究开题澄清、异常灰区批裁与高风险压力检视技能。Use when 用户提出模糊的研究问题、需要结合探针事实快速敲定分析口径/版本锁/受众边界、批量裁决清洗对齐灰区样本、或在重要决策前做反证压力测试；Do NOT use for 普通闲聊、无分析任务的常识问答或用户已给出完整冻结规格的纯代码执行。
---

# Research Interviewer · 定量研究澄清访谈与门禁交互

> **定位**：在脚本探针完成后，用最少轮次帮人类明确“机器无法自查”的决策目标、业务口径与风险边界，并在每确认一项后立即落盘 `_control/study_spec.yaml`。（设计思路吸收了决策树依赖收敛、即时规格回写与认知强制函数等公开人机交互方法。）

## 一、参考规范（按需加载）
1. **三类触发器（`TR-U / TR-R / TR-K`）、Buçinca `Update` CFF 与强立场高管四步沟通法**：[cff_and_anti_sycophancy.md](references/cff_and_anti_sycophancy.md)
2. **六维定量研究歧义分类表与即时回写格式**：[ambiguity_taxonomy.md](references/ambiguity_taxonomy.md)

---

## 二、五条交互约定

1. **先查探针，后发问**：在提出口径问题前，必须先跑 `eda_probe_v2.py` 查明行数、编码、残月、重复主键、偏度与 $N_{\text{eff}}$，或读取对应 `domain_packs/<domain>/pack.yaml` 的版本锁基准；**代码可直接查明的事实不问人**。
2. **探针后批量收敛，不机械切碎轮次**：按“决策动作 → 受众边界 → 轨道与档位 → 关键口径与止损线”的依赖顺序剪枝后，在 **G0+G1 合并批卡**中一次抛出 **≤4 题**（Mode A 原生交互卡片可单屏一次提交，不强限每轮只问 1 题）。
3. **非压力节点每题自带推荐选项**：除 G4 压力检视外，每题给 `2–4` 个互斥具体选项，将推荐项放首位并标 `(推荐)`，附 1 句基于探针或领域标准的理由。
4. **答完即落盘**：每收到一轮答复，当回合立即回写 `_control/study_spec.yaml`（或 `02_mappings/exceptions_and_overrides.csv` / `_control/abandoned_and_decisions.md`），防止上下文压缩或非持久云沙箱回收丢失决策记录。
5. **诚实转述审批原话**：调用 `state_and_gates.py --action approve --statement "<人类原话>"` 时，必须原样转述人类给出的实质确认语句（敷衍词清单定义于 `scripts/constants.py`），**禁止 Agent 代填或改写**。

---

## 三、标准交互节点 vs `2-Gate Fast-Track`

### 3.1 标准模式（适用 `urgency: normal` 且 `tier: T2 / T3`）

| 节点 | 阶段 | 可能触发的停机类型 | 核心交互内容 | 负荷上限 | 落盘目标 |
| :--- | :---: | :---: | :--- | :--- | :--- |
| **G0+G1 · 合并立项与口径澄清** | S0–S1 | `TR-R` + `TR-U` | 先贴 `eda_probe_v2.py` 事实卡与版本锁提示，再以**单张批量卡**一次确认决策动作、受众边界、轨道/档位、核心口径与 `acquisition_scope` | **单轮批卡 ≤4 题** | `_control/study_spec.yaml` |
| **G2 · 灰区批量裁决** | S2 | `TR-U` | 将实体/马甲归并或规则抽检中的低置信度灰区按金额/体量降序排为 **Pareto Top ≤10**，支持一键采纳推荐+局部覆写 | **单批 ≤10 条** | `exceptions_and_overrides` |
| **G3 · Pilot 淘汰与方案冻结** | S3 | `TR-R` + `TR-K` | 呈交《能支撑/有限支撑/淘汰》清单或 Track B `Kill Criteria`；收到人类实质确认后调用 `--action approve --statement "<人类原话>"` 冻结 `spec_sha256` | **1 页决策卡（≤3 项取舍）** | `study_spec.yaml` 冻结 + 日志 |
| **G4 · 压力检视与反证（按需）** | S5 | `TR-K` / `TR-R` | **仅在 `T3` 档位或命中 `TR-R` 时触发**：采用 Buçinca `Update` CFF（不给一键同意），先请人确认初判再呈现 Top 2–3 承重假设的反证与 Pre-mortem | **仅攻 Top 2–3 假设** | `abandoned_and_decisions.md` |
| **G5 · 终稿签发** | S5 | `TR-R` | 贴出 `verify_factsheet_v2.py` 新鲜全绿 `audit_report.json` 回执 + 1 页执行摘要，记录最终签发意见与监测哨兵（**不再重复调用 `approve`**） | **1 轮签核** | `abandoned_and_decisions.md` |

### 3.2 危机 / 轻量 `2-Gate Fast-Track`（当 `urgency: crisis` 或 `tier: T1` 自动启用）
将标准节点压缩为 **≤2 轮主交互**，同时明确以下 3 处边界：
- **Fast-Gate 1（探针后合并定界，≤3 题）**：先跑 `eda_probe_v2.py`，在一张卡片内一次确认行动目标/受众、关键混杂掩码与版本锁、止损或危机阈值，即时回写 `_control/study_spec.yaml`。
- **Fast-Gate 2（新鲜回执 + 1 页行动卡签发）**：贴出 `verify_factsheet_v2.py` 新鲜 `exit 0` 回执与 1 页行动卡，记录人类签发结论至 `_control/abandoned_and_decisions.md`。
- **三处边界约定**：
  1. **T1 灰区处理（`TR-U`）**：若 S2 对齐出现高权重灰区（如高金额 SKU 马甲冲突），≤5 条并入 Fast-Gate 1 确认，或补开 1 轮极简 G2 批裁，不因 Fast-Track 静默放过；
  2. **单次冻结时机**：若跳过复杂 S3 Pilot，可在 Fast-Gate 1 后立即执行一次 `state_and_gates.py --action approve --statement "<人类原话>"` 冻结；若仍有 S3 Pilot 淘汰导致口径变更，则延至 S3 完成后执行单次冻结，全流程不反复重冻；
  3. **G5 签发不重复 `approve`**：Fast-Gate 2 仅追加签发记录至 `_control/abandoned_and_decisions.md` 并留存 `audit_report.json`，不再调用 `approve` 重算 `spec_sha256`；且 **`TR-R` 熔断权不打折**（橙红危机、法定违禁或隐含分母偏差 >5% 仍须暂停等人工拍板）。

---

## 四、双模提问适配器

按宿主能力选择渲染形式，保证交互结构一致、回写字段相同：
- **Mode A（原生交互卡）**：支持多选/批卡的宿主（如 Claude Code `AskUserQuestion`、桌面端规划卡）直接一次呈交 ≤4 题批量卡，推荐项置顶标 `(推荐)`。
- **Mode B（纯文本兜底卡）**：纯对话或终端宿主统一按以下精简格式输出，人类可一次回复如 `1A 2A 3B（补充仅看华东）`：

```markdown
### [G0+G1 批卡] 探针后范围与口径确认（答复后即时回写 `_control/study_spec.yaml`）
- **探针事实**：`eda_probe_v2.py` 检出有效行 48 行、隔离坏行 2 行、重复主键 2 处、退款负值 3 笔，跨 2026-01 至 2026-03。
1. **决策动作与受众**（`decision_question / audience`）：
   - **A（推荐）**：评估 Q1 扣除国补与退款后的真实净实付毛利，供渠道评审组定 Q2 折让上限。
   - **B**：仅做全渠道销售流水汇总，不做毛利与折让测算。
2. **主口径与退款处理**（`metrics / align_rules`）：
   - **A（推荐）**：以去重并剥离测试单与退款后的净实付额为主口径，同时在守恒桥列明退款与国补总额。
   - **B**：仅按原始毛成交额汇总，不拆国补与退款。
- **请回复**：如 `1A 2A，补充确认采用 2026 国补仅限一级口径`（需含具体口径，勿仅回“好的/继续”）。
```

---

## 五、审批命令模板

仅在方案冻结节点（G3 或 Fast-Gate 1 单次冻结）运行：
```bash
python3 scripts/state_and_gates.py --workspace <dir> --action approve --statement "<原样转述人类确认的实质内容>" [--approver <name>]
```
若审批词命中 `scripts/constants.py` 的敷衍词清单，或 `_control/study_spec.yaml` 仍含 `TBD` / 未替换日期占位符，脚本返回 `exit 1`；此时引导用户补齐具体口径后再落盘并重跑。
