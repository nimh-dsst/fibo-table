from dataclasses import replace

import pandas as pd
import pytest

from fibo_table.epocs import epoc_event_frame
from fibo_table.stores import Store


def test_epoc_events_preserve_one_based_numbers_and_block_times(block):
    store = block.store("Cam1")
    events = epoc_event_frame(store)
    assert events.Event.tolist() == [1, 2]
    assert events["Onset (s)"].tolist() == [2.0, 7.0]
    assert events.loc[0, "Offset (s)"] == 4.0
    assert pd.isna(events.loc[1, "Offset (s)"])
    assert events["Offset status"].tolist() == ["Available", "Open-ended"]
    assert store.offsets == (4.0, float("inf"))


def test_missing_and_nonfinite_edges_remain_unusable_and_events_are_retained():
    store = Store(
        "Gate",
        "epocs",
        onsets=(2.0, float("nan"), 7.0),
        offsets=(4.0, float("-inf")),
    )
    events = epoc_event_frame(store)
    assert events.Event.tolist() == [1, 2, 3]
    assert events.loc[1, "Onset status"] == "Non-finite"
    assert events.loc[1, "Offset status"] == "Non-finite"
    assert events.loc[2, "Offset status"] == "Not available"
    assert pd.isna(events.loc[1, "Onset (s)"])
    assert events.loc[1:, "Offset (s)"].isna().all()
    # Offset-only metadata is retained without fabricating onsets.
    events = epoc_event_frame(replace(store, onsets=None, offsets=(4.0, 9.0)))
    assert events["Onset (s)"].isna().all()
    assert events["Onset status"].eq("Not available").all()
    assert events["Offset (s)"].tolist() == [4.0, 9.0]


@pytest.mark.parametrize("timestamps", [None, ()])
def test_unavailable_or_empty_timestamps_produce_no_invented_events(timestamps):
    assert epoc_event_frame(
        Store("Cam1", "epocs", onsets=timestamps, offsets=timestamps)
    ).empty


def test_non_epoc_source_is_not_interpreted_as_events():
    with pytest.raises(ValueError, match="Choose an epoc store"):
        epoc_event_frame(Store("Gate", "streams"))
