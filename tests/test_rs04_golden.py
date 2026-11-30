"""项目专属候选Golden重放；不关闭原生使用或RS04整体门禁。"""
import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from dataclasses import replace
from decimal import Decimal as D, localcontext, ROUND_DOWN
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from packages.application.carbon_accounting import CarbonAccountingUseCase
from packages.persistence import SQLiteRecordRepository
from packages.standards.carbon_material import CarbonMaterialCalculator, FuelPath, InputValue
from tests.carbon_national_fixture import PROCESS_SCOPES, patch_carbon_factors
from tests.rs04_fixture_helper import ASSET, G01, canonical
from tests.test_g06_carbon_material import _input, _resolver, _custom_fuel, _external_heat, _explicit_factor


class RS04GoldenTests(unittest.TestCase):
    def check_totals(self, result):
        # With the synthetic K values, CH4 is 0.5×0.272, 3×0.268, and 1×0.286 t.
        expected=G01['expected'] | {
            'calcination':'22.374', 'baking':'13.211', 'graphitization':'11.7865',
            'direct':'93.9181656', 'total':'143.7445656',
        }
        lines={line.line_id:line.amount for line in result.lines}
        for suffix,key in [('DIRECT','direct'),('INDIRECT','indirect'),('TOTAL','total')]:
            self.assertEqual(lines[f'CAR-FLD-{suffix}-RESULT'],D(expected[key]))
        self.assertEqual(result.total_amount,D(expected['total']))
        # Check all ten primary source totals, independently of the three grand totals.
        sources={'CAR-SRC-FUEL-001':'fuel','CAR-SRC-CALCINATION-001':'calcination',
                 'CAR-SRC-BAKING-001':'baking','CAR-SRC-GRAPHITIZATION-001':'graphitization',
                 'CAR-SRC-FUME-INCINERATION-001':'fume','CAR-SRC-FGD-001':'fgd',
                 'CAR-SRC-PURCHASED-ELECTRICITY-001':'purchased_power',
                 'CAR-SRC-EXPORTED-ELECTRICITY-001':'exported_power',
                 'CAR-SRC-PURCHASED-HEAT-001':'purchased_heat','CAR-SRC-EXPORTED-HEAT-001':'exported_heat'}
        for source,key in sources.items():
            values=[line.amount for line in result.lines if line.emission_source_id==source]
            self.assertTrue(values,(source,list(lines)))
            self.assertEqual(sum(values,D('0')),D(expected[key]),key)

    def test_g01_complete_multisource_formal_record_and_ambient_independence(self):
        import hashlib
        from tests.rs04_fixture_helper import ROOT
        from packages.standards.carbon_material import ALGORITHM_VERSION
        calculator=CarbonMaterialCalculator(parameter_resolver=_resolver())
        historical=canonical()
        updated=replace(
            historical, calcination=None, baking=None, graphitization=None,
            calcinations=(replace(historical.calcination,k1=None),),
            bakings=(replace(historical.baking,k2=None),),
            graphitizations=(replace(historical.graphitization,k3=None),),
        )
        self.assertNotEqual(ALGORITHM_VERSION,ASSET['calculator_version'])
        self.assertEqual(calculator.numeric_profile_id,ASSET['numeric_profile'])
        identity=ASSET['mapping_identity']
        mapping=(ROOT/identity['path']).read_bytes().replace(b'\r\n',b'\n')
        self.assertEqual(hashlib.sha256(mapping).hexdigest(),identity['sha256_normalized_lf'])
        with tempfile.TemporaryDirectory() as directory, patch_carbon_factors(*PROCESS_SCOPES):
            records=SQLiteRecordRepository(Path(directory)/'records.sqlite')
            use_case=CarbonAccountingUseCase(calculator,records)
            outdated=use_case.calculate(historical)
            self.assertTrue(outdated.blocked,outdated.problems)
            self.assertEqual(records.list_all(),())
            for ambient in (6,17,60):
                with localcontext() as context:
                    context.prec=ambient;context.rounding=ROUND_DOWN
                    result=use_case.calculate(updated)
                self.assertTrue(result.successful,result.problems)
                self.assertEqual(result.record.status.value,G01['expected_status'])
                self.check_totals(result.record.calculation_result)
            self.assertEqual(len(records.list_all()),3)

    def test_g01_h_explicit_heat_path_is_separate_from_excel_capability(self):
        fuel=_custom_fuel('heat-path',FuelPath.HEAT,'3',InputValue('.03','tC/GJ'),InputValue('1','ratio'))
        result=CarbonMaterialCalculator().calculate(_input(fuel_inputs=(fuel,)))
        self.assertTrue(result.successful,result.problems)
        self.assertEqual(result.result.total_amount,D(G01['fuels'][2]['expected']))

    def test_g02_role_interpretation_fixed_expectations(self):
        from tests.test_b_material_chain import MaterialChainTests
        from tests.test_b_material_normalization import rows,line,Role
        fixture=MaterialChainTests()
        inputs=(fixture.payload(),fixture.payload(rows(carbon=('80','80','80'))),
                fixture.payload((line('feed',Role.CALCINATION_FEED,'10','90','0'),line('cc',Role.CALCINED_PRODUCT,'0'),line('ucc',Role.UNDERBURN_RECOVERED,'5','80'))))
        # The first two vectors have 9 t volatile matter. With the isolated 0.4
        # factor, their methane contribution is 9×0.4×44/16 = 9.9 tCO₂.
        expected=('228.0666666666666666666666666666666666667','163.9',ASSET['cases']['G02']['expected_zero_cc'])
        with patch_carbon_factors(('process.k1','calcination','.4','ratio',None,None)):
            calculator=CarbonMaterialCalculator(parameter_resolver=_resolver())
            for value,total in zip(inputs,expected):
                outcome=calculator.calculate(value)
                self.assertTrue(outcome.successful,outcome.problems)
                self.assertEqual(outcome.result.total_amount,D(total))

    def test_g03_batches_fixed_expected(self):
        value=canonical()
        outcome=CarbonMaterialCalculator(parameter_resolver=_resolver()).calculate(_input(fgd_units=value.fgd_units))
        self.assertTrue(outcome.successful,outcome.problems)
        self.assertEqual(outcome.result.total_amount,D(ASSET['cases']['G03']['expected_batches']))

    def test_g04_monitoring_fixed_values_and_coverage(self):
        from tests.test_b_fume_chain import payload
        from tests.test_b_fume_segments import segment
        for key,parts in (
            ('full',(segment(0,180),segment(180,365,sid='s2',q='500',qvar='2000'))),
            ('gap',(segment(0,180),segment(185,365,sid='s2',q='500',qvar='2000'))),
            ('concurrent',(segment(0,365),segment(0,365,source='source-B',q='500'))),
            ('one_day',(segment(),))):
            outcome=CarbonMaterialCalculator().calculate(payload(*parts))
            self.assertTrue(outcome.successful,outcome.problems)
            self.assertEqual(outcome.result.total_amount,D(ASSET['cases']['G04'][key]))
            coverage_warning=any(p.code=='CAR-WARN-FUME-COVERAGE' for p in outcome.problems)
            self.assertEqual(coverage_warning,key in ('gap','one_day'))

    def test_g05_known_enthalpy_fixed_values(self):
        for factor,key in (('.11','known_heat'),('.08','measured_heat')):
            value=_input(purchased_heat=(_external_heat('heat','1000','2800',_explicit_factor('heat_emission_factor_default',factor,'tCO2/GJ')),))
            outcome=CarbonMaterialCalculator().calculate(value)
            self.assertTrue(outcome.successful,outcome.problems)
            self.assertEqual(outcome.result.total_amount,D(ASSET['cases']['G05'][key]))
