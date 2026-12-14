"""Read store listings and optionally enrich them with TDT index headers."""

from __future__ import annotations

import contextlib
import hashlib
import io
import math
import re
import warnings
from dataclasses import dataclass, replace
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory

import tdt

STORE_TYPES = ("streams", "epocs", "snips", "scalars")


def is_discovery_file(name: str) -> bool:
    """Identify listing/index metadata needed from a complete directory upload."""
    path = PurePosixPath(name.replace("\\", "/"))
    return path.name.casefold() == "storeslisting.txt" or path.suffix.casefold() in (
        ".tsq",
        ".tbk",
        ".tnt",
    )


@dataclass(frozen=True)
class Store:
    name: str
    kind: str = "unknown"
    object_name: str = ""
    channels: tuple[int, ...] = ()
    rate: float | None = None
    onsets: tuple[float, ...] | None = None
    offsets: tuple[float, ...] | None = None
    recorded: bool | None = None


@dataclass(frozen=True)
class Block:
    path: str
    stores: tuple[Store, ...]
    fingerprint: str
    notices: tuple[str, ...] = ()
    subject_id: str | None = None

    @property
    def name(self) -> str:
        return PurePosixPath(self.path).name

    @property
    def tank(self) -> str:
        return str(PurePosixPath(self.path).parent)

    def sources(self, kind: str) -> list[Store]:
        return [s for s in self.stores if s.kind == kind and s.recorded is not False]

    def store(self, name: str) -> Store | None:
        return next((s for s in self.stores if s.name == name), None)


def upload_path(name: str) -> PurePosixPath:
    """Preserve browser-relative identity without accepting filesystem escapes."""
    path = PurePosixPath(name.replace("\\", "/"))
    if (
        not path.parts
        or path.is_absolute()
        or ".." in path.parts
        or ":" in path.parts[0]
        or "\x00" in name
    ):
        raise ValueError(f"Invalid upload path: {name!r}")
    return path


def _kind(value: str) -> str:
    value = value.casefold()
    if re.search(r"\b(epocs?|epochs?|ttl|logic)\b", value):
        return "epocs"
    if re.search(r"\b(snips?|snippets?|spike|strobe store)\b", value):
        return "snips" if "strobe store" not in value else "unknown"
    if re.search(r"\b(scalars?)\b", value):
        return "scalars"
    if re.search(r"\b(streams?|continuous|fiber photometry)\b", value):
        return "streams"
    return "unknown"


def _channels(value: str, *, count: bool = False) -> tuple[int, ...]:
    if not value:
        return ()
    if count:
        if not value.isdecimal() or not 1 <= int(value) <= 4096:
            raise ValueError(f"Invalid channel count: {value!r}")
        return tuple(range(1, int(value) + 1))
    channels: set[int] = set()
    for item in re.split(r"[,;\s]+", value.strip("[]() ")):
        if not item:
            continue
        match = re.fullmatch(r"(\d+)(?:-(\d+))?", item)
        if not match:
            raise ValueError(f"Invalid channel list: {value!r}")
        first = int(match[1])
        last = int(match[2] or first)
        if not 1 <= first <= last <= 65535 or last - first > 4096:
            raise ValueError(f"Invalid channel range: {item!r}")
        channels.update(range(first, last + 1))
    return tuple(sorted(channels))


def _listing_fields(content: bytes) -> list[tuple[str, str]]:
    if content.startswith((b"\xff\xfe", b"\xfe\xff")):
        text = content.decode("utf-16")
    else:
        try:
            text = content.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = content.decode("cp1252")
    if "\x00" in text:
        raise ValueError(
            "StoresListing.txt contains binary data or unsupported encoding."
        )
    fields = []
    for line in text.splitlines():
        match = re.match(r"^\s*([^:=]+?)\s*[:=]\s*(.*?)\s*$", line)
        if match:
            key = re.sub(r"[^a-z0-9]", "", match[1].casefold())
            fields.append((key, match[2].strip()))
    return fields


def parse_subject_id(content: bytes) -> str | None:
    """Read Subject, Subject ID, or Subject Name metadata from a store listing.

    Preserve IDs as text, including leading zeros. Missing/empty values return
    ``None``; conflicting nonempty values raise ``ValueError``.
    """
    subjects = {
        value
        for key, value in _listing_fields(content)
        if key in ("subject", "subjectid", "subjectname") and value
    }
    if len(subjects) > 1:
        raise ValueError(
            "Conflicting subject IDs in StoresListing.txt; enter one manually."
        )
    return next(iter(subjects), None)


