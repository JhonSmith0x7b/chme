"""Submit a tested ZIP to an existing Chrome Web Store item using API v2."""

import json
import os
import sys
import time
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from zipfile import ZipFile


def request(action, data=None):
    publisher = os.environ["CWS_PUBLISHER_ID"]
    item = os.environ["CWS_EXTENSION_ID"]
    base = "https://chromewebstore.googleapis.com"
    if action == "upload":
        base += "/upload"
    url = f"{base}/v2/publishers/{publisher}/items/{item}:{action}"
    headers = {"Authorization": "Bearer " + os.environ["CWS_ACCESS_TOKEN"]}
    if data is not None:
        headers["Content-Type"] = "application/zip" if action == "upload" else "application/json"
    try:
        with urlopen(Request(url, data=data, headers=headers), timeout=60) as response:
            return json.load(response)
    except HTTPError as error:
        raise SystemExit(f"{action}: HTTP {error.code}. Check the Web Store dashboard.") from error


def publish(package, tag):
    with ZipFile(package) as archive:
        version = json.loads(archive.read("manifest.json"))["version"]
    if tag != f"v{version}":
        raise SystemExit("Tag and packaged version do not match")

    result = request("upload", package.read_bytes())
    state = result.get("uploadState")
    for _ in range(60):
        if state not in {"IN_PROGRESS", "UPLOAD_IN_PROGRESS"}:
            break
        time.sleep(5)
        state = request("fetchStatus").get("lastAsyncUploadState")
    if state != "SUCCEEDED" or result.get("crxVersion", version) != version:
        raise SystemExit(f"Upload not confirmed for {version} ({state}). No submission made.")

    result = request("publish", b'{"publishType":"DEFAULT_PUBLISH"}')
    state = result.get("state")
    print(f"Chrome Web Store {version}: {state}")
    if state not in {"PENDING_REVIEW", "PUBLISHED", "PUBLISHED_TO_TESTERS", "STAGED"}:
        raise SystemExit("Submission not confirmed. Check the Web Store dashboard.")


if __name__ == "__main__":
    publish(Path(sys.argv[1]), sys.argv[2])
