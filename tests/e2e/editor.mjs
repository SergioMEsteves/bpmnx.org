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

const { browser, page, errors, downloads } = await openBench();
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

// ---- arrows (#9): reshape, hand-routed arrows keep their shape, reconnect ----
await load(page, 'examples/01-element-enhancement.bpmn');
await page.click('#editBtn');
await page.evaluate(() => selectEdge('F3'));
const grip = await centerOf('.ed-grip');
await drag(grip, 0, 50);
const f3 = await page.evaluate(() => edgePts('F3'));
C.check(f3.length > 2 && f3.some(q => q.y > 160), `dragging a segment reshapes the arrow (${f3.length} points)`);
C.check(await page.evaluate(() => [...STATE.model.doc.getElementsByTagNameNS(DI, 'BPMNEdge')].some(e => e.getAttribute('bpmnElement') === 'F3' && isManualEdge(e))), 'reshaped arrow is marked bench:route="manual"');
await page.evaluate(() => moveNodes(['Task_Approve'], 0, 20));
const f3b = await page.evaluate(() => edgePts('F3'));
C.check(f3b.length === f3.length && f3b[0].x === f3[0].x && f3b[1].y === f3[1].y, 'moving an end keeps the hand-made route, only the end follows');
await page.evaluate(() => selectEdge('F3'));
const ends = await page.evaluate(() => [...document.querySelectorAll('.ed-end')].map(e => { const r = e.getBoundingClientRect(); return { x: r.x + r.width / 2, y: r.y + r.height / 2 }; }));
const hr = await centerOf('.node[data-id="Task_HumanReview"]');
await drag(ends[1], hr.x - ends[1].x, hr.y - ends[1].y);
C.check(await page.evaluate(() => { const f = STATE.model.flowsById.get('F3'); return f.targetRef === 'Task_HumanReview' && STATE.model.nodesById.get('Task_HumanReview').incoming.includes('F3') && !STATE.model.nodesById.get('Task_Approve').incoming.includes('F3'); }), 'dragging an arrow end onto another element reconnects it (refs and incoming lists)');

// ---- create, connect, rename, retype, boundary, delete (#10) ----
await load(page, 'examples/02b-lane-inheritance-clean.bpmn');
await page.keyboard.press('e');
const toScreen = (x, y) => page.evaluate(([x, y]) => { const v = STATE.view, svg = $('#canvas'); const q = svg.createSVGPoint(); q.x = x * v.k + v.tx; q.y = y * v.k + v.ty; const r = q.matrixTransform(svg.getScreenCTM()); return { x: r.x, y: r.y }; }, [x, y]);
const human = await page.evaluate(() => ({ ...STATE.diag.lanes.find(l => l.id === 'Lane_Human') }));
await page.click('#palette button[data-key="serviceTask"]');
const spot = await toScreen(human.x + 500, human.y + human.h / 2);
await page.mouse.click(spot.x, spot.y);
const made = await page.evaluate(() => { const n = STATE.model.nodesById.get(STATE.selectedId); return n && { id: n.id, local: n.local, lane: n.laneId }; });
C.check(made && made.local === 'serviceTask' && made.lane === 'Lane_Human', 'palette + click places a service task in the lane under the pointer');
await page.evaluate(() => { ED.sel = new Set(['Task_Approve']); select('Task_Approve'); });
const conn = await centerOf('.ed-conn'), tgt = await centerOf(`.node[data-id="${made.id}"]`);
await drag(conn, tgt.x - conn.x, tgt.y - conn.y);
C.check(await page.evaluate(id => STATE.model.nodesById.get(id).incoming.length === 1, made.id), 'dragging the connect handle onto an element adds a sequence flow');
await page.evaluate(id => { ED.sel = new Set([id]); select(id); }, made.id);
const conn2 = await centerOf('.ed-conn');
await drag(conn2, 180, 60);
const app = await page.evaluate(() => { const n = STATE.model.nodesById.get(STATE.selectedId); return { id: n.id, incoming: n.incoming.length }; });
C.check(app.id !== made.id && app.incoming === 1, 'dragging the connect handle to empty space appends a connected task');
await page.keyboard.press('F2'); await page.keyboard.type('Notify customer'); await page.keyboard.press('Enter');
C.check(await page.evaluate(id => STATE.model.nodesById.get(id).name, app.id) === 'Notify customer', 'F2 renames in place');
await page.selectOption('.edit-fields select', 'userTask');
C.check(await page.evaluate(id => STATE.model.nodesById.get(id).local, app.id) === 'userTask', 'inspector changes the task type, keeping the id');
await page.evaluate(id => addBoundary(id, 'timerEventDefinition'), app.id);
await page.evaluate(id => { ED.sel = new Set([id]); select(id); }, app.id);
await page.keyboard.press('Delete');
C.check(await page.evaluate(id => !STATE.model.nodesById.has(id) && ![...STATE.model.nodesById.values()].some(n => n.attachedToRef === id) && ![...STATE.model.flowsById.values()].some(f => f.targetRef === id), app.id), 'Delete removes the element, its boundary events and its arrows');
C.check(await page.evaluate(id => STATE.model.nodesById.get(id).outgoing.length === 0, made.id), '…and the incoming/outgoing references at the other end');

