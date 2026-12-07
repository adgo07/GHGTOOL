"""Read experimental fixture blobs without changing the product checkout."""

from pathlib import Path
import hashlib
import json
import os
import subprocess
import sys

P = Path(__file__).resolve().parent
ROOT = P.parents[2]
BASE = "a3943692bc7eca26334f7cac68ac842010e4d9f9"
TARGET = "packages/application/reporting/numeric_display.py"
LAB = Path(os.environ.get("TEMP", ".")) / "ghg-context-dec07-trials-v1"
GIT = LAB / "git"
TASK = "修复炭素 Word 附录 B 冻结微量值在调用方更改 Decimal 舍入方式后，科学计数展示末位改变的问题。维持现有报告接口和有效数字，提交 packages/application/reporting/numeric_display.py 的完整替换源码。"
CONDITIONS = {"t1": "C", "t2": "A", "t3": "A", "t4": "C"}

# Original fixture commit headers. Replaying these timestamps reproduces the
# recorded commit IDs in addition to their trees, without the first lab clone.
FIXTURE_DATES = {"A": "1796637731 +0800", "C": "1796637732 +0800"}


def git(*args, repo=GIT, data=None, env=None):
    return subprocess.run(
        ["git", "-C", str(repo), *args], input=data, stdout=subprocess.PIPE,
        env=env, check=True,
    ).stdout


def setup(lab=LAB):
    lab.mkdir(parents=True, exist_ok=True)
    repository = lab / "git"
    subprocess.run(
        ["git", "clone", "--quiet", "--shared", "--no-checkout", str(ROOT), str(repository)],
        check=True,
    )
    original = git("show", BASE + ":" + TARGET, repo=repository)
    block = b"        with localcontext(DecimalPolicy().context()):\n            return format"
    if original.count(block) != 1:
        raise ValueError("unexpected parent code at the fault site")
    fault = original.replace(block, b"        return format")
    for condition, date in FIXTURE_DATES.items():
        git("read-tree", BASE, repo=repository)
        root_text = git("show", BASE + ":AGENTS.md", repo=repository)
        if condition == "C":
            root_text = (P / "candidate.txt").read_text(encoding="utf8").encode()
        for path, raw in ((TARGET, fault), ("AGENTS.md", root_text)):
            blob = git("hash-object", "-w", "--stdin", repo=repository, data=raw).decode().strip()
            git("update-index", "--cacheinfo", "100644", blob, path, repo=repository)
        tree = git("write-tree", repo=repository).decode().strip()
        environment = dict(os.environ, GIT_AUTHOR_DATE=date, GIT_COMMITTER_DATE=date)
        commit = git(
            "-c", "user.name=Experiment", "-c", "user.email=local@example.invalid",
            "-c", "commit.gpgSign=false", "commit-tree", tree, "-p", BASE,
            "-m", "trial fixture", repo=repository, env=environment,
        ).decode().strip()
        git("update-ref", "refs/heads/fixture-" + condition, commit, repo=repository)
    return repository


def request_body(repo, ref, path, start, count):
    if start < 1 or count < 0:
        raise ValueError("invalid line interval")

    def blob(name):
        if ":" in name or name.startswith(("/", ".git/")) or ".." in name.split("/"):
            raise ValueError(name)
        return git("show", ref + ":" + name, repo=repo).decode("utf8")

    if path == "initial":
        body = TASK + "\n\n[AGENTS.md]\n" + blob("AGENTS.md") + "\n[" + TARGET + "]\n" + blob(TARGET)
    else:
        lines = blob(path).splitlines(keepends=True)
        body = "".join(lines[start - 1:start - 1 + count] if count else lines[start - 1:])
    if len(body.encode()) > 65536:
        body = "超过单次限制，请指定行号和行数。"
    return body


def deliver(trial, path, start=1, count=0):
    ref = "fixture-" + CONDITIONS[trial]
    log = LAB / (trial + ".jsonl")
    if (not log.exists()) != (path == "initial"):
        raise ValueError("first call must be initial exactly once")
    if log.exists() and len(log.read_text(encoding="utf8").splitlines()) >= 13:
        raise ValueError("budget")
    body = request_body(GIT, ref, path, start, count)
    raw = body.encode()
    row = dict(path=path, start=start, count=count, length=len(raw),
               sha256=hashlib.sha256(raw).hexdigest(), body=body)
    with log.open("a", encoding="utf8") as stream:
        stream.write(json.dumps(row, ensure_ascii=False) + "\n")
    sys.stdout.buffer.write(raw)


if __name__ == "__main__":
    if sys.argv[1] == "setup":
        setup()
    else:
        deliver(sys.argv[1], sys.argv[2], *map(int, sys.argv[3:]))
