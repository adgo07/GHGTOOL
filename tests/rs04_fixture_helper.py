"""RS04合成输入适配；所有预期来自独立JSON，不读取Calculator输出造真值。"""
from dataclasses import replace
from datetime import datetime
from decimal import Decimal as D
from io import BytesIO
import json
from pathlib import Path

from openpyxl import load_workbook
from packages.core import ElectricityAcquisitionMode as Acquisition, ElectricityAttribute as Attribute
from packages.core.parameter_resolution import UserProvidedParameterValue
from packages.excel.templates import ExcelTemplateService
from packages.standards.carbon_material import (
    BakingInput, CalcinationInput, GraphitizationInput, CarbonMaterialCalculator,
    FuelPath, InputValue, FGDInput, ElectricityOutputLine, HeatFactorMode,
    EmissionSourceState, EmissionSourceStatus,
)
from packages.standards.carbon_material_normalization import MaterialRole as Role
from tests.test_g06_carbon_material import (
    _input, _custom_fuel, _measured_parameter, _measured_fgd_component,
    _detail, _explicit_factor, _external_heat,
)
from tests.test_b_material_normalization import line
from tests.test_b_fume_segments import segment

ROOT = Path(__file__).resolve().parents[1]
ASSET = json.loads((ROOT / 'conformance/carbon_accounting/rs04_golden_candidates.json').read_text(encoding='utf-8'))
G01 = ASSET['cases']['G01']


def input_semantics(value):
    """比较业务值/单位/来源类型/方法/覆盖；生成ID和渠道来源定位另行保留。"""
    from packages.standards.carbon_material_normalization import normalize_material_inputs
    from packages.core.decimal_policy import DecimalPolicy
    from packages.core.units import UnitService
    units=UnitService(DecimalPolicy())
    def quantity(item,target=None):
        if item is None:return None
        original=item.unit.replace('CO₂','CO2')
        target=target or original
        number=item.value if original==target else units.convert(item.value,original,target)
        return (number,target,getattr(item,'source_kind',None),getattr(item,'factor_id',None))
    def process(name,items):
        output=[]
        for item in items:
            normalized=normalize_material_inputs(name,item.material_rows,policy=DecimalPolicy())
            if normalized.problems:raise AssertionError(normalized.problems)
            sources=sorted({(r.role.value,r.mass_basis,r.composition_basis,r.fixed_carbon_source.value,r.volatile_matter_source.value) for r in item.material_rows if r.mass_t is not None and D(str(r.mass_t))})
            output.append((dict(normalized.values),sources))
        return output
    def heat(rows):return [(quantity(r.amount,'kg'),quantity(r.enthalpy,'kJ/kg'),quantity(r.factor,'tCO2/GJ'),r.manual_enthalpy,r.steam_kind,r.source_boundary,r.fuel_emissions_accounted) for r in rows]
    return {
        'period':value.period,'boundary':value.boundary_confirmed,
        'fuels':[(r.path,quantity(r.activity),quantity(r.carbon_content),quantity(r.oxidation_rate,'ratio'),quantity(r.lower_heating_value)) for r in value.fuel_inputs],
        'calcination':process('calcination',value.calcinations),'baking':process('baking',value.bakings),'graphitization':process('graphitization',value.graphitizations),
        'fgd':[(r.execution_version,[(quantity(c.amount,'t'),quantity(c.carbonate_fraction,'ratio'),quantity(c.emission_factor,'tCO2/t'),quantity(c.conversion_rate,'ratio')) for c in r.components]) for r in value.fgd_units],
        'fume':[(r.start,r.end,[(key,quantity(getattr(r.measurements,key))) for key in ('q','qvar','hm','fch','fox','duration')]) for r in value.fume_segments],
        'fume_method':value.fume_execution_version,'material_method':value.material_execution_version,
        'purchased_power':[(r.electricity_amount,r.electricity_unit,r.acquisition_mode,r.attribute,None if r.factor_override is None else (r.factor_override.value,r.factor_override.unit),r.selected_factor_id) for r in value.electricity_details],
        'exported_power':[(quantity(r.amount),quantity(r.factor,'tCO2/MWh')) for r in value.exported_electricity],
        'purchased_heat':heat(value.purchased_heat),'exported_heat':heat(value.exported_heat),
    }


