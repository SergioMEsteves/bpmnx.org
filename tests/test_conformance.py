"""Expected diagnostics for every example and fixture.

Each fixture declares its expectation in an XML comment:
    <!-- expect: E-CODE@ref W-CODE@ref ... -->   (or "expect: none")
The examples are listed in EXAMPLES below.
"""
import glob
import os
import re
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import bpmnx_core as core  # noqa: E402
import migrate_1_0_to_1_1 as mig  # noqa: E402

EXAMPLES = {
    'examples/01-element-enhancement.bpmn': set(),
    'examples/02-lane-inheritance.bpmn': {'E-CONTRADICTION@Task_Classify'},
    'examples/02b-lane-inheritance-clean.bpmn': set(),
    'examples/03-participant-blackbox.bpmn': set(),
}


def got(path):
    _, diags = core.check_file(path)
    return {f"{d['code']}@{d['ref']}" if d['ref'] else d['code']
            for d in diags if d['severity'] in ('error', 'warning')}


@pytest.mark.parametrize('rel,want', sorted(EXAMPLES.items()))
def test_examples(rel, want):
    assert got(os.path.join(ROOT, rel)) == want


FIXTURES = sorted(glob.glob(os.path.join(ROOT, 'tests', 'fixtures', '**', '*.bpmn'), recursive=True))


@pytest.mark.parametrize('path', FIXTURES, ids=lambda p: os.path.relpath(p, ROOT))
def test_fixture(path):
    src = open(path, encoding='utf-8').read()
    m = re.search(r'<!--\s*expect:\s*(.*?)\s*-->', src, re.S)
    if not m:
        pytest.skip('no expect comment')
    want = set() if m.group(1).strip() == 'none' else set(m.group(1).split())
    # schema errors are noisy duplicates of engine errors; fixtures list engine codes only
    assert {g for g in got(path) if not g.startswith('E-SCHEMA')} == want


def test_policy_02b():
    m = core.parse_model(os.path.join(ROOT, 'examples/02b-lane-inheritance-clean.bpmn'))
    p = core.effective_policy(m, m.nodes['Task_Classify'])
    assert sorted(t['ref'] for t in p['toolDeny']) == ['billing', 'email.send']
    assert p['confidenceThreshold']['val'] == 0.8
    assert p['audited']['val'] is True


@pytest.mark.parametrize('rel', sorted(EXAMPLES))
def test_migration_roundtrip(rel):
    """1.1 examples rendered back to 1.0 and migrated forward are identical."""
    src = open(os.path.join(ROOT, rel), encoding='utf-8').read()
    as10 = src.replace(mig.NS11, mig.NS10).replace('version="1.1"', 'version="1.0"')
    assert mig.migrate(as10) == src


def test_startup_demo_is_clean_bpmnx_11(tmp_path):
    import json
    import subprocess
    from pathlib import Path

    bench = (Path(ROOT) / 'bench' / 'index.html').read_text(encoding='utf-8')
    embedded = re.search(r'<script id="samples"[^>]*>(.*?)</script>', bench, re.S)
    startup = re.search(r"loadModel\(samples\['([^']+)'\]", bench)
    assert embedded and startup
    samples = json.loads(embedded[1])
    xml = samples[startup[1]]
    assert mig.NS11 in xml and mig.NS10 not in xml
    demo = tmp_path / 'startup.bpmn'
    demo.write_text(xml, encoding='utf-8')
    assert got(str(demo)) == set()
    out = subprocess.run([sys.executable, os.path.join(ROOT, 'tools', 'check_layout.py'), str(demo)],
                         check=True, capture_output=True, text=True).stdout
    assert 'through=0 overlap=0 touch=0 cross=0 covered=0' in out


def test_event_subprocess_layout(tmp_path):
    """Expanded event sub-processes: children drawn inside the block, layout clean."""
    import shutil, subprocess, sys
    src = os.path.join(ROOT, 'tests', 'fixtures', 'rules', 'event-subprocess.bpmn')
    dst = tmp_path / 'esp.bpmn'
    shutil.copy(src, dst)
    tools = os.path.join(ROOT, 'tools')
    subprocess.run([sys.executable, os.path.join(tools, 'add_bpmndi.py'), str(dst), '--in-place'], check=True,
                   capture_output=True)
    xml = dst.read_text(encoding='utf-8')
    box = {m[0]: tuple(map(float, m[1:])) for m in re.findall(
        r'bpmnElement="([^"]+)"[^>]*>\s*<dc:Bounds x="([\d.-]+)" y="([\d.-]+)" width="([\d.]+)" height="([\d.]+)"', xml)}
    for parent, kids in (('ESP_W', ('SW', 'TW', 'EW')), ('ESP_U', ('SU', 'ThU', 'EU'))):
        px, py, pw, ph = box[parent]
        for k in kids:
            x, y, w, h = box[k]
            assert px <= x and x + w <= px + pw and py <= y and y + h <= py + ph, (parent, k)
    out = subprocess.run([sys.executable, os.path.join(tools, 'check_layout.py'), str(dst)],
                         capture_output=True, text=True).stdout
    assert 'through=0 overlap=0 touch=0' in out, out
