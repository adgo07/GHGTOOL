from pathlib import Path
from io import BytesIO
from decimal import Decimal
from dataclasses import replace
from hashlib import sha256
import json,sys,importlib.metadata as md
script_path=Path(__file__).resolve()
if script_path.parent.name != 'rs04' or script_path.parent.parent.name != 'docs':
    raise SystemExit('Expected this script under the repository docs/rs04 directory.')
import argparse
parser=argparse.ArgumentParser(description='Prepare isolated synthetic QA acceptance files.')
parser.add_argument('--output-dir',type=Path,default=Path('tmp/rs04-native'))
args=parser.parse_args()
out=args.output_dir
if out.exists() and any(out.iterdir()):
    raise SystemExit('Refusing to overwrite a nonempty output directory; choose a new isolated --output-dir.')
out.mkdir(parents=True,exist_ok=True)
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from openpyxl import load_workbook
from packages.excel.templates import ExcelTemplateService
from packages.excel.appendix_b import AppendixBWorkbookImporter
from packages.application.carbon_accounting import CarbonAccountingUseCase,CarbonAccountingPreviewUseCase,create_g06_parameter_resolver
from packages.application.catalog_queries import CatalogQueryService
from packages.persistence import SQLiteCatalogRepository,SQLiteRecordRepository,SQLiteProjectWorkspaceRepository,build_catalog_database
from packages.application.project_workspaces import ProjectWorkspaceService
from packages.reference_data import DEFAULT_SOURCE_PATH
from packages.standards.carbon_material import CarbonMaterialCalculator
from packages.application.reporting.model import build_report_model
from packages.infrastructure.reporting import render_report_docx
from tests.exb01_fixture_helper import appendix_b_context

master=ExcelTemplateService.default().read_bytes()
(out/'00-current-v11-blank.xlsx').write_bytes(master)
for name,amount in [('01-valid-heat-external',20),('02-invalid-negative',-1),('03-invalid-formula','=10+10'),('04-invalid-text-number','20')]:
    wb=load_workbook(BytesIO(master))
    for c,v in {'B3':'饱和蒸汽','C3':1,'F3':2800,'H3':'已知焓','I3':'缺省值','J3':'边界外'}.items():wb['B.9'][c]=v
    for c,v in {'B4':'纳入','B5':amount,'B6':'合成QA外部结果'}.items():wb['软件补充'][c]=v
    wb.save(out/(name+'.xlsx'));wb.close()
repo=SQLiteCatalogRepository(build_catalog_database(DEFAULT_SOURCE_PATH,out/'catalog.sqlite'))
calc=CarbonMaterialCalculator(parameter_resolver=create_g06_parameter_resolver(repo))
importer=AppendixBWorkbookImporter(preview_use_case=CarbonAccountingPreviewUseCase(calc),catalog_service=CatalogQueryService(repo))
records=SQLiteRecordRepository(out/'records.sqlite');projects=ProjectWorkspaceService(SQLiteProjectWorkspaceRepository(out/'projects.sqlite'))
summary={'python':sys.version,'executable':sys.executable,'independent_expected':{'heat_GJ':'1000*2800/1000000=2.8','ET_tCO2':'2.8*.11=.308','supplementary_total_tCO2':'.308+20=20.308'},'previews':{}}
for path in sorted(out.glob('0[1-4]*.xlsx')):
    preview=importer.import_preview(path,context=appendix_b_context(year=2026,enterprise_name='合成QA验收企业'))
    unit=preview.units[0]
    summary['previews'][path.name]={'can_calculate':unit.can_calculate,'errors':[str(e) for e in unit.errors],'record_count':len(records.list_all())}
    assert unit.can_calculate==path.name.startswith('01'),summary['previews']
    assert len(records.list_all())==0
    if unit.can_calculate:canonical=unit.input_value; prov=preview.provenance
workspace=projects.new_workspace('合成QA购热及外部补充')
provenance={'source':'EXCEL_APPENDIX_B','workbook':{'template_version':prov.template_version,'template_master_sha256':prov.template_master_sha256,'sha256':prov.workbook_sha256}}
projects.save(replace(workspace,units=(replace(workspace.units[0],canonical_input=canonical,ingress_provenance=provenance),)))
recovered=ProjectWorkspaceService(SQLiteProjectWorkspaceRepository(out/'projects.sqlite')).get(workspace.project_id)
assert recovered.units[0].canonical_input==canonical
result=CarbonAccountingUseCase(calc,records).calculate(recovered.units[0].canonical_input,ingress_provenance=provenance)
assert result.successful,result.problems
assert result.result.total_amount==Decimal('.308')
rid=result.record.record_id
assert Decimal(records.get_trace_snapshot(rid)['software_supplement']['supplementary_total_tco2'])==Decimal('20.308')
model=build_report_model(records.get(rid),raw_input_snapshot=records.get_raw_input_snapshot(rid),trace_snapshot=records.get_trace_snapshot(rid),provenance_snapshot=records.get_provenance_snapshot(rid),reporting_snapshot=records.get_reporting_snapshot(rid),report_qualification=records.get_report_qualification(rid))
(out/'05-synthetic-QA-frozen-record.docx').write_bytes(render_report_docx(model))
summary['record_id']=rid;summary['project_id']=workspace.project_id;summary['record_count']=len(records.list_all())
summary['fixed_dependency_versions']={}; mismatches=[]
for line in Path('requirements-build.txt').read_text(encoding='utf-8').splitlines():
    if '==' not in line or line.startswith('#'):continue
    name,expected=line.split('==');actual=md.version(name);summary['fixed_dependency_versions'][name]={'expected':expected,'actual':actual}
    if actual!=expected:mismatches.append(name)
summary['fixed_dependency_mismatches']=mismatches
summary['files']={p.name:{'bytes':p.stat().st_size,'sha256':sha256(p.read_bytes()).hexdigest()} for p in out.iterdir() if p.is_file() and p.suffix in ('.xlsx','.docx')}
(out/'sample-manifest.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps(summary,ensure_ascii=False,indent=2))
