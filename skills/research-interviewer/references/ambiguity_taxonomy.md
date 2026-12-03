# 六维定量研究歧义分类表与即答回写规范

本文件供 `skills/research-interviewer/SKILL.md` 在 **G0 `Decision-Grill`** 与 **G1 `Hypothesis & Scope Grill`** 使用。目标是在动笔建模前系统扫清 6 类最容易导致返工、口径漂移或报告末期大删节的隐藏歧义，并在每回答一题后立即回写 `_control/study_spec.yaml`。

---

## 一、六维定量研究歧义分类表

扫描顺序自上而下，**只有探针和 Domain Pack 无法自动判定且会改变下游结论的维度才允许发问**：

| 维度 | 核心歧义点（未说清必返工） | 典型反例与实战教训 | 对应 `study_spec.yaml` 落盘键 |
| :--- | :--- | :--- | :--- |
| **1. 决策目标与错判代价** | 报告究竟服务于什么具体动作（Go/No-Go、预算重配、危机应对、竞品监测）？**假阳性（盲目投入）与假阴性（错失机会）哪个代价更贵？** | 只说“分析一下竞品/数据”，导致做完一堆描述图却无法给出决策阈值与行动建议 | `decision_frame.action`<br>`decision_frame.asymmetric_cost`<br>`execution.track / tier / urgency` |
| **2. 受众边界与组织政治禁忌** | 谁看这份报告（董事会 / 业务部 / 外部客户 / 独立竞品观察附件）？**哪些内容严禁写入正文（如内部敏感建议、未披露自家财务对比）？** | 仓内 `weibo-haier-2026-11` 在 `v2.1 → v2.2` 末期整节删除“对本企业借鉴要点”，若在 S0 锁定“独立竞品观察附件”即可零返工 | `audience.primary_reader`<br>`audience.excluded_sections`<br>`audience.delivery_format` |
| **3. 主体边界、并表与层级本体** | 观测主体池如何划定（Peer Group 名单、组织五层角色本体、母子公司运营控制权 vs 股权比例并表、家电 SKU 马甲归并粒度）？ | 竞品对标名单中途增删；ESG 并表口径混用；账号层级角色靠 Analyst 隐性拍脑袋 | `entities.peer_group`<br>`entities.consolidation_boundary`<br>`entities.ontology_source` |
| **4. 时间窗口、残期与外部版本锁** | 评估基准日、起止周期、首尾残月剔除还是单列、跨财年如何对齐（LTM vs CY）、**强制国标/国补政策/排放因子/会计准则锁哪一版？** | 2026-07 拟上市冰箱误用 2025 旧国补与 `GB 12021.2-2015`；首尾不完整月直接算环比下跌 | `time_window.start / end / partial_handling`<br>`reference_version_lock` |
| **5. 口径分母、实付价与缺失语义** | 占比/强度分母用全盘还是已知子集？零售价用吊牌价还是国补后实付价？缺失值按 `not_found` 留空还是需回补？允许在什么白名单内自主补采？ | 把未披露项当 `0` 拉低均值；覆盖率 40% 强称行业 CR4；每补一份公告都打断审批 | `metrics.primary_denominator`<br>`metrics.price_basis`<br>`acquisition_scope` |
| **6. 混杂掩码、硬红线与止损线** | 哪些已知噪音必须建显性掩码（大促/抽奖/代言/水军/异常退货冲销）？哪些属于不可折中的二元法定红线？预设 `Kill Criteria` 数值是多少？ | 未剥离代言人官宣把短期脉冲当战略转向；未事前冻结止损线致沉没成本失控 | `confounders.explicit_masks`<br>`hard_rules.mandatory_blockers`<br>`kill_criteria` |

---

## 二、即答回写契约（每答完 1 题立即更新）

严禁等 5 轮访谈全部结束再一次性补写文档。每收到人类 1 条确认答复，立即以简洁标准缩进 YAML（兼容无 PyYAML 的纯 stdlib 解析器，避免复杂锚点与折叠语法）回写 `_control/study_spec.yaml`：

```yaml
# _control/study_spec.yaml 即时回写示范片段
decision_frame:
  action: "判定 500L 智能冰箱 2026-07 全国上市 Go / Conditional-Go / No-Go"
  asymmetric_cost: "假阳性代价极高（无证违规罚没 + 失补滞销 + 平台履约熔断）"

audience:
  primary_reader: "家电事业部产研与渠道评审委员会"
  excluded_sections:
    - "未审计的友商未公开内部成本猜测"
  delivery_format: "单文件离线 HTML + Markdown 决议单"

time_window:
  eval_date: "2026-07-01"
  partial_handling: "首尾不完整月仅入附录明细，不计入月度趋势主图"

reference_version_lock:
  gb_refrigerator: "GB 12021.2-2025 (effective 2026-06-01, old_cert_revoke 2026-09-01)"
  gb_emc: "GB 4343.1-2024 (effective 2026-06-01)"
  gb_safety: "GB 4706.1-2024 (effective 2026-08-01)"
  subsidy_policy: "CN_2026_6CAT_L1_ONLY_15PCT_CAP1500"

acquisition_scope:
  allowed_sources:
    - "CNCA / 中国能效标识网 / SAMR 公开标准与备案"
    - "奥维云网 AVC 与主要电商公开到手价快照"
  forbidden_actions:
    - "擅自变更对标竞品组或引入未核实传闻"

kill_criteria:
  - "存在任一 CCC / SRRC / 新国标法定 FAIL 红牌 -> 禁止按原期上市"
  - "计入改型 CAPEX 与失补情景后首年回收期 > 18 个月 -> 触发改型/缩区/Kill 决议"
```

同时，在 `_control/abandoned_and_decisions.md` 追加一行极简轨迹，确保任何跨会话冷启动或容器重启后均能零失真还原上下文：
```markdown
- [2026-07-01T09:15:00Z] [G0/G1-Writeback] 锁定评估基准日 2026-07-01、2026 国补仅限 1 级口径及 `GB 12021.2-2025` 版本锁；用户确认假阳性合规代价高于延期机会成本。
```
