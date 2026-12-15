from dataclasses import replace
from pathlib import Path

import pytest
import tdt

from fibo_table.assignments import update_assignments, validate
from fibo_table.data_streams import data_stream_assignments
from fibo_table.groups import create_assignment_group
from fibo_table.stores import (
    STORE_TYPES,
    Block,
    Store,
    check_stream,
    check_streams,
    confirm_store_types,
    discover_blocks,
)
from fibo_table.timebases import reference_assignments


def test_stream_check_uses_exact_store_all_types_and_no_waveforms(monkeypatch):
    def read_block(path, **options):
        assert options == {
            "headers": 1,
            "evtype": list(STORE_TYPES),
            "store": "_Sig",
            "verbose": 0,
        }
        assert [p.name for p in Path(path).iterdir()] == ["Block.tsq"]
        return tdt.StructType(
            stores=tdt.StructType(
                x_Sig=tdt.StructType(
                    name="_Sig", type_str="streams", chan=[7, 3, 7], fs=1017.25
                )
            )
        )

    monkeypatch.setattr(tdt, "read_block", read_block)
    store = check_stream(
        Store("_Sig", "streams", recorded=False),
        {"Block.tsq": b"index", "Block.sev": object()},
    )
    assert store.name == "_Sig" and store.stream_verified is True
    assert store.channels == (3, 7) and store.rate == 1017.25
    assert store.recorded is True and store.available
    assert store.stream_read_error is None


def test_real_sdk_verifies_stream_channels_and_conflicting_epoc(stream_index):
    files = {"Block.tsq": stream_index}
    stream = check_stream(Store("Wav1", "streams", recorded=False), files)
    assert stream.stream_verified is True and stream.available
    assert stream.channels == (3, 7) and stream.rate == 1017.25
    conflict = check_stream(Store("Cam1", "streams"), files)
    assert conflict.stream_verified is False and not conflict.available
    assert "epocs" in conflict.stream_read_error


@pytest.mark.parametrize("kind", ["unknown", "streams"])
def test_index_absence_does_not_hide_labeled_streams(kind, stream_index):
    blocks, errors = discover_blocks(
        [
            ("Tank/Block/StoresListing.txt", f"Store ID: Aux_\nType: {kind}".encode()),
            ("Tank/Block/Block.tsq", stream_index),
        ]
    )
    assert not errors
    block = blocks[0]
    assert block.store("Aux_").recorded is False
    if kind == "unknown":
        assert not block.sources("streams")
        block = confirm_store_types(block, {"Aux_": "streams"})
    assert [s.name for s in block.sources("streams")] == ["Aux_"]
    assert "SEV" in block.store("Aux_").stream_verification_note


def test_confirm_stream_clears_false_unavailability_and_reads_once(stream_index):
    block = Block(
        "Tank/Block",
        (Store("Wav1", recorded=False),),
        "v1",
        metadata_files=(("Block.tsq", stream_index),),
    )
    confirmed = confirm_store_types(block, {"Wav1": "streams"})
    assert confirmed.store("Wav1").stream_verified is True
    assert confirmed.sources("streams")[0].channels == (3, 7)
    assert confirm_store_types(confirmed, {"Wav1": "streams"}) == confirmed


@pytest.mark.parametrize("case", ["missing", "corrupt", "absent"])
def test_inconclusive_checks_preserve_labeled_stream_and_manual_metadata(
    monkeypatch, case
):
    def read_block(*args, **kwargs):
        if case == "corrupt":
            raise OSError("Unreadable index")
        return tdt.StructType(stores=tdt.StructType())

    monkeypatch.setattr(tdt, "read_block", read_block)
    original = Store("Aux_", "streams", channels=(9,), rate=100, recorded=False)
    files = {} if case == "missing" else {"Block.tsq": b"index"}
    checked = check_stream(original, files)
    assert checked.stream_verified is None and checked.available
    assert checked.stream_verification_note
    assert checked.channels == (9,) and checked.rate == 100


def test_failed_recheck_retains_a_known_type_conflict(monkeypatch):
    store = Store("Cam1", "streams", recorded=True, stream_verified=False)
    checked = check_stream(store, {})
    assert checked.stream_verified is False and not checked.available


def test_check_all_streams_is_scoped_to_own_block_and_preserves_epocs(
    stream_index, block
):
    block = replace(
        block,
        stores=(Store("Wav1", "streams"), block.store("Cam1")),
        metadata_files=(("Block.tsq", stream_index),),
    )
    checked = check_streams(block)
    assert checked.store("Wav1").stream_verified is True
    assert checked.store("Cam1") == block.store("Cam1")
    other = replace(block, path="Other/Block", metadata_files=())
    assert check_streams(other).store("Wav1").stream_verified is None
    assert block.store("Wav1").stream_verified is None


def test_pending_streams_and_conflicts_agree_across_roles_and_groups(block, table):
    stream = Store("Aux_", "streams", channels=(7,), recorded=False)
    block = replace(block, stores=(*block.stores, stream))
    values = {
        "experimental_signal_store": "Aux_",
        "experimental_signal_channel": 7,
        **data_stream_assignments([{"label": "opto", "store": "Aux_", "channel": 7}]),
        **reference_assignments(
            [
                {
                    "type": "stream",
                    "store": "Aux_",
                    "channel": 7,
                    "label": "video",
                    "event": 1,
                    "edge": "onset",
                    "trim": "align_only",
                },
            ]
        ),
    }
    table = update_assignments(table, table.iloc[0].row_id, values)
    errors, pending = validate(table.iloc[0].to_dict(), block)
    assert not errors
    assert sum("Not found in the uploaded index" in note for note in pending) == 3
    grouped, groups = create_assignment_group(
        table, {}, "Pending", table.iloc[0].row_id, {block.path: block}
    )
    assert grouped.iloc[0].assignment_group == "Pending" and "Pending" in groups
    conflict = replace(
        block, stores=(*block.stores[:-1], replace(stream, stream_verified=False))
    )
    errors, _ = validate(table.iloc[0].to_dict(), conflict)
    assert sum("not an available streams store" in error for error in errors) == 3
