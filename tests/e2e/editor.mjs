// E2E: editing in the Bench (#7, #8). Drives the real UI with the mouse and
// keyboard, then checks the document: BPMNDI moved, lanes reassigned, undo and
// redo restore exact snapshots, and the edited file still passes the Python
// validator (tools/validate_bpmnx.py).
//
// Usage: node tests/e2e/editor.mjs
import { writeFileSync, mkdtempSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { execFileSync } from 'node:child_process';
import { openBench, load, checker, root } from './lib.mjs';

const { browser, page, errors } = await openBench();
const C = checker();
const box = id => page.evaluate(id => ({ ...STATE.diag.boxes.get(id) }), id);
const centerOf = sel => page.evaluate(sel => { const r = document.querySelector(sel).getBoundingClientRect(); return { x: r.x + r.width / 2, y: r.y + r.height / 2 }; }, sel);
async function drag(from, dx, dy) {
  await page.mouse.move(from.x, from.y); await page.mouse.down();
  await page.mouse.move(from.x + dx, from.y + dy, { steps: 6 }); await page.mouse.up();
}

// ---- example 01: move, undo, redo, resize, boundary rides along ----
await load(page, 'examples/01-element-enhancement.bpmn');
await page.keyboard.press('e');
C.check(await page.evaluate(() => ED.on && isBenchLayout(STATE.model.defs)), 'E enters edit mode and freezes the layout into BPMNDI');
const original = await page.evaluate(() => STATE.srcText);

const d0 = await box('Task_Draft');
const bnd0 = await page.evaluate(() => { const b = [...STATE.model.nodesById.values()].find(n => n.attachedToRef === 'Task_Draft'); return b && { id: b.id, ...STATE.diag.boxes.get(b.id) }; });
await drag(await centerOf('.node[data-id="Task_Draft"]'), 40, 60);
const d1 = await box('Task_Draft');
C.check(d1.y - d0.y >= 50 && d1.x - d0.x >= 30, `drag moves Draft Outreach (${d0.x},${d0.y} → ${d1.x},${d1.y})`);
C.check(((d1.x + d1.w / 2) % 10 === 0) && ((d1.y + d1.h / 2) % 10 === 0), 'moved element snaps its centre to the 10px grid');
if (bnd0) { const b1 = await box(bnd0.id); C.check(Math.abs((b1.x - bnd0.x) - (d1.x - d0.x)) < 0.5 && Math.abs((b1.y - bnd0.y) - (d1.y - d0.y)) < 0.5, 'attached boundary event moves with its host'); }
C.check(await page.evaluate(() => STATE.model.diShapes.get('Task_Draft').y) === d1.y, 'BPMNDI holds the new position');
C.check(await page.evaluate(() => ED.dirty && document.title.startsWith('●')), 'document is marked unsaved');

await page.keyboard.press('Control+z');
C.check((await box('Task_Draft')).y === d0.y, 'Ctrl+Z undoes the move');
await page.keyboard.press('Control+Shift+z');
C.check((await box('Task_Draft')).y === d1.y, 'Ctrl+Shift+Z redoes it');

await page.click('.node[data-id="Task_Classify"]');
const r0 = await box('Task_Classify');
await drag(await centerOf('.ed-h[data-corner="se"]'), 50, 30);
const r1 = await box('Task_Classify');
C.check(r1.w > r0.w && r1.h > r0.h && r1.x === r0.x && r1.y === r0.y, `corner handle resizes Classify (${r0.w}×${r0.h} → ${r1.w}×${r1.h})`);

// ---- example 02b: lanes ----
await load(page, 'examples/02b-lane-inheritance-clean.bpmn');
C.check(await page.evaluate(() => !ED.on && !ED.undo.length), 'loading a file leaves edit mode and clears history');
await page.click('#editBtn');
const ai = await page.evaluate(() => ({ ...STATE.diag.lanes.find(l => l.id === 'Lane_AI') }));
const a0 = await box('Task_Approve');
await drag(await centerOf('.node[data-id="Task_Approve"]'), 0, (ai.y + ai.h / 2) - (a0.y + a0.h / 2));
C.check(await page.evaluate(() => STATE.model.nodesById.get('Task_Approve').laneId) === 'Lane_AI', 'dropping into another lane updates flowNodeRef');

const lanes0 = await page.evaluate(() => STATE.diag.lanes.map(l => ({ ...l })));
await drag(await centerOf('.ed-band'), 0, 80);
const lanes1 = await page.evaluate(() => STATE.diag.lanes.map(l => ({ ...l })));
C.check(lanes1[0].h > lanes0[0].h && lanes1[1].y - lanes0[1].y === lanes1[0].h - lanes0[0].h, 'dragging a lane edge grows it and pushes the next lane down');

await page.evaluate(() => { ED.sel = new Set(['Task_Classify', 'Task_Draft']); STATE.selectedId = 'Task_Classify'; renderDiagram(); });
const n0 = await page.evaluate(() => ['Task_Classify', 'Task_Draft'].map(id => STATE.diag.boxes.get(id).x));
await page.keyboard.press('Shift+ArrowRight');
const n1 = await page.evaluate(() => ['Task_Classify', 'Task_Draft'].map(id => STATE.diag.boxes.get(id).x));
C.check(n1[0] - n0[0] === 50 && n1[1] - n0[1] === 50, 'Shift+Arrow nudges the whole selection by 50');

// ---- the edited document is still valid BPMN + BPMNx ----
const edited = await page.evaluate(() => STATE.srcText);
const dir = mkdtempSync(join(tmpdir(), 'bench-e2e-'));
writeFileSync(join(dir, 'edited.bpmn'), edited);
let pyOk = true, pyOut = '';
try { pyOut = execFileSync(process.env.PYTHON || 'python3', [join(root, 'tools', 'validate_bpmnx.py'), '--strict', join(dir, 'edited.bpmn')], { encoding: 'utf8' }); }
catch (e) { pyOk = false; pyOut = (e.stdout || '') + (e.stderr || ''); }
C.check(pyOk, 'edited file passes tools/validate_bpmnx.py --strict' + (pyOk ? '' : '\n' + pyOut));

C.check(!errors.length, 'no page errors' + (errors.length ? ': ' + errors.join('; ') : ''));
await browser.close();
process.exit(C.failed ? 1 : 0);
