from pathlib import Path
from struct import pack

import pytest
import tdt

from fibo_table.stores import (
    Store,
    discover_blocks,
    enrich_headers,
    parse_listing,
    parse_subject_id,
)

LISTING = b"""Object ID : FibPho1 - Fiber Photometry
 Store ID : _465A
   Format : Float-32
    Scale : Unity
     Rate : 1017.25 Hz
 Store ID : _405A
 Channels : 1, 3-4
     Rate : 1017.25 Hz

Object ID : Cam1 - Epoch Event Storage
 Store ID : Cam1
   Format : Long

Object ID : Wave1 - Stream Data Storage
 Store ID : Wav1
 Channel Count : 2
 Rate : 24414.1 Hz

Object ID : RZ - Processor
 Store ID : PC0_
"""


def test_native_listing_preserves_stores_and_missing_metadata():
    stores = {s.name: s for s in parse_listing(LISTING)}
    assert list(stores) == ["_465A", "_405A", "Cam1", "Wav1", "PC0_"]
    assert stores["_465A"].kind == "streams"
    assert stores["_465A"].channels == ()
    assert stores["_405A"].channels == (1, 3, 4)
    assert stores["Cam1"].kind == "epocs"
    assert stores["Wav1"].channels == (1, 2)
    assert stores["PC0_"].kind == "unknown"


def test_data_input_stream_discovery_preserves_source_identity():
    listing = b"""Object ID: Input - Data Input Stream
Store ID: Inp_
Channels: 3, 7
Rate: 1017.25 Hz
Object ID: Sensor
Store ID: Aux_
Event Type: streams
"""
    stores = parse_listing(listing)
    assert stores[0] == Store(
        "Inp_", "streams", "Input - Data Input Stream", (3, 7), 1017.25
    )
    assert stores[1].name == "Aux_" and stores[1].kind == "streams"


@pytest.mark.parametrize("encoding", ["utf-8-sig", "utf-16", "cp1252"])
def test_listing_encodings_and_explicit_type(encoding):
    content = (
        "Subject : Café-001\nObject ID : Café\nStore ID : Gate\nEvent Type : epocs\n"
    )
    assert parse_listing(content.encode(encoding))[0].kind == "epocs"
    assert parse_subject_id(content.encode(encoding)) == "Café-001"


@pytest.mark.parametrize(
    ("field", "subject"),
    [
        ("Subject : 001", "001"),
        ("Subject ID: NA", "NA"),
        ("Subject Name = Mouse A", "Mouse A"),
        ("  sUbJeCt_Id \t:  mouse-007  ", "mouse-007"),
        ("Subject: rig:mouse=001", "rig:mouse=001"),
        ("Subject: 001\nSubject ID: 001", "001"),
        ("Subject:\nSubject Name: 001", "001"),
        ("Subject: \nSubject ID=", None),
    ],
)
def test_subject_metadata_preserves_text_and_tolerates_field_format(field, subject):
    assert parse_subject_id(field.encode() + b"\n" + LISTING) == subject


def test_missing_subject_is_not_inferred_from_store_names_or_other_values():
    listing = b"Object ID: Subject\nStore ID: Subj\nNotes: Subject ID: 001\n"
    assert parse_subject_id(listing) is None
    blocks, errors = discover_blocks([("001/Block/StoresListing.txt", listing)])
    assert not errors
    assert blocks[0].subject_id is None


def test_discovery_keeps_subjects_specific_to_each_block():
    blocks, errors = discover_blocks(
        [
            ("Tank/A/StoresListing.txt", b"Subject: 001\n" + LISTING),
            ("Tank/B/StoresListing.txt", b"Subject Name: NA\n" + LISTING),
        ]
    )
    assert not errors
    assert [block.subject_id for block in blocks] == ["001", "NA"]
    assert all(block.stores == parse_listing(LISTING) for block in blocks)


def test_conflicting_subjects_require_manual_entry_and_keep_stores_available():
    content = b"Subject: 001\nSubject ID: 002\n" + LISTING
    with pytest.raises(ValueError, match="Conflicting subject IDs"):
        parse_subject_id(content)
    blocks, errors = discover_blocks([("Tank/Block/StoresListing.txt", content)])
    assert not errors
    assert blocks[0].subject_id is None
    assert blocks[0].stores == parse_listing(LISTING)
    assert "Conflicting subject IDs" in blocks[0].notices[0]


@pytest.mark.parametrize("content", [b"not a listing", b"Store ID : ", b"x\x00y"])
def test_reject_unreadable_listings(content):
    with pytest.raises(ValueError):
        parse_listing(content)


def test_conflicting_store_ids_do_not_silently_overwrite():
    with pytest.raises(ValueError, match="Conflicting"):
        parse_listing(b"Store ID : Sig1\nType : streams\nStore ID : Sig1\nType : epocs")


