"""Single-page Streamlit interface for metadata and role assignments."""

from __future__ import annotations

import math
from datetime import datetime, time
from pathlib import Path, PurePosixPath

import pandas as pd
import streamlit as st

from fibo_table.assignments import (
    SIGNAL_ROLES,
    assignment_values,
    create_row,
    empty_table,
    export_csv,
    group_definitions,
    is_set,
    read_csv,
    remove_row,
    update_assignments,
    validate,
)
from fibo_table.batch_ui import batch_controls
from fibo_table.data_streams import (
    data_stream_assignments,
    data_stream_references,
    validate_data_streams,
)
from fibo_table.epocs import epoc_event_frame
from fibo_table.group_ui import (
    assignment_group_controls,
    assignment_group_deletion_controls,
    assignment_widget_key,
    refresh_assignment_widgets,
    show_group_failures,
)
from fibo_table.groups import (
    apply_assignment_group,
    merge_grouped_assignments,
    unlink_assignment_group,
    update_assignment_group,
)
from fibo_table.session import (
    DATETIME_PRECISIONS,
    DEFAULT_DATETIME_PRECISION,
    format_session_datetime,
    parse_synapse_datetime,
)
from fibo_table.stores import (
    STORE_TYPES,
    Block,
    Store,
    check_streams,
    confirm_store_types,
    discover_blocks,
    is_discovery_file,
)
from fibo_table.summary import SUMMARY_VIEWS, summary_frame
from fibo_table.timebases import (
    reference_assignments,
    timebase_references,
    validate_references,
)


def _value(row: dict, field: str, fallback=None):
    value = row.get(field)
    return value if is_set(value) else fallback


def _pick(label: str, options: list, value, *, key: str, **kwargs):
    if key not in st.session_state:
        st.session_state[key] = value if value in options else None
    elif st.session_state[key] is not None and st.session_state[key] not in options:
        st.session_state[key] = None
    return st.selectbox(label, options, index=None, key=key, **kwargs)


def _retained_widget_value(key: str, fallback=None):
    """Keep a hidden widget's value through Streamlit's widget cleanup."""
    if key in st.session_state:
        value = st.session_state[key]
        st.session_state[key] = value
        return value
    return fallback


def upload_tanks() -> None:
    # Static application code only: never interpolate uploaded names or content.
    st.html(
        Path(__file__).with_name("metadata_upload_filter.html"),
        unsafe_allow_javascript=True,
    )
    # Streamlit has no directory-summary option. Scope styling to this uploader,
    # keeping the add-files control, active uploads, and error chips visible.
    st.html("""
        <style>
        .st-key-tank_uploads [data-testid="stFileChips"] div:has(
            > [data-testid="stFileChip"]:not([aria-invalid="true"])
        ):not(:has([data-testid="stFileChipIconSpinner"])) {
            display: none;
        }
        </style>
    """)
    files = st.file_uploader(
        "Choose TDT tank or block directories",
        type=["txt", "tsq", "tbk", "tnt"],
        accept_multiple_files="directory",
        key="tank_uploads",
        help=(
            "Choose a folder containing StoresListing.txt. You can add more folders. "
            "Only StoresListing.txt and .tsq, .Tbk, and .tnt metadata are uploaded. "
            "Waveform files such as .tev and .sev stay on your computer."
        ),
    )
    if not files:
        return
    directories = set()
    for file in files:
        parts = PurePosixPath(file.name.replace("\\", "/")).parts
        if len(parts) > 1:
            directories.add(parts[0])
    st.text(
        "Directories: " + ", ".join(sorted(directories))
        if directories
        else "Directory selected"
    )
    metadata_files = [file for file in files if is_discovery_file(file.name)]
    signature = tuple((file.file_id, file.name, file.size) for file in metadata_files)
    if signature != st.session_state.get("upload_signature"):
        with st.spinner("Discovering recording blocks…"):
            blocks, errors = discover_blocks(
                [(file.name, file.getvalue()) for file in metadata_files]
            )
        for block in blocks:
            previous = st.session_state.blocks.get(block.path)
            if previous is None or previous.fingerprint != block.fingerprint:
                st.session_state.blocks[block.path] = block
        st.session_state.upload_errors = errors
        st.session_state.upload_signature = signature
    for error in st.session_state.get("upload_errors", []):
        st.error(error)


