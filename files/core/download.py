"""Downloading a big file to disk in pieces, with progress — the app
update's Setup.exe, and the card / deck files the tag synergy
calculation needs. Written to "<name>.part" first, so a broken download
never leaves a half file under the real name."""

from pathlib import Path

import requests

CHUNK = 256 * 1024


def download_file(url: str, dest: Path, headers: dict | None = None, progress=None,
                  timeout: int = 60, expected_size: int = 0) -> Path:
    """Downloads `url` to `dest`. progress(done, total) is called as it goes
    (total 0 when unknown: no Content-Length or expected_size). Raises on
    HTTP errors and when fewer bytes arrive than announced. Returns dest."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    partial = dest.with_name(dest.name + ".part")
    try:
        with requests.get(url, headers=headers or {}, stream=True, timeout=timeout) as response:
            response.raise_for_status()
            # Content-Length counts the bytes as sent — compressed, when the
            # server gzips the file (Scryfall's bulk files) — while
            # iter_content hands out the unpacked bytes: so progress and the
            # completeness check count what came over the wire (raw.tell())
            total = int(response.headers.get("Content-Length") or expected_size or 0)
            with open(partial, "wb") as f:
                for chunk in response.iter_content(chunk_size=CHUNK):
                    f.write(chunk)
                    if progress:
                        progress(response.raw.tell(), total)
            done = response.raw.tell()
        if total and done != total:
            raise OSError(f"download incomplete ({done} of {total} bytes)")
        partial.replace(dest)
    finally:
        partial.unlink(missing_ok=True)  # a failed download leaves nothing behind
    return dest
