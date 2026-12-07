"""Replay mathematical and application boundary probes in an isolated checkout."""
from decimal import Decimal as D, localcontext, ROUND_DOWN, Inexact, Rounded
from copy import deepcopy
import json, sys
from pathlib import Path
sys.path.insert(0,str(Path.cwd()))
from packages.application.reporting.numeric_display import preserve_displayed_nonzero as show
from packages.application.reporting.appendix_b import _display_cell
from packages.application.reporting.software_supplement import software_supplement_display

def probe(index):
    with localcontext() as ctx:
        ctx.rounding = ROUND_DOWN
        if index == 0: return show(D("2.50"), "2.5000") == "2.5000"
        if index == 1: return show(D("-0"), "-0.00") == "-0.00"
        if index == 2: return show(D("1.245e-8"), "0.00") == "1.25E-8"
        if index == 3: return show(D("-1.245e-8"), "-0.00") == "-1.25E-8"
        ctx.prec, ctx.Emin, ctx.Emax = 2, -2, 2
        ctx.traps[Inexact] = ctx.traps[Rounded] = True
        if index == 4: return show(D("9.995e-96"), "0.00") == "1.00E-95"
        if index == 5:
            before = repr(ctx)
            show(D("9.995e-96"), "0.00")
            return repr(ctx) == before
        if index == 6:
            cell = _display_cell("0.000001245", source="来源", detail="审计", unit="t")
            return (cell.value,cell.source,cell.source_detail)==("1.25E-6","来源","审计；展示前完整值：0.000001245 t")
        node = {"software_supplement":{"status":"COMPLETED_POSITIVE","amount_tco2":"0.000001245"}}
        before = deepcopy(node)
        rows, _ = software_supplement_display(node)
        return rows[2][1]=="1.25E-6" and rows[1][1]=="历史未记录" and node==before and software_supplement_display({}) is None

names = ["ordinary","signed_zero","positive_tie","negative_tie","ambient_pressure","context_preserved","appendix_b","software_and_history"]
results = {}
for i,name in enumerate(names):
    try: results[name] = bool(probe(i))
    except Exception as exc: results[name] = type(exc).__name__
print(json.dumps(results))
