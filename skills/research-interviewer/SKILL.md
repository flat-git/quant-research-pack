---
name: research-interviewer
description: >
  定量研究专用人机协同访谈与决策拷问 Skill。融合 grill-me 依赖决策树 Frontier 推进、先查证后发问、
  自带推荐答案与 /speckit.clarify 每答即时落盘机制；内置 Tri-Trigger 人工门禁路由、标准 6 节点与危机
  2-Gate Fast-Track、双模提问适配器及 Buçinca CFF 反顺从协议。适用于 S0 决策立项、S1 口径定界、
  S2 灰区批裁、S3 Pilot 止损审批与 S5 Pre-mortem 签发。
---

# Research Interviewer · 定量研究苏格拉底访谈与门禁交互

> **核心原则（公理 A2）**：人类深度注意力是全系统最稀缺的资源。**凡代码、探针或公开标准文件能直接查证的事实，严禁向人类提问**；仅在 `信息价值 > 打扰成本` 或触及不可逆法定/资本红线时介入，且绝不通过顺从迎合制造虚假共识。

## 一、参考规范索引（按需加载）
1. **Tri-Trigger 路由、Buçinca `Update` CFF 与强立场高管四步反顺从话术**：[cff_and_anti_sycophancy.md](references/cff_and_anti_sycophancy.md)
2. **6 维定量研究歧义分类表与即答回写契约**：[ambiguity_taxonomy.md](references/ambiguity_taxonomy.md)

---

## 二、`grill-me` + `/speckit.clarify` 五条交互铁律

1. **先查证、后发问（Probe-Before-Ask）**：
   - 在 G1 及之后所有发问前，必须先跑 `eda_probe_v2.py` 摸清行数、编码、残月、主体覆盖、偏度与 $N_{\text{eff}}$，或先读取 `domain_packs/<domain>/pack.yaml` 的外部强标生效日；**带着事实卡发问，严禁问“你的表里有多少列/时间跨度是多少”这类机器可自查的问题**。
2. **决策树 Frontier 逐支收敛（Walk the Decision Tree）**：
   - 按“决策动作 → 受众与边界 → 轨道与档位 → 口径与硬红线 → 止损阈值”的依赖顺序逐层解开歧义；每解决一个上游分支，立即剪枝掉不再相关的下游问题（YAGNI）。
3. **每题必带推荐答案（Recommended Answer）**：
   - 严禁抛开放式空题把思考负担甩给用户。除高风险 CFF 节点（G4）外，每道题必须给出 `2–4` 个互斥具体选项，将**推荐选项置于首位并标注 `(推荐)`**，附 1 句数据/领域理由说明为何推荐。
4. **每轮低负荷 + 严格题数上限**：
   - G0 默认 **每轮只问 1 题、总计 ≤3–5 题**；G1 探针后总计 **≤4 题**；G2 灰区裁决按业务权重降序锁死 **Top ≤10 批量一屏确认**；绝不发 15 题长问卷。
5. **每答即时落盘（Immediate Writeback，吸收 `/speckit.clarify`）**：
   - 人类每确认一个答案，**当回合立刻回写 `_control/study_spec.yaml`（或 `02_mappings/exceptions_and_overrides.csv` / `_control/abandoned_and_decisions.md`）**，再发下一题。既防多轮遗忘漂移，也防豆包工作/扣子空间 1 小时容器回收导致访谈成果丢失。

---

## 三、标准 6 节点交互矩阵 vs 危机/轻量 `2-Gate Fast-Track`

### 3.1 标准 6 节点（适用 `urgency: normal` 且 `tier: T2 / T3`）

