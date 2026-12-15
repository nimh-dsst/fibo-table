from datetime import datetime

import pandas as pd
import pytest

from fibo_table.assignments import (
    create_row,
    empty_table,
    export_csv,
    read_csv,
    update_assignments,
    validate,
)


@pytest.mark.parametrize(
    "subject,site,session",
    [
        ("", "site", datetime(2026, 1, 1)),
        ("subject", " ", datetime(2026, 1, 1)),
        ("subject", "site", None),
    ],
)
def test_recording_details_are_required(block, subject, site, session):
    with pytest.raises(ValueError, match="Enter subject ID"):
        create_row(empty_table(), block, subject, site, session)


def test_new_recordings_default_to_minute_precision(block):
    table = create_row(
        empty_table(), block, "001", "NA", datetime(2026, 6, 16, 13, 12, 52)
    )
    assert table.iloc[0].session_datetime_precision == "minute"
    assert table.iloc[0].session_datetime == "2026-06-16T13:12:00"
    with pytest.raises(ValueError, match="duplicate recording rows"):
        create_row(table, block, "001", "NA", datetime(2026, 6, 16, 13, 12, 59))


def test_multiple_sites_share_a_block_and_editing_preserves_row_identity(block, table):
    table = create_row(table, block, "001", "site-2", datetime(2026, 5, 1, 9, 30))
    assert table.block_path.tolist() == [block.path, block.path]
    assert table.row_id.nunique() == 2
    row_id = table.iloc[0].row_id
    changed = update_assignments(table, row_id, {"subject_id": "updated"})
    assert changed.iloc[0].row_id == row_id
    assert table.iloc[0].subject_id == "001"
    pd.testing.assert_series_equal(changed.iloc[1], table.iloc[1])


def test_exact_recording_duplicate_is_rejected_after_precision_truncation(block, table):
    with pytest.raises(ValueError, match="duplicate recording rows"):
        create_row(
            table,
            block,
            " 001 ",
            " NA ",
            datetime(2026, 5, 1, 9, 30, 59),
            precision="minute",
        )


def test_edit_cannot_duplicate_another_site_and_preserves_original_table(block, table):
    table = create_row(table, block, "001", "site-2", datetime(2026, 5, 1, 9, 30))
    original = table.copy()
    with pytest.raises(ValueError, match="duplicate recording rows"):
        update_assignments(table, table.iloc[1].row_id, {"site_id": "NA"})
    pd.testing.assert_frame_equal(table, original)


def test_experimental_signal_required_but_other_roles_optional(
    block, table, configured_row
):
    assert (
        "Choose an experimental signal." in validate(table.iloc[0].to_dict(), block)[0]
    )
    assert validate(configured_row, block) == ([], [])


@pytest.mark.parametrize("store,channel", [("Cam1", 1), ("absent", 1), ("_465A", 2)])
def test_sources_and_channels_checked_against_block(
    block, configured_row, store, channel
):
    configured_row.update(
        experimental_signal_store=store, experimental_signal_channel=channel
    )
    assert validate(configured_row, block)[0]


def test_timebases_are_independent_and_labels_must_differ(block, configured_row):
    configured_row.update(
        timebase_epoc_store="Cam1",
        timebase_epoc_label="video",
        timebase_epoc_edge="offset",
        timebase_epoc_event=1,
        timebase_stream_store="Gate",
        timebase_stream_channel=1,
        timebase_stream_label="behavior",
        timebase_stream_edge="onset",
        timebase_stream_event=3,
        timebase_stream_trim="high_only",
    )
    errors, pending = validate(configured_row, block)
    assert not errors
    assert any("waveform data" in message for message in pending)
    configured_row["timebase_stream_label"] = " VIDEO "
    assert "different timebase labels" in " ".join(validate(configured_row, block)[0])


