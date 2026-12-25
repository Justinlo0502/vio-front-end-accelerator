#!/usr/bin/env python3
"""Download a slice of a EuRoC MAV sequence.

    python scripts/get_euroc.py V1_01_easy --start 0 --frames 600

ETH publishes the sequences inside very large zip files (6 to 12 GB). This downloads only
the one sequence you ask for (0.7 to 1.6 GB) and keeps it in data/downloads/, so another slice
of it needs no new download. It then unpacks left-camera frames, their timestamps, the whole
IMU and ground-truth tracks, and the sensor calibration into data/euroc/<sequence>/.

Terms: the dataset is "In Copyright - Non-Commercial Use Permitted"
(http://rightsstatements.org/page/InC-NC/1.0/). data/ is git-ignored: never commit it.
Please cite Burri et al., "The EuRoC micro aerial vehicle datasets", IJRR 2016,
doi:10.1177/0278364915620033. Data: doi:10.3929/ethz-b-000690084.
"""
import argparse
import http.client
import io
import sys
import time
import urllib.request
import zipfile
import zlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

BASE = "https://www.research-collection.ethz.ch/bitstreams/{}/download"
ARCHIVES = {
    "MH_": BASE.format("7b2419c1-62b5-4714-b7f8-485e5fe3e5fe"),
    "V1_": BASE.format("02ecda9a-298f-498b-970c-b7c44334d880"),
    "V2_": BASE.format("ea12bc01-3677-4b4c-853d-87c7870b8c44"),
}
SEQUENCES = ("MH_01_easy MH_02_easy MH_03_medium MH_04_difficult MH_05_difficult V1_01_easy "
             "V1_02_medium V1_03_difficult V2_01_easy V2_02_medium V2_03_difficult").split()


class HttpFile(io.RawIOBase):
    """A read-only, seekable file backed by HTTP range requests, with a few cached blocks."""
    BLOCK = 4 << 20

    def __init__(self, url):
        self.url, self.pos, self.cache = url, 0, {}
        self.size = None
        self._get(0, 1)

    def _get(self, start, n):
        req = urllib.request.Request(self.url, headers={"Range": f"bytes={start}-{start + n - 1}"})
        for attempt in range(8):
            try:
                with urllib.request.urlopen(req, timeout=120) as r:
                    # The server sometimes answers 200 or 404 to a good request, so retry both.
                    if r.status != 206:
                        raise OSError(f"the server ignored the byte range (status {r.status})")
                    self.size = int(r.headers["Content-Range"].split("/")[1])
                    data = r.read()
                want = min(n, self.size - start)
                if len(data) != want:
                    raise OSError(f"short read: {len(data)} of {want} bytes")
                return data
            except (OSError, http.client.HTTPException) as e:
                if attempt == 7:
                    raise SystemExit(f"Download failed: {e}. Try again later.")
                time.sleep(min(2 ** attempt, 20))

    def readable(self):
        return True

    def seekable(self):
        return True

    def tell(self):
        return self.pos

    def seek(self, off, whence=0):
        self.pos = off + (0, self.pos, self.size)[whence]
        return self.pos

    def readinto(self, buf):
        n = min(len(buf), self.size - self.pos)
        if n <= 0:
            return 0
        b, off = divmod(self.pos, self.BLOCK)
        if b not in self.cache:
            if len(self.cache) >= 8:
                self.cache.pop(next(iter(self.cache)))
            self.cache[b] = self._get(b * self.BLOCK, self.BLOCK)
        part = self.cache[b][off:off + n]
        buf[:len(part)] = part
        self.pos += len(part)
        return len(part)


def fetch_inner_zip(url, seq, path):
    """Copy <seq>.zip out of the published archive, checking its CRC."""
    if path.exists():
        return
    remote = HttpFile(url)
    outer = zipfile.ZipFile(io.BufferedReader(remote, 1 << 16))
    info = next(i for i in outer.infolist() if i.filename.endswith(f"/{seq}.zip"))
    if info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
        raise SystemExit(f"Unexpected compression in {info.filename}")
    head = remote._get(info.header_offset, 30)
    start = info.header_offset + 30 + int.from_bytes(head[26:28], "little") \
        + int.from_bytes(head[28:30], "little")

    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".part")
    step = 16 << 20
    blocks = range(0, info.compress_size, step)
    inflate = zlib.decompressobj(-15) if info.compress_type == zipfile.ZIP_DEFLATED else None
    crc = done = 0
    with ThreadPoolExecutor(4) as pool, tmp.open("wb") as f:
        # Work in small groups so that finished blocks never pile up in memory.
        for g in range(0, len(blocks), 8):
            for data in pool.map(lambda o: remote._get(start + o, min(step, info.compress_size - o)),
                                 blocks[g:g + 8]):
                done += len(data)
                data = inflate.decompress(data) if inflate else data
                crc = zlib.crc32(data, crc)
                f.write(data)
            print(f"\r{seq}: {done / 1e6:.0f} of {info.compress_size / 1e6:.0f} MB",
                  end="", file=sys.stderr, flush=True)
        if inflate:
            tail = inflate.flush()
            crc = zlib.crc32(tail, crc)
            f.write(tail)
    print(file=sys.stderr)
    if crc != info.CRC:
        raise SystemExit("The download is damaged (CRC mismatch). Run the script again.")
    tmp.rename(path)


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("sequence", choices=SEQUENCES)
    ap.add_argument("--start", type=int, default=0, help="first frame (20 frames per second)")
    ap.add_argument("--frames", type=int, default=600)
    ap.add_argument("--out", type=Path, default=Path(__file__).resolve().parents[1] / "data")
    a = ap.parse_args()

    inner = a.out / "downloads" / f"{a.sequence}.zip"
    fetch_inner_zip(ARCHIVES[a.sequence[:3]], a.sequence, inner)
    z = zipfile.ZipFile(inner)
    out = a.out / "euroc" / a.sequence
    root = next(n for n in z.namelist() if n.endswith("mav0/cam0/data.csv") and "__MACOSX" not in n)
    root = root[:-len("cam0/data.csv")]

    for name in ("cam0/data.csv", "cam0/sensor.yaml", "imu0/data.csv", "imu0/sensor.yaml",
                 "state_groundtruth_estimate0/data.csv"):
        path = out / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(z.read(root + name))
    rows = [r.split(",") for r in (out / "cam0/data.csv").read_text().splitlines()[1:]]
    rows = rows[a.start:a.start + a.frames]
    if not rows:
        raise SystemExit("--start is past the end of the sequence")
    (out / "cam0/data").mkdir(exist_ok=True)
    for _, name in rows:
        path = out / "cam0/data" / name.strip()
        if not path.exists():
            tmp = path.with_suffix(".part")
            tmp.write_bytes(z.read(f"{root}cam0/data/{name.strip()}"))
            tmp.rename(path)                        # a stopped download leaves no broken image
    print(f"{len(rows)} frames in {out}")


if __name__ == "__main__":
    main()
