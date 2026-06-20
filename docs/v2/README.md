# v2: 港股/美股财报三表标准化

日期：2026-06-20

## 概述

v2 是 MVP 的后续阶段，在已有基础设施上扩展港股和美股市场的三大主表（资产负债表、利润表/损益表、现金流量表）提取能力。

**上游 PRD:** [Issue #12 — 港股优先的 v2 财报三表标准化升级](https://github.com/cengbiao-code/fin_data/issues/12)

## v2 的核心目标

1. **港股提取可用** — 处理港股 PDF 特有的编码问题（Big5/Adobe-CNS1 CMap、缺失 ToUnicode）、无边框表格布局，产出可用的三张报表。
2. **美股提取可用** — 处理美股 PDF 的长文本、跨页表格、列聚类，产出可用的三张报表。
3. **DuckDB 可信发布管道** — 将提取+校验后的事实持久化到分析库并提供宽表视图。
4. **pipeline 韧性** — 提取器回退（PdfPlumber→PyMuPDF→Camelot）、编码诊断工具、文本修复。

## v2 的非目标（明确不做的）

- 不做完整 Web UI / API Server。
- 不做 ticker-period 自动发现（仍需用户指定 --market --fiscal-year）。
- 不做 SEC / XBRL ingest（schema 预留字段，暂不实现）。
- 不做 OCR（扫描版 PDF 直接拒绝）。
- 不做附注明细表按优先级分批实现（MVP 计划涵盖）。
- 不做跨期或跨报告推算。

## v2 与 MVP 的关系

v2 **不替换** MVP 基础设施，而是在其之上增量构建。详见[管线演变评估](plans/2026-06-20-v2-hk-milestone-plan.md#管线演变评估)。

## 阅读顺序

1. [`docs/design.md`](../design.md) — 整体架构与产品决策（v2 遵循相同架构）。
2. [`docs/v2/README.md`](README.md) — 当前文档，v2 范围说明。
3. [`docs/plans/2026-06-20-v2-hk-milestone-plan.md`](../plans/2026-06-20-v2-hk-milestone-plan.md) — Milestone 1/2/3 执行计划。
4. 相关 `docs/specs/` 文件与 MVP 保持一致。
5. [`docs/plans/2026-06-13-hk-pdf-text-encoding-diagnostics-design.md`](../plans/2026-06-13-hk-pdf-text-encoding-diagnostics-design.md) — 港股 PDF 编码诊断设计。

## 相关文档索引

| 文档 | 位置 | 说明 |
|------|------|------|
| PRD（Issue #12） | GitHub Issues | 需求来源和产品背景 |
| 管线演变与 Milestone 计划 | [`docs/plans/2026-06-20-v2-hk-milestone-plan.md`](../plans/2026-06-20-v2-hk-milestone-plan.md) | 保留/适配/淘汰分析，三阶段里程碑 |
| HK 编码诊断设计 | [`docs/plans/2026-06-13-hk-pdf-text-encoding-diagnostics-design.md`](../plans/2026-06-13-hk-pdf-text-encoding-diagnostics-design.md) | 港股 PDF 编码问题的诊断方案设计 |
| HK 编码诊断实现 | [`docs/plans/2026-06-13-hk-pdf-text-encoding-diagnostics-implementation.md`](../plans/2026-06-13-hk-pdf-text-encoding-diagnostics-implementation.md) | 编码诊断的实现任务切片 |
| 领域词汇 | [`docs/agents/domain.md`](../agents/domain.md) | 项目领域术语和架构规则 |