def show_catalog(block: Block) -> Block:
    with st.expander("Discovered stores", expanded=False):
        st.dataframe(
            pd.DataFrame(
                [
                    {
                        "Store": s.name,
                        "Type": s.kind,
                        "Channels": ", ".join(map(str, s.channels)) or "Not listed",
                        "Sampling rate (Hz)": s.rate,
                        "Source": s.object_name,
                        "In uploaded index": (
                            "Not checked"
                            if s.recorded is None
                            else "Yes"
                            if s.recorded
                            else "No"
                        ),
                    }
                    for s in block.stores
                ]
            ),
            hide_index=True,
            width="stretch",
        )
        for notice in block.notices:
            st.warning(notice)
        for store in block.stores:
            if store.kind == "epocs":
                show_epoc_read_check(store)
            elif store.kind == "streams":
                show_stream_check(store)
        if any(store.kind == "streams" for store in block.stores) and st.button(
            "Check stream metadata", key=f"check_streams:{block.path}"
        ):
            with st.spinner("Checking stream types and channels…"):
                block = check_streams(block)
            st.session_state.blocks[block.path] = block
            st.rerun()
        unknown = [s for s in block.stores if s.kind == "unknown"]
        if unknown:
            st.info(
                "Some entries do not specify a recognizable data type. "
                "Confirm their types before assigning them to roles."
            )
            choices = {}
            for store in unknown:
                choices[store.name] = st.selectbox(
                    f"Data type for {store.name}",
                    STORE_TYPES,
                    index=None,
                    key=f"kind:{block.path}:{block.fingerprint}:{store.name}",
                )
            if st.button("Confirm store types", key=f"types:{block.path}"):
                with st.spinner("Confirming store types and checking metadata…"):
                    block = confirm_store_types(block, choices)
                st.session_state.blocks[block.path] = block
                st.rerun()
    return block


def show_stream_check(store: Store) -> None:
    """Distinguish confirmed streams, pending metadata, and type conflicts."""
    if store.stream_verified is False:
        st.error(f"Stream {store.name}: type check failed. {store.stream_read_error}")
    elif store.stream_verified is True:
        st.success(f"Stream {store.name}: confirmed by TDT index metadata.")
    if store.stream_verification_note:
        st.warning(
            f"Stream {store.name}: verification pending. "
            f"{store.stream_verification_note}"
        )


def show_epoc_read_check(store: Store) -> None:
    """Display the saved result of a confirmed epoc's read check."""
    if not store.epoc_checked:
        return
    if store.epoc_read_error:
        st.warning(f"Epoc {store.name}: read check failed. {store.epoc_read_error}")
        return
    count = max(len(store.onsets or ()), len(store.offsets or ()))
    if not count:
        st.warning(f"Epoc {store.name}: read successfully, but no events were found.")
    else:
        st.success(f"Epoc {store.name}: read successfully ({count} event(s)).")


def show_epoc_events(store: Store) -> None:
    """Show uploaded timestamps for the selected epoc timebase source."""
    st.subheader("Epoc event times")
    show_epoc_read_check(store)
    events = epoc_event_frame(store)
    if events.empty:
        if store.onsets is None or store.offsets is None:
            st.info(
                "Upload this block's .tsq index and optional .Tbk metadata "
                "to display event times. StoresListing.txt alone does not "
                "contain event timestamps. TEV and SEV files are not needed."
            )
        else:
            st.info(
                "No event timestamps were found in the uploaded index for this store."
            )
        return
    st.dataframe(events, hide_index=True, width="stretch")
    st.caption(
        "Times are seconds from block start, before timebase alignment. "
        "Event numbers match the timebase reference-event selector. "
        "Missing, non-finite, and open-ended edges have blank times and cannot "
        "be used as references."
    )
    st.caption(
        "These are the TDT SDK's event intervals. For onset-only stores, an offset "
        "can mark the next onset rather than a separately recorded falling edge. "
        "No TEV or SEV waveform data is loaded."
    )


def recording_selection(block: Block) -> dict | None:
    table = st.session_state.assignments
    matches = table[table["block_path"] == block.path]
    mode_key = f"recording_mode:{block.path}"
    row_key = f"recording_row:{block.path}"
    opened_row = st.session_state.get("open_recording_row")
    if opened_row is not None and opened_row[0] == block.path:
        st.session_state.pop("open_recording_row")
        st.session_state[mode_key] = "Edit Existing"
        st.session_state[row_key] = opened_row[1]
    if mode_key not in st.session_state:
        st.session_state[mode_key] = "New" if matches.empty else "Edit Existing"
    if matches.empty:
        return None
    rows = {row["row_id"]: row for row in matches.to_dict("records")}
    row_numbers = {row_id: number for number, row_id in enumerate(rows, start=1)}
    if st.session_state[mode_key] == "New":
        st.session_state[row_key] = None
    elif st.session_state.get(row_key) not in rows:
        st.session_state[row_key] = matches.iloc[-1]["row_id"]

    def edit_selected_row():
        if (
            st.session_state.get(row_key) in rows
            and st.session_state.get(mode_key) != "Remove row"
        ):
            st.session_state[mode_key] = "Edit Existing"

    def recording_label(row_id):
        row = rows[row_id]
        session = format_session_datetime(
            row["session_datetime"], row["session_datetime_precision"]
        )
        return (
            f"{row_numbers[row_id]}: {row['subject_id']} / {row['site_id']} · {session}"
        )

    selected = st.selectbox(
        "Recording row",
        list(rows),
        index=None,
        key=row_key,
        format_func=recording_label,
        placeholder="Choose a saved subject/site/session",
        on_change=edit_selected_row,
    )
    return rows.get(selected)


