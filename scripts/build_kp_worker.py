"""Build the small Sites Worker with the current reader pages as its initial fallback."""

import argparse
import json
from pathlib import Path

from scripts.publish_kp_site import reader_bundle


def build(checkout, static_directory):
    root = Path(__file__).resolve().parents[1]
    source = (root / "hosting/kp-worker.mjs").read_text(encoding="utf-8")
    bundle = reader_bundle(static_directory)
    worker = checkout / "worker/index.mjs"
    worker.parent.mkdir(exist_ok=True)
    worker.write_text(
        source + "\nexport default createWorker(" + json.dumps(bundle, ensure_ascii=False) + ");\n",
        encoding="utf-8",
    )
    destination = checkout / "dist/server/index.js"
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(worker.read_text(encoding="utf-8"), encoding="utf-8")
    manifest = checkout / ".openai/hosting.json"
    data = json.loads(manifest.read_text(encoding="utf-8"))
    data.pop("static", None)
    data.update(d1=None, r2="BUCKET")
    manifest.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    target = checkout / "dist/.openai/hosting.json"
    target.parent.mkdir(exist_ok=True)
    target.write_text(manifest.read_text(encoding="utf-8"), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkout", required=True, type=Path)
    parser.add_argument("--static-directory", required=True, type=Path)
    args = parser.parse_args()
    build(args.checkout, args.static_directory)
