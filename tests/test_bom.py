import json
from pathlib import Path
import pytest
from dfm_agent.bom import check, extract_project

ROOT=Path(__file__).resolve().parents[1]

def run():
    return check(ROOT/'tests/fixtures/bom_bad.json', ROOT/'data/jlc_parts_snapshot.csv')

def test_missing_part_number():
    result=run()
    assert any(v['rule_id']=='bom_missing_part_number' and v['object']=='R1' for v in result['violations'])

def test_zero_stock():
    result=run()
    assert any(v['rule_id']=='bom_zero_stock' and v['object']=='C1' for v in result['violations'])

def test_package_mismatch_and_extended_fee_unknown():
    result=run()
    assert any(v['rule_id']=='bom_package_mismatch' and v['object']=='U1' for v in result['violations'])
    assert result['is_sample'] is True

def test_real_example_project_bom():
    project=Path('/home/sandbox/LCEDA-Pro/example-projects/示例工程_快速入门.eprj2')
    if not project.is_file(): pytest.skip('本机 EasyEDA 示例工程不存在')
    bom=extract_project(project)
    assert len(bom['components']) > 0
    assert all(c['reference'] and c['value'] and c['lcsc_part'] for c in bom['components'])
    assert any(c['package'] for c in bom['components'])