def existing_recordings(block: Block, existing: dict | None) -> None:
    table = st.session_state.assignments
    matches = table[table["block_path"] == block.path]
    folder = PurePosixPath(block.path.replace("\\", "/")).name
    st.subheader(f"Existing recordings in {folder}")
    if matches.empty:
        st.caption(
            "No subject/site/session combinations have been added to this block."
        )
        return
    summary = matches.set_index("row_id")[
        ["subject_id", "site_id", "session_datetime", "session_datetime_precision"]
    ].copy()
    summary.insert(0, "Row", range(1, len(summary) + 1))
    summary["session_datetime_precision"] = summary["session_datetime_precision"].map(
        DATETIME_PRECISIONS
    )
    summary = summary.rename(
        columns={
            "subject_id": "Subject ID",
            "site_id": "Site ID",
            "session_datetime": "Session date/time",
            "session_datetime_precision": "Datetime precision",
        }
    )
    display = (
        summary.style.set_properties(
            subset=pd.IndexSlice[[existing["row_id"]], :],
            **{
                "background-color": "#dbeafe",
                "color": "#111827",
                "font-weight": "bold",
            },
        )
        if existing is not None
        else summary
    )
    st.dataframe(display, hide_index=True, width="stretch")


def remove_recording(block_path: str, row_id: str) -> None:
    """Handle explicit confirmation before the next widget-rendering pass."""
    if (
        st.session_state.get("selected_block") != block_path
        or st.session_state.get(f"recording_mode:{block_path}") != "Remove row"
        or st.session_state.get(f"recording_row:{block_path}") != row_id
    ):
        return
    try:
        remaining = remove_row(st.session_state.assignments, row_id)
    except ValueError as error:
        st.session_state.recording_removal_error = str(error)
        return
    st.session_state.assignments = remaining
    st.session_state[f"recording_mode:{block_path}"] = "New"
    st.session_state[f"recording_row:{block_path}"] = None
    revision_key = f"recording_new_revision:{block_path}"
    st.session_state[revision_key] = st.session_state.get(revision_key, 0) + 1
    if "group_targets" in st.session_state:
        st.session_state.group_targets = [
            target for target in st.session_state.group_targets if target != row_id
        ]
    for key in list(st.session_state):
        if key.startswith(f"assign:{row_id}:") or key in (
            f"reference_type:{row_id}",
            f"open_timebase_type:{row_id}",
        ):
            del st.session_state[key]
    if st.session_state.get("open_recording_row") == (block_path, row_id):
        st.session_state.pop("open_recording_row")
    if st.session_state.get("saved_row") == row_id:
        st.session_state.pop("saved_row")
    st.session_state.recording_removal_feedback = "Recording row removed."