def canonical():
    """直接装配显式Canonical输入；不调用UI或Excel产生该对照输入。"""
    fuels = []
    for i, f in enumerate(G01['fuels']):
        path = FuelPath(f['path'])
        unit = 'tC/GJ' if f.get('lhv') or path is FuelPath.HEAT else 'tC/10^4Nm3' if path is FuelPath.VOLUME else 'tC/t'
        kwargs = {'lower_heating_value': _measured_parameter('lhv', f['lhv'], 'GJ/t')} if f.get('lhv') else {}
        fuels.append(_custom_fuel(f'golden-fuel-{i}', path, f['amount'], InputValue(f['carbon'], unit), InputValue(f['oxidation'], 'ratio'), **kwargs))
    processes = {}
    for name, kind, key in (('calcination', CalcinationInput, 'k1'), ('baking', BakingInput, 'k2'), ('graphitization', GraphitizationInput, 'k3')):
        rows = tuple(line(f'{name}-{i}', Role(role), mass, carbon, volatile) for i, (role,mass,carbon,volatile) in enumerate(G01['materials'][name]))
        processes[name] = kind(material_rows=rows, **{key: _measured_parameter(key, G01['k'], 'ratio')})
    f = G01['fume']
    smoke = segment(0,365,q=f['q'],qvar=f['qvar'],hm=f['hm'],fch=f['fch'],fox=f['fox'])
    batches = tuple(FGDInput(instance_id=f'batch-{i}',facility_id='facility-1',batch_id=f'batch-{i}',execution_version='FGD_V2',components=tuple(
        replace(_measured_fgd_component(b['amount'],fraction,factor,tr,carbonate_type=kind),component_id=f'component-{j}')
        for j,(kind,fraction,factor,tr) in enumerate(b['components']))) for i,b in enumerate(G01['fgd_batches']))
    purchased, exported = [], []
    for i,(direction,amount,factor) in enumerate(G01['power']):
        if direction == 'exported':
            exported.append(ElectricityOutputLine(f'power-{i}', amount, _explicit_factor('electricity_emission_factor_national',factor,'tCO2/MWh')))
        else:
            detail = _detail(f'power-{i}',amount,Acquisition.PURCHASED,Attribute.NONFOSSIL if direction=='nonfossil' else Attribute.ORDINARY)
            if direction != 'nonfossil':
                detail = replace(detail, factor_override=UserProvidedParameterValue(factor,'tCO₂/MWh',source_reference='RS04合成实数输入'))
            purchased.append(detail)
    heat = {'purchased': [], 'exported': []}
    for i,(direction,mass,h,factor) in enumerate(G01['heat']):
        heat[direction].append(_external_heat(f'heat-{i}',mass,h,_explicit_factor('heat_emission_factor_default',factor,'tCO2/GJ')))
    return _input(fuel_inputs=tuple(fuels),**processes,fgd_units=batches,
        fume_segments=(smoke,),fume_execution_version='FUME_V2',electricity_details=tuple(purchased),
        exported_electricity=tuple(exported),purchased_heat=tuple(heat['purchased']),exported_heat=tuple(heat['exported']))


def set_choice(combo, value):
    index = combo.findData(value)
    if index < 0:
        raise AssertionError(f'实际控件不存在选项 {value}')
    combo.setCurrentIndex(index)


