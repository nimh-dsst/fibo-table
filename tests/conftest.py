from dataclasses import replace
from datetime import datetime

import pytest

from fibo_table.assignments import create_row, empty_table
from fibo_table.stores import Block, Store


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
    return create_row(empty_table(), block, "001", "NA", datetime(2026, 5, 1, 9, 30))


@pytest.fixture
def configured_row(table):
    row = table.iloc[0].to_dict()
    row.update(experimental_signal_store="_465A", experimental_signal_channel=3)
    return row
