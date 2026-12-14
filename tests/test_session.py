from datetime import UTC, datetime

import pytest

from fibo_table.session import parse_synapse_datetime, truncate_datetime


@pytest.mark.parametrize(
    "path",
    [
        "Tank/Subject-260616-131252",
        "Tank-260616-131252/Block-001",
        "Outer/Tank-260616-131252/Unstamped/Block-001",
        r"Tank\Subject-260616-131252",
    ],
)
def test_synapse_datetime_from_block_or_nearest_parent(path):
    assert parse_synapse_datetime(path) == datetime(2026, 6, 16, 13, 12, 52)


def test_block_timestamp_takes_precedence_over_tank():
    path = "Tank-260615-090000/Subject-260616-131252"
    assert parse_synapse_datetime(path) == datetime(2026, 6, 16, 13, 12, 52)


@pytest.mark.parametrize(
    "name",
    [
        "Block",
        "Block-260616-13125",
        "Block-260616-131252-extra",
        "Block-260616-131252\n",
        "Block-260230-131252",
        "Block-261316-131252",
        "Block-260616-241252",
        "Block-260616-136052",
        "Block-260616-131260",
        "Block-260229-131252",
    ],
)
def test_missing_or_invalid_suffix_requires_manual_datetime(name):
    assert parse_synapse_datetime(name) is None


def test_invalid_block_suffix_does_not_inherit_another_recording_time():
    assert parse_synapse_datetime("Tank-260615-090000/Block-260230-131252") is None


def test_calendar_validation_and_explicit_century():
    assert parse_synapse_datetime("Block-240229-000000") == datetime(2024, 2, 29)
    assert parse_synapse_datetime("Block-690101-000000") == datetime(2069, 1, 1)


@pytest.mark.parametrize(
    "precision, expected",
    [
        ("second", datetime(2026, 6, 16, 13, 12, 52)),
        ("minute", datetime(2026, 6, 16, 13, 12)),
        ("hour", datetime(2026, 6, 16, 13)),
        ("day", datetime(2026, 6, 16)),
        ("month", datetime(2026, 6, 1)),
        ("year", datetime(2026, 1, 1)),
    ],
)
def test_precision_is_applied_consistently_to_parsing_and_manual_values(
    precision, expected
):
    value = datetime(2026, 6, 16, 13, 12, 52, 987654)
    assert truncate_datetime(value, precision) == expected
    assert parse_synapse_datetime("Block-260616-131252", precision) == expected


def test_precision_truncates_instead_of_rounding_and_preserves_timezone():
    value = datetime(2026, 12, 31, 23, 59, 59, tzinfo=UTC)
    assert truncate_datetime(value, "day") == datetime(2026, 12, 31, tzinfo=UTC)


@pytest.mark.parametrize("precision", [None, "millisecond", "unsupported"])
def test_invalid_precision_is_rejected(precision):
    with pytest.raises(ValueError, match="precision"):
        truncate_datetime(datetime(2026, 1, 1), precision)
    with pytest.raises(ValueError, match="precision"):
        parse_synapse_datetime("Block", precision)
