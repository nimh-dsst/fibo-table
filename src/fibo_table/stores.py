"""Read store listings and optionally enrich them with TDT index headers."""

from __future__ import annotations

import contextlib
import hashlib
import io
import math
import re
import warnings
from dataclasses import dataclass, field, replace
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
    epoc_checked: bool = False
    epoc_read_error: str | None = None
    stream_verified: bool | None = None
    stream_read_error: str | None = None

    @property
    def available(self) -> bool:
        """Keep labeled streams selectable unless SDK metadata contradicts them.

        A stream absent from the uploaded TSQ may live in an unuploaded SEV
        file. Its waveform presence remains unconfirmed rather than disproven.
        Other store types retain the index-presence requirement.
        """
        if self.kind == "streams":
            return self.stream_verified is not False
        return self.recorded is not False

    @property
    def stream_verification_note(self) -> str | None:
        """Describe an inconclusive stream check for UI and validation notes."""
        if self.kind != "streams" or self.stream_verified is False:
            return None
        if self.stream_read_error:
            return self.stream_read_error
        if self.recorded is False:
            return (
                "Not found in the uploaded index. A stream saved only in SEV "
                "files cannot be confirmed from uploaded metadata."
            )
        return None


@dataclass(frozen=True)
class Block:
    path: str
    stores: tuple[Store, ...]
    fingerprint: str
    notices: tuple[str, ...] = ()
    subject_id: str | None = None
    metadata_files: tuple[tuple[str, bytes], ...] = field(default=(), repr=False)

    @property
    def name(self) -> str:
        return PurePosixPath(self.path).name

    @property
    def tank(self) -> str:
        return str(PurePosixPath(self.path).parent)

    def sources(self, kind: str) -> list[Store]:
        return [s for s in self.stores if s.kind == kind and s.available]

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


def _read_metadata(files: dict[str, bytes], **options) -> tdt.StructType:
    files = {
        name: content
        for name, content in files.items()
        if PurePosixPath(name).suffix.casefold() in (".tsq", ".tbk", ".tnt")
    }
    indexes = [name for name in files if name.casefold().endswith(".tsq")]
    if not indexes:
        raise ValueError("Upload this block's .tsq index and optional .Tbk metadata.")
    if len(indexes) != 1:
        raise ValueError("Multiple TDT index files were uploaded for this block.")
    with TemporaryDirectory(prefix="fibo-table-") as directory:
        for name, content in files.items():
            relative = upload_path(name)
            if len(relative.parts) != 1:
                raise ValueError("Metadata filenames must be within one block.")
            path = Path(directory) / relative.name
            suffix = ".Tbk" if path.suffix.lower() == ".tbk" else path.suffix.lower()
            path.with_suffix(suffix).write_bytes(content)
        with warnings.catch_warnings(), contextlib.redirect_stdout(io.StringIO()):
            warnings.simplefilter("ignore")
            return tdt.read_block(directory, verbose=0, **options)


def enrich_headers(
    stores: tuple[Store, ...], files: dict[str, bytes]
) -> tuple[Store, ...]:
    """Read only uploaded TSQ/Tbk metadata; never load waveform data."""
    headers = _read_metadata(files, headers=1, evtype=["streams", "epocs"])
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
                stream_verified=True if header.get("type_str") == "streams" else None,
                stream_read_error=None,
            )
        )
    return tuple(enriched)


def read_epoc(store: Store, files: dict[str, bytes]) -> Store:
    """Read one exact epoc from uploaded index metadata without waveforms.

    Return a new store containing the SDK timestamps and a successful read check.
    Missing indexes, absent epocs, and unreadable timestamps raise an error.
    Empty timestamp arrays and non-finite edges are preserved for validation.
    Read headers so waveform files are unnecessary and event values do not
    trigger the SDK's automatic 3/4-value reinterpretation of event intervals.
    """
    if store.kind != "epocs":
        raise ValueError("Choose an epoc store to check readability.")
    data = _read_metadata(files, headers=1, evtype=["epocs"], store=store.name)
    fields = dict(data.items()) if data is not None else {}
    stores = fields.get("stores")
    for key, raw_epoc in stores.items() if stores is not None else ():
        epoc = dict(raw_epoc.items())
        if str(epoc.get("name", key)) != store.name or epoc.get("type_str") != "epocs":
            continue
        if epoc.get("onset") is None and epoc.get("offset") is None:
            raise ValueError("The epoc was returned without event timestamps.")
        return replace(
            store,
            onsets=tuple(float(t) for t in epoc["onset"])
            if epoc.get("onset") is not None
            else None,
            offsets=tuple(float(t) for t in epoc["offset"])
            if epoc.get("offset") is not None
            else None,
            recorded=True,
            epoc_checked=True,
            epoc_read_error=None,
        )
    raise ValueError(f"The index did not return {store.name!r} as an epoc store.")


