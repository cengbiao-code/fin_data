"""#24 — Minimal Streamlit dashboard for the financial-report pipeline.

Usage:
    streamlit run src/fin_report_extractor/v2/streamlit_app.py

Displays extraction runs, QA flags, facts from all three layers,
workbook export, and approve/reject actions.
"""

from __future__ import annotations

from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any

import pandas as pd
import streamlit as st

from fin_report_extractor.audit_db import connect_audit_db, initialize_audit_db
from fin_report_extractor.v2.approval_store import (
    ApprovalRecord,
    latest_approval,
    load_approval_records,
    save_approval_record,
)

# ─────────────────────────────────────────────────────────────────────
#  Configuration
# ─────────────────────────────────────────────────────────────────────

_DEFAULT_AUDIT_DB = "data/db/audit.sqlite"
_DEFAULT_ANALYTICS_DB = "data/db/analytics.duckdb"
_DEFAULT_APPROVAL_DIR = "data/approvals"


# ─────────────────────────────────────────────────────────────────────
#  Helpers
# ─────────────────────────────────────────────────────────────────────


@st.cache_data(ttl=10)
def _load_runs(audit_db: str) -> pd.DataFrame:
    conn = connect_audit_db(audit_db)
    initialize_audit_db(conn)
    try:
        df = pd.read_sql_query(
            """
            select e.extraction_run_id, e.report_id, e.status,
                   r.company_name, r.market, r.fiscal_year, r.report_type,
                   e.run_started_at
            from extraction_runs e
            join reports r on r.report_id = e.report_id
            order by e.run_started_at desc
            """,
            conn,
        )
        return df
    finally:
        conn.close()


@st.cache_data(ttl=10)
def _load_qa_flags(audit_db: str) -> pd.DataFrame:
    """Load QA flags from v2 approval gate output (validation_results)."""
    conn = connect_audit_db(audit_db)
    initialize_audit_db(conn)
    try:
        df = pd.read_sql_query(
            """
            select extraction_run_id, rule_id as category,
                   severity, message as flag_message
            from validation_results
            order by extraction_run_id, severity, rule_id
            """,
            conn,
        )
        return df
    finally:
        conn.close()


@st.cache_data(ttl=10)
def _load_facts_by_run(
    audit_db: str,
    run_id: str,
) -> pd.DataFrame:
    conn = connect_audit_db(audit_db)
    initialize_audit_db(conn)
    try:
        df = pd.read_sql_query(
            """
            select fact_id, table_role, normalized_concept_id as concept,
                   raw_label as label, normalized_value as value,
                   currency, unit_confidence, fact_status, page_number
            from extracted_facts
            where extraction_run_id = ?
            order by table_role, page_number
            """,
            conn,
            params=(run_id,),
        )
        return df
    finally:
        conn.close()


def _export_workbook(audit_db: str, run_id: str, market: str) -> Path | None:
    """Generate a double-layer workbook and return the path."""
    from fin_report_extractor.v2.double_layer_workbook import (
        export_double_layer_workbook,
    )
    from fin_report_extractor.v2.fact_converter import (
        extracted_facts_to_normalized_report,
    )
    from fin_report_extractor.v2.approval_gate import run_approval_gate

    conn = connect_audit_db(audit_db)
    initialize_audit_db(conn)
    try:
        report = extracted_facts_to_normalized_report(conn, run_id)
        decision = run_approval_gate(conn, report, market=market)
        tmp = NamedTemporaryFile(suffix=".xlsx", delete=False)
        path = export_double_layer_workbook(
            conn,
            run_id,
            output_path=tmp.name,
            approval=decision,
            market=market,
        )
        return path
    except Exception as exc:
        st.error(f"Failed to export workbook: {exc}")
        return None
    finally:
        conn.close()


# ─────────────────────────────────────────────────────────────────────
#  Page
# ─────────────────────────────────────────────────────────────────────


