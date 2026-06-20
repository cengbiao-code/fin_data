# Documentation Guide

## MVP（已完成）

MVP（最小可行产品）覆盖 A 股三大主表的基础提取、校验、Review Workbook 和 DuckDB 可信发布。

### MVP Reading Order

1. Start with [`design.md`](design.md) for product decisions, architecture, workflow, and non-goals.
2. Use [`specs/data-schema.md`](specs/data-schema.md) when implementing SQLite audit storage or DuckDB analytics storage.
3. Use [`specs/rule-packs.md`](specs/rule-packs.md) when implementing YAML market rules, concept mapping, unit handling, period handling, or validation behavior.
4. Use [`specs/review-workbook.md`](specs/review-workbook.md) when implementing Excel review export, correction import, or manual review rules.
5. Use [`plans/2026-05-31-mvp.md`](plans/2026-05-31-mvp.md) as the executable MVP task plan.

## v2：港股/美股财报三表标准化（进行中）

v2 在 MVP 之上扩展港股和美股三大主表提取能力。参见：

- [`v2/README.md`](v2/README.md) — v2 入口文档，链接 PRD、范围说明
- [`plans/2026-06-20-v2-hk-milestone-plan.md`](plans/2026-06-20-v2-hk-milestone-plan.md) — 管线演变评估 + Milestone 1/2/3 计划

## Authority

- `design.md` defines the product and architecture decisions.
- `specs/` defines implementation contracts.
- `plans/` defines execution order and test-first implementation steps.
- `research/` is background material only. It can inform decisions, but it is not an implementation contract.
- `v2/` defines v2 scope, pipeline evolution strategy, and milestone breakdown.
