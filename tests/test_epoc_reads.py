from dataclasses import replace
from pathlib import Path

import pytest
import tdt

from fibo_table.stores import (
    Block,
    Store,
    confirm_store_types,
    discover_blocks,
    read_epoc,
)


def test_targeted_read_uses_exact_name_and_epocs_only(monkeypatch):
    def read_block(path, **options):
        assert options == {
            "headers": 1,
            "evtype": ["epocs"],
            "store": "_Cam",
            "verbose": 0,
        }
        assert sorted(p.name for p in Path(path).iterdir()) == [
            "Block.Tbk",
            "Block.tsq",
        ]
        return tdt.StructType(
            stores=tdt.StructType(
                x_Cam=tdt.StructType(
                    name="_Cam",
                    type_str="epocs",
                    onset=[2.0, 7.0],
                    offset=[4.0, float("inf")],
                )
            )
        )

    monkeypatch.setattr(tdt, "read_block", read_block)
    original = Store("_Cam", "epocs", object_name="Processor")
    loaded = read_epoc(
        original,
        {
            "Block.TSQ": b"index",
            "Block.tbk": b"settings",
            "Block.tev": object(),
            "notes.txt": object(),
        },
    )
    assert loaded.name == "_Cam" and loaded.object_name == "Processor"
    assert loaded.onsets == (2.0, 7.0)
    assert loaded.offsets == (4.0, float("inf"))
    assert loaded.epoc_checked and loaded.epoc_read_error is None
    assert loaded.recorded is True
    assert original.onsets is None and not original.epoc_checked


@pytest.mark.parametrize("name", ["Cam1", "_TTL", "cam_"])
def test_real_sdk_reads_confirmed_epoc_without_waveforms(paired_epoc_index, name):
    index = paired_epoc_index.replace(b"Cam1", name.encode())
    loaded = read_epoc(Store(name, "epocs"), {"Block.tsq": index})
    assert loaded.name == name
    assert loaded.onsets == pytest.approx((2.0, 7.0), abs=0.0001)
    assert loaded.offsets == pytest.approx((4.0, 9.0), abs=0.0001)
    assert loaded.epoc_checked and loaded.recorded


@pytest.mark.parametrize(
    ("files", "message"),
    [
        ({"Block.tbk": b"settings"}, "Upload this block's .tsq"),
        ({"A.tsq": b"index", "B.tsq": b"index"}, "Multiple TDT index"),
        ({"../Block.tsq": b"index"}, "Invalid upload path"),
    ],
)
def test_missing_ambiguous_or_unsafe_metadata_is_rejected_before_sdk(
    monkeypatch, files, message
):
    def unexpected_read(*args, **kwargs):
        pytest.fail("The SDK must not read incomplete or unsafe metadata.")

    monkeypatch.setattr(tdt, "read_block", unexpected_read)
    with pytest.raises(ValueError, match=message):
        read_epoc(Store("Cam1", "epocs"), files)


@pytest.mark.parametrize(
    "data",
    [
        None,
        tdt.StructType(stores=tdt.StructType()),
        tdt.StructType(
            stores=tdt.StructType(
                cam1=tdt.StructType(type_str="epocs", onset=[1.0], offset=[2.0])
            )
        ),
        tdt.StructType(
            stores=tdt.StructType(
                Cam1=tdt.StructType(type_str="streams", data=[0.0, 1.0])
            )
        ),
    ],
)
def test_no_epoc_or_wrong_type_or_case_is_not_substituted(monkeypatch, data):
    monkeypatch.setattr(tdt, "read_block", lambda *args, **kwargs: data)
    with pytest.raises(ValueError, match="did not return 'Cam1' as an epoc"):
        read_epoc(Store("Cam1", "epocs"), {"Block.tsq": b"index"})


def test_empty_events_are_readable_and_missing_edges_are_not_invented(monkeypatch):
    result = tdt.StructType(type_str="epocs", onset=[], offset=[])
    monkeypatch.setattr(
        tdt,
        "read_block",
        lambda *args, **kwargs: tdt.StructType(stores=tdt.StructType(Cam1=result)),
    )
    loaded = read_epoc(Store("Cam1", "epocs"), {"Block.tsq": b"index"})
    assert loaded.onsets == loaded.offsets == ()
    assert loaded.epoc_checked and loaded.epoc_read_error is None
    result = tdt.StructType(type_str="epocs", offset=[float("inf"), 9.0])
    loaded = read_epoc(Store("Cam1", "epocs"), {"Block.tsq": b"index"})
    assert loaded.onsets is None and loaded.offsets == (float("inf"), 9.0)
    result = tdt.StructType(type_str="epocs")
    with pytest.raises(ValueError, match="without event timestamps"):
        read_epoc(Store("Cam1", "epocs"), {"Block.tsq": b"index"})


def test_confirmation_isolates_failures_preserves_metadata_and_checks_once(
    monkeypatch,
):
    calls = []

    def read_block(path, **options):
        name = options["store"]
        calls.append(name)
        if name == "Fail":
            raise OSError("Unreadable index")
        return tdt.StructType(
            stores=tdt.StructType(
                Good=tdt.StructType(type_str="epocs", onset=[2.0], offset=[3.0])
            )
        )

    monkeypatch.setattr(tdt, "read_block", read_block)
    known = Store("Sig1", "streams", channels=(3,))
    failed = Store("Fail", onsets=(1.0,), offsets=(1.5,))
    block = Block(
        "Tank/Block",
        (known, Store("Good"), failed, Store("Aux_"), Store("Wait")),
        "version",
        metadata_files=(("Block.tsq", b"index"),),
    )
    choices = {"Good": "epocs", "Fail": "epocs", "Aux_": "streams"}
    confirmed = confirm_store_types(block, choices)
    assert confirmed.path == block.path and confirmed.fingerprint == block.fingerprint
    assert confirmed.metadata_files == block.metadata_files
    assert confirmed.store("Sig1") == known
    assert confirmed.store("Good").onsets == (2.0,)
    assert confirmed.store("Fail") == replace(
        failed, kind="epocs", epoc_checked=True, epoc_read_error="Unreadable index"
    )
    assert confirmed.store("Aux_").kind == "streams"
    assert confirmed.store("Wait").kind == "unknown"
    assert confirm_store_types(confirmed, choices) == confirmed
    assert calls == ["Good", "Fail", "Aux_"]
    assert block.store("Good").kind == "unknown"


def test_discovery_retains_only_own_metadata_and_resets_checks_on_revision(
    paired_epoc_index,
):
    files = [
        ("Tank/A/StoresListing.txt", b"Store ID: Cam1"),
        ("Tank/A/Block.TSQ", paired_epoc_index),
        ("Tank/A/Block.tev", b"waveforms"),
        ("Tank/B/StoresListing.txt", b"Store ID: Cam1"),
    ]
    blocks, errors = discover_blocks(files)
    assert not errors
    assert blocks[0].metadata_files == (("Block.TSQ", paired_epoc_index),)
    assert blocks[1].metadata_files == ()
    unknown = replace(blocks[0], stores=(Store("Cam1"),))
    confirmed = confirm_store_types(unknown, {"Cam1": "epocs"})
    assert confirmed.store("Cam1").epoc_checked
    revised, errors = discover_blocks([*files, ("Tank/A/Block.tnt", b"changed")])
    assert not errors
    assert revised[0].fingerprint != confirmed.fingerprint
    assert not revised[0].store("Cam1").epoc_checked
    assert not revised[1].store("Cam1").epoc_checked
