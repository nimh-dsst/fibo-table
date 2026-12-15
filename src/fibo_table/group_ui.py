"""Compact group creation and batch membership controls."""

from __future__ import annotations

import streamlit as st

from fibo_table.assignments import update_assignments
from fibo_table.groups import (
    apply_assignment_group,
    create_assignment_group,
    delete_assignment_group,
    unlink_assignment_group,
)
from fibo_table.session import format_session_datetime


def assignment_widget_key(row: dict, suffix: str) -> str:
    """Version role widgets so batch updates replace stale frontend selections."""
    revision = st.session_state.get("assignment_revision", 0)
    return f"assign:{row['row_id']}:{revision}:{suffix}"


def refresh_assignment_widgets() -> None:
    st.session_state.assignment_revision = (
        st.session_state.get("assignment_revision", 0) + 1
    )


def show_group_failures(failures: dict[str, list[str]]) -> None:
    table = st.session_state.assignments.set_index("row_id")
    for row_id, errors in failures.items():
        row = table.loc[row_id]
        st.error(
            f"{row['block_path']} · {row['subject_id']} / {row['site_id']} "
            f"· {row['session_datetime']}: " + " ".join(errors)
        )


def delete_selected_group(name: str) -> None:
    """Confirm the current target before removing a group from session state."""
    if st.session_state.get("group_to_delete") != name:
        return
    try:
        table, groups = delete_assignment_group(
            st.session_state.assignments, st.session_state.assignment_groups, name
        )
    except ValueError as error:
        st.session_state.group_to_delete = None
        st.session_state.group_deletion_feedback = {"error": str(error)}
        return
    st.session_state.assignments = table
    st.session_state.assignment_groups = groups
    st.session_state.group_to_delete = None
    if st.session_state.get("batch_group") == name:
        if groups:
            st.session_state.batch_group = sorted(groups)[0]
        else:
            st.session_state.pop("batch_group", None)
    st.session_state.group_deletion_feedback = {
        "message": f"Deleted group {name!r}. Recordings retain their saved assignments."
    }


def assignment_group_deletion_controls() -> None:
    """Offer group deletion even without a selected row or uploaded metadata."""
    feedback = st.session_state.pop("group_deletion_feedback", None)
    if feedback:
        if "error" in feedback:
            st.error(feedback["error"])
        else:
            st.success(feedback["message"])
    groups = st.session_state.assignment_groups
    if not groups:
        return
    with st.expander("Delete group", expanded=False):
        name = st.selectbox(
            "Group to delete",
            sorted(groups),
            index=None,
            key="group_to_delete",
            placeholder="Choose a saved group",
        )
        if name is None:
            return
        members = int(st.session_state.assignments["assignment_group"].eq(name).sum())
        st.warning(
            f"Delete group {name!r}? {members} linked recording(s) will become "
            "independent and keep their saved role assignments."
        )
        st.button(
            "Confirm delete group",
            type="primary",
            key=f"delete_group:{name}",
            on_click=delete_selected_group,
            args=(name,),
        )


def assignment_group_controls(row: dict, values: dict) -> None:
    """Create a linked group from the current role selections, then offer reuse."""
    table = st.session_state.assignments
    groups = st.session_state.assignment_groups
    blocks = st.session_state.blocks
    feedback = st.session_state.pop("group_feedback", None)
    if feedback:
        if feedback.get("failures"):
            st.warning(feedback["message"])
        else:
            st.success(feedback["message"])
        show_group_failures(feedback.get("failures", {}))
    with st.form(
        f"add_assignment_group:{row['row_id']}", clear_on_submit=True, border=False
    ):
        left, right = st.columns([3, 1], vertical_alignment="bottom")
        name = left.text_input(
            "New group name",
            key=assignment_widget_key(row, "new_group_name"),
            help=(
                "Save the current signal, data stream, and timebase selections "
                "as a linked group."
            ),
        )
        with right:
            create = st.form_submit_button("Add Group")
    if create:
        try:
            candidate = update_assignments(table, row["row_id"], values)
            result, definitions = create_assignment_group(
                candidate, groups, name, row["row_id"], blocks
            )
            st.session_state.assignments = result
            st.session_state.assignment_groups = definitions
            st.session_state.group_feedback = {
                "message": f"Created group {name.strip()!r} with these assignments."
            }
            refresh_assignment_widgets()
            st.rerun()
        except ValueError as error:
            st.error(str(error))
    if not groups:
        return
    with st.expander("Apply groups to recordings", expanded=False):
        labels = {}
        for recording in table.to_dict("records"):
            session = format_session_datetime(
                recording["session_datetime"], recording["session_datetime_precision"]
            )
            labels[recording["row_id"]] = (
                f"{recording['subject_id']} / {recording['site_id']} · {session}"
            )
        selected_group = st.selectbox(
            "Assignment group", sorted(groups), key="batch_group"
        )
        members = int(table["assignment_group"].eq(selected_group).sum())
        st.caption(
            f"{members} linked recording(s). Edit a member's roles and save group "
            "assignments to update every member."
        )
        if st.checkbox("Select all recording rows", key="group_all_rows"):
            targets = table["row_id"].tolist()
        else:
            targets = st.multiselect(
                "Recording rows",
                table["row_id"].tolist(),
                format_func=labels.__getitem__,
                key="group_targets",
            )
        left, right = st.columns(2)
        if left.button(
            "Apply group to selected rows",
            disabled=not targets,
            key=f"apply_group:{selected_group}",
        ):
            result, failures = apply_assignment_group(
                table, selected_group, groups[selected_group], targets, blocks
            )
            applied = len(targets) - len(failures)
            st.session_state.assignments = result
            st.session_state.group_feedback = {
                "message": f"Applied {selected_group!r} to {applied} recording(s).",
                "failures": failures,
            }
            if applied:
                refresh_assignment_widgets()
            st.rerun()
        if right.button(
            "Remove selected rows from group",
            disabled=not targets,
            key=f"unlink_group:{selected_group}",
        ):
            st.session_state.assignments = unlink_assignment_group(table, targets)
            st.session_state.group_feedback = {
                "message": "Removed group links; saved role assignments were retained."
            }
            refresh_assignment_widgets()
            st.rerun()
