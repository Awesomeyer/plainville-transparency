"""Read-only Codex account observations over the documented stdio app-server API."""

from __future__ import annotations

import json
import math
import os
import queue
import shutil
import subprocess
import threading
import time
from datetime import UTC, datetime
from pathlib import Path


def child_environment():
    environment = os.environ.copy()
    for name in ("OPENAI_API_KEY", "CODEX_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY"):
        environment.pop(name, None)
    return environment


def codex_executable():
    if os.name == "nt":
        installed = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs/OpenAI/Codex/bin/codex.exe"
        if installed.is_file():
            return str(installed)
    found = shutil.which("codex")
    if not found:
        raise FileNotFoundError("Codex CLI is not installed")
    return found


def utc_now():
    return datetime.now(UTC).isoformat()


def _number(value):
    return type(value) in (int, float) and math.isfinite(value)


def allowance_observation(result):
    """Project only quota metadata; discard email, account IDs, credit IDs and tokens."""
    if not isinstance(result, dict):
        result = {}
    raw = result.get("rateLimitsByLimitId")
    if not isinstance(raw, dict) or not raw:
        legacy = result.get("rateLimits")
        raw = {legacy.get("limitId") or "codex": legacy} if isinstance(legacy, dict) else {}
    buckets = {}
    for key, bucket in raw.items():
        if not isinstance(bucket, dict):
            continue
        windows = {}
        for name in ("primary", "secondary"):
            window = bucket.get(name)
            if not isinstance(window, dict):
                windows[name] = None
                continue
            used = window.get("usedPercent")
            duration = window.get("windowDurationMins")
            reset = window.get("resetsAt")
            windows[name] = {
                "used_percent": used if _number(used) and 0 <= used <= 100 else None,
                "duration_minutes": duration if type(duration) is int and duration > 0 else None,
                "resets_at": reset if type(reset) is int and reset > 0 else None,
            }
        buckets[str(key)] = windows
    return {"observed_at": utc_now(), "available": bool(buckets), "buckets": buckets}


def allowance_delta(before, after):
    """Observed percentage points, never an attributed charge or a reset-crossing subtraction."""
    rows = []
    first = before.get("buckets", {})
    last = after.get("buckets", {})
    for key in sorted(set(first) | set(last)):
        for name in ("primary", "secondary"):
            a, b = first.get(key, {}).get(name), last.get(key, {}).get(name)
            reason, delta = None, None
            if not a or not b or any(w.get("used_percent") is None for w in (a, b)):
                reason = "unavailable"
            elif (
                a.get("resets_at") is None
                or a.get("duration_minutes") is None
                or a.get("resets_at") != b.get("resets_at")
                or a.get("duration_minutes") != b.get("duration_minutes")
            ):
                reason = "window_changed_or_unknown"
            elif b["used_percent"] < a["used_percent"]:
                reason = "usage_decreased_or_reset"
            else:
                delta = round(b["used_percent"] - a["used_percent"], 6)
            rows.append(
                {
                    "bucket": key,
                    "window": name,
                    "before": a,
                    "after": b,
                    "observed_percentage_points": delta,
                    "unavailable_reason": reason,
                }
            )
    return {
        "windows": rows,
        "interpretation": "Shared-account, rounded observations; "
        "other activity may contribute. "
        "Zero movement does not mean zero consumption. Not a dollar charge.",
    }


class CodexAccount:
    """Only initialize, auth read and rate-limit read are exposed; never start a model turn."""

    METHODS = frozenset({"initialize", "account/read", "account/rateLimits/read"})

    def __init__(self, executable=None, timeout=20):
        self.executable = executable or codex_executable()
        self.timeout = timeout
        self.messages = queue.Queue()
        self.sequence = 0
        self.process = None

    def __enter__(self):
        self.process = subprocess.Popen(
            [self.executable, "app-server", "--stdio"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            encoding="utf-8",
            env=child_environment(),
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )

        def read():
            try:
                for line in self.process.stdout:
                    try:
                        message = json.loads(line)
                        if isinstance(message, dict):
                            self.messages.put(message)
                    except ValueError:
                        continue
            finally:
                self.messages.put(None)

        threading.Thread(target=read, daemon=True).start()
        try:
            self.request(
                "initialize",
                {
                    "clientInfo": {
                        "name": "plainville_local_summary",
                        "title": "Plainville local summary",
                        "version": "0.1.0",
                    }
                },
            )
            self.process.stdin.write(json.dumps({"method": "initialized"}) + "\n")
            self.process.stdin.flush()
            account = self.request("account/read", {"refreshToken": False}).get("account") or {}
            if account.get("type") not in {"chatgpt", "chatgptAuthTokens"}:
                raise RuntimeError("Sign in to Codex with ChatGPT; API-key/unknown auth refused")
            return self
        except BaseException:
            self.close()
            raise

    def request(self, method, params=None):
        if method not in self.METHODS:
            raise ValueError("Account adapter only permits documented read operations")
        self.sequence += 1
        identity = self.sequence
        message = {"id": identity, "method": method}
        if params is not None:
            message["params"] = params
        self.process.stdin.write(json.dumps(message) + "\n")
        self.process.stdin.flush()
        deadline = time.monotonic() + self.timeout
        while True:
            try:
                response = self.messages.get(timeout=max(0.001, deadline - time.monotonic()))
            except queue.Empty as exc:
                raise TimeoutError("Codex account read timed out") from exc
            if response is None:
                raise RuntimeError("Codex account reader exited")
            if response.get("id") == identity:
                if "error" in response:
                    raise RuntimeError("Codex account read failed")
                result = response.get("result", {})
                if not isinstance(result, dict):
                    raise RuntimeError("Codex account returned invalid data")
                return result
            if time.monotonic() >= deadline:
                raise TimeoutError("Codex account read timed out")

    def observe(self):
        try:
            return allowance_observation(self.request("account/rateLimits/read"))
        except (OSError, RuntimeError, TimeoutError):
            return {
                "observed_at": utc_now(),
                "available": False,
                "buckets": {},
                "unavailable_reason": "Codex allowance read failed",
            }

    def close(self):
        if self.process is not None:
            try:
                self.process.stdin.close()
            except (OSError, ValueError):
                pass
            try:
                self.process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self.process.terminate()
                try:
                    self.process.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    self.process.kill()
                    self.process.wait(timeout=3)

    def __exit__(self, *args):
        self.close()
