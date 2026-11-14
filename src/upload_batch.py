"""Streams local image files to Notion CDN upload endpoints using tickets from notion-create-file-upload."""

from __future__ import annotations

import json
import sys
import urllib.request
from pathlib import Path
from typing import Any

from src.shared import resolve_media_path

BOUNDARY = "----WebKitFormBoundary7MA4YWxkTrZu0gW"


def _build_multipart_body(filename: str, file_bytes: bytes) -> bytes:
    """Builds a multipart/form-data payload for uploading a JPEG image."""
    body = bytearray()
    body.extend(f"--{BOUNDARY}\r\n".encode())
    disposition = f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'
    body.extend(disposition.encode())
    body.extend(b"Content-Type: image/jpeg\r\n\r\n")
    body.extend(file_bytes)
    body.extend(f"\r\n--{BOUNDARY}--\r\n".encode())
    return bytes(body)


def _upload_single_ticket(ticket: dict[str, Any]) -> None:
    """Uploads a single image file described by a Notion upload ticket."""
    char = str(ticket.get("char", "unknown"))
    if ticket.get("already_uploaded"):
        print(f"Skipping {char} (already uploaded)")
        return

    file_path = Path(resolve_media_path(str(ticket["file_path"])))
    if not file_path.exists():
        print(f"Error: file not found at {file_path}")
        sys.exit(1)

    upload_url = str(ticket["upload_url"])
    if not upload_url.startswith(("https://", "http://")):
        print(f"Error: unsupported upload URL scheme for {char}")
        sys.exit(1)

    body = _build_multipart_body(file_path.name, file_path.read_bytes())
    req = urllib.request.Request(upload_url, data=body, method="POST")
    headers: dict[str, str] = ticket.get("upload_headers") or {}
    for key, val in headers.items():
        req.add_header(key, val)
    req.add_header("Content-Type", f"multipart/form-data; boundary={BOUNDARY}")

    try:
        with urllib.request.urlopen(req) as resp:
            res_json = json.loads(resp.read().decode("utf-8"))
            print(f"Successfully uploaded {char}: status {res_json.get('status')}")
            ticket["already_uploaded"] = True
    except OSError as exc:
        print(f"Failed to upload {char}: {exc}")
        sys.exit(1)


def upload_batch(tickets_file: str) -> None:
    """Uploads all pending tickets in tickets_file and updates the file in-place."""
    path = Path(tickets_file)
    tickets: list[dict[str, Any]] = json.loads(path.read_text(encoding="utf-8"))
    for ticket in tickets:
        _upload_single_ticket(ticket)
    path.write_text(json.dumps(tickets, ensure_ascii=False, indent=2), encoding="utf-8")


def main() -> None:
    """CLI entry point for batch uploading Notion handwriting images."""
    if len(sys.argv) < 2:
        print("Usage: upload_batch.py <tickets_json>")
        sys.exit(1)
    upload_batch(sys.argv[1])


if __name__ == "__main__":
    main()
