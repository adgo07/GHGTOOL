"""Smoke-test a Windows onedir candidate in an isolated user-data directory."""

from __future__ import annotations

import argparse
import json
import hashlib
import os
import subprocess
import sys
import tempfile
import time
from decimal import Decimal
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from apps.carbon_accounting_desktop.release_info import DATA_SUBDIRECTORY, EXECUTABLE_NAME, LOG_SUBDIRECTORY


APP_NAME = f"{EXECUTABLE_NAME}.exe"
ANNUAL_PARAMETER_ASSETS = {
    "grid_2015_parameters.json",
    "energy_gwp_parameters.json",
    "regional_gwp_parameters.json",
    "industry_fluorinated_gwp.json",
    "national_default_factors.json",
    "annual_factor_library.json",
    "power_2015_fuel_parameters.json",
    "cold_store_refrigerants.json",
}


def _run_probe(executable, flag, output, environment, *, timeout, extra_args=()):
    result = subprocess.run(
        [str(executable), flag, str(output), *extra_args],
        cwd=executable.parent, env=environment, capture_output=True, timeout=timeout,
    )
    if result.returncode:
        error_file = output.with_suffix(".error.txt")
        detail = (error_file.read_text(encoding="utf-8") if error_file.is_file()
                  else result.stderr.decode(errors="replace").strip())
        raise RuntimeError(f"{flag} failed with exit code {result.returncode}. {detail}")
    if not output.is_file():
        raise RuntimeError(f"{flag} did not write its proof file")


