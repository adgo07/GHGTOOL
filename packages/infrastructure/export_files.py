"""Publication of a completed temporary export in its destination directory."""

from contextlib import contextmanager
import logging
import os
from pathlib import Path
from typing import BinaryIO
from uuid import uuid4


_LOGGER = logging.getLogger(__name__)


def publish_export_file(staged: Path, target: Path, *, overwrite: bool) -> None:
    """Publish the staged file and let the caller clean up its temporary path."""
    if overwrite:
        os.replace(staged, target)
    elif os.name == "nt":
        os.rename(staged, target)
    else:
        # POSIX rename replaces existing files. Linking claims the name atomically.
        os.link(staged, target)


def open_exclusive_export_temporary_file(
    directory: Path, prefix: str, *, delete_on_close: bool = False,
) -> tuple[Path, BinaryIO]:
    """Open a sibling temporary file and retry only a filename collision."""
    flags = getattr(os, "O_TEMPORARY", 0) if delete_on_close else 0

    def opener(path: str, mode_flags: int) -> int:
        return os.open(path, mode_flags | flags, 0o600)

    for attempt in range(3):
        path = directory / f"{prefix}{uuid4().hex}.tmp"
        try:
            return path, open(path, "xb", opener=opener)
        except FileExistsError:
            if attempt == 2:
                raise


def write_report_atomically(path: Path, content: bytes, *, overwrite: bool = True) -> None:
    """Publish a target only after the complete report has been written."""
    with _staged_report(path, content) as temporary_path:
        publish_export_file(temporary_path, path, overwrite=overwrite)


@contextmanager
def _staged_report(path: Path, content: bytes):
    temporary_path: Path | None = None
    try:
        temporary_path, temporary_file = open_exclusive_export_temporary_file(path.parent, ".ghg-report-")
        with temporary_file:
            temporary_file.write(content)
            temporary_file.flush()
        yield temporary_path
    finally:
        if temporary_path is not None:
            try:
                temporary_path.unlink(missing_ok=True)
            except OSError:
                _LOGGER.exception("Unable to remove temporary report file %s", temporary_path)


@contextmanager
def stage_report(path: Path, content: bytes, *, overwrite: bool):
    """Provide the publication callback while its temporary file is available."""
    with _staged_report(path, content) as temporary_path:
        yield lambda: publish_export_file(temporary_path, path, overwrite=overwrite)