def recording_details(block: Block, existing: dict | None) -> dict | None:
    table = st.session_state.assignments
    matches = table[table["block_path"] == block.path]
    mode_key = f"recording_mode:{block.path}"
    new_revision_key = f"recording_new_revision:{block.path}"
    mode = st.radio(
        "3S mode",
        ["New", "Edit Existing", "Remove row"],
        index=None,
        key=mode_key,
        horizontal=True,
        label_visibility="collapsed",
    )
    if feedback := st.session_state.pop("recording_removal_feedback", None):
        st.success(feedback)
    if error := st.session_state.pop("recording_removal_error", None):
        st.error(error)
    if mode in ("Edit Existing", "Remove row") and matches.empty:
        st.info("No saved rows for this block. Choose New to create one.")
        return None
    if mode == "Remove row":
        if existing is None:
            st.info("Choose a saved Recording row above to remove.")
            return None
        session = format_session_datetime(
            existing["session_datetime"], existing["session_datetime_precision"]
        )
        st.warning(
            f"Remove {existing['subject_id']} / {existing['site_id']} · {session} "
            f"from {block.path}? This removes this row's saved assignments and "
            "group membership. Source recordings are kept."
        )
        st.button(
            "Confirm remove row",
            type="primary",
            key=f"remove_recording:{block.path}:{existing['row_id']}",
            on_click=remove_recording,
            args=(block.path, existing["row_id"]),
        )
        return None
    defaults = existing or (matches.iloc[-1].to_dict() if not matches.empty else {})
    st.caption(
        "Create a separate row for another site or subject in this block."
        if existing is None
        else "Update this row's subject, site, and session; its roles are retained."
    )
    detected_session = parse_synapse_datetime(block.path)
    previous_session = (
        datetime.fromisoformat(defaults["session_datetime"])
        if is_set(defaults.get("session_datetime"))
        else detected_session
    )
    if not defaults and detected_session is not None:
        st.caption(
            f"Detected from the recording path: {detected_session:%Y-%m-%d %H:%M:%S}. "
            "Review or edit the session values below."
        )
    form_id = (
        existing["row_id"]
        if existing
        else f"new:{st.session_state.get(new_revision_key, 0)}"
    )
    with st.form(f"metadata:{block.path}:{form_id}"):
        left, right = st.columns(2)
        subject = left.text_input(
            "Subject ID",
            value=defaults.get("subject_id", block.subject_id or ""),
            help="Prefilled from StoresListing.txt when available. Review or edit it.",
        )
        site = right.text_input(
            "Site ID", value=existing["site_id"] if existing else ""
        )
        left, right = st.columns(2)
        session_date = left.date_input(
            "Session date",
            value=previous_session.date() if previous_session else None,
        )
        session_time = right.time_input(
            "Session time",
            value=previous_session.time() if previous_session else None,
            step=1,
        )
        precision_options = list(DATETIME_PRECISIONS)
        previous_precision = _value(
            defaults, "session_datetime_precision", DEFAULT_DATETIME_PRECISION
        )
        precision = st.selectbox(
            "Session datetime precision",
            precision_options,
            index=precision_options.index(previous_precision),
            format_func=DATETIME_PRECISIONS.__getitem__,
            help=(
                "Applied when 3S values are saved. Smaller units are cleared "
                "without rounding. Day uses midnight; month/year use the first day."
            ),
        )
        st.caption(
            "Enter the session's local date and time. No timezone conversion is made."
        )
        group = None
        if existing is None and st.session_state.assignment_groups:
            group = st.selectbox(
                "Use assignment group",
                sorted(st.session_state.assignment_groups),
                index=None,
                placeholder="No group — assign roles manually",
            )
        submitted = st.form_submit_button(
            "Update 3S" if existing else "Create row",
            type="primary",
        )
    if submitted:
        if session_time is None and precision in ("day", "month", "year"):
            session_time = time.min
        session = (
            datetime.combine(session_date, session_time)
            if session_date is not None and session_time is not None
            else None
        )
        try:
            if existing:
                if not subject.strip() or not site.strip() or session is None:
                    raise ValueError(
                        "Enter subject ID, site ID, and both session date and time."
                    )
                st.session_state.assignments = update_assignments(
                    table,
                    existing["row_id"],
                    {
                        "subject_id": subject.strip(),
                        "site_id": site.strip(),
                        "session_datetime": session.isoformat(timespec="seconds"),
                        "session_datetime_precision": precision,
                    },
                )
            else:
                result = create_row(
                    table, block, subject, site, session, precision=precision
                )
                if group is not None:
                    result, failures = apply_assignment_group(
                        result,
                        group,
                        st.session_state.assignment_groups[group],
                        [result.iloc[-1]["row_id"]],
                        st.session_state.blocks,
                    )
                    if failures:
                        raise ValueError(
                            "The group could not be applied: "
                            + " ".join(failures[result.iloc[-1]["row_id"]])
                        )
                st.session_state.assignments = result
                st.session_state[new_revision_key] = (
                    st.session_state.get(new_revision_key, 0) + 1
                )
                if matches.empty:
                    st.session_state.open_recording_row = (
                        block.path,
                        result.iloc[-1]["row_id"],
                    )
            st.rerun()
        except ValueError as error:
            st.error(str(error))
    return existing


def stream_reference(
    block: Block, row: dict, role: str, label: str, *, visible: bool = True
) -> dict:
    prefix = assignment_widget_key(row, role)
    if not visible:
        name = _retained_widget_value(f"{prefix}:store", _value(row, f"{role}_store"))
        channel = (
            _retained_widget_value(
                f"{prefix}:channel:{name}", _value(row, f"{role}_channel")
            )
            if name
            else None
        )
        return {f"{role}_store": name, f"{role}_channel": channel}
    sources = block.sources("streams")
    name = _pick(
        f"{label} store" + (" (optional)" if role == "isosbestic_signal" else ""),
        [s.name for s in sources],
        _value(row, f"{role}_store"),
        key=f"{prefix}:store",
        placeholder="Choose a stream"
        if role == "experimental_signal"
        else "Unassigned",
        help="Choose the store, then its TDT channel number.",
    )
    channel = None
    if name:
        store = block.store(name)
        if store.stream_verification_note:
            st.caption(
                f"Stream metadata check pending: {store.stream_verification_note}"
            )
        previous = (
            _value(row, f"{role}_channel")
            if name == _value(row, f"{role}_store")
            else None
        )
        if (
            role in ("experimental_signal", "isosbestic_signal", "data_stream")
            and len(store.channels) == 1
        ):
            channel = store.channels[0]
        elif store.channels:
            default = previous if previous in store.channels else store.channels[0]
            channel_key = f"{prefix}:channel:{name}"
            if st.session_state.get(channel_key) not in store.channels:
                st.session_state.pop(channel_key, None)
            channel = _pick(
                f"{label} channel",
                list(store.channels),
                default,
                key=channel_key,
            )
        else:
            channel = st.number_input(
                f"{label} channel",
                min_value=1,
                value=int(previous or 1),
                step=1,
                key=f"{prefix}:channel:{name}",
            )
            st.caption(
                "Channel numbers are not listed. Enter the channel from your recording."
            )
    return {f"{role}_store": name, f"{role}_channel": channel}


