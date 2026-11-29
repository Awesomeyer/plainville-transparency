"""Exercise the real PowerShell runner with fixture process and publisher results."""

import os
import subprocess
import tempfile
import unittest
from pathlib import Path


@unittest.skipUnless(os.name == "nt", "Windows scheduled runner")
class RunnerPublishTests(unittest.TestCase):
    def test_processing_failure_skips_publish_and_publish_failure_is_not_hidden(self):
        shell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
        runner = Path(__file__).resolve().parents[1] / "scripts/run_kp_daily.ps1"
        environment = os.environ.copy()
        # Python does not perform pwsh's Windows PowerShell module-path adjustment.
        environment.pop("PSModulePath", None)
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            output = root / "preview"
            output.mkdir()
            (output / "hosted-site.json").write_text('{"enabled":true}')
            authdir = root / "PlainvilleTransparency"
            authdir.mkdir()
            # Only synthetic credentials; no real account access is used by this test.
            setup = root / "auth.ps1"
            setup.write_text(
                "param([string]$Destination)\n$ErrorActionPreference='Stop'\n"
                "$secret=[Security.SecureString]::new(); "
                "foreach($character in 'fixture'.ToCharArray()){$secret.AppendChar($character)}; "
                "[pscustomobject]@{"
                "ServiceToken=$secret;UploadToken=$secret"
                "} | Export-Clixml -LiteralPath $Destination"
            )
            setup_result = subprocess.run(
                [
                    str(shell),
                    "-NoProfile",
                    "-File",
                    str(setup),
                    str(authdir / "kp-sites-auth.clixml"),
                ],
                capture_output=True,
                timeout=20,
                env=environment,
            )
            self.assertEqual(setup_result.returncode, 0, setup_result.stderr)
            self.assertTrue((authdir / "kp-sites-auth.clixml").exists(), setup_result.stderr)
            fake = root / "python.ps1"
            fake.write_text(
                "if ($args -contains 'pipeline.kp_daily') { "
                "Add-Content -LiteralPath $env:KP_FIXTURE_TRACE -Value 'process'; "
                "exit ([int]$env:KP_FIXTURE_PROCESS_EXIT) }; "
                "Add-Content -LiteralPath $env:KP_FIXTURE_TRACE -Value 'publish'; "
                "exit ([int]$env:KP_FIXTURE_PUBLISH_EXIT)"
            )
            trace = root / "trace.txt"
            for process_exit, publish_exit, expected, calls in [
                (1, 0, 1, ["process"]),
                (0, 1, 1, ["process", "publish"]),
                (0, 0, 0, ["process", "publish"]),
            ]:
                trace.write_text("")
                env = dict(
                    environment,
                    LOCALAPPDATA=str(root),
                    KP_FIXTURE_TRACE=str(trace),
                    KP_FIXTURE_PROCESS_EXIT=str(process_exit),
                    KP_FIXTURE_PUBLISH_EXIT=str(publish_exit),
                )
                result = subprocess.run(
                    [
                        str(shell),
                        "-NoProfile",
                        "-File",
                        str(runner),
                        "-SourceDb",
                        str(root / "source.db"),
                        "-OutputDirectory",
                        str(output),
                        "-PythonPath",
                        str(fake),
                    ],
                    env=env,
                    capture_output=True,
                    text=True,
                    timeout=20,
                )
                self.assertEqual(result.returncode, expected, result.stderr)
                self.assertEqual(
                    trace.read_text().splitlines(), calls, result.stdout + result.stderr
                )