// ---- BPMNx enhancements (#11) ----
const fill = async (label, val) => {
  const c = page.locator('.enh-edit .ef-row', { hasText: label }).first().locator('input,textarea,select').first();
  const kind = await c.evaluate(e => e.tagName + ':' + (e.type || ''));
  if (kind.startsWith('SELECT')) await c.selectOption(val);
  else if (kind === 'INPUT:checkbox') await c.setChecked(val);
  else { await c.fill(val); await c.evaluate(e => e.dispatchEvent(new Event('change'))); }
};
await page.evaluate(() => select('Task_Classify'));
C.check(await page.evaluate(() => !document.querySelector('.enh-edit') && !!document.querySelector('.edit-fields')), 'Edit shows process fields only, no BPMNx');
const textBefore = await page.evaluate(() => STATE.srcText);
await page.click('#enhanceBtn');
C.check(await page.evaluate(() => !ED.on && ENHANCE.on && !!document.querySelector('.enh-edit') && !document.querySelector('.edit-fields:not(.enh-edit)') && getComputedStyle($('#palette')).display === 'none'), 'Enhance replaces Edit and shows BPMNx fields only, for the same element');
await drag(await centerOf('.node[data-id="Task_Classify"]'), 40, 40);
await page.evaluate(() => select('Task_Classify'));
for (const k of ['Delete', 'ArrowRight', 'F2']) await page.keyboard.press(k);
C.check(await page.evaluate(() => STATE.srcText) === textBefore && !(await page.$('.ed-inline')), 'Enhance cannot move, delete or rename');
await fill('Confidence', '0.9');
await fill('Tools denied', 'payments.charge: never charges');
const pol = await page.evaluate(() => { const e = effectivePolicy(STATE.model, STATE.model.nodesById.get('Task_Classify')); return { conf: e.confidenceThreshold.val, deny: e.toolDeny.map(t => t.ref) }; });
C.check(pol.conf === 0.9 && pol.deny.includes('payments.charge') && pol.deny.includes('email.send'), 'envelope edits reach the resolved policy (lane deny still inherited)');
await page.click('.enh-edit button:has-text("+ escalation")');
const routes = await page.evaluate(() => [...document.querySelectorAll('.enh-edit .ef-row')].filter(r => r.textContent.startsWith('Route to')).map(r => [...r.querySelectorAll('option')].map(o => o.value)));
const reach = await page.evaluate(() => [...reachableFrom(STATE.model, STATE.model.nodesById.get('Task_Classify'))]);
C.check(routes.length === 1 && routes[0].slice(1).every(v => reach.includes(v)), 'escalation targets offered are only reachable elements');
const plain = await page.evaluate(() => [...STATE.model.nodesById.values()].find(n => !n.enh && n.local === 'serviceTask').id);
await page.evaluate(id => select(id), plain);
await page.click('.enh-edit button:has-text("Program")');
C.check(await page.evaluate(id => STATE.model.nodesById.get(id).enh?.determinism, plain) === 'deterministic', 'a plain task can be enhanced as Program');
await page.click('.enh-edit button:has-text("Remove enhancement")');
C.check(await page.evaluate(id => !STATE.model.nodesById.get(id).enh && !kid(bpmnEl(STATE.model.doc, id), BPMN, 'extensionElements'), plain), 'removing it leaves no empty extensionElements');
const laneSpot = await page.evaluate(() => { const l = STATE.diag.lanes.find(l => l.id === 'Lane_AI'); const v = STATE.view, svg = $('#canvas'); const q = svg.createSVGPoint(); q.x = (l.x + 60) * v.k + v.tx; q.y = (l.y + l.h - 15) * v.k + v.ty; const r = q.matrixTransform(svg.getScreenCTM()); return { x: r.x, y: r.y }; });
await page.mouse.click(laneSpot.x, laneSpot.y);
C.check(await page.evaluate(() => STATE.selectedScope && STATE.selectedScope.id === 'Lane_AI'), 'clicking a lane band selects the lane');
await fill('Tools denied', 'email.send\nbilling\nsms.send: no texting');
const laneDeny = () => page.evaluate(() => effectivePolicy(STATE.model, STATE.model.nodesById.get('Task_Draft')).toolDeny.some(t => t.ref === 'sms.send'));
C.check(await laneDeny(), 'a lane deny added in the form is inherited by its elements');
await page.evaluate(() => document.activeElement.blur());
await page.keyboard.press('Control+z');
C.check(!(await laneDeny()), 'Ctrl+Z works in the Enhance view');
await page.keyboard.press('Control+Shift+z');
if (process.env.SHOT) { await page.evaluate(() => select('Task_Classify')); await page.screenshot({ path: process.env.SHOT }); }
await page.keyboard.press('e');
C.check(await page.evaluate(() => ED.on && !ENHANCE.on), 'E switches from Enhance back to Edit');

