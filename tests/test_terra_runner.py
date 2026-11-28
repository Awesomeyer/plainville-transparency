"""Repeatable generation/publishing tests; no model, quota or network calls."""

import io
import json
import os
import subprocess
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import MagicMock, Mock, patch

from api.automatic_summary import PREVIEW_ROOT, load_snapshot
from pipeline.codex_account import (
    CodexAccount,
    allowance_delta,
    allowance_observation,
    child_environment,
)
from pipeline.terra_runner import Job, generate_codex, run_job, single_writer


def observation(used=10, reset=10000):
    return allowance_observation(
        {
            "rateLimits": {
                "limitId": "codex",
                "primary": {"usedPercent": used, "windowDurationMins": 300, "resetsAt": reset},
                "secondary": None,
            }
        }
    )


class FakeAccount:
    def __init__(self):
        self.values = [observation(10), observation(12)]
        self.calls = []

    def __call__(self, executable):
        return self

    def __enter__(self):
        self.calls.append("chatgpt_auth")
        return self

    def observe(self):
        self.calls.append("observe")
        return deepcopy(self.values.pop(0))

    def __exit__(self, *args):
        self.calls.append("close")


class TerraRunnerTests(unittest.TestCase):
    def setUp(self):
        PREVIEW_ROOT.mkdir(parents=True, exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(prefix="runner-test-", dir=PREVIEW_ROOT)
        self.base = Path(self.temp.name)
        self.output = self.base / "site"
        self.source = self.base / "source.pdf"
        self.source.write_bytes(b"saved PDF fixture; renderer is injected")
        self.job = Job(
            meeting_id=177,
            body="King Philip School Committee",
            meeting_date="2026-10-19",
            source_path=str(self.source),
            source_kind="packet",
            source_title="Saved agenda and exhibits",
            source_url="https://www.kingphilip.org/packet.pdf",
        )
        self.text = "### Budget\n\nUnverified-looking $999 billion claim, published whole."
        self.account = FakeAccount()
        self.generator_calls = []

    def tearDown(self):
        self.temp.cleanup()

    def renderer(self, source, directory):
        directory.mkdir()
        image = directory / "page-01.jpg"
        image.write_bytes(b"saved image fixture")
        return [image]

    def generator(self, directory, prompt, images, executable, timeout):
        self.generator_calls.append((directory, prompt, images, executable, timeout))
        (directory / "summary.md").write_text(self.text, encoding="utf-8")
        (directory / "events.jsonl").write_text(
            json.dumps(
                {"type": "turn.completed", "usage": {"input_tokens": 100, "output_tokens": 20}}
            ),
            encoding="utf-8",
        )
        return 0

    def run_job(self, **changes):
        return run_job(
            self.job,
            self.output,
            **{
                "executable": "codex-fixture",
                "renderer": self.renderer,
                "generator": self.generator,
                "account_factory": self.account,
                **changes,
            },
        )

    def test_generate_publish_and_allowance_movement_without_editorial_checks(self):
        result = self.run_job()
        snapshot = load_snapshot(self.output, 177)
        self.assertEqual(snapshot.summary_text, self.text)
        self.assertEqual(snapshot.model_used, "gpt-6.1-terra")
        self.assertEqual(snapshot.generation_mode, "codex-chatgpt")
        self.assertEqual(result["metrics"]["status"], "published_locally")
        row = result["metrics"]["allowance_delta"]["windows"][0]
        self.assertEqual(row["observed_percentage_points"], 2)
        self.assertIn("Shared-account", result["metrics"]["allowance_delta"]["interpretation"])
        self.assertEqual(self.account.calls, ["chatgpt_auth", "observe", "observe", "close"])
        self.assertEqual(result["metrics"]["usage"]["input_tokens"], 100)
        run = Path(result["run_directory"])
        self.assertEqual((run / "summary.md").read_text(encoding="utf-8"), self.text)
        self.assertTrue((run / "allowance-before.json").exists())
        self.assertTrue((run / "allowance-after.json").exists())
        self.assertFalse((self.output / ".terra-runner.lock").exists())

    def test_exact_inputs_reuse_snapshot_without_model_or_allowance_calls(self):
        self.run_job()
        calls = self.account.calls.copy()
        result = self.run_job()
        self.assertTrue(result["reused"])
        self.assertEqual(self.account.calls, calls)
        self.assertEqual(len(self.generator_calls), 1)

    def test_changed_source_runs_again_and_replaces_whole_summary(self):
        self.run_job()
        self.source.write_bytes(b"changed source")
        self.text = "Replacement generated response."
        self.account.values = [observation(12), observation(13)]
        self.run_job()
        self.assertEqual(len(self.generator_calls), 2)
        self.assertEqual(load_snapshot(self.output, 177).summary_text, self.text)

    def test_failed_or_empty_generation_keeps_prior_snapshot_and_records_after(self):
        self.run_job()
        prior = (self.output / "meeting-177.json").read_bytes()
        self.source.write_bytes(b"next input")
        for code, response in ((1, "partial output"), (0, " \n")):
            self.account.values = [observation(13), observation(14)]

            def broken(directory, *args, response=response, code=code):
                (directory / "summary.md").write_text(response, encoding="utf-8")
                return code

            with self.assertRaises((RuntimeError, ValueError)):
                self.run_job(generator=broken)
            self.assertEqual((self.output / "meeting-177.json").read_bytes(), prior)
            metrics = json.loads((self.output / "last-run.json").read_text())
            self.assertEqual(metrics["status"], "failed")
            self.assertIsNotNone(metrics["allowance_after"])
            self.assertFalse((self.output / ".terra-runner.lock").exists())

    def test_timeout_records_usage_window_and_leaves_no_publication(self):
        with self.assertRaises(subprocess.TimeoutExpired):
            self.run_job(generator=Mock(side_effect=subprocess.TimeoutExpired("codex", 600)))
        self.assertFalse((self.output / "meeting-177.json").exists())
        metrics = json.loads((self.output / "last-run.json").read_text())
        self.assertEqual(metrics["error_type"], "TimeoutExpired")
        self.assertIsNotNone(metrics["allowance_after"])

    def test_unknown_or_api_key_auth_cannot_start_generation(self):
        bad = MagicMock()
        bad.return_value.__enter__ = Mock(side_effect=RuntimeError("auth refused"))
        with self.assertRaises(RuntimeError):
            self.run_job(account_factory=bad)
        self.assertEqual(self.generator_calls, [])
        self.assertFalse((self.output / "meeting-177.json").exists())

    def test_unavailable_quota_is_unknown_not_zero_and_does_not_filter_content(self):
        self.account.values[1] = {"available": False, "buckets": {}}
        result = self.run_job()
        row = result["metrics"]["allowance_delta"]["windows"][0]
        self.assertIsNone(row["observed_percentage_points"])
        self.assertEqual(row["unavailable_reason"], "unavailable")
        self.assertEqual(load_snapshot(self.output, 177).summary_text, self.text)

    def test_reset_window_is_not_subtracted(self):
        self.account.values = [observation(90, reset=10000), observation(1, reset=20000)]
        result = self.run_job()
        row = result["metrics"]["allowance_delta"]["windows"][0]
        self.assertIsNone(row["observed_percentage_points"])
        self.assertEqual(row["unavailable_reason"], "window_changed_or_unknown")

    def test_concurrent_writer_does_not_generate_or_remove_other_lock(self):
        self.output.mkdir()
        with single_writer(self.output):
            with self.assertRaises(FileExistsError):
                self.run_job()
            self.assertTrue((self.output / ".terra-runner.lock").exists())
        self.assertEqual(self.generator_calls, [])

    def test_corrupt_existing_snapshot_does_not_trigger_paid_retry(self):
        self.output.mkdir()
        (self.output / "meeting-177.json").write_text("{broken", encoding="utf-8")
        with self.assertRaises(ValueError):
            self.run_job()
        self.assertEqual(self.generator_calls, [])

    def test_source_copy_is_stable_if_original_changes_during_generation(self):
        original = self.source.read_bytes()

        def change_source(directory, *args):
            self.source.write_bytes(b"edited while model was running")
            return self.generator(directory, *args)

        result = self.run_job(generator=change_source)
        copied = Path(result["run_directory"]) / "input.pdf"
        self.assertEqual(copied.read_bytes(), original)

    def test_output_scope_rejected_before_any_source_or_model_work(self):
        with self.assertRaises(ValueError):
            run_job(self.job, Path("plainville.db"), renderer=Mock(), generator=Mock())

    def test_snapshot_write_failure_preserves_prior_without_suppressing_it(self):
        self.run_job()
        prior = load_snapshot(self.output, 177)
        self.source.write_bytes(b"new source")
        self.account.values = [observation(), observation()]
        with patch("pipeline.terra_runner.store_snapshot", side_effect=OSError("disk")):
            with self.assertRaises(OSError):
                self.run_job()
        self.assertEqual(load_snapshot(self.output, 177), prior)

    def test_export_failure_does_not_hide_successfully_published_snapshot(self):
        with patch("pipeline.terra_runner.export_page", side_effect=OSError("HTML export")):
            result = self.run_job()
        self.assertIsNone(result["page"])
        self.assertEqual(result["metrics"]["status"], "published_locally")
        self.assertEqual(load_snapshot(self.output, 177).summary_text, self.text)

    def test_subprocess_uses_terra_read_only_chatgpt_and_no_api_environment(self):
        directory = self.base / "subprocess"
        directory.mkdir()
        with (
            patch.dict(os.environ, {"OPENAI_API_KEY": "never-pass", "CODEX_API_KEY": "no"}),
            patch("pipeline.terra_runner.subprocess.run") as child,
        ):
            child.return_value.returncode = 0
            generate_codex(directory, "prompt", [self.source], "codex-fixture", 20)
        args, kwargs = child.call_args
        command = args[0]
        self.assertEqual(command[command.index("-m") + 1], "gpt-6.1-terra")
        self.assertIn("read-only", command)
        self.assertIn("--ignore-user-config", command)
        self.assertIn('web_search="disabled"', command)
        self.assertNotIn("OPENAI_API_KEY", kwargs["env"])
        self.assertNotIn("CODEX_API_KEY", kwargs["env"])
        self.assertEqual(kwargs["timeout"], 20)


class AllowanceTests(unittest.TestCase):
    def test_projection_discards_identifiers_credentials_and_reset_actions(self):
        raw = {
            "accountId": "private-id",
            "email": "private@example.com",
            "accessToken": "secret",
            "rateLimitResetCredits": {"id": "reset-id"},
            "rateLimits": {
                "limitId": "codex",
                "primary": {"usedPercent": 0, "windowDurationMins": 300, "resetsAt": 10000},
            },
        }
        result = allowance_observation(raw)
        encoded = json.dumps(result)
        for value in ("private-id", "private@example.com", "secret", "reset-id"):
            self.assertNotIn(value, encoded)
        self.assertEqual(result["buckets"]["codex"]["primary"]["used_percent"], 0)

    def test_missing_invalid_and_null_values_are_not_zero(self):
        for value in (None, True, -1, 101, float("nan")):
            result = observation(value)
            self.assertIsNone(result["buckets"]["codex"]["primary"]["used_percent"])
        self.assertFalse(allowance_observation({})["available"])
        self.assertFalse(allowance_observation(None)["available"])
        self.assertFalse(allowance_observation([])["available"])

    def test_unchanged_rounded_percent_is_not_claimed_zero_consumption(self):
        result = allowance_delta(observation(10), observation(10))
        self.assertEqual(result["windows"][0]["observed_percentage_points"], 0)
        self.assertIn("Zero movement does not mean zero consumption", result["interpretation"])

    def test_decreased_usage_is_unknown_and_multi_bucket_ids_stay_separate(self):
        result = allowance_delta(observation(10), observation(9))
        self.assertIsNone(result["windows"][0]["observed_percentage_points"])
        after = observation(12)
        after["buckets"]["another"] = after["buckets"].pop("codex")
        rows = allowance_delta(observation(10), after)["windows"]
        self.assertTrue(all(r["observed_percentage_points"] is None for r in rows))

    def test_credit_purchase_reset_and_login_rpc_methods_are_not_available(self):
        account = CodexAccount(executable="unused")
        for method in (
            "account/login/start",
            "account/rateLimitResetCredit/consume",
            "account/sendAddCreditsNudgeEmail",
            "turn/start",
        ):
            with self.assertRaises(ValueError):
                account.request(method)

    def test_environment_does_not_mutate_parent(self):
        with patch.dict(os.environ, {"GEMINI_API_KEY": "parent-secret"}):
            self.assertNotIn("GEMINI_API_KEY", child_environment())
            self.assertEqual(os.environ["GEMINI_API_KEY"], "parent-secret")

    def test_stdio_handshake_reads_account_and_allowance_without_model_turn(self):
        class KeepInput(io.StringIO):
            def close(self):
                pass

        process = Mock()
        process.stdin = KeepInput()
        process.stdout = io.StringIO(
            "\n".join(
                json.dumps(m)
                for m in [
                    {"id": 1, "result": {}},
                    {"id": 2, "result": {"account": {"type": "chatgpt", "email": "private"}}},
                    {
                        "id": 3,
                        "result": {
                            "rateLimits": {
                                "limitId": "codex",
                                "primary": {
                                    "usedPercent": 23,
                                    "windowDurationMins": 300,
                                    "resetsAt": 10000,
                                },
                            }
                        },
                    },
                    {"id": 4, "result": None},
                ]
            )
        )
        with patch("pipeline.codex_account.subprocess.Popen", return_value=process):
            with CodexAccount(executable="codex-fixture") as account:
                result = account.observe()
                unavailable = account.observe()
        methods = [json.loads(line)["method"] for line in process.stdin.getvalue().splitlines()]
        self.assertEqual(
            methods,
            [
                "initialize",
                "initialized",
                "account/read",
                "account/rateLimits/read",
                "account/rateLimits/read",
            ],
        )
        self.assertEqual(result["buckets"]["codex"]["primary"]["used_percent"], 23)
        self.assertFalse(unavailable["available"])

    def test_api_key_auth_is_rejected_by_real_adapter(self):
        process = Mock()
        process.stdin = io.StringIO()
        process.stdout = io.StringIO(
            '{"id":1,"result":{}}\n{"id":2,"result":{"account":{"type":"apiKey"}}}\n'
        )
        with patch("pipeline.codex_account.subprocess.Popen", return_value=process):
            with self.assertRaisesRegex(RuntimeError, "API-key/unknown auth refused"):
                with CodexAccount(executable="codex-fixture"):
                    self.fail("must reject API-key auth")


if __name__ == "__main__":
    unittest.main()
