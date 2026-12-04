"""Which country an IP address belongs to, offline, from the DB-IP Lite country file.

The file (CC BY 4.0, https://db-ip.com) has one IP range per line: first address, last
address, two-letter country code. The first time Stargazer reads a file it builds a compact
index: the sorted range starts as fixed-size bytes plus their codes, so a lookup is a binary
search. The index is kept in ~/.cache/stargazer as plain bytes (no pickle, so a changed cache
file can't run code), and later starts only read it.
"""
from __future__ import annotations

import bisect
import datetime
import gzip
import io
import json
import logging
import os
import socket
import struct
import urllib.error
import urllib.request

log = logging.getLogger(__name__)

HERE = os.path.dirname(os.path.abspath(__file__))
BUNDLED = os.path.join(HERE, "data", "dbip-country-lite.csv.gz")
FILE_NAME = "dbip-country-lite.csv.gz"
ISO_CODES = "/usr/share/iso-codes/json/iso_3166-1.json"
URL = "https://download.db-ip.com/free/dbip-country-lite-{month}.csv.gz"
MAGIC = b"STARGAZER-GEO-1\n"
HEADER = struct.Struct("<QqQQQQ")
MIN_RANGES = 100_000            # a real file has about 730,000 ranges
MAX_DOWNLOAD = 64 * 1024 * 1024
MAX_UNPACKED = 256 * 1024 * 1024


class _Starts:
    """A list-like view of fixed-size big-endian numbers, for bisect. Bytes compare like
    the numbers they hold, so no conversion is needed."""

    def __init__(self, data: bytes, width: int):
        self.data, self.width = data, width

    def __len__(self):
        return len(self.data) // self.width

    def __getitem__(self, i):
        return self.data[i * self.width:(i + 1) * self.width]


class GeoIndex:
    def __init__(self, v4: bytes, v4_codes: bytes, v6: bytes, v6_codes: bytes):
        self.v4, self.v4_codes, self.v6, self.v6_codes = v4, v4_codes, v6, v6_codes
        self._v4 = _Starts(v4, 4)
        self._v6 = _Starts(v6, 16)

    def __len__(self):
        return len(self._v4) + len(self._v6)

    def lookup(self, ip: str) -> str | None:
        """Two-letter country code, or None when unknown."""
        family = socket.AF_INET6 if ":" in ip else socket.AF_INET
        try:
            packed = socket.inet_pton(family, ip)
        except (OSError, ValueError):
            return None
        starts, codes = (self._v6, self.v6_codes) if family == socket.AF_INET6 else (self._v4, self.v4_codes)
        i = bisect.bisect_right(starts, packed) - 1
        if i < 0:
            return None
        code = codes[2 * i:2 * i + 2].decode("ascii", "replace")
        return None if code in ("ZZ", "--") else code


def build(lines) -> GeoIndex:
    """Index the CSV lines. Gaps between ranges become 'unknown' (ZZ)."""
    out = {4: (bytearray(), bytearray()), 6: (bytearray(), bytearray())}
    last_end = {4: -1, 6: -1}
    for line in lines:
        parts = line.strip().split(",")
        if len(parts) < 3:
            continue
        first, last, code = parts[0].strip('"'), parts[1].strip('"'), parts[2].strip().strip('"').upper()
        family = socket.AF_INET6 if ":" in first else socket.AF_INET
        try:
            start, end = socket.inet_pton(family, first), socket.inet_pton(family, last)
        except (OSError, ValueError):
            continue
        version = 6 if family == socket.AF_INET6 else 4
        number = int.from_bytes(start, "big")
        if number <= last_end[version]:
            continue                                # out of order or overlapping
        starts, codes = out[version]
        if last_end[version] >= 0 and number > last_end[version] + 1:
            starts += (last_end[version] + 1).to_bytes(len(start), "big")
            codes += b"ZZ"
        starts += start
        codes += code.encode("ascii", "replace") if len(code) == 2 and code.isalpha() else b"ZZ"
        last_end[version] = int.from_bytes(end, "big")
    for version, width in ((4, 4), (6, 16)):
        if 0 <= last_end[version] < 2 ** (8 * width) - 1:
            out[version][0].extend((last_end[version] + 1).to_bytes(width, "big"))
            out[version][1].extend(b"ZZ")
    return GeoIndex(bytes(out[4][0]), bytes(out[4][1]), bytes(out[6][0]), bytes(out[6][1]))


def read_csv_gz(path: str) -> GeoIndex:
    with gzip.open(path, "rt", encoding="ascii", errors="replace") as f:
        return build(f)


def _cache_name(source: str) -> str:
    return "geo-" + ("user" if not source.startswith(HERE) else "bundled") + ".idx"


def save_index(index: GeoIndex, path: str, source_stat: os.stat_result) -> None:
    os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "wb") as f:
        f.write(MAGIC)
        f.write(HEADER.pack(source_stat.st_size, source_stat.st_mtime_ns,
                            len(index.v4), len(index.v4_codes), len(index.v6), len(index.v6_codes)))
        for part in (index.v4, index.v4_codes, index.v6, index.v6_codes):
            f.write(part)
    os.replace(tmp, path)