def main() -> None:
    """Main entry point for the Streamlit dashboard."""
    st.set_page_config(
        page_title="Fin Report Dashboard",
        layout="wide",
    )

    st.title("📊 财务报表提取仪表板")
    st.caption("浏览提取运行、检查 QA 标记、审批/拒绝报告")

    # ── Sidebar ─────────────────────────────────────────────────────────
    with st.sidebar:
        st.header("设置")
        audit_db = st.text_input("审计数据库路径", value=_DEFAULT_AUDIT_DB)
        analytics_db = st.text_input(
            "分析数据库路径", value=_DEFAULT_ANALYTICS_DB
        )
        approval_dir = st.text_input(
            "审批记录目录", value=_DEFAULT_APPROVAL_DIR
        )

        # Check if DB exists
        if not Path(audit_db).exists():
            st.warning("⚠️ 审计数据库不存在 — 请先运行 `fin-report init-db`")
        else:
            st.success("✅ 已连接")

    st.divider()

    # ── Runs tab ────────────────────────────────────────────────────────
    runs_df = _load_runs(audit_db)

    if runs_df.empty:
        st.info("暂无提取运行记录。请先运行 `fin-report e2e-run` 或 `fin-report extract-tables`。")
        st.stop()

    st.subheader("提取运行记录")
    selected_row = st.dataframe(
        runs_df,
        width='stretch',
        hide_index=True,
        on_select="rerun",
        selection_mode="single-row",
    )

    # Determine selected run
    selected_run: str | None = None
    if selected_row and selected_row.selection.rows:
        idx = selected_row.selection.rows[0]
        selected_run = str(runs_df.iloc[idx]["extraction_run_id"])

    if not selected_run:
        st.info("请从上方表格中选择一条运行记录以查看详情。")
        st.stop()

    # Get metadata about the selected run
    run_meta = runs_df[runs_df["extraction_run_id"] == selected_run]
    if run_meta.empty:
        st.error("已选运行记录未找到")
        st.stop()

    company_name = run_meta.iloc[0].get("company_name", "Unknown") or "Unknown"
    fiscal_year = run_meta.iloc[0].get("fiscal_year", "?")
    market = run_meta.iloc[0].get("market", "hk")

    st.markdown(f"### 已选: {company_name} ({fiscal_year}) · `{selected_run[:8]}...`")

    # ── Tabs ────────────────────────────────────────────────────────────
    tab_qa, tab_facts, tab_export, tab_approve = st.tabs(
        ["QA 标记", "提取事实", "导出", "审批"]
    )

    # ── QA tab ──────────────────────────────────────────────────────────
    with tab_qa:
        qa_df = _load_qa_flags(audit_db)
        run_qa = qa_df[qa_df["extraction_run_id"] == selected_run]

        if run_qa.empty:
            st.success("✅ 没有 QA 标记（或尚未运行验证）")
        else:
            # Color-code severity
            def _color_severity(val: str) -> str:
                if val == "error":
                    return "background-color: #fdd"
                if val == "warning":
                    return "background-color: #ffe"
                return ""

            st.dataframe(
                run_qa.drop(columns=["extraction_run_id"]),
                width='stretch',
                hide_index=True,
                column_config={
                    "severity": st.column_config.Column(
                        "严重程度", width="small"
                    ),
                    "category": st.column_config.Column("类别", width="medium"),
                    "flag_message": st.column_config.Column(
                        "消息", width="large"
                    ),
                },
            )

        # Show latest approval
        approval = latest_approval(selected_run, data_dir=approval_dir)
        if approval:
            status_icon = "✅" if approval.action == "approved" else "❌"
            st.info(
                f"{status_icon} 最新审批: **{approval.action}** "
                f"(审批人: {approval.reviewer or 'N/A'}, "
                f"时间: {approval.timestamp})"
            )

    # ── Facts tab ───────────────────────────────────────────────────────
    with tab_facts:
        facts_df = _load_facts_by_run(audit_db, selected_run)

        if facts_df.empty:
            st.warning("未提取到事实数据")
        else:
            roles = facts_df["table_role"].unique()
            role_tabs = st.tabs(
                [r.replace("statement.", "") for r in roles]
            )
            for i, role in enumerate(roles):
                with role_tabs[i]:
                    role_df = facts_df[facts_df["table_role"] == role].drop(
                        columns=["table_role", "fact_id"]
                    )
                    st.dataframe(role_df, width='stretch', hide_index=True)

    # ── Export tab ──────────────────────────────────────────────────────
    with tab_export:
        st.markdown("生成双层 Excel 工作簿（Layer 1 原始 + Layer 2 规范化 + QA）")

        if st.button("📥 生成并下载工作簿", type="primary"):
            with st.spinner("正在生成工作簿..."):
                wb_path = _export_workbook(audit_db, selected_run, market)

            if wb_path and wb_path.exists():
                with wb_path.open("rb") as f:
                    st.download_button(
                        label="⬇️ 下载 Excel 文件",
                        data=f,
                        file_name=f"report_{selected_run[:8]}.xlsx",
                        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    )
                st.success(f"工作簿已生成: {wb_path}")
            else:
                st.error("工作簿生成失败 — 请检查数据库状态")

    # ── Approve / Reject tab ────────────────────────────────────────────
    with tab_approve:
        st.markdown("对当前提取运行记录进行审批操作。")

        col1, col2 = st.columns(2)

        with col1:
            reviewer = st.text_input("审批人姓名", value="")

        with col2:
            notes = st.text_area("备注（可选）", value="")

        col_a, col_b = st.columns(2)
        with col_a:
            if st.button("✅ 批准", width='stretch', type="primary"):
                record = ApprovalRecord(
                    extraction_run_id=selected_run,
                    action="approved",
                    reviewer=reviewer or None,
                    notes=notes or None,
                )
                save_approval_record(record, data_dir=approval_dir)
                st.success(f"已批准运行 {selected_run[:8]}...")
                st.cache_data.clear()

        with col_b:
            if st.button("❌ 拒绝", use_container_width=True):
                record = ApprovalRecord(
                    extraction_run_id=selected_run,
                    action="rejected",
                    reviewer=reviewer or None,
                    notes=notes or None,
                )
                save_approval_record(record, data_dir=approval_dir)
                st.success(f"已拒绝运行 {selected_run[:8]}...")
                st.cache_data.clear()

        # Show approval history
        history = load_approval_records(selected_run, data_dir=approval_dir)
        if history:
            st.markdown("#### 审批历史")
            history_df = pd.DataFrame(
                [
                    {
                        "操作": r.action,
                        "审批人": r.reviewer or "",
                        "备注": r.notes or "",
                        "时间": r.timestamp,
                    }
                    for r in history
                ]
            )
            st.dataframe(history_df, width='stretch', hide_index=True)


if __name__ == "__main__":
    main()
