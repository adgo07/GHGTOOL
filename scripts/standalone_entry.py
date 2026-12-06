"""PyInstaller launcher for the desktop app and its release diagnostics."""

from __future__ import annotations


def main(*, built_standard_profile: str | None = None):
    from apps.carbon_accounting_desktop.app import main as desktop_main
    return desktop_main(built_standard_profile=built_standard_profile)


def entry(*, built_standard_profile: str | None = None) -> int:
    from scripts.standalone_probes import run_probe_if_requested

    probe_status = run_probe_if_requested(built_standard_profile=built_standard_profile)
    if probe_status is not None:
        return probe_status
    if built_standard_profile is None:
        return main()
    return main(built_standard_profile=built_standard_profile)


if __name__ == "__main__":
    raise SystemExit(entry())