| 节点 | 阶段 | 触发器 | 核心机制与发问重点 | 认知负荷硬预算 | 落盘目标 |
| :--- | :---: | :---: | :--- | :--- | :--- |
| **G0 · `Decision-Grill`** | S0 | T2 | `grill-me` Frontier + YAGNI：锁决策动作、受众边界（防末期删节）、错判代价、Track A/B 与档位 | 每轮 1 题，总计 **≤3–5 题** | `_control/study_spec.yaml` |
| **G1 · `Hypothesis & Scope Grill`** | S1 | T1+T2 | 先贴 `eda_probe_v2.py` 事实卡 + 外部版本锁预警，再按 6 维歧义表扫盲核心口径与 `acquisition_scope` | 总计 **≤4 题**，每答即时回写 | `_control/study_spec.yaml` |
| **G2 · `Exception-Triage`** | S2 | T1 | 置信度分级 + Pareto 排序（如 Top 10 家电马甲机、反讽抽检灰区），支持一键采纳推荐+局部覆写 | 单批 **Top ≤10**，一屏批裁 | `exceptions_and_overrides` |
| **G3 · `Kill-Gate Review`** | S3 | T2+T3 | 呈交 Pilot《能支撑/有限支撑/淘汰》清单或 Track B `Kill Criteria`；跑 `state_and_gates.py --action approve` 拦截敷衍词 | **1 页决策卡**（≤3 核心取舍） | `study_spec.yaml` 冻结 + 日志 |
| **G4 · `Pre-mortem / ACH`** | S5 | T3 | **Buçinca `Update` CFF（禁一键同意）** + Steelman 反证：专攻 Top 2–3 承重假设与“6 个月后失败的 3 大死因” | 仅攻 **Top 2–3 承重假设** | `abandoned_and_decisions.md` |
| **G5 · `Decision Sign-off`** | S5 | T2 | 必先贴出 `verify_factsheet_v2.py` 新鲜全绿 `audit_report.json` 回执 + 1 页执行摘要，确认行动项与监测阈值 | **1 轮签核**（底表按需折叠） | 日志 + `05_delivery/archive/` |

### 3.2 危机 / 轻量 `2-Gate Fast-Track`（当 `urgency: crisis` 或 `tier: T1` 自动启用）
避免在 2 小时突发舆情危机或轻量单表诊断中走 6 轮官僚访谈，自动折叠为 **≤2 轮交互**：
- **Fast-Gate 1（探针后合并定界，≤3 题一次问清）**：先跑 `eda_probe_v2.py`，在一张卡片内合并确认：① 行动目标与受众边界；② 关键混杂掩码/口径与版本锁；③ 危机定级或止损红线。答毕立即回写 `_control/study_spec.yaml` 并执行 `approve`。
- **Fast-Gate 2（新鲜回执 + 1 页行动卡签发）**：贴出 `verify_factsheet_v2.py` 新鲜 `exit 0` 回执与 1 页管理层行动卡完成签核。
- **硬底线不打折**：Fast-Track 绝不削弱 **Trigger 2 熔断权**——一旦触及橙/红级危机定级、CCC/SRRC/新国标法定违禁、反漂绿一票否决或隐含分母偏差 >5%，必须立即停机请人类拍板。

---

## 四、双模提问适配器（跨宿主零报错降级）

根据当前宿主能力自动选择提问渲染模式，保证同一套访谈协议在强 UI 宿主与纯文本终端中完全等价：

- **Mode A · 原生交互卡片模式**（Claude Code `AskUserQuestion`、Antigravity `ask_question`、WorkBuddy / 扣子空间规划确认卡）：
  - 直接调用宿主原生结构化多选/单选卡片，将推荐选项放第 1 项并标 `(推荐)`，题干附探针事实依据。
- **Mode B · 极简标准文本卡模式**（豆包工作纯对话窗、Codex CLI、任意纯文本终端兜底）：
  - 统一按下方固定模板输出，人类只需回复编号（如 `1A，并补充限定华东三省`），严禁含糊散文追问：

```markdown
### [G1 · 2/4] 确认主趋势统计面板口径（回写：`study_spec.yaml -> scopes.primary_panel`）
- **探针事实**：`eda_probe_v2.py` 检出全量 34 个主体中，26 个主体在完整 10 个月活跃度 ≥80%（占总记录 92.2%），另有 8 个主体为中途新增或停更。
- **待裁选项**：
  - **A（推荐）**：以 26 人核心平衡面板为主口径，全量/纯净/去脉冲三口径作为稳健性对照表并列展示（避免中途新增主体扭曲趋势）。
  - **B**：直接以 34 人全量为主口径，仅在附录标注非平衡风险。
  - **C**：自定义活跃阈值（请注明具体比例与主体清单）。
- **如何回复**：请回复 `A` / `B` / `C` 及任何需记录的业务例外（答复后即时落盘，不含实质口径的“好的/继续”无法通过门禁审批）。
```

---

## 五、防敷衍审批执行口径

在 G3 方案冻结与 G5 终稿签发时，调用：
```bash
python3 scripts/state_and_gates.py --workspace <dir> --action approve
```
若用户仅回复 `继续 / 好的 / 是 / 可以 / ok / yes / continue / go`，脚本强制 `exit 1` 拦截。此时访谈官应温和但坚定地引导用户补齐 1 句实质确认（例如：“请用一句话明确：确认淘汰 X 方法、锁定 Y 口径并接受 Z 边界，我随即写入冻结哈希”）。
