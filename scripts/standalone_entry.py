"""PyInstaller entry point and isolated G08 image-resource probe."""
from __future__ import annotations
import json
import argparse
import sys
import traceback
from pathlib import Path

def main(*, built_standard_profile: str | None = None):
    from apps.carbon_accounting_desktop.app import main as desktop_main
    return desktop_main(built_standard_profile=built_standard_profile)


def verify_image_resources() -> dict[str, list[int]]:
    """Decode actual PNG/SVG assets without opening a native window or database."""
    from importlib.resources import files
    from PySide6.QtGui import QPixmap
    from PySide6.QtWidgets import QApplication
    if QApplication.instance() is None:
        raise RuntimeError("image probe requires an application context")
    result = {}
    for relative in ("branding/qingzhou_logo.png", "icons/home.svg"):
        image = QPixmap(str(files("resources").joinpath(*relative.split("/"))))
        if image.isNull() or image.width() <= 0 or image.height() <= 0:
            raise RuntimeError(f"standalone image resource failed to load: {relative}")
        result[relative] = [image.width(), image.height()]
    return result


def verify_chinese_resources() -> dict:
    from PySide6.QtCore import QCoreApplication
    from PySide6.QtWidgets import QApplication
    from packages.ui.chinese import initialize_chinese
    from packages.ui.dialogs import MessageBox
    status = initialize_chinese(QApplication.instance())
    if not status["loaded"]:
        raise RuntimeError(f"packaged Chinese initialization failed: {status}")
    if getattr(sys, "frozen", False) and not Path(status["path"]).resolve().is_relative_to(Path(sys._MEIPASS).resolve()):
        raise RuntimeError("translation is outside the actual package")
    translated = QCoreApplication.translate("QPlatformTheme", "Cancel")
    if translated != "取消":
        raise RuntimeError("Qt Cancel translation was not installed")
    box = MessageBox()
    button = box.addButton(MessageBox.StandardButton.Cancel)
    if button.text() != "取消":
        raise RuntimeError("packaged safe Cancel button is not Chinese")
    return {"loaded": True, "qt_cancel": translated, "safe_cancel": button.text()}


def entry(*, built_standard_profile: str | None = None) -> int:
    if any(flag in sys.argv[1:] for flag in (
        "--probe-images", "--probe-chinese", "--probe-accounting", "--probe-gypsum", "--probe-industries",
    )):
        parser = argparse.ArgumentParser(description="Isolated standalone diagnostics")
        group = parser.add_mutually_exclusive_group(required=True)
        group.add_argument("--probe-images", type=Path)
        group.add_argument("--probe-chinese", type=Path)
        group.add_argument("--probe-accounting", type=Path)
        group.add_argument("--probe-gypsum", type=Path)
        group.add_argument("--probe-industries", type=Path)
        parser.add_argument("--industry-cases", type=Path)
        args = parser.parse_args()
        if bool(args.probe_industries) != bool(args.industry_cases):
            parser.error("--probe-industries requires --industry-cases")
        if args.probe_industries and built_standard_profile is not None:
            parser.error("--probe-industries requires the full build")
        if args.probe_accounting and built_standard_profile == "building-gypsum":
            parser.error("--probe-accounting requires the carbon-material implementation")
        if args.probe_gypsum and built_standard_profile != "building-gypsum":
            parser.error("--probe-gypsum requires the building-gypsum build")
        output = args.probe_images or args.probe_chinese or args.probe_accounting or args.probe_gypsum or args.probe_industries
        try:
            _write_probe_result(args, built_standard_profile, output)
        except Exception:
            # A windowed PyInstaller executable opens a modal traceback on an
            # unhandled exception. Automated diagnostics must exit unattended.
            detail = traceback.format_exc()
            if sys.stderr is not None:
                try:
                    print(detail, file=sys.stderr)
                except (OSError, ValueError):
                    pass
            try:
                with output.with_suffix(".error.txt").open("x", encoding="utf-8") as stream:
                    stream.write(detail)
            except OSError:
                pass  # The output directory itself may be inaccessible.
            return 1
        return 0
    if built_standard_profile is None:
        return main()
    return main(built_standard_profile=built_standard_profile)


def _write_probe_result(args, built_standard_profile, output: Path) -> None:
    if args.probe_industries:
        from scripts.standalone_industry_probe import verify_industries
        result = verify_industries(args.industry_cases)
    elif args.probe_gypsum:
        from scripts.standalone_gypsum_probe import verify_gypsum
        result = verify_gypsum(output.with_suffix(".docx"))
    else:
        from PySide6.QtWidgets import QApplication
        application = QApplication.instance() or QApplication([])
        if args.probe_accounting:
            from scripts.standalone_accounting_probe import verify_accounting
            result = verify_accounting(built_standard_profile or "full")
        else:
            result = verify_image_resources() if args.probe_images else verify_chinese_resources()
    with Path(output).open("x", encoding="utf-8") as stream:
        json.dump(result, stream)


if __name__ == "__main__":
    raise SystemExit(entry())
