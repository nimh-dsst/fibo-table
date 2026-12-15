from dataclasses import replace
from datetime import datetime

import pandas as pd
import pytest

from fibo_table.assignments import create_row, empty_table, update_assignments
from fibo_table.data_streams import data_stream_assignments
from fibo_table.session import format_session_datetime
from fibo_table.summary import SUMMARY_VIEWS, summary_frame
from fibo_table.timebases import reference_assignments


@pytest.fixture
def batch(block, table):
    table = update_assignments(
        table,
        table.iloc[0].row_id,
        {
            "experimental_signal_store": "_465A",
            "experimental_signal_channel": 3,
            "isosbestic_signal_store": "_405A",
            "isosbestic_signal_channel": 1,
            "experimental_raw_signal_store": "Gate",
            "experimental_raw_signal_channel": 1,
            "isosbestic_modulating_signal_store": "_465A",
            "isosbestic_modulating_signal_channel": 1,
            **reference_assignments(
                [
                    {
                        "type": "epoc",
                        "store": "Cam1",
                        "label": "video",
                        "edge": "onset",
                        "event": 1,
                    },
                    {
                        "type": "epoc",
                        "store": "Cam1",
                        "label": "trial",
                        "edge": "onset",
                        "event": 2,
                    },
                    {
                        "type": "stream",
                        "store": "Gate",
                        "channel": 1,
                        "label": "behavior",
                        "edge": "offset",
                        "event": 3,
                        "trim": "high_only",
                    },
                ]
            ),
        },
    )
    table = create_row(
        table, block, "NA", "003", datetime(2026, 6, 16), precision="month"
    )
    missing = replace(block, path="OtherTank/Block-001")
    table = create_row(table, missing, "001", "NA", datetime(2026, 5, 1, 9, 30))
    return table


def test_status_view_keeps_all_recordings_and_source_identity(block, batch):
    batch.loc[batch.index[0], "assignment_group"] = "Shared rig"
    original = batch.copy(deep=True)
    result = summary_frame(batch, {block.path: block})
    assert result.columns.tolist() == ["Status", "Subject", "Site", "Session", "Group"]
    assert result.iloc[0].Group == "Shared rig"
    assert result.iloc[1:].Group.isna().all()
    assert result.Status.tolist() == ["Complete", "Draft", "Draft"]
    assert result.Subject.tolist() == ["001", "NA", "001"]
    assert result.Site.tolist() == ["NA", "003", "NA"]
    assert result.Session.tolist() == [
        "2026-05-01 09:30:00",
        "2026-06",
        "2026-05-01 09:30:00",
    ]
    assert (
        result.index.get_level_values("block_path").tolist()
        == batch.block_path.tolist()
    )
    assert result.index.get_level_values("row_id").tolist() == batch.row_id.tolist()
    pd.testing.assert_frame_equal(batch, original)


@pytest.mark.parametrize(
    ("view", "experimental", "isosbestic"),
    [
        ("Signals", "_465A / channel 3", "_405A / channel 1"),
        ("Raw signals", "Gate / channel 1", None),
        ("Modulating signals", None, "_465A / channel 1"),
    ],
)
def test_signal_views_keep_optional_nulls_and_distinguish_store_and_channel(
    block, batch, view, experimental, isosbestic
):
    original = batch.copy(deep=True)
    result = summary_frame(batch, {block.path: block}, view)
    assert result.columns.tolist() == [
        "Subject",
        "Site",
        "Session",
        "Experimental",
        "Isosbestic",
    ]
    for column, value in (("Experimental", experimental), ("Isosbestic", isosbestic)):
        assert (
            pd.isna(result.iloc[0][column])
            if value is None
            else result.iloc[0][column] == value
        )
        assert result.iloc[1:][column].isna().all()
    pd.testing.assert_frame_equal(batch, original)


def test_timebase_view_keeps_every_reference_and_unassigned_recordings(block, batch):
    result = summary_frame(batch, {block.path: block}, "Timebases")
    assert len(result) == 5
    assert result.iloc[:3].Label.tolist() == ["video", "trial", "behavior"]
    assert result.iloc[:3].Event.tolist() == [1, 2, 3]
    assert result.iloc[:3].Type.tolist() == ["epoc", "epoc", "stream"]
    assert result.iloc[2].Trimming == "high_only"
    assert result.iloc[:2].Channel.isna().all()
    assert result.iloc[2].Channel == 1
    assert result.iloc[3:].Label.isna().all()
    assert (
        result.index.get_level_values("row_id").tolist()
        == [batch.iloc[0].row_id] * 3 + batch.row_id.tolist()[1:]
    )


@pytest.mark.parametrize("view", SUMMARY_VIEWS)
def test_empty_summary_views_are_supported(view):
    assert summary_frame(empty_table(), {}, view).empty


def test_data_stream_view_keeps_every_input_and_unassigned_recordings(
    data_block, table
):
    table = update_assignments(
        table,
        table.iloc[0].row_id,
        data_stream_assignments(
            [
                {"label": "opto", "store": "Inp_", "channel": 3},
                {"label": "force", "store": "Inp_", "channel": 7},
            ]
        ),
    )
    table = create_row(table, data_block, "001", "right", datetime(2026, 5, 1))
    original = table.copy(deep=True)
    result = summary_frame(table, {data_block.path: data_block}, "Data Stream")
    assert result.columns.tolist() == [
        "Subject",
        "Site",
        "Session",
        "Label",
        "Store",
        "Channel",
    ]
    assert result.iloc[:2].Label.tolist() == ["opto", "force"]
    assert result.iloc[:2].Store.tolist() == ["Inp_", "Inp_"]
    assert result.iloc[:2].Channel.tolist() == [3, 7]
    assert pd.isna(result.iloc[2].Label)
    assert result.index.get_level_values("row_id").tolist() == [
        table.iloc[0].row_id
    ] * 2 + [table.iloc[1].row_id]
    pd.testing.assert_frame_equal(table, original)


@pytest.mark.parametrize(
    ("precision", "expected"),
    [
        ("second", "2026-06-16 13:12:52"),
        ("minute", "2026-06-16 13:12"),
        ("hour", "2026-06-16 13"),
        ("day", "2026-06-16"),
        ("month", "2026-06"),
        ("year", "2026"),
    ],
)
def test_session_display_matches_selected_precision(precision, expected):
    assert format_session_datetime("2026-06-16T13:12:52", precision) == expected
