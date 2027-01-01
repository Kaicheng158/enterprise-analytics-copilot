"""Short-lived column blocks for replaying a prepared, single-sheet sale.

This is an optional acceleration inside a private upload directory. The signed
branch, committed report, source digest and original lease remain authoritative.
There is no endpoint for reading, constructing or addressing these blocks.
"""

from hashlib import sha256
import json
import lzma
import os
import stat
from struct import Struct
import time

from .reader import MAX_ROWS, Stop, check

NAME = "scope-v1.xzblocks"
_PARTIAL = NAME + ".partial"
MAX_BYTES = 8 * 1024**2
MIN_SOURCE_BYTES = 512 * 1024
_ROWS = 8192
_PLAIN = 4 * 1024**2
_TOTAL = 256 * 1024**2
_LENGTH = Struct(">I")


def _fingerprint(path, owner, digest, until, source, excluded, payload):
    # One immutable upload only, including the exact authorization generation,
    # sheet and cleaning basis. No client-provided selectors are trusted here.
    identity = [NAME, path.parent.name, path.name, owner, digest, until, source, excluded]
    key = sha256(json.dumps(identity, sort_keys=True).encode())
    key.update(payload)
    return key.hexdigest()


class Recorder:
    """Tee only rows actually consumed by the engine. A review publishes nothing."""

    def __init__(self, target, path, meta, selected, initial):
        self.target = target
        self.path = path
        self.meta = meta
        self.initial = initial
        self.enabled = (len(selected) == 1 and self.initial.st_size >= MIN_SOURCE_BYTES
                        and bool(meta.get("owner")) and meta.get("until", 0) > time.time())
        self.blocks = bytearray()
        self.batch = []
        self.count = self.size = self.chars = 0
        self.fields = None

    def add(self, index, encoding, checked, stats):
        self.target.add(index, encoding, self._capture(checked) if self.enabled else checked, stats)

    def _capture(self, checked):
        from .engine import schema, table_family

        for n, row, formulas in checked:
            if not self.enabled:
                # The quality pass owns this iterator. Delegation would close it
                # if an early review stops tentative aggregation mid-sheet.
                yield n, row, formulas
                continue
            if self.fields is None:
                if sum(bool(x) for x in row) >= 2:
                    self.fields, _ = schema(row)
                    self.enabled = (table_family(self.fields) in ("lines", "amount", "list")
                                    and len(self.fields) <= 16)
                    self.positions = sorted(self.fields.values())
                    self.header = [v if i in self.positions else "" for i, v in enumerate(row)]
                    self.previous = n
            else:
                # Trimmed strings retain the original numeric and ID precision.
                # Dates in amount columns have already failed the quality pass.
                values = [row[i] for i in self.positions]
                self.batch.append([n - self.previous, sorted(formulas), *values])
                self.previous = n
                self.count += 1
                self.chars += sum(map(len, values))
                if len(self.batch) >= _ROWS or self.chars >= 400_000:
                    self._flush()
            yield n, row, formulas

    def _flush(self):
        if not self.batch:
            return
        body = json.dumps([self.header, list(zip(*self.batch))], ensure_ascii=False,
                          separators=(",", ":")).encode()
        self.chars = 0
        self.batch.clear()
        self.size += len(body)
        self.enabled = len(body) <= _PLAIN and self.size <= _TOTAL
        if self.enabled:
            try:
                block = lzma.compress(body, preset=0)
                self.enabled = len(self.blocks) + _LENGTH.size + len(block) <= MAX_BYTES
                if self.enabled:
                    self.blocks.extend(_LENGTH.pack(len(block)))
                    self.blocks.extend(block)
            except lzma.LZMAError:
                self.enabled = False
        if not self.enabled:
            self.blocks.clear()

    def publish(self, report):
        """Called only after the whole input and all clean-up choices are verified."""
        if not self.enabled or self.count != report["rows"] or len(report["sources"]) != 1:
            return
        source, = report["sources"]
        if source["fields"] != self.fields:
            return
        self._flush()
        if not self.enabled or not self.blocks or time.time() >= self.meta["until"]:
            return
        before, after = self.initial, self.path.stat()
        check(os.path.samestat(before, after) and before.st_ctime_ns == after.st_ctime_ns, "changed")
        # Leave headroom for the metadata field under the worker's existing
        # 8 MiB report bound. Optional acceleration cannot crowd out a result.
        if len(json.dumps(report, ensure_ascii=False).encode()) + 256 > 8 * 1024**2:
            return
        fingerprint = _fingerprint(self.path, self.meta["owner"], self.meta["digest"], self.meta["until"],
                                   source, report["preparation"]["excluded"], self.blocks)
        folder = self.path.parent
        # A killed writer can leave at most one partial per private upload.
        # Never reuse it, follow it, or overwrite it on a subsequent retry.
        partial = folder / _PARTIAL
        try:
            if json.loads((folder / "meta").read_bytes()) != self.meta:
                return  # The upload may have been deleted during the scan.
            fd = os.open(partial, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            try:
                with os.fdopen(fd, "wb") as tmp:
                    tmp.write(self.blocks)
                if time.time() >= self.meta["until"]:
                    return
                os.replace(partial, folder / NAME)
            finally:
                partial.unlink(missing_ok=True)
        except (OSError, ValueError):
            return  # The original file can still be replayed.
        report["replay_digest"] = fingerprint


def lookup(path, digest, until, preparation):
    """Read bounded bytes once and check them before decoding. Misses replay the file."""
    expected = preparation.get("replay_digest")
    owner = preparation.get("replay_owner")
    if not (expected and owner and len(preparation["sources"]) == 1 and until > time.time()):
        return None
    source, = preparation["sources"]
    try:
        fd = os.open(path.parent / NAME, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as stream:
            info = os.fstat(fd)
            if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_uid != os.getuid()
                    or info.st_mode & 0o077 or not 0 < info.st_size <= MAX_BYTES):
                return None
            blob = stream.read(MAX_BYTES + 1)
    except OSError:
        return None
    if len(blob) != info.st_size or expected != _fingerprint(
            path, owner, digest, until, source, preparation["excluded"], blob):
        return None
    return _rows(blob, source)


def _rows(blob, source):
    fields = sorted(source["fields"].values())
    pos = size = count = 0
    number = source["header"]
    while pos < len(blob):
        length, = _LENGTH.unpack_from(blob, pos)
        pos += _LENGTH.size
        decoder = lzma.LZMADecompressor(memlimit=4 * 1024**2)
        data = decoder.decompress(blob[pos:pos + length], max_length=_PLAIN + 1)
        pos += length
        size += len(data)
        check(decoder.eof and not decoder.unused_data and len(data) <= _PLAIN and size <= _TOTAL, "changed")
        header, columns = json.loads(data)
        if not count:
            yield number, header, set()
        check(len(columns) == len(fields) + 2 and len(columns[0]) <= _ROWS, "changed")
        dense = len(header) == len(fields)
        for delta, cached, *values in zip(*columns, strict=True):
            number += delta
            count += 1
            check(delta > 0 and count <= MAX_ROWS and (count > 1 or number == source["start"]), "changed")
            if not dense:
                row = [""] * len(header)
                for i, v in zip(fields, values, strict=True):
                    row[i] = v
                values = row
            yield number, values, set(cached)
    check(count == source["rows"] and number == source["end"], "changed")
