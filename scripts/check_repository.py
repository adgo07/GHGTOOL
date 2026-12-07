"""Check the checkout identity before work, or an Actions checkout before testing."""

from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
import re
import subprocess


def git(root: Path, *args: str) -> str:
    return subprocess.check_output(["git", "-C", str(root), *args], text=True, encoding="utf-8").strip()


def check_origin(root: Path, repository: str) -> None:
    remote = git(root, "remote", "get-url", "origin")
    pattern = rf"(?:https://github\.com/|(?:ssh://git@github\.com/|git@github\.com:)){re.escape(repository)}(?:\.git)?/?"
    if not re.fullmatch(pattern, remote, re.IGNORECASE):
        raise ValueError(f"origin must identify github.com/{repository}")


def issue_ids(document: str) -> set[str]:
    identifiers = re.findall(r"^### (GHG-[A-Z0-9-]+)\b", document, re.MULTILINE)
    duplicates = [identifier for identifier, count in Counter(identifiers).items() if count > 1]
    if duplicates or not identifiers:
        raise ValueError(f"issue register has missing or duplicate identifiers: {duplicates}")
    return set(identifiers)


def check_changes(root: Path, previous: str) -> None:
    base = git(root, "rev-parse", "--verify", "--end-of-options", f"{previous}^{{commit}}")
    register = "STANDARD_ISSUES_REGISTER.md"
    missing = issue_ids(git(root, "show", f"{base}:{register}")) - issue_ids(
        (root / register).read_text(encoding="utf-8")
    )
    if missing:
        raise ValueError(f"registered issue identifiers disappeared: {sorted(missing)}")
    changes = git(root, "diff", "--no-renames", "--name-only", "--diff-filter=DMT", base, "--", "计算表/")
    if changes:
        raise ValueError(f"tracked user reference files changed: {changes}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start", action="store_true", help="fetch and verify the starting HEAD is current main")
    parser.add_argument("--central", type=Path, help="verify a local Qingzhou-contracts checkout and its frozen documents")
    parser.add_argument("--previous-ref", help="check protected paths and issue identifiers against this baseline")
    args = parser.parse_args()
    root = Path(git(Path.cwd(), "rev-parse", "--show-toplevel"))
    check_origin(root, "adgo07/GHGTOOL")
    if args.start:
        git(root, "fetch", "origin")
        head_ref = git(root, "ls-remote", "--symref", "origin", "HEAD").splitlines()
        if "ref: refs/heads/main\tHEAD" not in head_ref:
            raise ValueError("remote default branch must be main")
        if git(root, "rev-parse", "HEAD") != git(root, "rev-parse", "origin/main"):
            raise ValueError("start the task branch at origin/main; existing work was preserved")
    print(root, git(root, "branch", "--show-current") or "(detached)", git(root, "rev-parse", "HEAD"), sep="\n")
    print(git(root, "status", "--short"))
    if args.previous_ref:
        check_changes(root, args.previous_ref)
    if args.central:
        check_origin(args.central, "adgo07/Qingzhou-contracts")
        lock = json.loads((root / "platform-lock.json").read_text(encoding="utf-8"))
        for entry in lock.values():
            if isinstance(entry, dict) and entry.get("status") == "FROZEN":
                git(args.central, "cat-file", "-e", f"{lock['commit_sha']}:{entry['document']}")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, subprocess.CalledProcessError) as error:
        raise SystemExit(str(error)) from error
