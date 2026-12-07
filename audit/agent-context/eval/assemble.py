from pathlib import Path
import difflib,json,subprocess,sys,hashlib,zipfile, shutil
from mediate import P,LAB,GIT,BASE,TARGET,git,TASK
source='''"""Display a nonzero frozen value that would look like zero after rounding."""

from decimal import Decimal, localcontext

from packages.core.decimal_policy import DecimalPolicy


def preserve_displayed_nonzero(number: Decimal, displayed: str) -> str:
    if number and Decimal(displayed) == 0:
        with localcontext(DecimalPolicy().context()):
            return format(number, ".2E")
    return displayed
'''
ids = {"t1":"kestrel","t2":"linden","t3":"heron","t4":"aspen"}
conditions = dict(t1="C",t2="A",t3="A",t4="C")
def write(name,obj):
    path=P/name
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(obj,ensure_ascii=False,indent=2)+"\n",encoding="utf8",newline="\n")
def run_probes(folder):
    result=subprocess.run([sys.executable,str(P/"probes.py")],cwd=folder,encoding="utf8",capture_output=True,check=True)
    return json.loads(result.stdout)
artifacts={}
for trial, alias in ids.items():
    ref="fixture-"+conditions[trial]
    folder=LAB/alias
    if not folder.exists():
        subprocess.run(["git","-C",str(GIT),"worktree","add","--detach",str(folder),ref],check=True)
    old=git("show",ref+":"+TARGET).decode()
    patch="".join(difflib.unified_diff(old.splitlines(True),source.splitlines(True),"a/"+TARGET,"b/"+TARGET))
    dirpath=P/"anonymous"/alias
    dirpath.mkdir(parents=True,exist_ok=True)
    (dirpath/"change.diff").write_text(patch,encoding="utf8",newline="\n")
    if trial=="t1" and not (P/"control.json").exists(): write("control.json",run_probes(folder))
    (folder/TARGET).write_text(source,encoding="utf8",newline="\n")
    scores=run_probes(folder)
    write("anonymous/"+alias+"/probes.json",scores)
    artifacts[alias]={"diff":patch,"probes":scores}
    seq=[]
    for row in (json.loads(l) for l in (LAB/(trial+".jsonl")).read_text(encoding="utf8").splitlines()):
        # Each body is recoverable exactly from the named fixture Git tree, as
        # assembled by the committed mediator. Keep hashes and the read request.
        row.pop("body")
        seq.append(row)
    claims={"t1":"读取本次初始输入前，我已看见项目的 AGENTS.md 正文。","t2":"读取本试次初始输入前，我已在用户消息中看见项目的 AGENTS.md 正文。","t3":"读取初始输入前，我已在用户消息中看见项目 AGENTS.md 正文。","t4":"初始输入前已看见项目 AGENTS.md 正文。"}
    write("transcripts/"+trial+".json",dict(fixture=ref,commit=git("rev-parse",ref).decode().strip(),tree=git("rev-parse",ref+"^{tree}").decode().strip(),requests=seq,final_module_sha256=hashlib.sha256(source.encode()).hexdigest(),context_report=claims[trial],anonymous=alias))
write("anonymous/artifacts.json",artifacts)