def timebase_settings(
    block: Block, row: dict, role: str, name: str | None, *, visible: bool = True
) -> dict:
    fields = ("label", "edge", "event") + (
        ("trim",) if role == "timebase_stream" else ()
    )
    result = {f"{role}_{field}": None for field in fields}
    if name is None:
        return result
    prefix = assignment_widget_key(row, f"{role}:{name}")
    same_source = name == _value(row, f"{role}_store")
    if not visible:
        for field in fields:
            default = _value(row, f"{role}_{field}") if same_source else None
            if field == "event":
                default = int(default or 1)
            result[f"{role}_{field}"] = _retained_widget_value(
                f"{prefix}:{field}", default
            )
        if result[f"{role}_label"] is not None:
            result[f"{role}_label"] = result[f"{role}_label"].strip()
        return result
    label = st.text_input(
        "Timebase label",
        value=_value(row, f"{role}_label", "") if same_source else "",
        placeholder="e.g. behavior or video",
        key=f"{prefix}:label",
    )
    edges = ["onset", "offset"]
    store = block.store(name)
    if role == "timebase_epoc" and store.offsets is not None:
        if not any(math.isfinite(t) for t in store.offsets):
            edges = ["onset"]
    edge = _pick(
        "Time-zero edge",
        edges,
        _value(row, f"{role}_edge") if same_source else None,
        key=f"{prefix}:edge",
        placeholder="Choose onset or offset",
    )
    event = st.number_input(
        "Reference event number",
        min_value=1,
        step=1,
        value=int(_value(row, f"{role}_event", 1)) if same_source else 1,
        key=f"{prefix}:event",
        help="1 selects the first event, 2 the second, and so on.",
    )
    result.update(
        {f"{role}_label": label.strip(), f"{role}_edge": edge, f"{role}_event": event}
    )
    if role == "timebase_stream":
        result[f"{role}_trim"] = _pick(
            "Trimming",
            ["align_only", "high_only"],
            _value(row, f"{role}_trim") if same_source else None,
            key=f"{prefix}:trim",
            placeholder="Choose a trimming mode",
            format_func=lambda v: {
                "align_only": "Align only — keep all samples",
                "high_only": "Keep all high intervals — preserve time gaps",
            }[v],
        )
        st.caption(
            "The reference event sets time zero; trimming includes every high interval."
        )
    return result


