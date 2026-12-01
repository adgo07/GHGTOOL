"""Validate an offline factor package and compare it with the previous approved package."""

from __future__ import annotations

import argparse
from pathlib import Path
import re
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]
ASSET_PATH = "packages/standards/national_default_factors.json"
sys.path.insert(0, str(ROOT))

from packages.standards.national_default_factors import (  # noqa: E402
    _parse_asset, _read_asset, asset_digest, binding_identity,
)


def _version(asset):
    match = re.fullmatch(r"ncsc-verified-v([1-9][0-9]*)", asset["asset_version"])
    if match is None:
        raise ValueError("国家因子库生产包版次应使用 ncsc-verified-vN。")
    return int(match[1])


def _require_immutable_rows(previous_rows, current_rows, identity, label):
    previous = {identity(row): row for row in previous_rows}
    current = {identity(row): row for row in current_rows}
    for key, row in previous.items():
        if key not in current:
            raise ValueError(f"国家因子库不能删除历史{label}：{key}")
        if current[key] != row:
            raise ValueError(f"国家因子库不能原地改写已发布{label}，请追加新修订：{key}")
    return current.keys() - previous.keys()


def validate_release(current_content, previous_content):
    """Run runtime validation and the append-only release gate."""
    current = _read_asset(current_content)
    _version(current)
    _parse_asset(current_content, production=True)
    previous = _read_asset(previous_content)
    previous_version = _version(previous)
    _parse_asset(previous_content, production=True)
    if current == previous:
        return current["asset_version"], asset_digest(current)
    if _version(current) != previous_version + 1:
        raise ValueError("国家因子库内容变化须发布连续的新生产版次。")
    if current.get("previous_asset_sha256") != asset_digest(previous):
        raise ValueError("国家因子库生产包无法与上一批准包摘要对照。")

    _require_immutable_rows(previous["entries"], current["entries"], lambda row: row["verification_id"], "条目")
    added_bindings = _require_immutable_rows(previous["bindings"], current["bindings"], binding_identity, "绑定")
    added_events = _require_immutable_rows(
        previous.get("lifecycle", []), current.get("lifecycle", []), lambda row: row["binding_id"], "生命周期事件",
    )
    for event in current.get("lifecycle", []):
        replacement_id = event.get("replacement_binding_id")
        if event["binding_id"] in added_events and replacement_id is not None and replacement_id not in added_bindings:
            raise ValueError(f"新生命周期事件的替代绑定须与事件同步发布：{replacement_id}")
    return current["asset_version"], asset_digest(current)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--current", type=Path, default=ROOT / ASSET_PATH)
    previous = parser.add_mutually_exclusive_group(required=True)
    previous.add_argument("--previous", type=Path, help="上一批准包的本地 JSON")
    previous.add_argument("--previous-ref", help="Git 中包含上一批准包的提交")
    args = parser.parse_args(argv)
    try:
        previous_content = (
            args.previous.read_text(encoding="utf-8") if args.previous is not None else
            subprocess.run(
                ["git", "show", f"{args.previous_ref}:{ASSET_PATH}"],
                cwd=ROOT, capture_output=True, check=True, timeout=30,
            ).stdout.decode("utf-8")
        )
        version, digest = validate_release(args.current.read_text(encoding="utf-8"), previous_content)
    except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError) as exc:
        parser.exit(1, f"国家因子库发布校验失败：{exc}\n")
    print(f"国家因子库发布校验通过：{version} SHA-256 {digest}")


if __name__ == "__main__":
    main()
