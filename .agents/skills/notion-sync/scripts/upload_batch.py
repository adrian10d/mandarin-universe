#!/usr/bin/env python3
"""
upload_batch.py
Streams local image files to Notion CDN upload endpoints using tickets generated
by `notion-create-file-upload`. Requires network access (BypassSandbox: true).
"""

import os
import sys
import json
import urllib.request

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", "scripts")))
from shared import resolve_media_path  # noqa: E402

def upload_batch(tickets_file: str):
    with open(tickets_file, "r", encoding="utf-8") as f:
        tickets = json.load(f)

    boundary = "----WebKitFormBoundary7MA4YWxkTrZu0gW"

    for t in tickets:
        char = t.get("char", "unknown")
        if t.get("already_uploaded"):
            print(f"Skipping {char} (already uploaded)")
            continue

        file_path = resolve_media_path(t["file_path"])
        upload_url = t["upload_url"]
        headers = t["upload_headers"]

        if not os.path.exists(file_path):
            print(f"Error: file not found at {file_path}")
            sys.exit(1)

        with open(file_path, "rb") as f_img:
            file_bytes = f_img.read()

        body = bytearray()
        body.extend(f"--{boundary}\r\n".encode("utf-8"))
        disposition = f'Content-Disposition: form-data; name="file"; filename="{os.path.basename(file_path)}"\r\n'
        body.extend(disposition.encode("utf-8"))
        body.extend(b"Content-Type: image/jpeg\r\n\r\n")
        body.extend(file_bytes)
        body.extend(f"\r\n--{boundary}--\r\n".encode("utf-8"))

        req = urllib.request.Request(upload_url, data=body, method="POST")
        for k, v in headers.items():
            req.add_header(k, v)
        req.add_header("Content-Type", f"multipart/form-data; boundary={boundary}")

        try:
            with urllib.request.urlopen(req) as resp:
                resp_text = resp.read().decode("utf-8")
                res_json = json.loads(resp_text)
                print(f"Successfully uploaded {char}: status {res_json.get('status')}")
                t["already_uploaded"] = True
        except Exception as e:
            print(f"Failed to upload {char}: {e}")
            sys.exit(1)

    with open(tickets_file, "w", encoding="utf-8") as f:
        json.dump(tickets, f, ensure_ascii=False, indent=2)

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: upload_batch.py <tickets_json>")
        sys.exit(1)
    upload_batch(sys.argv[1])