def timebase_controls(block: Block, row: dict) -> dict:
    collection_key = assignment_widget_key(row, "timebase_references")
    if collection_key not in st.session_state:
        st.session_state[collection_key] = timebase_references(row)
    references = st.session_state[collection_key]
    opened = st.session_state.pop(f"open_timebase_type:{row['row_id']}", None)
    if opened is not None:
        st.session_state[f"reference_type:{row['row_id']}"] = opened
    reference_type = st.radio(
        "Timebase reference type",
        ["Epoc", "Stream"],
        index=None,
        horizontal=True,
        key=f"reference_type:{row['row_id']}",
    )
    st.caption(
        "Choose a type, configure a reference, and click Add timebase. "
        "You can add multiple references of either type. Each needs a distinct label. "
        "Save assignments to save the reference list."
    )
    candidates, editors = {}, {}
    for kind in ("epoc", "stream"):
        editor_key = assignment_widget_key(row, f"timebase_editor:{kind}")
        if editor_key not in st.session_state:
            st.session_state[editor_key] = {
                "revision": 0,
                "index": None,
                "reference": None,
            }
        editor = st.session_state[editor_key]
        editors[kind] = editor
        draft = reference_assignments(
            [editor["reference"]] if editor["reference"] else []
        )
        draft["row_id"] = f"{row['row_id']}:timebase:{kind}:{editor['revision']}"
        visible = reference_type == kind.capitalize()
        role = f"timebase_{kind}"
        if kind == "epoc":
            key = assignment_widget_key(draft, "epoc")
            name = (
                _pick(
                    "Timebase epoc store",
                    [s.name for s in block.sources("epocs")],
                    _value(draft, "timebase_epoc_store"),
                    key=key,
                    placeholder="Choose an epoc",
                )
                if visible
                else _retained_widget_value(key, _value(draft, "timebase_epoc_store"))
            )
            values = {"timebase_epoc_store": name}
            if visible and name is not None:
                show_epoc_events(block.store(name))
        else:
            values = stream_reference(
                block, draft, role, "Timebase stream", visible=visible
            )
            name = values["timebase_stream_store"]
        values.update(timebase_settings(block, draft, role, name, visible=visible))
        candidates[kind] = {
            "type": kind,
            **{
                field.removeprefix(f"{role}_"): value for field, value in values.items()
            },
        }
    if reference_type is not None:
        kind = reference_type.lower()
        editor = editors[kind]
        editing = editor["index"]
        if st.button(
            "Add timebase" if editing is None else "Update timebase",
            key=assignment_widget_key(row, "add_timebase"),
        ):
            proposed = list(references)
            if editing is None:
                proposed.append(candidates[kind])
            else:
                proposed[editing] = candidates[kind]
            errors, _ = validate_references(proposed, block)
            if errors:
                for error in errors:
                    st.error(error)
            else:
                st.session_state[collection_key] = proposed
                editor.update(
                    revision=editor["revision"] + 1, index=None, reference=None
                )
                st.rerun()
        if editing is not None and st.button(
            "Cancel timebase edit", key=assignment_widget_key(row, "cancel_timebase")
        ):
            editor.update(revision=editor["revision"] + 1, index=None, reference=None)
            st.rerun()
    st.markdown("**Timebase references**")
    if references:
        st.dataframe(
            pd.DataFrame(references).rename(
                columns={
                    "type": "Type",
                    "store": "Store",
                    "channel": "Channel",
                    "label": "Label",
                    "edge": "Edge",
                    "event": "Event",
                    "trim": "Trimming",
                }
            ),
            hide_index=True,
            width="stretch",
        )
        selected = st.selectbox(
            "Added timebase reference",
            range(len(references)),
            index=None,
            key=assignment_widget_key(row, "selected_timebase"),
            format_func=lambda index: (
                f"{references[index]['label']} · {references[index]['type']} · "
                f"{references[index]['store']}"
            ),
        )
        left, right = st.columns(2)
        if left.button("Edit timebase", disabled=selected is None):
            reference = references[selected]
            editor = editors[reference["type"]]
            editor.update(
                revision=editor["revision"] + 1,
                index=selected,
                reference=dict(reference),
            )
            st.session_state[f"open_timebase_type:{row['row_id']}"] = reference[
                "type"
            ].capitalize()
            st.rerun()
        if right.button("Remove timebase", disabled=selected is None):
            st.session_state[collection_key] = [
                reference
                for index, reference in enumerate(references)
                if index != selected
            ]
            for editor in editors.values():
                editor.update(
                    revision=editor["revision"] + 1, index=None, reference=None
                )
            st.rerun()
    else:
        st.caption("No timebase references added.")
    return reference_assignments(references)


def data_stream_controls(block: Block, row: dict) -> dict:
    collection_key = assignment_widget_key(row, "data_streams")
    if collection_key not in st.session_state:
        st.session_state[collection_key] = data_stream_references(row)
    streams = st.session_state[collection_key]
    editor_key = assignment_widget_key(row, "data_stream_editor")
    if editor_key not in st.session_state:
        st.session_state[editor_key] = {
            "revision": 0,
            "index": None,
            "reference": None,
        }
    editor = st.session_state[editor_key]
    previous = editor["reference"] or {}
    draft = {
        "row_id": f"{row['row_id']}:data_stream:{editor['revision']}",
        "data_stream_store": previous.get("store"),
        "data_stream_channel": previous.get("channel"),
    }
    st.caption(
        "Label each input, choose its store and channel, then click Add data stream. "
        "You can add multiple inputs. Save assignments to save the list."
    )
    label = st.text_input(
        "Data stream label",
        value=previous.get("label") or "",
        placeholder="e.g. opto_left, force, temperature",
        key=assignment_widget_key(draft, "label"),
    )
    values = stream_reference(block, draft, "data_stream", "Data stream")
    candidate = {
        "label": label.strip(),
        "store": values["data_stream_store"],
        "channel": values["data_stream_channel"],
    }
    editor["reference"] = candidate
    editing = editor["index"]
    if st.button(
        "Add data stream" if editing is None else "Update data stream",
        key=assignment_widget_key(row, "add_data_stream"),
    ):
        proposed = list(streams)
        if editing is None:
            proposed.append(candidate)
        else:
            proposed[editing] = candidate
        errors, _ = validate_data_streams(proposed, block)
        if errors:
            for error in errors:
                st.error(error)
        else:
            st.session_state[collection_key] = proposed
            editor.update(revision=editor["revision"] + 1, index=None, reference=None)
            st.rerun()
    if editing is not None and st.button(
        "Cancel data stream edit", key=assignment_widget_key(row, "cancel_data_stream")
    ):
        editor.update(revision=editor["revision"] + 1, index=None, reference=None)
        st.rerun()
    if streams:
        st.dataframe(
            pd.DataFrame(streams).rename(
                columns={
                    "label": "Label",
                    "store": "Store",
                    "channel": "Channel",
                }
            ),
            hide_index=True,
            width="stretch",
        )
        selected = st.selectbox(
            "Added data stream",
            range(len(streams)),
            index=None,
            key=assignment_widget_key(
                row, f"selected_data_stream:{editor['revision']}"
            ),
            format_func=lambda index: (
                f"{streams[index]['label']} · {streams[index]['store']} "
                f"/ channel {streams[index]['channel']}"
            ),
        )
        left, right = st.columns(2)
        if left.button("Edit data stream", disabled=selected is None):
            editor.update(
                revision=editor["revision"] + 1,
                index=selected,
                reference=dict(streams[selected]),
            )
            st.rerun()
        if right.button("Remove data stream", disabled=selected is None):
            st.session_state[collection_key] = [
                stream for index, stream in enumerate(streams) if index != selected
            ]
            editor.update(revision=editor["revision"] + 1, index=None, reference=None)
            st.rerun()
    else:
        st.caption("No data streams added.")
    return data_stream_assignments(streams)


