"""Batch review, row expansion, and explicit approval controls."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from fibo_table.batch import (
    BATCH_FIELDS,
    expand_batch_rows,
    reconcile_batch_rows,
    sync_saved_batch_groups,
)
from fibo_table.group_ui import refresh_assignment_widgets
from fibo_table.groups import approve_batch_rows
from fibo_table.session import DATETIME_PRECISIONS


def _reset_editor(rows: pd.DataFrame) -> None:
    st.session_state.batch_drafts = rows.copy()
    st.session_state.batch_editor_base = rows.copy()
    st.session_state.batch_editor_revision = (
        st.session_state.get("batch_editor_revision", 0) + 1
    )


def batch_controls() -> None:
    """Show Batch once a group exists, retaining unapproved edits across reruns."""
    groups = st.session_state.assignment_groups
    if not groups:
        return
    table = st.session_state.assignments
    blocks = st.session_state.blocks
    names = sorted(groups)
    previous = st.session_state.get("batch_drafts")
    rows = reconcile_batch_rows(
        previous,
        table,
        blocks,
        names,
        previous_table=st.session_state.get("batch_saved_snapshot"),
        previous_groups=st.session_state.get("batch_group_names"),
    )
    if (
        previous is None
        or not rows.equals(previous)
        or names != st.session_state.get("batch_group_names")
    ):
        _reset_editor(rows)
    st.session_state.batch_saved_snapshot = table.copy()
    st.session_state.batch_group_names = names
    with st.expander("Batch", expanded=False):
        if not blocks:
            st.info("Upload tank directories to prepare batch assignments.")
            return
        st.caption(
            "Review subjects, sites, sessions, and groups, then approve checked rows. "
            "Each block is shown separately within its tank. "
            "New rows use a sole group and sole saved site as defaults. "
            "Saved rows show their group from Summary; change existing memberships "
            "in Apply groups to recordings."
        )
        if len(groups) > 1:
            st.info("Choose an assignment group for each new batch row.")
        edited = st.data_editor(
            st.session_state.batch_editor_base,
            key=f"batch_editor:{st.session_state.batch_editor_revision}",
            hide_index=True,
            width="stretch",
            disabled=["row_id", "tank_path", "block_path"],
            column_order=[
                "include",
                "tank_path",
                "block_path",
                "subject_id",
                "site_id",
                "session_datetime",
                "session_datetime_precision",
                "assignment_group",
            ],
            column_config={
                "row_id": None,
                "include": st.column_config.CheckboxColumn("Approve", default=True),
                "tank_path": st.column_config.TextColumn("Tank directory"),
                "block_path": st.column_config.TextColumn("Recording block"),
                "subject_id": st.column_config.TextColumn("Subject ID"),
                "site_id": st.column_config.TextColumn("Site ID"),
                "session_datetime": st.column_config.TextColumn(
                    "Session date/time",
                    help=(
                        "Local ISO datetime, for example 2026-06-16T13:12:52. "
                        "No timezone conversion."
                    ),
                ),
                "session_datetime_precision": st.column_config.SelectboxColumn(
                    "Datetime precision",
                    options=list(DATETIME_PRECISIONS),
                    required=True,
                ),
                "assignment_group": st.column_config.SelectboxColumn(
                    "Assignment group",
                    options=names,
                    help=(
                        "Choose a group for new rows. Saved rows follow Summary; "
                        "change their group in Apply groups to recordings."
                    ),
                ),
            },
        )
        drafts = sync_saved_batch_groups(edited[list(BATCH_FIELDS)], table)
        if not drafts.equals(edited[list(BATCH_FIELDS)]):
            _reset_editor(drafts)
            st.rerun()
        st.session_state.batch_drafts = drafts
        with st.expander("Add Subject/Site to Block", expanded=False):
            with st.form("expand_batch", border=False):
                count = st.number_input(
                    "Number of additional subjects/sites per block",
                    min_value=1,
                    value=1,
                    step=1,
                    help="Adds this many extra rows to each selected block.",
                )
                selected = st.multiselect(
                    "Blocks", sorted(blocks), key="expand_batch_blocks"
                )
                add = st.form_submit_button("Add rows")
            if add:
                try:
                    _reset_editor(
                        expand_batch_rows(drafts, selected, count, table, blocks, names)
                    )
                    st.session_state.pop("batch_feedback", None)
                    st.rerun()
                except ValueError as error:
                    st.error(str(error))
            st.caption("Edit the added subjects or sites so each recording is unique.")
        if st.button(
            "Approve batch",
            type="primary",
            disabled=not drafts["include"].fillna(False).any(),
        ):
            try:
                result, failures, approved = approve_batch_rows(
                    table, drafts, groups, blocks
                )
                st.session_state.assignments = result
                # Save normalized details and uncheck successful rows. Failed and
                # excluded drafts retain their inputs for correction or later use.
                saved = result.set_index("row_id")
                for index, draft in drafts.iterrows():
                    if draft["row_id"] in approved:
                        for field in BATCH_FIELDS:
                            if field not in ("row_id", "include"):
                                drafts.loc[index, field] = saved.loc[
                                    draft["row_id"], field
                                ]
                        drafts.loc[index, "include"] = False
                _reset_editor(drafts)
                st.session_state.batch_saved_snapshot = result.copy()
                st.session_state.batch_feedback = {
                    "approved": len(approved),
                    "failures": failures,
                }
                if approved:
                    refresh_assignment_widgets()
                st.rerun()
            except ValueError as error:
                st.error(str(error))
        if feedback := st.session_state.get("batch_feedback"):
            message = f"Approved {feedback['approved']} recording(s)."
            if feedback["failures"]:
                st.warning(
                    message + f" Skipped {len(feedback['failures'])} row(s); "
                    "correct them and approve again."
                )
            else:
                st.success(message + " The assignment table is ready for CSV export.")
            labels = drafts.set_index("row_id").to_dict("index")
            for row_id, errors in feedback["failures"].items():
                if row_id in labels:
                    row = labels[row_id]
                    st.error(
                        f"{row['tank_path']} · {row['block_path']} · "
                        f"{row['subject_id']} / {row['site_id']} · "
                        f"{row['session_datetime']}: " + " ".join(errors)
                    )
        st.caption(
            "Approved rows keep their IDs and linked groups. "
            "Unchecked rows are left alone. "
            "Approval checks metadata; waveform checks remain pending where applicable."
        )