def test_missing_edge_and_invalid_epoc_offset_are_reported(block, configured_row):
    configured_row.update(
        timebase_epoc_store="Cam1",
        timebase_epoc_label="video",
        timebase_epoc_event=2,
        timebase_epoc_edge=pd.NA,
    )
    assert "choose onset or offset" in " ".join(validate(configured_row, block)[0])
    configured_row["timebase_epoc_edge"] = "offset"
    assert "no usable offset" in " ".join(validate(configured_row, block)[0])
    configured_row["timebase_epoc_event"] = 3
    configured_row["timebase_epoc_edge"] = "onset"
    assert "no usable onset" in " ".join(validate(configured_row, block)[0])


def test_csv_roundtrip_preserves_ids_nulls_settings_and_drafts(
    block, table, configured_row
):
    table = update_assignments(table, configured_row["row_id"], configured_row)
    content = export_csv(table, {block.path: block})
    restored = read_csv(content)
    pd.testing.assert_frame_equal(restored, table)
    assert restored.iloc[0].subject_id == "001"
    assert restored.iloc[0].site_id == "NA"
    assert pd.isna(restored.iloc[0].timebase_epoc_store)
    assert "configured" in content.decode()
    draft = create_row(empty_table(), block, "NA", "001", datetime(2026, 1, 1))
    assert "draft" in export_csv(draft, {block.path: block}).decode()


def test_restoring_duplicate_row_ids_is_rejected(block, table):
    duplicated = pd.concat([table, table], ignore_index=True)
    with pytest.raises(ValueError, match="duplicate"):
        read_csv(export_csv(duplicated, {block.path: block}))


def test_multisite_csv_roundtrip_and_duplicate_recording_rejection(block, table):
    table = create_row(table, block, "001", "site-2", datetime(2026, 5, 1, 9, 30))
    table = update_assignments(
        table,
        table.iloc[1].row_id,
        {"experimental_signal_store": "_405A", "experimental_signal_channel": 1},
    )
    pd.testing.assert_frame_equal(
        read_csv(export_csv(table, {block.path: block})), table
    )
    table.loc[1, "site_id"] = "NA"
    # Alternate ISO formatting cannot bypass identity checks on import.
    table.loc[1, "session_datetime"] = "2026-05-01 09:30"
    with pytest.raises(ValueError, match="duplicate recording rows"):
        read_csv(table.to_csv(index=False).encode())


@pytest.mark.parametrize(
    "precision", ["second", "minute", "hour", "day", "month", "year"]
)
def test_session_precision_survives_csv_roundtrip(block, precision):
    table = create_row(
        empty_table(),
        block,
        "001",
        "NA",
        datetime(2026, 6, 16, 13, 12, 52),
        precision=precision,
    )
    restored = read_csv(export_csv(table, {block.path: block}))
    pd.testing.assert_frame_equal(restored, table)
    assert restored.iloc[0].session_datetime_precision == precision


def test_changing_precision_updates_saved_datetime_without_changing_row_id(table):
    row_id = table.iloc[0].row_id
    updated = update_assignments(
        table,
        row_id,
        {
            "session_datetime": "2026-06-16T13:12:52",
            "session_datetime_precision": "hour",
        },
    )
    assert updated.iloc[0].session_datetime == "2026-06-16T13:00:00"
    assert updated.iloc[0].row_id == row_id


def test_legacy_csv_defaults_to_full_precision(table):
    legacy = (
        table.drop(columns="session_datetime_precision").to_csv(index=False).encode()
    )
    restored = read_csv(legacy)
    pd.testing.assert_frame_equal(restored, table)


@pytest.mark.parametrize("precision", ["invalid", "minute"])
def test_inconsistent_csv_datetime_precision_is_rejected(block, precision):
    table = create_row(
        empty_table(),
        block,
        "001",
        "NA",
        datetime(2026, 6, 16, 13, 12, 52),
        precision="second",
    )
    table.loc[0, "session_datetime_precision"] = precision
    with pytest.raises(ValueError, match="precision"):
        read_csv(table.to_csv(index=False).encode())
