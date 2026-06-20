# v2 港股/美股财报三表标准化 — Milestone 计划

日期：2026-06-20

## 管线演变评估

v2 在 MVP 基础设施上增量构建，不替换现有 pipeline。以下评估当前各组件在 v2 中的策略。

### 保留（Keep As-Is）

这些组件直接复用，不做改动：

| 组件 | 说明 |
|------|------|
| CLI 框架（argparse 子命令） | `init-db`、`import-pdf`、`profile-pdf`、`validate-run`、`export-review` 等命令结构和注册逻辑不变 |
| SQLite 审计数据库 | schema 字段预留了多市场支持，无需改动 |
| DuckDB 分析数据库概念 | 宽表发布是 v2 的新增功能，但底层 schema 概念沿用 MVP |
| Domain 模型（`domain.py`） | `FactRef`、`ValidationResult`、`ValidationStatus`、`RuleTolerance` 等核心类型不变 |
| 规则包加载（`rules.py`） | `load_market_rule_pack()` 接口不变 |
| Review Workbook 规格 | Excel 导出/导入合约不变 |
| 校验引擎 | `validate_assets_equal_liabilities_plus_equity()` 等核心规则不变 |
| 编码诊断工具 | `inspect-pdf-fonts`、`hk_content_decoder`、`pdf_font_inspector` 作为独立诊断层，不进入抽取主路径 |
| YAML 规则格式 | `statement_titles.include` / `statement_titles.prefer` / `scope_keywords` 等结构不变 |

### 适配（Adapt）

这些组件需要扩展或调整以支持多市场：

| 组件 | 改动内容 |
|------|----------|
| **PdfPlumber 提取器** `pdfplumber_extractor.py` | 新增 `_has_healthy_text_layer()` 检查，在检测到文本层问题时自动触发 PyMuPDF 回退 |
| **PyMuPDF 提取器** `pymupdf_extractor.py` | **新增模块**（不在 MVP 范围内），处理港股无边框表格；列聚类（合并相邻列、吸收脚注列）；在 PdfPlumber table_count == 0 时作为自动回退 |
| **Camelot 提取器** `camelot_extractor.py` | **Adapter 实现**（MVP 只有接口 scaffold），新增 grid 模式提取能力和 `ImportError` 优雅降级 |
| **文本修复** `pdf_text_repair.py` | **新增模块**，修复 CMap 残渣（蜎→及、╱→/、艴→' 等），供诊断工具使用 |
| **表格分类器** `table_classifier.py` | 标注逻辑改造：新增 `_looks_like_note_table()`（收紧 note 检测）、`_has_independent_parent_reference()`（母公司范围判断）、`_content_rule_match()`（回退到科目内容匹配）；`prefer` 列表提升到 0.95 置信度 |
| **事实提取器** `fact_extractor.py` | 港股标签匹配模式扩展（全角括号变体如 經營（虧損））；美股三表 completeness 加入 comprehensive income；負債總額 exact match first 修复 |
| **报表工作簿** `statement_workbook.py` | **新增模块**，Excel 三表导出 + 各市场完整性检查（关键科目列表因市场而异） |
| **可信发布** `trusted_publish.py` | **新增 publish-trusted CLI 命令**；宽表视图（`statement_wide_balance_sheet` 等）；fact 状态新增 `normalized` |
| **YAML 规则包** | 各市场独立扩展：`rules/hk/` 完整规则包、`rules/us/` 补充 US 三表匹配模式、`rules/a_share/` 新增科目别名 |
| **CLI 命令** `cli.py` | 新增 `export-pdf-statements`（一键三表导出）、`export-statements`、`publish-trusted`、`inspect-pdf-fonts`；提取器自动回退 |

### 淘汰（Deprecate）

以下项目在 v2 中不再维护：

| 项目 | 原因 |
|------|------|
| 远程分支新增的根目录 `CONTEXT.md` | 与本仓库文档规范冲突（约定文档统一放在 `docs/` 下，且根目录无 CONTEXT.md）；领域词汇优先纳入 `docs/v2/` 文档体系 |
| 旧抽取结果 `.xlsx` 测试产出（`data/review_exports/*.xlsx`） | IDE 扫描临时文件；产物应输出到 `data/review_exports/` 但不应提交 |
| 独立 `scripts/run_meituan.py` 脚本 | 手动冒烟逻辑已标准化为 `export-pdf-statements` CLI 命令，脚本不再需要 |

---

## Milestone 1：港股/美股提取落地（已完成）

### 范围

Milestone 1 对应远程分支 `codex/v2-hk-financials-normalizer` 已完成的工作。这是 v2 的功能基线和首个可用版本。