def check_stream(store: Store, files: dict[str, bytes]) -> Store:
    """Check a labeled stream's exact SDK type, channels, and sampling rate.

    Use header-only reads of the uploaded index, including other event types
    so an epoc, snip, or scalar cannot be mistaken for a stream. Set
    ``stream_verified`` to true for an SDK stream, false for a known conflicting
    type, or null when the uploaded metadata cannot establish its type. Missing
    metadata and absent index entries remain selectable with pending notes;
    confirming waveform availability requires access to TEV/SEV recordings.
    """
    if store.kind != "streams":
        raise ValueError("Choose a stream store to check its metadata.")
    try:
        data = _read_metadata(
            files, headers=1, evtype=list(STORE_TYPES), store=store.name
        )
        fields = dict(data.items()) if data is not None else {}
        headers = fields.get("stores")
        if headers is None:
            raise ValueError("The TDT index did not contain readable store headers.")
        for key, raw_header in headers.items() if headers is not None else ():
            header = dict(raw_header.items())
            if str(header.get("name", key)) != store.name:
                continue
            kind = header.get("type_str")
            if kind in STORE_TYPES and kind != "streams":
                return replace(
                    store,
                    recorded=True,
                    stream_verified=False,
                    stream_read_error=f"TDT identifies this store as {kind}.",
                )
            if kind != "streams":
                raise ValueError("TDT did not report a recognizable stream type.")
            channels = tuple(sorted({int(c) for c in header.get("chan", []) if c > 0}))
            rate = float(header["fs"]) if "fs" in header else store.rate
            if rate is not None and (not math.isfinite(rate) or rate <= 0):
                rate = None
            return replace(
                store,
                channels=channels or store.channels,
                rate=rate,
                recorded=True,
                stream_verified=True,
                stream_read_error=None,
            )
        return replace(
            store,
            recorded=store.recorded if store.stream_verified is not None else False,
            stream_read_error=(
                "Not found in the uploaded index. A stream saved only in SEV "
                "files cannot be confirmed from uploaded metadata."
            ),
        )
    except Exception as error:
        return replace(
            store,
            stream_read_error=str(error) or type(error).__name__,
        )


def check_streams(block: Block) -> Block:
    """Recheck labeled streams using only their own block's uploaded metadata."""
    files = dict(block.metadata_files)
    return replace(
        block,
        stores=tuple(
            check_stream(store, files) if store.kind == "streams" else store
            for store in block.stores
        ),
    )


def confirm_store_types(block: Block, choices: dict[str, str | None]) -> Block:
    """Confirm unknown types and check each newly declared epoc or stream once.

    Read only the block's retained uploaded metadata. A failed epoc read keeps
    its confirmed type and existing metadata, recording the error beside that
    store. Labeled streams remain selectable while SDK verification is pending,
    but an observed conflicting type excludes them from stream roles. Other
    stores and all recording assignments remain independent.
    """
    stores = []
    for store in block.stores:
        kind = choices.get(store.name)
        if kind is None or store.kind != "unknown":
            stores.append(store)
            continue
        if kind not in STORE_TYPES:
            raise ValueError(f"Unrecognized store type: {kind!r}.")
        store = replace(store, kind=kind)
        if kind == "epocs":
            try:
                store = read_epoc(store, dict(block.metadata_files))
            except Exception as error:
                store = replace(
                    store,
                    epoc_checked=True,
                    epoc_read_error=str(error) or type(error).__name__,
                )
        elif kind == "streams":
            store = check_stream(store, dict(block.metadata_files))
        stores.append(store)
    return replace(block, stores=tuple(stores))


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
        headers = {
            n: c
            for n, c in entries.items()
            if Path(n).suffix.lower() in (".tsq", ".tbk", ".tnt")
        }
        indexes = [n for n in headers if n.lower().endswith(".tsq")]
        if indexes:
            try:
                if len(indexes) != 1:
                    raise ValueError(
                        "Multiple TDT index files were uploaded for this block."
                    )
                stores = enrich_headers(stores, headers)
            except Exception as error:
                # A bad binary index must not hide a successfully parsed listing.
                notices.append(f"Could not confirm TDT headers: {error}")
        blocks.append(
            Block(
                label,
                stores,
                digest.hexdigest(),
                tuple(notices),
                subject_id,
                metadata_files=tuple(sorted(headers.items())),
            )
        )
    if not blocks and not errors:
        errors.append("No StoresListing.txt found. Choose a tank or block directory.")
    return blocks, errors
