"""Download the source archive into an immutable, dated landing folder."""
from __future__ import annotations

import hashlib
import json
import time
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import requests

from .config import Settings, get_logger, rel

log = get_logger(__name__)


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _download(url: str, dest: Path, timeout: int, retries: int) -> None:
    last_error: Exception | None = None
    for attempt in range(1, retries + 1):
        try:
            with requests.get(url, stream=True, timeout=timeout) as resp:
                resp.raise_for_status()
                tmp = dest.with_suffix(dest.suffix + ".part")
                with open(tmp, "wb") as fh:
                    for chunk in resp.iter_content(1 << 20):
                        fh.write(chunk)
                tmp.replace(dest)
                return
        except requests.RequestException as exc:
            last_error = exc
            log.warning("download attempt %d/%d failed: %s", attempt, retries, exc)
            time.sleep(2 * attempt)
    raise RuntimeError(f"could not download {url}") from last_error


def latest_landing(settings: Settings) -> Path:
    runs = sorted(p for p in settings.path("raw").iterdir() if p.is_dir())
    if not runs:
        raise FileNotFoundError("no raw extraction found; run the extract step first")
    return runs[-1]


def extract(settings: Settings, force: bool = False) -> dict:
    """Land the workbook once per day. Existing landed files are never overwritten."""
    src = settings.source
    stamp = datetime.now(timezone.utc)
    landing = settings.path("raw") / stamp.strftime("%Y-%m-%d")
    meta_path = landing / "extraction_metadata.json"

    if meta_path.exists() and not force:
        log.info("raw landing %s already exists; reusing it", landing.name)
        return json.loads(meta_path.read_text(encoding="utf-8"))

    landing.mkdir(parents=True, exist_ok=True)
    archive = landing / "online_retail_ii.zip"
    log.info("downloading %s", src["url"])
    _download(src["url"], archive, settings.http["timeout_seconds"], settings.http["retries"])

    with zipfile.ZipFile(archive) as zf:
        members = zf.namelist()
        if src["workbook_name"] not in members:
            raise ValueError(f"{src['workbook_name']} not in archive members {members}")
        zf.extract(src["workbook_name"], landing)

    workbook = landing / src["workbook_name"]
    meta = {
        "source_name": src["name"],
        "publisher": src["publisher"],
        "doi": src["doi"],
        "license": src["license"],
        "source_url": src["url"],
        "landing_page": src["landing_page"],
        "extracted_at_utc": stamp.isoformat(timespec="seconds"),
        "archive_file": archive.name,
        "archive_bytes": archive.stat().st_size,
        "archive_sha256": sha256_of(archive),
        "workbook_file": workbook.name,
        "workbook_bytes": workbook.stat().st_size,
        "workbook_sha256": sha256_of(workbook),
        "archive_members": members,
    }
    meta_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")
    for f in (archive, workbook, meta_path):
        f.chmod(0o444)
    log.info("landed %s (%s bytes)", rel(workbook), meta["workbook_bytes"])
    return meta
