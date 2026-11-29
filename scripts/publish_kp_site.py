"""Send prepared reader pages to the existing private Site without model or source calls."""

import argparse
import hashlib
import json
import os
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

import requests

from api.automatic_summary import preview_location
from pipeline.terra_runner import atomic_json, single_writer
from scripts.export_kp_site import export_site

SITE = "https://plainville-kp-meetings.wehmeyer-greg.chatgpt.site"


def verify_hosted(*, service_token, upload_token):
    headers = {
        "OAI-Sites-Authorization": f"Bearer {service_token}",
        "Authorization": f"Bearer {upload_token}",
        "Content-Type": "application/json",
    }
    with requests.Session() as session:
        before = session.get(
            SITE + "/__coverage/status", headers=headers, timeout=30, allow_redirects=False
        )
        before.raise_for_status()
        expected = before.json()["hash"]
        if not expected:
            raise RuntimeError("No hosted coverage to verify")
        unauthorized = session.put(
            SITE + "/__coverage/upload",
            headers={
                "OAI-Sites-Authorization": f"Bearer {service_token}",
                "Content-Type": "application/json",
            },
            data=b"{}",
            timeout=30,
            allow_redirects=False,
        )
        rejected = session.put(
            SITE + "/__coverage/upload",
            headers=headers,
            data=b"{}",
            timeout=30,
            allow_redirects=False,
        )
        after = session.get(
            SITE + "/__coverage/status", headers=headers, timeout=30, allow_redirects=False
        )
        after.raise_for_status()
        if (
            unauthorized.status_code != 401
            or rejected.status_code != 400
            or after.json()["hash"] != expected
        ):
            raise RuntimeError("Rejected upload did not preserve the hosted coverage")
        page = session.get(SITE + "/", headers=headers, timeout=30, allow_redirects=False)
        if page.status_code != 200 or "Recent coverage" not in page.text:
            raise RuntimeError("Hosted reader page unavailable")
        return {
            "status": "verified",
            "hash": expected,
            "unauthorized_status": 401,
            "invalid_bundle_status": 400,
            "reader_status": 200,
        }


def reader_bundle(directory):
    return {
        "format": "kp-reader-1",
        "files": {
            "/" + path.relative_to(directory).as_posix(): path.read_text(encoding="utf-8")
            for path in sorted(directory.rglob("*"))
            if path.is_file()
        },
    }


def publish(directory, *, service_token, upload_token, transport=None):
    directory = preview_location(directory)
    with single_writer(directory):
        with tempfile.TemporaryDirectory() as workspace:
            output = Path(workspace) / "reader"
            export_site(directory, output)
            bundle = reader_bundle(output)
            payload = json.dumps(bundle, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        if not json.loads(bundle["files"]["/static/meetings.json"]):
            raise ValueError("Refusing to replace hosted coverage with an empty meeting set")
        if len(payload) > 2 * 1024 * 1024:
            raise ValueError("Reader bundle exceeds the supported 2 MiB limit")
        expected = hashlib.sha256(payload).hexdigest()
        headers = {
            "OAI-Sites-Authorization": f"Bearer {service_token}",
            "Authorization": f"Bearer {upload_token}",
            "Content-Type": "application/json",
        }
        session = transport or requests.Session()
        try:
            response = session.put(
                SITE + "/__coverage/upload",
                data=payload,
                headers=headers,
                timeout=(10, 60),
                allow_redirects=False,
            )
            if response.status_code != 200 or response.json().get("hash") != expected:
                raise RuntimeError("Hosted update was not acknowledged")
            readback = session.get(
                SITE + "/__coverage/status",
                headers=headers,
                timeout=(10, 30),
                allow_redirects=False,
            )
            if readback.status_code != 200 or readback.json().get("hash") != expected:
                raise RuntimeError("Hosted update readback did not match")
            report = {
                "status": "published",
                "hash": expected,
                "bytes": len(payload),
                "unchanged": bool(response.json().get("unchanged")),
                "url": SITE,
            }
            atomic_json(directory / "kp-site-publish-report.json", report)
            return report
        except Exception:
            atomic_json(
                directory / "kp-site-publish-report.json",
                {
                    "status": "failed",
                    "reason": "Hosted upload or readback failed; retry from saved local output.",
                },
            )
            raise
        finally:
            if transport is None:
                session.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, required=True)
    parser.add_argument("--verify-only", action="store_true")
    args = parser.parse_args()
    try:
        service = os.environ["KP_SITE_SERVICE_TOKEN"]
        upload = os.environ["KP_SITE_UPLOAD_TOKEN"]
        if not service or not upload or urlsplit(SITE).scheme != "https":
            raise ValueError("Missing private Site access")
        result = (
            verify_hosted(service_token=service, upload_token=upload)
            if args.verify_only
            else publish(args.directory, service_token=service, upload_token=upload)
        )
        print(json.dumps(result))
    except Exception as exc:
        # Network errors can contain headers; never include exception text in task output.
        parser.exit(1, f"Private Site update failed ({type(exc).__name__}).\n")