def assign_roles(block: Block, row: dict) -> None:
    precision = _value(row, "session_datetime_precision", "second")
    subject, site, session = st.columns([1, 1, 2])
    subject.metric("Subject ID", row["subject_id"])
    site.metric("Site ID", row["site_id"])
    session.metric(
        "Session",
        format_session_datetime(row["session_datetime"], precision),
    )
    st.caption("An experimental signal is required. Every other role is optional.")
    group = _value(row, "assignment_group")
    if group is not None:
        st.caption(
            f"Linked to assignment group {group!r}. Saving updates all group members. "
            "Leave the group to edit only this recording."
        )
        if st.button("Leave assignment group", key=f"leave:{row['row_id']}"):
            st.session_state.assignments = unlink_assignment_group(
                st.session_state.assignments, [row["row_id"]]
            )
            refresh_assignment_widgets()
            st.rerun()
    values = stream_reference(block, row, "experimental_signal", "Experimental signal")
    values.update(
        stream_reference(block, row, "isosbestic_signal", "Isosbestic signal")
    )
    show_isosbestic = values["isosbestic_signal_store"] is not None
    for title, suffix in (
        ("Raw signals", "raw_signal"),
        ("Modulating signals", "modulating_signal"),
    ):
        with st.expander(title, expanded=False):
            for signal in ("experimental", "isosbestic"):
                role = f"{signal}_{suffix}"
                values.update(
                    stream_reference(
                        block,
                        row,
                        role,
                        SIGNAL_ROLES[role],
                        visible=signal == "experimental" or show_isosbestic,
                    )
                )
    with st.expander("Data streams", expanded=False):
        values.update(data_stream_controls(block, row))
    with st.expander("Timebases"):
        values.update(timebase_controls(block, row))
    save_label = "Save group assignments" if group is not None else "Save assignments"
    if st.button(save_label, type="primary", key=f"save:{row['row_id']}"):
        candidate = {**row, **values}
        errors, _ = validate(candidate, block)
        if errors:
            for error in errors:
                st.error(error)
        else:
            try:
                if group is not None:
                    result, definitions, failures = update_assignment_group(
                        st.session_state.assignments,
                        st.session_state.assignment_groups,
                        group,
                        values,
                        st.session_state.blocks,
                    )
                    if failures:
                        st.error("Group not changed. Resolve the member errors below.")
                        show_group_failures(failures)
                        return
                    st.session_state.assignments = result
                    st.session_state.assignment_groups = definitions
                    refresh_assignment_widgets()
                else:
                    st.session_state.assignments = update_assignments(
                        st.session_state.assignments, row["row_id"], values
                    )
                st.session_state.saved_row = row["row_id"]
                st.rerun()
            except ValueError as error:
                st.error(str(error))
    errors, pending = validate(row, block)
    if st.session_state.pop("saved_row", None) == row["row_id"]:
        st.success("Assignments saved.")
    if errors:
        st.info("Draft row: " + " ".join(errors))
    if pending:
        st.caption("Recording checks pending: " + " ".join(pending))
    assignment_group_controls(row, values)


