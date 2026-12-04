<!--
  Quant Research Pack 标准可编译报告模板骨架（report_template.tpl.md）
  使用说明：
  1. 本模板供 scripts/compile_report.py 直接读取并编译为 report.md 与离线单文件 report.html。
  2. 正文仅使用四类确定性占位符语法：metric.<id>（可附 :pct1/:f2/:cny_wan 等格式）、ent.<id>.<attr>、
     table.<id> 及可选 chart.<id>（双花括号包裹）；未在 factsheet.json 中定义的占位符会触发 exit 1。
  3. 最小 factsheet.json 契约键参考（完整样例见 docs/schemas.md；可运行示例 examples/appliance_orders/ 仅源码仓库提供）：
     - metrics: headline_kpi, primary_delta, sample_n_eff, weakest_evidence_grade,
                hard_rule_status, key_finding_1_val, key_finding_2_val, stress_downside_val
     - entity_registry: subject_01 (name, role, segment)
     - tables: exec_summary, hard_rule_verdict, main_findings, robustness_matrix,
               ach_and_scenarios, action_and_signposts, pilot_gate_summary,
               conservation_summary, version_lock_ledger
     - authorized_constants: 如正文含合法年份/阶段数字，在此列表登记
  4. 撰写具体研究报告时，按课题需要增删章节与占位符，并删去所有 [填写：...] 提示括号。
-->

# [填写：研究报告主标题——使用陈述句点明对象、核心判断与评估窗口]

- **研究对象与受众**：{{ ent.subject_01.name }}（{{ ent.subject_01.segment }}）｜面向 [填写：决策受众]
- **样本与证据基准**：有效样本量 {{ metric.sample_n_eff }} ｜核心结论最弱证据等级 {{ metric.weakest_evidence_grade }} ｜硬规则总判定 {{ metric.hard_rule_status }}
- **数据口径与隔离说明**：[填写：主分析口径、外部版本锁基准日、抽检模式与复核隔离等级]

---

## 执行摘要与管理层决议卡

> **核心判断**：[填写：一句陈述句给出核心行动建议（Go / Conditional-Go / No-Go / 战略调整），直接引用 {{ metric.headline_kpi }} 与变动 {{ metric.primary_delta }}，说明关键约束条件。]

{{ table.exec_summary }}

[填写：用一段紧凑文字点明三件事——核心数字的经营含义、当前最可能推翻该结论的硬约束或竞争假设、以及建议立即执行的动作和量化复查条件。通过“删除测试”，删去重复表头与自我防御套话。]

---

## 一、硬规则前置判定与决策边界

[填写：先交代不可折中的法定、合规、安全或经营底线（二元硬规则先于连续收益优化）。当前硬规则总判定为 {{ metric.hard_rule_status }}。若存在不通过项，直接说明具体缺口、刚性周期与对经济测算的影响。]

{{ table.hard_rule_verdict }}

---

## 二、核心实证发现与主体机制剖析

[填写：以陈述句分段展开主线实证。以下示范实体属性模板绑定——正文点名主体的职务、品类或分组均由 entity_registry 编译注入，降低属性错写风险。]

以重点观测主体 {{ ent.subject_01.name }}（规范身份：{{ ent.subject_01.role }}，所属分组：{{ ent.subject_01.segment }}）为例，核心指标表现为 {{ metric.key_finding_1_val }}，对照基准或细分口径表现为 {{ metric.key_finding_2_val }}。[填写：展开背后的运营、渠道、成本或行为机制，以及对业务决策的直接含义。]

{{ table.main_findings }}

---

## 三、多口径稳健性、情景压力测试与竞争假设反证

[填写：说明结论在不同口径（如核心平衡面板 / 全量 / 纯净子集 / 去脉冲，或低样本双口径桥）下是否同向成立；展示压力情景（如国补退坡、分母切换、转化率下移）下的下限表现 {{ metric.stress_downside_val }}。]

{{ table.robustness_matrix }}

### 竞争假设（ACH）与事前验尸（Pre-mortem）边界

[填写：聚焦主要承重假设，陈述能够证伪主推判断的反证条件，以及若半年后该决策失败最可能对应的具体机制。若存在未解决的数据源实质矛盾，在此直陈其对判断的影响。]

{{ table.ach_and_scenarios }}

---

## 四、管理层行动选项与监测哨兵（Signposts）

[填写：列出互斥且可落地的行动选项（如改型延期 / 缩区试点 / 止损退出，或具体运营与资本配置动作），明确每项动作的前置条件、责任主体与早期证伪触发阈值。]

{{ table.action_and_signposts }}

---

## 附录 A：方法筛选、Pilot 淘汰与统计档位说明

[填写：简要说明按有效样本量 {{ metric.sample_n_eff }} 对应的统计档位，以及 Pilot 阶段保留、降级与主动淘汰的方法清单和数据依据。]

{{ table.pilot_gate_summary }}

## 附录 B：可逆清洗对齐与三项守恒核对回执

[填写：说明原始输入只读校验、坏行隔离、实体/马甲归并方式及三项守恒核对通过情况；若涉及规则分类，按 state.json 实际登记的 audit_mode 如实披露口径与抽检覆盖。]

{{ table.conservation_summary }}

## 附录 C：外部版本锁、证据等级与局限性台账

[填写：列出锁定的强制国标、政策补贴窗口、排放因子或会计准则版次，以及不在本次正文覆盖范围内的已知缺口。]

{{ table.version_lock_ledger }}
