"""Publication of a completed temporary export in its destination directory."""

import os
from pathlib import Path


def publish_export_file(staged: Path, target: Path, *, overwrite: bool) -> None:
    """Publish the staged file and let the caller clean up its temporary path."""
    if overwrite:
        os.replace(staged, target)
    elif os.name == "nt":
        os.rename(staged, target)
    else:
        # POSIX rename replaces existing files. Linking claims the name atomically.
        os.link(staged, target)