def smoke(artifact: str | Path, *, starts: int = 2, wait_seconds: float = 90.0) -> None:
    if os.name != "nt":
        raise RuntimeError("standalone smoke test must run on Windows")
    root = Path(artifact).resolve()
    executable = root / APP_NAME
    if not executable.is_file():
        raise FileNotFoundError(executable)

    manifest = json.loads((root / "build-manifest.json").read_text(encoding="utf-8"))
    profile = manifest.get("standard_profile", "full")
    if profile not in {"full", "carbon-material", "building-gypsum"}:
        raise RuntimeError(f"unknown packaged standard profile: {profile}")
    source_factor_asset = Path(__file__).resolve().parents[1] / "packages" / "standards" / "national_default_factors.json"
    national_factors_sha256 = hashlib.sha256(source_factor_asset.read_bytes()).hexdigest()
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
        _run_probe(executable, "--probe-images", image_probe, environment, timeout=30)
        images = json.loads(image_probe.read_text(encoding="utf-8"))
        if set(images) != {"branding/qingzhou_logo.png", "icons/home.svg"} or any(
            len(size) != 2 or min(size) <= 0 for size in images.values()
        ):
            raise RuntimeError("standalone PNG/SVG resource proof is invalid")
        print("standalone-images: PASS (PNG/SVG)")
        chinese_probe = Path(data_root) / "chinese-resources.json"
        _run_probe(executable, "--probe-chinese", chinese_probe, environment, timeout=30)
        chinese = json.loads(chinese_probe.read_text(encoding="utf-8"))
        if not chinese.get("loaded") or chinese.get("safe_cancel") != "取消" or chinese.get("qt_cancel") != "取消":
            raise RuntimeError("standalone Chinese resource proof is invalid")
        print("standalone-chinese: PASS (actual packaged translation and safe buttons)")
        if profile != "building-gypsum":
            accounting_probe = Path(data_root) / "accounting.json"
            _run_probe(executable, "--probe-accounting", accounting_probe, environment, timeout=120)
            accounting = json.loads(accounting_probe.read_text(encoding="utf-8"))
            # IAPWS IF97 Table 15, 0.0035 MPa / 300 K. Transform the reference's
            # last-place uncertainty through 1 t of steam and the synthetic measured 0.143 tCO2/GJ.
            expected = Decimal("2549.91145") * Decimal("0.000143")
            tolerance = Decimal("0.000005") * Decimal("0.000143")
            if (accounting["standard_id"] != "gbt_32151_34_2024" or accounting["catalog_count"] != 53
                    or not accounting["word_has_if97"] or accounting["unit"] != "tCO2"
                    or accounting["unconfirmed_power_blocked"] is not True
                    or accounting.get("national_catalog_checks") != {
                        "bound_2023_electricity": True, "unbound_coal_reference": True,
                    }
                    or accounting["national_factors_sha256"] != national_factors_sha256
                    or abs(Decimal(accounting["total"]) - expected) > tolerance):
                raise RuntimeError(f"standalone accounting verification failed: {accounting!r}")
            print(f"standalone-accounting: PASS (Excel -> Project -> IF97 -> Record -> Word, {accounting['total']} tCO2)")
            print("standalone-factor-directory: PASS (bundled electricity binding and browse-only coal entry)")
        if profile == "building-gypsum":
            gypsum_probe = Path(data_root) / "gypsum-accounting.json"
            _run_probe(executable, "--probe-gypsum", gypsum_probe, environment, timeout=120)
            gypsum = json.loads(gypsum_probe.read_text(encoding="utf-8"))
            report = gypsum_probe.with_suffix(".docx")
            if (gypsum["standard_id"] != "gbt_32151_39_2025" or gypsum["standard_version"] != "2025"
                    or not gypsum["record_id"] or Decimal(gypsum["total"]) != Decimal("5.30")
                    or not gypsum["unverified_legacy_power_blocked"]
                    or gypsum["national_factors_sha256"] != national_factors_sha256
                    or gypsum["unit"] != "tCO₂" or gypsum["word"] != report.name or not report.is_file()):
                raise RuntimeError(f"standalone gypsum verification failed: {gypsum!r}")
            print(f"standalone-gypsum: PASS (Excel -> Project -> Record -> Word, {gypsum['total']} tCO2)")
        if profile == "full":
            industry_probe = Path(data_root) / "industry-results.json"
            cases = Path(__file__).resolve().parents[1] / "conformance" / "regional"
            _run_probe(executable, "--probe-industries", industry_probe, environment, timeout=120,
                       extra_args=("--industry-cases", str(cases)))
            industries = json.loads(industry_probe.read_text(encoding="utf-8"))
            if len(industries["results"]) != 51 or set(industries["assets"]) != ANNUAL_PARAMETER_ASSETS:
                raise RuntimeError("standalone annual industry calculation or bundled parameter coverage is incomplete")
            statuses = [item["status"] for item in industries["results"].values()]
            completed = statuses.count("COMPLETED")
            blocked = sum("source_guard" in item for item in industries["results"].values())
            pending = {sid for sid, item in industries["results"].items() if item["status"] == "AWAITING_VERIFIED_POSITIVE"}
            if (completed, blocked, pending) != (51, 19, set()):
                raise RuntimeError(f"standalone annual verification missing expected results: {(completed, blocked, pending)}")
            parameter_root = Path(__file__).resolve().parents[1] / "packages" / "standards"
            for name, evidence in industries["assets"].items():
                if hashlib.sha256((parameter_root / name).read_bytes()).hexdigest() != evidence["sha256"]:
                    raise RuntimeError(f"standalone parameter resource differs from the source release: {name}")
            print(f"standalone-industries: {completed} exact annual totals; {blocked} confirmed source blocks; "
                  f"{len(ANNUAL_PARAMETER_ASSETS)} byte-verified parameter assets")
        for attempt in range(1, starts + 1):
            user_root = Path(data_root) / f"startup-{attempt}"
            user_root.mkdir()
            database_dir = user_root.joinpath(*DATA_SUBDIRECTORY)
            records = database_dir / "records.sqlite"
            projects = database_dir / "projects.sqlite"
            logs = user_root.joinpath(*LOG_SUBDIRECTORY, "application.jsonl")
            start = time.monotonic()
            process = subprocess.Popen(
                [str(executable)],
                cwd=root,
                env=dict(environment, LOCALAPPDATA=str(user_root)),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            try:
                while True:
                    if process.poll() is not None:
                        raise RuntimeError(f"standalone startup {attempt} exited with code {process.returncode}")
                    if (records.is_file() and projects.is_file() and logs.is_file()
                            and "application_started" in logs.read_text(encoding="utf-8")):
                        print(f"standalone startup {attempt}: {time.monotonic() - start:.1f}s to window and databases")
                        break
                    if time.monotonic() - start >= wait_seconds:
                        raise RuntimeError(f"standalone startup {attempt}: window and databases not ready in {wait_seconds}s")
                    time.sleep(0.2)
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
