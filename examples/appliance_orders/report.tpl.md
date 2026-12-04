# 2026 Q1 家电渠道订单净实付额与国补折让诊断报告

- **主推观测主体**：{{ ent.sku_rf500.name }}（{{ ent.sku_rf500.role }}，{{ ent.sku_rf500.segment }}）
- **样本与证据基准**：有效对齐订单 {{ metric.aligned_order_count }} 笔（有效样本量 {{ metric.sample_n_eff }}）｜最弱证据等级 {{ metric.weakest_evidence_grade }} ｜硬规则判定 {{ metric.hard_rule_status }}
- **抽检与复核说明**：本示例按确定性规则口径运行（`audit_mode: rule_only`），未开展人工逐条抽检；复核在单会话脚本内完成（`degraded_single_session`）。

---

## 执行摘要

> **核心判断**：2026 Q1 剔除测试单、重复推送单（如 ORD-1005、ORD-1018）与退款红冲（如 ORD-1041）后，实际有效商业订单净实付总额为 {{ metric.net_paid_total }}，较有效毛额 {{ metric.gross_aligned_total }} 折让约 {{ metric.subsidy_share }} 的国补与 {{ metric.coupon_total }} 平台券；硬规则总判定为 {{ metric.hard_rule_status }}，建议按净实付口径核定下季渠道费用上限。

{{ table.exec_summary }}

{{ chart.fig_price_bridge }}

---

## 一、渠道结构与马甲归并后的主力机型表现

完成跨渠道型号马甲归并后，主力机型表现分化明显：
- {{ ent.sku_rf500.name }}（{{ ent.sku_rf500.role }}，{{ ent.sku_rf500.segment }}）贡献 {{ metric.rf500_orders }} 笔订单与 {{ metric.rf500_net_paid }} 净实付额（代表性首单 ORD-1001）；
- {{ ent.sku_wm10.name }}（{{ ent.sku_wm10.role }}，{{ ent.sku_wm10.segment }}）实现净实付额 {{ metric.wm10_net_paid }}；
- {{ ent.sku_ac15.name }}（{{ ent.sku_ac15.role }}，{{ ent.sku_ac15.segment }}）实现净实付额 {{ metric.ac15_net_paid }}。

{{ table.channel_breakdown }}

{{ chart.fig_channel_net }}

---

## 二、退款冲销、国补结构与可逆对账审计

原始输入经探针隔离 {{ metric.quarantined_rows }} 行坏行后，形成 {{ metric.raw_staged_rows }} 行干净暂存记录；再经外置规则对齐至 {{ metric.aligned_order_count }} 笔有效商业单，退款红冲合计 {{ metric.reversals_total }}（退款率 {{ metric.refund_rate }}），国补合计 {{ metric.gov_subsidy_total }}。

{{ table.conservation_summary }}
