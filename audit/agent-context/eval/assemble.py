"""Verify the first four responses against the frozen anonymous judging inputs."""

import argparse
import difflib
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory

from mediate import CONDITIONS, P, TARGET, git, request_body, setup


ALIASES = {"t1": "kestrel", "t2": "linden", "t3": "heron", "t4": "aspen"}


def load(relative):
    return json.loads((P / relative).read_text(encoding="utf8"))


def equal(actual, expected, what):
    if actual != expected:
        raise ValueError(f"{what} differs from the frozen evidence")


def original_answer(trial):
    raw = (P / "raw" / (trial + ".txt")).read_text(encoding="utf8")
    match = re.fullmatch(r"```python\n(.*?)^```\n\n([^\n]+)\n?", raw, re.S | re.M)
    if match is None or not match[1].endswith("\n") or "```" in match[1]:
        raise ValueError(f"{trial}: expected one Python block followed by the author's context report")
    return match[1], match[2]


def probes(checkout):
    result = subprocess.run(
        [sys.executable, "-B", str(P / "probes.py")], cwd=checkout, check=True,
        stdout=subprocess.PIPE, encoding="utf8",
    )
    return json.loads(result.stdout)


def replay_requests(trial, repository, transcript, logs):
    ref = transcript["fixture"]
    requests = transcript["requests"]
    if not 1 <= len(requests) <= 13:
        raise ValueError(f"{trial}: invalid request count")
    full_rows = []
    for index, request in enumerate(requests):
        path = request["path"]
        equal(path == "initial", index == 0, trial + " request order")
        body = request_body(repository, ref, path, request["start"], request["count"])
        data = body.encode()
        equal(len(data), request["length"], trial + " read length")
        equal(hashlib.sha256(data).hexdigest(), request["sha256"], trial + " read hash")
        full_rows.append(dict(request, body=body))
    if logs is not None:
        rows = (logs / (trial + ".jsonl")).read_text(encoding="utf8").splitlines()
        equal(full_rows, [json.loads(row) for row in rows], trial + " original mediator log")
    return len(requests)


def replay(lab, logs):
    repository = setup(lab)
    bundle = load("anonymous/artifacts.json")
    equal(set(bundle), set(ALIASES.values()), "anonymous roster")
    control = load("control.json")
    for trial, alias in ALIASES.items():
        transcript = load(f"transcripts/{trial}.json")
        ref = "fixture-" + CONDITIONS[trial]
        equal(transcript["anonymous"], alias, trial + " alias")
        equal(transcript["fixture"], ref, trial + " condition")
        for field, revision in (("commit", ref), ("tree", ref + "^{tree}")):
            equal(git("rev-parse", revision, repo=repository).decode().strip(), transcript[field], trial + " " + field)
        reads = replay_requests(trial, repository, transcript, logs)
        source, report = original_answer(trial)
        equal(report, transcript["context_report"], trial + " context statement")
        equal(hashlib.sha256(source.encode()).hexdigest(), transcript["final_module_sha256"], trial + " module")
        old = git("show", ref + ":" + TARGET, repo=repository).decode("utf8")
        patch = "".join(difflib.unified_diff(old.splitlines(True), source.splitlines(True),
                                             "a/" + TARGET, "b/" + TARGET))
        directory = P / "anonymous" / alias
        equal(patch, (directory / "change.diff").read_text(encoding="utf8"), trial + " anonymous patch")
        equal(patch, bundle[alias]["diff"], trial + " judge patch")

        # The checkout is private to this trial. A fresh interpreter reads each variant.
        folder = lab / alias
        git("worktree", "add", "--quiet", "--detach", str(folder), ref, repo=repository)
        equal(probes(folder), control, trial + " fault control")
        (folder / TARGET).write_bytes(source.encode())
        scores = probes(folder)
        equal(scores, load(f"anonymous/{alias}/probes.json"), trial + " anonymous probes")
        equal(scores, bundle[alias]["probes"], trial + " judge probes")
        print(f"{trial} {alias}: {reads} reads; raw response, patch, control and {len(scores)} probes verified", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--original-logs", type=Path, help="also match every original trial input body")
    args = parser.parse_args()
    with TemporaryDirectory(prefix="ghg-independent-replay-") as temp:
        replay(Path(temp), args.original_logs)