def load_index(path: str, source_stat: os.stat_result) -> GeoIndex | None:
    """The cached index, if it was built from exactly this file and looks whole."""
    try:
        with open(path, "rb") as f:
            if f.read(len(MAGIC)) != MAGIC:
                return None
            size, mtime, n4, c4, n6, c6 = HEADER.unpack(f.read(HEADER.size))
            if (size, mtime) != (source_stat.st_size, source_stat.st_mtime_ns):
                return None
            if n4 % 4 or n6 % 16 or c4 != n4 // 2 or c6 != n6 // 8:
                return None
            parts = [f.read(n) for n in (n4, c4, n6, c6)]
            if [len(p) for p in parts] != [n4, c4, n6, c6] or f.read(1):
                return None
            return GeoIndex(*parts)
    except (OSError, struct.error):
        return None


def source_path(data_dir: str) -> str:
    """A downloaded update when there is one, else the copy that came with Stargazer."""
    user = os.path.join(data_dir, "geo", FILE_NAME)
    return user if os.path.isfile(user) else BUNDLED


def load(data_dir: str, cache_dir: str) -> GeoIndex:
    source = source_path(data_dir)
    stat = os.stat(source)
    cache = os.path.join(cache_dir, _cache_name(source))
    index = load_index(cache, stat)
    if index is None:
        log.info("indexing the country file %s", source)
        index = read_csv_gz(source)
        try:
            save_index(index, cache, stat)
        except OSError as e:
            log.warning("could not keep the country index: %s", e)
    return index


def month_of(data_dir: str) -> str:
    """'November 2026': which month's country file is in use. The month sits in a small
    file next to it, because DB-IP's file has no date inside and copying resets file dates."""
    source = source_path(data_dir)
    try:
        with open(source + ".month", encoding="ascii") as f:
            stamp = datetime.datetime.strptime(f.read().strip(), "%Y-%m")
    except (OSError, ValueError):
        stamp = datetime.datetime.fromtimestamp(os.stat(source).st_mtime)
    return stamp.strftime("%B %Y")


def country_names(path: str = ISO_CODES) -> dict[str, str]:
    """Two-letter code -> the everyday country name, from Ubuntu's iso-codes list."""
    try:
        with open(path, encoding="utf-8") as f:
            entries = json.load(f)["3166-1"]
        return {e["alpha_2"]: e.get("common_name") or e["name"] for e in entries}
    except (OSError, ValueError, KeyError, TypeError):
        return {}


class UpdateError(RuntimeError):
    pass


def check_download(data: bytes) -> int:
    """Make sure a download really is a country file. Returns its number of ranges."""
    try:
        unpacked = gzip.GzipFile(fileobj=io.BytesIO(data)).read(MAX_UNPACKED + 1)
    except (OSError, EOFError) as e:
        raise UpdateError("The download isn't a valid file.") from e
    if len(unpacked) > MAX_UNPACKED:
        raise UpdateError("The download is far bigger than a country file.")
    lines = unpacked.decode("ascii", "replace").splitlines()
    good = 0
    for line in lines:
        parts = line.split(",")
        if len(parts) >= 3 and len(parts[2].strip()) == 2:
            good += 1
    if good < MIN_RANGES or good < len(lines) * 0.99:
        raise UpdateError("The download doesn't look like a country file.")
    return good


def download_latest(data_dir: str, today: datetime.date | None = None, opener=urllib.request.urlopen) -> str:
    """Fetch this month's file (or last month's, early in the month), check it, and put it in
    place. Returns the month it is from, like "December 2026"."""
    today = today or datetime.date.today()
    first = today.replace(day=1)
    months = [first, (first - datetime.timedelta(days=1)).replace(day=1)]
    last_error = "No new file was found."
    for month in months:
        url = URL.format(month=month.strftime("%Y-%m"))
        request = urllib.request.Request(url, headers={"User-Agent": "Stargazer/1.0"})
        try:
            with opener(request, timeout=60) as response:
                data = response.read(MAX_DOWNLOAD + 1)
        except urllib.error.HTTPError as e:
            last_error = f"The server answered {e.code}."
            continue
        except (urllib.error.URLError, OSError) as e:
            raise UpdateError("Couldn't reach db-ip.com. Check the internet connection.") from e
        if len(data) > MAX_DOWNLOAD:
            raise UpdateError("The download is far bigger than a country file.")
        check_download(data)
        folder = os.path.join(data_dir, "geo")
        os.makedirs(folder, mode=0o700, exist_ok=True)
        target = os.path.join(folder, FILE_NAME)
        with open(target + ".tmp", "wb") as f:
            f.write(data)
        os.replace(target + ".tmp", target)
        with open(target + ".month", "w", encoding="ascii") as f:
            f.write(month.strftime("%Y-%m") + "\n")
        return month.strftime("%B %Y")
    raise UpdateError(last_error)
