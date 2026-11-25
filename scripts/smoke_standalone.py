"""Smoke-test a Windows onedir candidate in an isolated user-data directory."""

from __future__ import annotations

import argparse
import json
import hashlib
import os
import subprocess
import tempfile
import time
from decimal import Decimal
from pathlib import Path


APP_NAME = "QingzhouCarbonAccounting.exe"


def smoke(artifact: str | Path, *, starts: int = 2, wait_seconds: float = 8.0) -> None:
    if os.name != "nt":
        raise RuntimeError("standalone smoke test must run on Windows")
    root = Path(artifact).resolve()
    executable = root / APP_NAME
    if not executable.is_file():
        raise FileNotFoundError(executable)

    with tempfile.TemporaryDirectory(prefix="qz-g08-smoke-") as data_root:
        environment = os.environ.copy()
        environment["LOCALAPPDATA"] = data_root
        # Diagnostics create temporary projects. Keep every database outside
        # the release directory, including on machines with restricted TEMP.
        for name in ("TEMP", "TMP", "TMPDIR"):
            environment[name] = data_root
        environment["QT_QPA_PLATFORM"] = "offscreen"
        environment.pop("QZ_G08_IMAGE_PROBE_PATH", None)
        image_probe = Path(data_root) / "image-resources.json"
        probe = subprocess.run([str(executable), "--probe-images", str(image_probe)], cwd=root, env=environment,
                               capture_output=True, timeout=30)
        if probe.returncode != 0 or not image_probe.is_file():
            raise RuntimeError(f"standalone image probe failed: {probe.returncode}")
        images = json.loads(image_probe.read_text(encoding="utf-8"))
        if set(images) != {"branding/qingzhou_logo.png", "icons/home.svg"} or any(
            len(size) != 2 or min(size) <= 0 for size in images.values()
        ):
            raise RuntimeError("standalone PNG/SVG resource proof is invalid")
        print("standalone-images: PASS (PNG/SVG)")
        chinese_probe = Path(data_root) / "chinese-resources.json"
        probe = subprocess.run([str(executable), "--probe-chinese", str(chinese_probe)],
                               cwd=root, env=environment, capture_output=True, timeout=30)
        if probe.returncode or not chinese_probe.is_file():
            raise RuntimeError("standalone Chinese resource probe failed")
        chinese = json.loads(chinese_probe.read_text(encoding="utf-8"))
        if not chinese.get("loaded") or chinese.get("safe_cancel") != "取消" or chinese.get("qt_cancel") != "取消":
            raise RuntimeError("standalone Chinese resource proof is invalid")
        print("standalone-chinese: PASS (actual packaged translation and safe buttons)")
        accounting_probe = Path(data_root) / "accounting.json"
        subprocess.run([str(executable), "--probe-accounting", str(accounting_probe)],
                       cwd=root, env=environment, check=True, timeout=120)
        accounting = json.loads(accounting_probe.read_text(encoding="utf-8"))
        # IAPWS IF97 Table 15, 0.0035 MPa / 300 K. Transform the reference's
        # last-place uncertainty through 1 t of steam and the adopted 0.11 tCO2/GJ.
        expected = Decimal("2549.91145") * Decimal("0.00011")
        tolerance = Decimal("0.000005") * Decimal("0.00011")
        if (accounting["standard_id"] != "gbt_32151_34_2024" or accounting["catalog_count"] != 19
                or not accounting["word_has_if97"] or accounting["unit"] != "tCO2"
                or abs(Decimal(accounting["total"]) - expected) > tolerance):
            raise RuntimeError(f"standalone accounting verification failed: {accounting!r}")
        print(f"standalone-accounting: PASS (Excel → Project → IF97 → Record → Word, {accounting['total']} tCO2)")
        industry_probe = Path(data_root) / "industry-results.json"
        cases = Path(__file__).resolve().parents[1] / "conformance" / "regional"
        subprocess.run([str(executable), "--probe-industries", str(industry_probe), "--industry-cases", str(cases)],
                       cwd=root, env=environment, check=True, timeout=120)
        industries = json.loads(industry_probe.read_text(encoding="utf-8"))
        if len(industries["results"]) != 17 or len(industries["assets"]) != 3:
            raise RuntimeError("standalone annual industry calculation or bundled parameter coverage is incomplete")
        parameter_root = Path(__file__).resolve().parents[1] / "packages" / "standards"
        for name, evidence in industries["assets"].items():
            if hashlib.sha256((parameter_root / name).read_bytes()).hexdigest() != evidence["sha256"]:
                raise RuntimeError(f"standalone parameter resource differs from the source release: {name}")
        print("standalone-industries: PASS (17 exact annual totals; 3 byte-verified parameter assets)")
        for attempt in range(1, starts + 1):
            process = subprocess.Popen(
                [str(executable)],
                cwd=root,
                env=environment,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            try:
                time.sleep(wait_seconds)
                if process.poll() is not None:
                    raise RuntimeError(
                        f"standalone startup {attempt} exited with code {process.returncode}"
                    )
                records = (
                    Path(data_root)
                    / "QingzhouEnergySuite"
                    / "carbon_accounting"
                    / "data"
                    / "records.sqlite"
                )
                projects = (
                    Path(data_root)
                    / "QingzhouEnergySuite"
                    / "carbon_accounting"
                    / "data"
                    / "projects.sqlite"
                )
                logs = (
                    Path(data_root)
                    / "QingzhouEnergySuite"
                    / "carbon_accounting"
                    / "logs"
                    / "application.jsonl"
                )
                if not records.is_file():
                    raise RuntimeError(f"records database missing after startup {attempt}")
                if not projects.is_file():
                    raise RuntimeError(f"projects database missing after startup {attempt}")
                if not logs.is_file():
                    raise RuntimeError(f"structured log missing after startup {attempt}")
            finally:
                if process.poll() is None:
                    process.terminate()
                    try:
                        process.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait(timeout=5)

    print(f"standalone-smoke: PASS ({starts} isolated starts)")


def main() -> int:
    parser = argparse.ArgumentParser(description="Smoke-test a Windows standalone candidate")
    parser.add_argument("artifact", type=Path)
    parser.add_argument("--starts", type=int, default=2)
    args = parser.parse_args()
    smoke(args.artifact, starts=args.starts)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