// ---- save, versions, autosave (#12) ----
await page.waitForTimeout(1400);                                  // autosave settles
C.check(!!(await page.evaluate(() => Store.getDraft(docKey()))), 'edits are autosaved as a draft');
await page.keyboard.press('Control+s');
await page.waitForFunction(() => !ED.dirty);
const saved = downloads[downloads.length - 1];
C.check(saved && saved.suggestedFilename() === '02b-lane-inheritance-clean.bpmn', 'Ctrl+S saves (downloads where the browser cannot write back)');
C.check(!(await page.evaluate(() => Store.getDraft(docKey()))), 'saving clears the draft');
const savedText = await page.evaluate(() => STATE.srcText);
C.check(/exporter="BPMNx Bench"/.test(savedText) && /exporterVersion="1.3"/.test(savedText), 'saved file names its exporter');
await page.evaluate(() => rename('Task_Draft', 'Draft the summary'));
await page.keyboard.press('Control+Shift+s');
await page.fill('#verPop input', 'renamed draft step'); await page.keyboard.press('Enter');
await page.waitForFunction(() => STATE.srcName.endsWith('.v1.bpmn') && !ED.dirty);
await page.evaluate(() => moveNodes(['Task_Classify'], 0, 20));
await page.click('#versionBtn'); await page.fill('#verPop input', 'moved classify'); await page.click('#verPop button:has-text("Save version")');
await page.waitForFunction(() => STATE.srcName.endsWith('.v2.bpmn'));
await page.click('#tabVersions');
await page.waitForFunction(() => document.querySelectorAll('#versionsBody .vrow').length === 3);
const rows = await page.evaluate(() => [...document.querySelectorAll('#versionsBody .vrow')].slice(1).map(r => r.textContent));
C.check(/v2/i.test(rows[0]) && /moved classify/.test(rows[0]) && /1 moved/.test(rows[0]) && /renamed draft step/.test(rows[1]) && /1 changed/.test(rows[1]),
  'Versions tab lists v2 and v1 with notes and change summaries');
C.check(downloads.map(d => d.suggestedFilename()).join(',').includes('02b-lane-inheritance-clean.v2.bpmn'), 'a new version is written as name.vN.bpmn');
await page.click('#versionsBody .vrow:last-child button:has-text("Restore")');
C.check(await page.evaluate(() => ED.undo[ED.undo.length - 1].label === 'restore version 1' && STATE.diag.boxes.get('Task_Classify').y !== undefined), 'restoring a version is an undoable edit');
await page.keyboard.press('Control+z');