def fill_gui(gui):
    """实际Qt控件逐项录入，不能把Canonical注入GUI求值方法。"""
    gui.enterprise_name.setText('RS04合成完整多源')
    gui.period_year.setValue(G01['year'])
    gui.boundary_confirmed.setChecked(True)
    for combo in gui._source_statuses.values():
        set_choice(combo, 'INVOLVED')
    for i, f in enumerate(G01['fuels']):
        if i:
            gui._add_fuel_row()
        row = gui._fuel_rows[i]
        row.fuel_type.setEditText(f'RS04合成燃料{i}')
        row.fuel_type.confirm_name(force=True)
        set_choice(row.path, FuelPath(f['path']))
        set_choice(row.carbon_basis, 'HEAT_CONTENT' if f.get('lhv') else 'DIRECT')
        if f.get('lhv'):
            set_choice(row.lhv_source, 'MEASURED')
            row.lower_heating_value.setText(f['lhv'])
            set_choice(row.carbon_source, 'MEASURED')
            row.carbon.setText(f['carbon'])
        else:
            set_choice(row.direct_carbon_source, 'MEASURED')
            row.carbon_direct.setText(f['carbon'])
        set_choice(row.oxidation_source, 'MEASURED')
        row.oxidation.setText(str(D(f['oxidation'])*100))
        row.activity.setText(f['amount'])
    for name, specs in G01['materials'].items():
        process = gui._process_rows[name][0]
        byrole = {r['role'].currentData():r for r in process['materials']}
        for role,mass,carbon,volatile in specs:
            row = byrole[Role(role)]
            row['name'].setText('RS04合成物料')
            for key,value in (('mass',mass),('fixed_carbon',carbon),('volatile_matter',volatile)):
                if value is not None:
                    if key != 'mass':
                        set_choice(row[f'{key}_source'], 'MEASURED')
                    row[key].setText(value)
    f = G01['fume']
    smoke = gui._process_rows['fume'][0]
    for key in ('q','qvar','hm','fch','duration','fox'):
        value = f['days'] if key=='duration' else str(D(f['fox'])*100) if key=='fox' else f[key]
        smoke['fields'][key].setText(value)
    smoke['segment_start'].setText(f['start']); smoke['segment_end'].setText(f['end'])
    for i,b in enumerate(G01['fgd_batches']):
        batch = gui._process_rows['fgd'][0] if not i else gui._add_process_row('fgd')
        batch['reagent_name'].setText(f'RS04批{i}')
        batch['group_amount'].setText(b['amount'])
        components = [batch['components'][0]] + [gui._add_fgd_component(batch) for _ in b['components'][1:]]
        for component,(kind,fraction,factor,tr) in zip(components,b['components']):
            component['carbonate_type'].setEditText(kind); component['carbonate_type'].confirm_name(force=True)
        for component,(kind,fraction,factor,tr) in zip(components,b['components']):
            for field,value in (('i',str(D(fraction)*100)),('tr',str(D(tr)*100))):
                set_choice(component[f'{field}_source'], 'MEASURED'); component[field].setText(value)
            # C.2 factor is selected from registered identity, not an invented official value.
            set_choice(component['ef1_source'], 'STANDARD_DEFAULT')
    for i,(direction,amount,factor) in enumerate(G01['power']):
        row = gui._energy_family_rows['electricity'][0] if not i else gui._add_unified_energy_row(kind='purchased_electricity')
        set_choice(row.kind,'exported_electricity' if direction=='exported' else 'purchased_electricity')
        if direction == 'nonfossil':
            set_choice(row.attribute,Attribute.NONFOSSIL)
        else:
            set_choice(row.factor_mode,'MANUAL'); row.manual_factor.setText(factor)
        row.amount.setText(amount)
    for i,(direction,mass,h,factor) in enumerate(G01['heat']):
        row = gui._energy_family_rows['heat'][0] if not i else gui._add_unified_energy_row(kind='purchased_heat')
        set_choice(row.kind,'exported_heat' if direction=='exported' else 'purchased_heat')
        set_choice(row.enthalpy_mode,'MANUAL'); row.enthalpy.setText(h)
        row.amount.setText(str(D(mass)/1000))
        set_choice(row.heat_factor_mode,HeatFactorMode.MEASURED); row.measured_heat_factor.setText(factor)
        if direction=='purchased':
            set_choice(row.heat_boundary,'OUTSIDE_ENTERPRISE')