### 已完成内容

- **港股提取：** PyMuPDF 无边框表格提取器，支持 Big5/Adobe-CNS1 编码的港股 PDF；`hk_content_decoder` 作为解码候选；`pdf_text_repair` 用于 CMap 残渣修复。
- **美股提取：** 三表 completeness 检查；列聚类；`comprehensive income` 模式并入 IS 标题。
- **提取器回退：** PdfPlumber → PyMuPDF → Camelot 三级回退链。
- **DuckDB 可信发布：** `publish-trusted` CLI 命令；宽表视图；fact 状态 `normalized`。
- **表格分类增强：** note 表检测收紧、母公司范围判断、content-based 回退匹配。
- **事实提取：** 港股标签匹配修复（全角括号、負債總額 exact match）。
- **报表导出：** `export-pdf-statements` 一键命令 + 各市场完整性检查。
- **测试：** 新增约 30 个测试文件/模块覆盖，总计 139 个测试通过。
- **验证通过：** 美团 2025 年报（HK）完整流程。

### 第一阶段的假设

- 先处理年报和中期报告（年度/半年/季度）。
- 美团作为第一个黄金样本（已验证通过）。
- 腾讯等港股后续加入样本集。
- 不做 ticker-period 自动发现。
- 不做 SEC/A 股 v2 实现（A 股保持 MVP 状态）。

### Milestone 1 确认的架构决策

- 候选解码文本不写入 SQLite 审计库或 DuckDB 分析库（仅用于诊断）。
- 提取器回退自动触发，无需用户干预。
- 一键导出命令内部串行执行完整流水线。

---

## Milestone 2：港股覆盖扩展与 Pipeline 加固（建议）

### 范围

扩大港股覆盖的公司和报告类型，加固 pipeline 的鲁棒性。

### 候选工作项

- [ ] **扩展港股样本集** — 验证腾讯、友邦、汇丰等不同布局风格港股 PDF。
- [ ] **跨页表格合并** — 处理三张表在不同页的连续表格场景（现金流跨页列数不一致已修复，需要更多场景验证）。
- [ ] **附注表提取** — 按 MVP 优先级（营收/成本 → 资产质量 → 投资与金融资产 → 费用与研发）开始港股附注提取。
- [ ] **Camelot 提取器完善** — 当前作为 grid 模式备选，验证在更多 PDF 上的效果。
- [ ] **DuckDB 查询优化** — 宽表视图按市场和公司分区。
- [ ] **性能基准** — 记录大型 PDF 的提取耗时和内存使用。

### 不做

- 不做扫描版 PDF 支持（OCR）。
- 不做自动市场检测。
- 不做 ticker-period 自动发现。
- 不做完整 Web UI。

---

## Milestone 3：跨市场标准化与 AI 查询层（未来）

### 范围

将港股、美股、A 股数据统一到可比较的跨市场事实标准，构建 AI 可读的查询层。

### 候选工作项

- [ ] **跨市场概念映射** — 不同市场对同一财务概念的表述差异标准化（如 HK「期內盈利」vs US「Net income」vs A 股「净利润」）。
- [ ] **事实溯源** — 跨市场事实的原始报告链接和差异分析。
- [ ] **AI 查询层** — 基于可信 DuckDB 数据，提供自然语言接口查询财报数据。
- [ ] **批量处理** — 同一家公司多期报告的批量导入和提取。
- [ ] **HTML 摘要报告** — 替代 Excel Review Workbook 的在线/离线报告（MVP 已有预留）。

### 不做（Milestone 3 之后）

- 不做实时市场数据（财报是历史数据，非实时行情）。
- 不做投资建议或财务分析（系统只提取和标准化，不分析）。

---

## 引用文档

- [PRD Issue #12](https://github.com/cengbiao-code/fin_data/issues/12)
- [`docs/design.md`](../design.md)
- [`docs/specs/data-schema.md`](../specs/data-schema.md)
- [`docs/specs/rule-packs.md`](../specs/rule-packs.md)
- [`docs/specs/review-workbook.md`](../specs/review-workbook.md)
- [`docs/plans/2026-05-31-mvp.md`](2026-05-31-mvp.md)（MVP 计划，不受影响）
- [`docs/plans/2026-06-13-hk-pdf-text-encoding-diagnostics-design.md`](2026-06-13-hk-pdf-text-encoding-diagnostics-design.md)
- [`docs/plans/2026-06-13-hk-pdf-text-encoding-diagnostics-implementation.md`](2026-06-13-hk-pdf-text-encoding-diagnostics-implementation.md)