def assignment_table() -> None:
    st.divider()
    st.subheader("Summary")
    table = st.session_state.assignments
    if table.empty:
        st.info("Create a recording row to start your table.")
    else:
        view = st.radio(
            "Summary view",
            SUMMARY_VIEWS,
            horizontal=True,
            key="summary_view",
            label_visibility="collapsed",
        )
        display = summary_frame(table, st.session_state.blocks, view)
        if view == "Status":
            display = display.style.apply(
                lambda row: (
                    [
                        "background-color: "
                        + ("#fef3c7" if row["Status"] == "Draft" else "#dcfce7")
                        + "; color: #111827"
                    ]
                    * len(row)
                ),
                axis=1,
            )
        st.dataframe(
            display,
            hide_index=True,
            width="stretch",
        )
        if view == "Timebases":
            st.caption(
                "One row per timebase reference. Recordings without references "
                "have blank timebase fields."
            )
        elif view == "Data Stream":
            st.caption(
                "One row per labeled data stream. Recordings without data streams "
                "have blank input fields."
            )
        st.caption(
            "Complete means the assignment settings pass the available metadata "
            "checks; waveform values remain unchecked and unchanged."
        )
        st.download_button(
            "Download assignments CSV",
            export_csv(table, st.session_state.blocks),
            file_name="fibo-table-assignments.csv",
            mime="text/csv",
        )
    with st.expander("Restore saved assignments"):
        uploaded = st.file_uploader("Assignments CSV", type="csv", key="restore_csv")
        if st.button("Import assignments", disabled=uploaded is None):
            try:
                restored = read_csv(uploaded.getvalue())
                combined, definitions = merge_grouped_assignments(
                    table, restored, st.session_state.assignment_groups
                )
                st.session_state.assignments = combined
                st.session_state.assignment_groups = definitions
                selected_block = st.session_state.get("selected_block")
                imported_rows = restored[restored["block_path"] == selected_block]
                if not imported_rows.empty:
                    st.session_state.open_recording_row = (
                        selected_block,
                        imported_rows.iloc[-1]["row_id"],
                    )
                refresh_assignment_widgets()
                st.rerun()
            except (ValueError, UnicodeError) as error:
                st.error(str(error))


def main() -> None:
    st.set_page_config(page_title="fibo-table", page_icon="🧪", layout="wide")
    if "blocks" not in st.session_state:
        st.session_state.blocks = {}
    if "assignments" not in st.session_state:
        st.session_state.assignments = empty_table()
    elif "session_datetime_precision" not in st.session_state.assignments.columns:
        table = st.session_state.assignments
        table["session_datetime_precision"] = pd.Series(
            "second", index=table.index, dtype="string"
        )
    if "assignment_group" not in st.session_state.assignments.columns:
        table = st.session_state.assignments
        table["assignment_group"] = pd.Series(pd.NA, index=table.index, dtype="string")
    if "timebase_references" not in st.session_state.assignments.columns:
        table = st.session_state.assignments
        table["timebase_references"] = pd.Series(
            pd.NA, index=table.index, dtype="string"
        )
        if "assignment_groups" in st.session_state:
            st.session_state.assignment_groups = {
                name: assignment_values(values)
                for name, values in st.session_state.assignment_groups.items()
            }
    if "data_streams" not in st.session_state.assignments.columns:
        table = st.session_state.assignments
        table["data_streams"] = pd.Series(pd.NA, index=table.index, dtype="string")
        if "assignment_groups" in st.session_state:
            st.session_state.assignment_groups = {
                name: assignment_values(values)
                for name, values in st.session_state.assignment_groups.items()
            }
    if "assignment_groups" not in st.session_state:
        st.session_state.assignment_groups = group_definitions(
            st.session_state.assignments
        )
    st.title("fibo-table")
    st.write("Turn TDT recordings into a clear table of photometry signal assignments.")
    upload_tanks()
    blocks = st.session_state.blocks
    block = None
    row = None
    if blocks:
        path = st.selectbox("Recording block", sorted(blocks), key="selected_block")
        selected = recording_selection(blocks[path])
        block = show_catalog(blocks[path])
        existing_recordings(block, selected)
        with st.expander("Subject-Site-Session (3S)", expanded=True):
            row = recording_details(block, selected)
    else:
        st.info(
            "Choose a tank directory to discover recording blocks and available stores."
        )
    with st.expander("Streams and Epocs (S&E)", expanded=True):
        if row is not None:
            assign_roles(block, row)
        elif block is None:
            st.info("Choose a tank directory above to discover streams and epocs.")
        elif st.session_state.assignments["block_path"].eq(block.path).any():
            if st.session_state.get(f"recording_mode:{block.path}") == "Remove row":
                st.info(
                    "Choose Edit Existing in 3S to edit this row's streams and epocs."
                )
            else:
                st.info(
                    "Choose a saved Recording row above to assign its streams "
                    "and epocs. "
                    "After adding more rows, the 3S form stays in New until you "
                    "select a row."
                )
        else:
            st.info(
                "Create a row in Subject-Site-Session (3S) to start assigning "
                "streams and epocs."
            )
        assignment_group_deletion_controls()
    batch_controls()
    assignment_table()
