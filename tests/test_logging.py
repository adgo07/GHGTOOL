from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from collections import Counter
from pathlib import Path

from apps.carbon_accounting_desktop.logging_config import configure_logging


class StructuredLoggingTest(unittest.TestCase):
    def test_only_safe_operational_tokens_are_written(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            logger = configure_logging(Path(directory), app_version="1.0.0")
            try:
                logger.event(
                    "application_started",
                    component="desktop_app",
                    outcome="started",
                    enterprise_name="不应写入日志的企业",
                    activity_data="123.45",
                    license_key="SECRET-KEY",
                )

                payload = json.loads(logger.log_path.read_text(encoding="utf-8"))
            finally:
                logger.close()

        self.assertEqual(payload["event"], "application_started")
        self.assertEqual(payload["component"], "desktop_app")
        self.assertEqual(payload["outcome"], "started")
        self.assertNotIn("enterprise_name", payload)
        self.assertNotIn("activity_data", payload)
        self.assertNotIn("license_key", payload)
        self.assertNotIn("不应写入日志的企业", json.dumps(payload, ensure_ascii=False))
        self.assertNotIn("123.45", json.dumps(payload, ensure_ascii=False))
        self.assertNotIn("SECRET-KEY", json.dumps(payload, ensure_ascii=False))

    def test_two_processes_append_to_current_log_across_rotation(self) -> None:
        peer_code = """
import sys
from pathlib import Path
from apps.carbon_accounting_desktop.logging_config import configure_logging

logger = configure_logging(Path(sys.argv[1]), app_version="peer")
print("ready", flush=True)
if sys.stdin.readline().strip() != "write":
    raise SystemExit(1)
for index in range(100):
    logger.event("application_exited", outcome=index)
logger.close()
"""
        with tempfile.TemporaryDirectory() as directory:
            log_path = Path(directory) / "application.jsonl"
            # A full, valid JSONL file forces a rotation while both loggers are active.
            historical_row = b'{"event":"historical"}\n'
            historical_log = historical_row * (1_048_576 // len(historical_row) + 1)
            log_path.write_bytes(historical_log)
            for index in range(1, 4):
                log_path.with_suffix(f".jsonl.{index}").write_text(
                    f'{{"archive":{index}}}\n', encoding="utf-8"
                )

            logger = configure_logging(Path(directory), app_version="parent")
            try:
                with subprocess.Popen(
                    [sys.executable, "-c", peer_code, directory],
                    cwd=Path(__file__).resolve().parents[1],
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                ) as peer:
                    try:
                        self.assertEqual(peer.stdout.readline().strip(), "ready")
                        logger.event("application_started")
                        peer.stdin.write("write\n")
                        peer.stdin.flush()
                        for index in range(100):
                            logger.event("application_exited", outcome=index)
                        _, errors = peer.communicate(timeout=15)
                        self.assertEqual(peer.returncode, 0, errors)
                        self.assertEqual(errors, "")
                    finally:
                        if peer.poll() is None:
                            peer.kill()
            finally:
                logger.close()

            rows = [
                json.loads(line)
                for line in log_path.read_text(encoding="utf-8").splitlines()
            ]
            self.assertEqual(rows[0]["event"], "application_started")
            self.assertEqual(
                Counter((row["app_version"], row["event"], row["outcome"]) for row in rows[1:]),
                Counter(
                    (version, "application_exited", str(index))
                    for version in ("parent", "peer")
                    for index in range(100)
                ),
            )
            self.assertEqual(log_path.with_suffix(".jsonl.1").read_bytes(), historical_log)
            self.assertEqual(json.loads(log_path.with_suffix(".jsonl.2").read_bytes()), {"archive": 1})
            self.assertEqual(json.loads(log_path.with_suffix(".jsonl.3").read_bytes()), {"archive": 2})
            self.assertFalse(log_path.with_suffix(".jsonl.4").exists())


if __name__ == "__main__":
    unittest.main()