def workbook(path):
    """v11实际母版填写；Decimal只作为数值写入，未由输出生成任何输入。"""
    w = load_workbook(BytesIO(ExcelTemplateService.default().read_bytes()))
    s = w['B.2']
    for i,f in enumerate(G01['fuels']):
        r = 4+i
        for col,value in {'A':f'RS04合成燃料{i}','B':D(f['amount']),'C':'10⁴Nm³' if f['path']=='VOLUME' else 't',
                          'E':'计算值' if f.get('lhv') else '实测值','I':D(f['oxidation'])*100,'J':'实测值','M':'自定义'}.items():
            s[f'{col}{r}']=value
        if f.get('lhv'):
            for col,value in {'F':D(f['lhv']),'G':'实测值','L':D(f['carbon']),'N':'实测值'}.items():s[f'{col}{r}']=value
        else:s[f'D{r}']=D(f['carbon'])
    placements = {'calcination':('B.3',[(4,0,2),(5,0,3),(6,1,2),(7,2,2),(8,3,2),(9,1,3)]),
                  'baking':('B.4',[(4,0,2),(5,1,2),(6,0,3),(7,1,3),(8,2,2),(9,3,2)]),
                  'graphitization':('B.5',[(4,0,2),(5,1,2),(6,0,3),(7,2,2),(8,3,2)])}
    for name,(sheet,places) in placements.items():
        for row,index,field in places:
            spec=G01['materials'][name][index]
            w[sheet][f'D{row}']=D(spec[1]);w[sheet][f'E{row}']=D(spec[field] or '0');w[sheet][f'F{row}']='实测值'
    f=G01['fume']
    for col,value in {'A':D(f['q']),'B':D(f['qvar']),'C':D(f['hm']),'D':D(f['fch']),'E':D(f['fox'])*100,'F':D(f['days']),
                      'H':'RS04烟气源','I':'RS04计量边界','J':'RS04段1','K':f['start'],'L':f['end'],'M':'d'}.items():w['B.6'][f'{col}3']=value
    for i,b in enumerate(G01['fgd_batches']):
        for j,(kind,fraction,factor,tr) in enumerate(b['components']):
            row=3+i*3+j
            if not j:
                w['B.7'][f'A{row}']=f'RS04批{i}';w['B.7'][f'B{row}']=D(b['amount'])
            for col,value in {'C':kind,'D':D(fraction)*100,'F':D(tr)*100,'J':'缺省值','K':'实测值','L':'实测值'}.items():
                w['B.7'][f'{col}{row}']=value
    # Insert before the existing footer; the registered header and footer remain intact.
    def extend(sheet,count):
        shifted=[str(item) for item in sheet.merged_cells.ranges if item.min_row>=5]
        for item in shifted:sheet.unmerge_cells(item)
        sheet.insert_rows(5,count)
        from openpyxl.worksheet.cell_range import CellRange
        for item in shifted:
            target=CellRange(item);target.shift(row_shift=count);sheet.merge_cells(str(target))
    extend(w['B.8'],3)
    for row,(direction,amount,factor) in enumerate(G01['power'],3):
        for col,value in {'A':'输出' if direction=='exported' else '购入','B':'非化石电力' if direction=='nonfossil' else '电网电力','C':D(amount),'D':None if direction=='nonfossil' else D(factor)}.items():w['B.8'][f'{col}{row}']=value
    extend(w['B.9'],1)
    # Explicitly match GUI's OUTSIDE_ENTERPRISE/False declarations for both directions;
    # blank workbook fields remain unknown and are not equivalent declarations.
    for row,(direction,mass,h,factor) in enumerate(G01['heat'],3):
        for col,value in {'A':'输出' if direction=='exported' else '购入','B':'饱和蒸汽','C':D(mass)/1000,'F':D(h),'G':D(factor),'H':'已知焓','I':'实测值','J':'边界外','K':'未计入'}.items():w['B.9'][f'{col}{row}']=value
    w.save(path);w.close()
    return path