def test_directory_identity_partial_failure_and_unsafe_paths():
    blocks, errors = discover_blocks(
        [
            ("TankA/Block1/StoresListing.txt", LISTING),
            ("TankB/Block1/StoresListing.txt", LISTING),
            ("TankA/BadBlock/StoresListing.txt", b"broken"),
            ("../escape/StoresListing.txt", LISTING),
            ("TankA/Block1/ignored.tev", b"ignored"),
        ]
    )
    assert [b.path for b in blocks] == ["TankA/Block1", "TankB/Block1"]
    assert len(errors) == 2
    assert blocks[0].tank == "TankA"


def test_duplicate_uploads_and_conflicts():
    path = "Tank/Block/StoresListing.txt"
    blocks, errors = discover_blocks([(path, LISTING), (path, LISTING)])
    assert len(blocks) == 1 and not errors
    blocks, errors = discover_blocks([(path, LISTING), (path, b"different")])
    assert not blocks and "conflicting" in errors[0]


def test_extra_tank_files_do_not_affect_discovery_or_metadata_fingerprint():
    listing = ("Tank/Block/StoresListing.txt", LISTING)
    original, _ = discover_blocks([listing])
    complete, errors = discover_blocks(
        [
            listing,
            ("Tank/Block/Block.Tdx", b"index cache"),
            ("Tank/Block/Block.tev", b"waveforms"),
            ("Tank/Block/Block.tin", b"Synapse archive"),
            ("Tank/Block/Notes.txt", b"unrelated text"),
        ]
    )
    assert not errors
    assert complete == original


def test_sdk_enrichment_uses_headers_only_and_original_name(monkeypatch):
    def read_block(path, **kwargs):
        assert kwargs == {"headers": 1, "evtype": ["streams", "epocs"], "verbose": 0}
        assert list(Path(path).glob("*.Tbk"))
        return tdt.StructType(
            stores=tdt.StructType(
                x465A=tdt.StructType(name="465A", type_str="streams", chan=[1, 3, 3]),
                Cam1=tdt.StructType(
                    name="Cam1",
                    type_str="epocs",
                    onset=[1.0],
                    offset=[2.0],
                ),
            )
        )

    monkeypatch.setattr(tdt, "read_block", read_block)
    stores = enrich_headers(
        (Store("465A"), Store("Cam1"), Store("Unused")),
        {"Tank_Block.tsq": b"index", "Tank_Block.tbk": b"settings"},
    )
    assert stores[0].channels == (1, 3)
    assert stores[1].onsets == (1.0,)
    assert stores[2].recorded is False


def test_bad_index_keeps_listing_visible():
    blocks, errors = discover_blocks(
        [
            ("Tank/Block/StoresListing.txt", LISTING),
            ("Tank/Block/Block.tsq", b"not a valid index"),
        ]
    )
    assert not errors
    assert blocks[0].stores
    assert "Could not confirm" in blocks[0].notices[0]


def test_real_sdk_reads_synthetic_index_without_waveforms():
    start = 1_700_000_000.0

    def event(kind, name, channel, seconds):
        code = int.from_bytes(name.encode("ascii"), "little")
        return pack(
            "<iiiHHdQif", 10, kind, code, channel, 0, start + seconds, 0, 0, 1017.25
        )

    def marker(code, seconds):
        return pack(
            "<iiiHHdQif", 10, tdt.EVTYPE_MARK, code, 0, 0, start + seconds, 0, 0, 0.0
        )

    index = b"".join(
        [
            bytes(40),
            marker(tdt.EVMARK_STARTBLOCK, 0),
            event(tdt.EVTYPE_STREAM, "465A", 1, 0.1),
            event(tdt.EVTYPE_STREAM, "465A", 3, 0.1),
            event(tdt.EVTYPE_STRON, "Cam1", 0, 2),
            marker(tdt.EVMARK_STOPBLOCK, 10),
        ]
    )
    stores = enrich_headers((Store("465A"), Store("Cam1")), {"Block.tsq": index})
    assert stores[0].kind == "streams"
    assert stores[0].channels == (1, 3)
    assert stores[0].rate == 1017.25
    assert stores[1].kind == "epocs"
    assert stores[1].onsets[0] == pytest.approx(2, abs=0.0001)
    assert stores[1].offsets == (float("inf"),)


def test_real_sdk_reads_paired_epoc_onsets_and_offsets_without_waveforms(
    paired_epoc_index,
):
    stores = enrich_headers((Store("Cam1", "epocs"),), {"Block.tsq": paired_epoc_index})
    assert stores[0].onsets == pytest.approx((2.0, 7.0), abs=0.0001)
    assert stores[0].offsets == pytest.approx((4.0, 9.0), abs=0.0001)
