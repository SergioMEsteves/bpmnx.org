// E2E: the extension API (window.BPMNxBench): panels, events, and changes that
// go through undo and the version history.
//
// Usage: node tests/e2e/extensions.mjs
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { openBench, load, checker, root } from './lib.mjs';

const { browser, page, errors, downloads } = await openBench();
const C = checker();
const settle = () => page.evaluate(() => new Promise(r => setTimeout(r)));

await page.evaluate(() => BPMNxBench.ready);
C.check(await page.evaluate(() => document.querySelector('#sideTabs').hidden && !document.querySelector('.ext-panel')
  && getComputedStyle(document.querySelector('#inspector')).marginTop === '0px'), 'without an extension the side column is unchanged');

await load(page, 'examples/02b-lane-inheritance-clean.bpmn');
const s0 = await page.evaluate(() => BPMNxBench.getState());
C.check(s0.open && s0.name === '02b-lane-inheritance-clean.bpmn' && s0.findings.length === 0 && !s0.dirty && !s0.canUndo, 'getState describes the open model');

// ---- panel ----
await page.evaluate(() => {
  window.seen = [];
  for (const t of ['load', 'change', 'select']) BPMNxBench.on(t, s => seen.push([t, s.canUndo, s.selection && s.selection.id]));
  window.panel = BPMNxBench.addPanel({ id: 'demo', title: 'Demo', mount(el) { el.innerHTML = '<textarea id="demoText"></textarea><button id="demoBtn">Go</button>'; } });
});
C.check(await page.isVisible('#inspector') && !await page.isVisible('#demoText'), 'a new panel starts behind the inspector');
await page.click('#sideTabs button:has-text("Demo")');
C.check(await page.isVisible('#demoText') && !await page.isVisible('#inspector'), 'its tab shows it in place of the inspector');
await page.focus('#demoBtn'); await page.keyboard.press('e');
C.check(!await page.evaluate(() => ED.on), 'keys pressed in a panel do not trigger shortcuts');
await page.click('#sideBtn');
C.check(!await page.isVisible('#demoText') && !await page.isVisible('#sideTabs'), 'hiding the side column hides the panel');
await page.evaluate(() => panel.show());
C.check(await page.isVisible('#demoText'), 'show() brings the side column back');

// ---- apply: one undoable step, drawing kept when the structure is the same ----
const boxes = () => page.evaluate(() => JSON.stringify([...STATE.diag.boxes].map(([id, b]) => [id, Math.round(b.x), Math.round(b.y)]).sort()));
const drawn = await boxes(), lanes = await page.evaluate(() => STATE.diag.lanes.length);
const r1 = await page.evaluate(() => {
  const doc = new DOMParser().parseFromString(STATE.srcText, 'application/xml');
  for (const d of [...doc.getElementsByTagNameNS('http://www.omg.org/spec/BPMN/20100524/DI', 'BPMNDiagram')]) d.remove();
  [...doc.getElementsByTagName('*')].find(e => e.getAttribute('id') === 'Task_Approve').setAttribute('name', 'Approve it');
  return BPMNxBench.apply(new XMLSerializer().serializeToString(doc), 'rename by extension');
});
await settle();
C.check(r1.ok && r1.changed && await page.evaluate(() => STATE.model.nodesById.get('Task_Approve').name) === 'Approve it', 'apply replaces the document');
C.check(await boxes() === drawn && await page.evaluate(() => STATE.diag.lanes.length) === lanes, 'the drawing and its lanes are kept');
C.check(await page.evaluate(() => seen.some(([t, u]) => t === 'change' && u)), 'change fires once the step can be undone');
await page.evaluate(() => BPMNxBench.undo());
C.check(await page.evaluate(() => BPMNxBench.getState().xml) === s0.xml, 'one undo restores the exact document');

const bad = await page.evaluate(() => BPMNxBench.apply('<oops', 'bad'));
C.check(!bad.ok && bad.error && await page.evaluate(() => BPMNxBench.getState().xml) === s0.xml, 'unreadable XML is refused');

// in edit mode a document with a new structure still gets explicit positions
await page.evaluate(() => setEditMode(true));
const other = readFileSync(join(root, 'examples/01-element-enhancement.bpmn'), 'utf8');
await page.evaluate(xml => BPMNxBench.apply(xml, 'other process'), other);
C.check(await page.evaluate(() => ED.on && isBenchLayout(STATE.model.defs)), 'edit mode stays usable after apply');
await page.evaluate(() => { BPMNxBench.undo(); setEditMode(false); });

// ---- edit, select, check ----
C.check(await page.evaluate(() => BPMNxBench.edit('no-op', () => {})) === false, 'edit reports when nothing changed');
C.check(await page.evaluate(() => BPMNxBench.edit('rename', d => { [...d.getElementsByTagName('*')].find(e => e.getAttribute('id') === 'Task_Approve').setAttribute('name', 'Z'); })), 'edit commits a DOM change');
await page.evaluate(() => { clearSelection(); }); await settle();
C.check(await page.evaluate(() => BPMNxBench.select('Task_Approve') && !BPMNxBench.select('nope')), 'select finds elements only'); await settle();
C.check(await page.evaluate(() => seen.at(-1)[0] === 'select' && seen.at(-1)[2] === 'Task_Approve'), 'select fires with the selection');
const inv = await page.evaluate(xml => BPMNxBench.check(xml), readFileSync(join(root, 'tests/fixtures/bench/sample-invalid.bpmn'), 'utf8'));
C.check(inv.ok && inv.findings.some(f => f.severity === 'error'), 'check validates a document that is not open');

// ---- checkpoint ----
const cp = await page.evaluate(() => BPMNxBench.checkpoint('before rewrite'));
const cp2 = await page.evaluate(() => Store.listVersions(docKey()).then(v => v.map(x => x.note)));
C.check(cp.n === 1 && cp2.join() === 'before rewrite', 'checkpoint adds a version with its note');
C.check(downloads.length === 0 && await page.evaluate(() => ED.dirty), 'without a download, and the document stays unsaved');

const loop = await page.evaluate(xml => BPMNxBench.apply(xml, 'repeated id'), readFileSync(join(root, 'tests/fixtures/rules/repeated-id-nesting.bpmn'), 'utf8'));
C.check(loop.ok, 'a sub-process nested in its own id does not hang the page');

await page.evaluate(() => panel.remove());
C.check(await page.isVisible('#inspector') && !await page.isVisible('#sideTabs'), 'removing the last panel restores the side column');
C.check(errors.length === 0, 'no page errors' + (errors.length ? ': ' + errors.join('; ') : ''));

await browser.close();
process.exit(C.failed ? 1 : 0);
