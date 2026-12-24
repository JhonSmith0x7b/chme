"""Package the extension for the Chrome Web Store, optionally using a vX.Y.Z tag."""

import argparse
import json
import re
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo


ROOT = Path(__file__).resolve().parents[1]


def build(tag=None, output=ROOT / "dist"):
    source = ROOT / "extension"
    manifest = json.loads((source / "manifest.json").read_text(encoding="utf-8"))
    version = manifest["version"] if tag is None else tag.removeprefix("v")
    if tag is not None and not tag.startswith("v"):
        raise ValueError("Expected a tag such as v0.1.1")
    if not re.fullmatch(r"(?:0|[1-9][0-9]{0,4})(?:\.(?:0|[1-9][0-9]{0,4})){2}", version):
        raise ValueError("Expected a three-part Chrome version without leading zeros")
    if not 0 < max(map(int, version.split("."))) <= 65535:
        raise ValueError("Version components must be 0–65535 and cannot all be zero")
    manifest["version"] = version

    # Only ship the runtime files declared in the manifest.
    files = {"manifest.json": (json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode()}
    scripts = [name for entry in manifest.get("content_scripts", []) for name in entry["js"]]
    for name in [manifest["background"]["service_worker"], *scripts, *manifest["icons"].values()]:
        files[name] = (source / name).read_bytes()

    package = output / f"ChMe-{version}.zip"
    package.parent.mkdir(exist_ok=True)
    with ZipFile(package, "w") as archive:
        for name, data in files.items():
            archive.writestr(ZipInfo(name), data, compress_type=ZIP_DEFLATED)
    return package


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tag")
    print(build(parser.parse_args().tag))
