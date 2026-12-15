from dataclasses import replace
from datetime import datetime
from struct import pack

import pytest
import tdt

from fibo_table.assignments import create_row, empty_table
from fibo_table.stores import Block, Store


@pytest.fixture
def paired_epoc_index():
    """A TSQ with two epoc onset/offset pairs and no waveform dependencies."""
    start = 1_700_000_000.0

    def event(kind, name, seconds, buddy="\x00\x00\x00\x00"):
        return pack(
            "<iiiIddif",
            10,
            kind,
            int.from_bytes(name.encode(), "little"),
            int.from_bytes(buddy.encode(), "little"),
            start + seconds,
            1.0,
            0,
            0.0,
        )

    def marker(code, seconds):
        return pack(
            "<iiiIddif", 10, tdt.EVTYPE_MARK, code, 0, start + seconds, 0.0, 0, 0.0
        )

    return b"".join(
        [
            bytes(40),
            marker(tdt.EVMARK_STARTBLOCK, 0),
            event(tdt.EVTYPE_STRON, "Cam1", 2),
            event(tdt.EVTYPE_STROFF, "Cam0", 4, "Cam1"),
            event(tdt.EVTYPE_STRON, "Cam1", 7),
            event(tdt.EVTYPE_STROFF, "Cam0", 9, "Cam1"),
            marker(tdt.EVMARK_STOPBLOCK, 10),
        ]
    )


@pytest.fixture
def stream_index():
    """A TSQ with a multichannel stream and an epoc, without any waveforms."""
    start = 1_700_000_000.0

    def event(kind, name, channel, seconds):
        return pack(
            "<iiiHHdQif",
            10,
            kind,
            int.from_bytes(name.encode(), "little"),
            channel,
            0,
            start + seconds,
            0,
            0,
            1017.25,
        )

    def marker(code, seconds):
        return pack(
            "<iiiHHdQif", 10, tdt.EVTYPE_MARK, code, 0, 0, start + seconds, 0, 0, 0.0
        )

    return b"".join(
        [
            bytes(40),
            marker(tdt.EVMARK_STARTBLOCK, 0),
            event(tdt.EVTYPE_STREAM, "Wav1", 3, 0.1),
            event(tdt.EVTYPE_STREAM, "Wav1", 7, 0.1),
            event(tdt.EVTYPE_STRON, "Cam1", 0, 2),
            marker(tdt.EVMARK_STOPBLOCK, 10),
        ]
    )


@pytest.fixture
def block():
    return Block(
        "Tank/Block-001",
        (
            Store("_465A", "streams", channels=(1, 3)),
            Store("_405A", "streams", channels=(1,)),
            Store("Gate", "streams", channels=(1,)),
            Store("Cam1", "epocs", onsets=(2.0, 7.0), offsets=(4.0, float("inf"))),
        ),
        "fixture",
    )


@pytest.fixture
def data_block(block):
    return replace(
        block,
        stores=(
            *block.stores,
            Store("Inp_", "streams", channels=(3, 7)),
            Store("Aux_", "streams"),
        ),
        fingerprint="data-fixture",
    )


@pytest.fixture
def table(block):
    return create_row(
        empty_table(),
        block,
        "001",
        "NA",
        datetime(2026, 5, 1, 9, 30),
        precision="second",
    )


@pytest.fixture
def configured_row(table):
    row = table.iloc[0].to_dict()
    row.update(experimental_signal_store="_465A", experimental_signal_channel=3)
    return row
