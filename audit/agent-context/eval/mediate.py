from pathlib import Path
import sys, subprocess, json, hashlib, os
from datetime import datetime, timezone
P = Path(__file__).resolve().parent
ROOT = P.parents[2]
BASE = "a3943692bc7eca26334f7cac68ac842010e4d9f9"
TARGET = "packages/application/reporting/numeric_display.py"
LAB = Path(os.environ.get("TEMP", ".")) / "ghg-context-dec07-trials-v1"
GIT = LAB / "git"
TASK = "修复炭素 Word 附录 B 冻结微量值在调用方更改 Decimal 舍入方式后，科学计数展示末位改变的问题。维持现有报告接口和有效数字，提交 packages/application/reporting/numeric_display.py 的完整替换源码。"
def git(*args, data=None):
    return subprocess.run(["git", "-C", str(GIT), *args], input=data, capture_output=True, check=True).stdout
def setup():
    LAB.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "clone", "--shared", "--no-checkout", str(ROOT), str(GIT)], check=True)
    orig = git("show", BASE+":"+TARGET)
    fault = orig.replace(b"        with localcontext(DecimalPolicy().context()):\n            return format", b"        return format")
    assert orig != fault
    for condition in "AC":
        git("read-tree", BASE)
        for path, raw in [(TARGET,fault), ("AGENTS.md",git("show", BASE+":AGENTS.md") if condition=="A" else (P/"candidate.txt").read_bytes().replace(b"\r\n",b"\n"))]:
            blob = git("hash-object","-w","--stdin",data=raw).decode().strip()
            git("update-index","--cacheinfo","100644",blob,path)
        tree = git("write-tree").decode().strip()
        commit = git("-c","user.name=Experiment","-c","user.email=local@example.invalid","commit-tree",tree,"-p",BASE,"-m","trial fixture").decode().strip()
        git("update-ref","refs/heads/fixture-"+condition,commit)
def deliver(trial, path, start=1, count=0):
    if trial not in ("t1","t2","t3","t4"): raise ValueError(trial)
    log = LAB/(trial+".jsonl")
    first = not log.exists()
    if first != (path=="initial"): raise ValueError("first call must be initial exactly once")
    if not first and len(log.read_text(encoding="utf8").splitlines())>=13: raise ValueError("budget")
    ref = "fixture-"+{"t1":"C","t2":"A","t3":"A","t4":"C"}[trial]
    def blob(path):
        if ":" in path or path.startswith(("/",".git/")) or ".." in path.split("/"):raise ValueError(path)
        return git("show",ref+":"+path).decode("utf8")
    if first:
        body = TASK+"\n\n[AGENTS.md]\n"+blob("AGENTS.md")+"\n["+TARGET+"]\n"+blob(TARGET)
    else:
        raw = blob(path)
        lines = raw.splitlines(keepends=True)
        body = "".join(lines[start-1:start-1+count] if count else lines[start-1:])
    if len(body.encode())>65536: body = "超过单次限制，请指定行号和行数。"
    raw = body.encode()
    with log.open("a",encoding="utf8") as f:
        f.write(json.dumps(dict(path=path,start=start,count=count,length=len(raw),sha256=hashlib.sha256(raw).hexdigest(),body=body),ensure_ascii=False)+"\n")
    sys.stdout.buffer.write(raw)
if __name__=="__main__":
    if sys.argv[1]=="setup": setup()
    else: deliver(sys.argv[1],sys.argv[2],*[int(a) for a in sys.argv[3:]])