// ---- feedback round: help, ports, merge/split, pools, lanes, sub-processes ----
await load(page, 'examples/01-element-enhancement.bpmn');
await page.keyboard.press('e');
await page.click('#helpBtn');
C.check(await page.isVisible('#edHelp'), 'the ? button opens the editing help on click');
await page.click('#helpClose');
const scr = (x, y) => page.evaluate(([x, y]) => { const v = STATE.view, svg = $('#canvas'); const q = svg.createSVGPoint(); q.x = x * v.k + v.tx; q.y = y * v.k + v.ty; const r = q.matrixTransform(svg.getScreenCTM()); return { x: r.x, y: r.y }; }, [x, y]);
const endsOf = () => page.evaluate(() => [...document.querySelectorAll('.ed-end')].map(e => { const r = e.getBoundingClientRect(); return { x: r.x + r.width / 2, y: r.y + r.height / 2 }; }));
const dragTo = async (a, b) => { await page.mouse.move(a.x, a.y); await page.mouse.down(); await page.mouse.move(b.x, b.y, { steps: 8 }); await page.mouse.up(); };
await page.evaluate(() => selectEdge('F3'));
const ap = await page.evaluate(() => ({ ...STATE.diag.boxes.get('Task_Approve') }));
await dragTo((await endsOf())[1], await scr(ap.x + ap.w / 2, ap.y + 2));
const f3e = await page.evaluate(() => { const p = edgePts('F3'); return { end: p[p.length - 1], target: STATE.model.flowsById.get('F3').targetRef }; });
C.check(f3e.target === 'Task_Approve' && f3e.end.y === ap.y && Math.abs(f3e.end.x - (ap.x + ap.w / 2)) < 1, 'dragging an arrow end along its element moves the entry point (here to the top)');
const f5 = await page.evaluate(() => edgePts('F5'));
await page.evaluate(() => selectEdge('F_Disqualified'));
await dragTo((await endsOf())[1], await scr((f5[0].x + f5[1].x) / 2, f5[0].y));
const mg = await page.evaluate(() => { const p = edgePts('F_Disqualified'); return { target: STATE.model.flowsById.get('F_Disqualified').targetRef, last: p[p.length - 1], label: ED.undo[ED.undo.length - 1].label }; });
C.check(mg.target === 'End_Manual' && mg.last.x === f5[f5.length - 1].x && mg.last.y === f5[f5.length - 1].y && /merge/.test(mg.label), 'dropping an arrow end on another arrow merges into it: same target, shared final run, no gateway');
await page.keyboard.press('Control+z');
await page.evaluate(() => selectEdge('F_Disqualified'));
const f4 = await page.evaluate(() => edgePts('F4'));
await dragTo((await endsOf())[0], await scr((f4[0].x + f4[1].x) / 2, f4[0].y));
C.check(await page.evaluate(() => STATE.model.flowsById.get('F_Disqualified').sourceRef === 'Task_Approve' && STATE.model.nodesById.get('Gw_Route').outgoing.indexOf('F_Disqualified') < 0), 'dropping an arrow start on another arrow splits from it (source becomes that arrow\'s source)');
await page.keyboard.press('Control+z');
await page.evaluate(() => { ED.sel = new Set(['Task_HumanReview']); select('Task_HumanReview'); });
const f4b = await page.evaluate(() => edgePts('F4b'));
await dragTo(await centerOf('.ed-conn'), await scr((f4b[0].x + f4b[1].x) / 2, f4b[0].y));
C.check(await page.evaluate(() => STATE.model.nodesById.get('Task_HumanReview').outgoing.some(id => STATE.model.flowsById.get(id).targetRef === 'End_Sent')), 'dropping the connect handle on an arrow adds a flow that merges into it');
await page.click('#palette button[data-key="pool"]');
await page.mouse.click(600, 640);
const pools = await page.evaluate(() => ({ collab: STATE.model.collaborationId, parts: [...STATE.model.participantsById.values()].map(p => p.processRef), boxes: STATE.diag.pools.map(p => ({ ...p })), sel: STATE.selectedScope }));
C.check(pools.collab && pools.parts.length === 2 && pools.parts.every(Boolean) && pools.sel?.kind === 'participant', 'adding a pool to a plain process wraps the process in a pool and adds a new one');
C.check(pools.boxes[0].y + pools.boxes[0].h <= pools.boxes[1].y, 'the new pool sits below the existing one');
await page.click('#inspBody button:has-text("Split into lanes")');
await page.click('#inspBody button:has-text("Lane below")');
C.check(await page.evaluate(() => [...STATE.model.lanesById.values()].filter(l => l.processId === STATE.model.participantsById.get(STATE.diag.pools[1].id).processRef).length) === 3, 'pool inspector splits a pool into lanes and adds lanes below');
await page.keyboard.press('Delete');
C.check(await page.evaluate(() => STATE.model.lanesById.size) === 2, 'Del removes an empty lane');
const lane1 = await page.evaluate(() => ({ ...STATE.diag.lanes[0] }));
await page.click('#palette button[data-key="subProcess"]');
await page.mouse.click(...Object.values(await scr(lane1.x + 260, lane1.y + lane1.h / 2)));
const spId = await page.evaluate(() => STATE.selectedId);
C.check(await page.evaluate(id => { const n = STATE.model.nodesById.get(id); return n.local === 'subProcess' && [...STATE.model.nodesById.values()].some(c => c.parentId === id); }, spId), 'palette adds an expanded sub-process with a start event inside');
const spb = await page.evaluate(id => ({ ...STATE.diag.boxes.get(id) }), spId);
await page.click('#palette button[data-key="task"]');
await page.mouse.click(...Object.values(await scr(spb.x + 220, spb.y + spb.h / 2)));
C.check(await page.evaluate(id => STATE.model.nodesById.get(STATE.selectedId).parentId === id, spId), 'a task dropped inside the sub-process belongs to it');
C.check(await page.evaluate(() => STATE.validation.filter(v => v.severity === 'error').length) === 0, 'still conformant after all of that');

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