def parse_listing(content: bytes) -> tuple[Store, ...]:
    """Parse Synapse's Object ID / Store ID records, preserving exact IDs.

    Object ID remains in scope across multiple Store ID entries. Type and channel
    metadata vary by Synapse version; absent information stays unknown.
    """

    records: list[dict[str, str]] = []
    current: dict[str, str] | None = None
    object_name = ""
    for key, value in _listing_fields(content):
        if key in ("objectid", "objectname", "gizmo"):
            object_name = value
            current = None
        elif key in ("storeid", "storename"):
            if not value or re.search(r"\s", value):
                raise ValueError(f"Invalid Store ID: {value!r}")
            current = {"name": value, "object": object_name}
            records.append(current)
        elif current is not None:
            current[key] = value

    if not records:
        raise ValueError(
            "No 'Store ID : name' entries were found in StoresListing.txt."
        )
    stores: dict[str, Store] = {}
    for record in records:
        kind = _kind(record.get("eventtype", record.get("type", "")))
        if kind == "unknown":
            kind = _kind(record["object"])
        rate = None
        rate_text = record.get("rate", record.get("samplingrate", ""))
        if rate_text:
            match = re.search(r"[\d.]+(?:e[+-]?\d+)?", rate_text, re.I)
            if match:
                rate = float(match[0])
                if not math.isfinite(rate) or rate <= 0:
                    rate = None
        # A rate alone is not a reliable discriminator for snippets or scalars.
        channels = _channels(record.get("channels", record.get("channel", "")))
        for count_key in ("channelcount", "numchannels", "numberofchannels", "nchan"):
            if count_key in record:
                channels = _channels(record[count_key], count=True)
        store = Store(record["name"], kind, record["object"], channels, rate)
        previous = stores.get(store.name)
        if previous is not None and previous != store:
            raise ValueError(f"Conflicting entries for store {store.name!r}.")
        stores[store.name] = store
    return tuple(stores.values())


def enrich_headers(
    stores: tuple[Store, ...], files: dict[str, bytes]
) -> tuple[Store, ...]:
    """Read only uploaded TSQ/Tbk metadata; never load waveform data."""
    with TemporaryDirectory(prefix="fibo-table-") as directory:
        for name, content in files.items():
            path = Path(directory) / name
            suffix = ".Tbk" if path.suffix.lower() == ".tbk" else path.suffix.lower()
            path.with_suffix(suffix).write_bytes(content)
        with warnings.catch_warnings(), contextlib.redirect_stdout(io.StringIO()):
            warnings.simplefilter("ignore")
            headers = tdt.read_block(
                directory, headers=1, evtype=["streams", "epocs"], verbose=0
            )
        # StructType subclasses dict, but its inherited .get / `in` methods do
        # not see attribute-backed fields. Normalize through its .items().
        fields = dict(headers.items()) if headers is not None else {}
        store_headers = fields.get("stores")
        if not store_headers:
            raise ValueError("The TDT index did not contain readable store headers.")
        by_name = {}
        for key, raw_header in store_headers.items():
            header = dict(raw_header.items())
            by_name[str(header.get("name", key))] = header
        enriched = []
        for store in stores:
            header = by_name.get(store.name)
            if header is None:
                enriched.append(replace(store, recorded=False))
                continue
            channels = tuple(sorted({int(c) for c in header.get("chan", []) if c > 0}))
            enriched.append(
                replace(
                    store,
                    kind=header.get("type_str", store.kind),
                    channels=channels or store.channels,
                    rate=float(header["fs"]) if "fs" in header else store.rate,
                    onsets=tuple(float(t) for t in header.get("onset", []))
                    if "onset" in header
                    else None,
                    offsets=tuple(float(t) for t in header.get("offset", []))
                    if "offset" in header
                    else None,
                    recorded=True,
                )
            )
        return tuple(enriched)


def discover_blocks(files: list[tuple[str, bytes]]) -> tuple[list[Block], list[str]]:
    """Group directory uploads by the parent of each StoresListing.txt."""
    grouped: dict[PurePosixPath, dict[str, bytes]] = {}
    errors: list[str] = []
    conflicts: set[PurePosixPath] = set()
    for name, content in files:
        try:
            path = upload_path(name)
        except ValueError as error:
            errors.append(str(error))
            continue
        if not is_discovery_file(name):
            continue
        folder = grouped.setdefault(path.parent, {})
        if path.name in folder and folder[path.name] != content:
            conflicts.add(path.parent)
        folder[path.name] = content
    blocks = []
    for parent, entries in sorted(grouped.items()):
        listings = [n for n in entries if n.casefold() == "storeslisting.txt"]
        if not listings:
            continue
        label = str(parent)
        if parent in conflicts or len(listings) != 1:
            errors.append(
                f"{label}: conflicting files; upload one version of this block."
            )
            continue
        try:
            stores = parse_listing(entries[listings[0]])
        except (ValueError, UnicodeError) as error:
            errors.append(f"{label}: {error}")
            continue
        digest = hashlib.sha256()
        for name, content in sorted(entries.items()):
            digest.update(name.encode())
            digest.update(hashlib.sha256(content).digest())
        notices = []
        subject_id = None
        try:
            subject_id = parse_subject_id(entries[listings[0]])
        except ValueError as error:
            notices.append(str(error))
        indexes = [n for n in entries if n.lower().endswith(".tsq")]
        if indexes:
            try:
                if len(indexes) != 1:
                    raise ValueError(
                        "Multiple TDT index files were uploaded for this block."
                    )
                headers = {
                    n: c
                    for n, c in entries.items()
                    if Path(n).suffix.lower() in (".tsq", ".tbk", ".tnt")
                }
                stores = enrich_headers(stores, headers)
            except Exception as error:
                # A bad binary index must not hide a successfully parsed listing.
                notices.append(f"Could not confirm TDT headers: {error}")
        blocks.append(
            Block(label, stores, digest.hexdigest(), tuple(notices), subject_id)
        )
    if not blocks and not errors:
        errors.append("No StoresListing.txt found. Choose a tank or block directory.")
    return blocks, errors
