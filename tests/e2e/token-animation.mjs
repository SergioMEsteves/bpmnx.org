// E2E: the simulation token travels along the arrow it takes, and survives
// re-renders (selection, inspector) mid-move. Issue #6.
//
// Usage: node tests/e2e/token-animation.mjs
// Needs the `playwright` package and a Chromium (npx playwright install chromium,
// or PW_CHROMIUM=/path/to/chromium).
import { chromium } from 'playwright';
import { dirname, join } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const root = join(dirname(fileURLToPath(import.meta.url)), '..', '..');
const bench = pathToFileURL(join(root, 'bench', 'index.html')).href;
const files = [
  'examples/01-element-enhancement.bpmn',
  'examples/02b-lane-inheritance-clean.bpmn',
  'tests/fixtures/bench/parallel-join.bpmn',
  'tests/fixtures/rules/boundary-and-throw.bpmn',
];

const browser = await chromium.launch(process.env.PW_CHROMIUM ? { executablePath: process.env.PW_CHROMIUM } : {});
const page = await browser.newPage();
const errors = [];
page.on('pageerror', e => errors.push(e.message));
await page.goto(bench);
let failed = 0;
const fail = (f, msg) => { failed++; console.log(`FAIL ${f}: ${msg}`); };

for (const f of files) {
  await page.setInputFiles('input[type=file]', join(root, f));
  await page.waitForFunction(() => STATE.model && STATE.tokens.length > 0);
  const res = await page.evaluate(async () => {
    const sleep = ms => new Promise(r => setTimeout(r, ms));
    STATE.manualBranch = false; STATE.speed = 1;
    const drawn = () => new Map([...document.querySelectorAll('#tokenLayer g')]
      .filter(g => !g.getAttribute('data-tok').startsWith('g') && g.style.visibility !== 'hidden')
      .map(g => { const [x, y] = g.getAttribute('transform').match(/[-\d.]+/g).map(Number); return [Number(g.getAttribute('data-tok')), { x, y }]; }));
    const dist = (pt, pts) => { let best = Infinity;
      for (let i = 1; i < pts.length; i++) { const a = pts[i-1], b = pts[i], dx = b.x-a.x, dy = b.y-a.y, L = dx*dx+dy*dy;
        let t = L ? ((pt.x-a.x)*dx + (pt.y-a.y)*dy) / L : 0; t = Math.max(0, Math.min(1, t));
        best = Math.min(best, Math.hypot(a.x+dx*t-pt.x, a.y+dy*t-pt.y)); }
      return best; };
    const out = { steps: 0, moving: 0, problems: [] };
    for (let k = 0; k < 20 && STATE.tokens.length; k++) {
      step(); out.steps++;
      await sleep(110);
      select(STATE.selectedId, true);                // force a full re-render mid-move
      await sleep(40);
      const pos = drawn();
      for (const tok of STATE.tokens) {
        const a = STATE.tokAnim.get(tok.id), p = pos.get(tok.id);
        if (!a || !p) continue;
        if (performance.now() < a.t0 + a.dur && a.pts.length > 1) {
          out.moving++;
          const off = dist(p, a.pts);
          if (off > 0.5) out.problems.push(`token ${tok.id} → ${tok.at} is ${off.toFixed(1)} off its path`);
          if (tok.via) { const e = STATE.diag.edges.find(e => e.id === tok.via);
            const offEdge = dist(p, [center(STATE.diag.boxes.get(e.from)), ...e.pts, center(STATE.diag.boxes.get(tok.at))]);
            if (offEdge > 0.5) out.problems.push(`token ${tok.id} left arrow ${tok.via}`); }
        }
      }
      await sleep(900);
      const end = drawn();
      for (const tok of STATE.tokens) { const p = end.get(tok.id), c = center(STATE.diag.boxes.get(tok.at));
        if (p && Math.hypot(p.x-c.x, p.y-c.y) > 0.5) out.problems.push(`token ${tok.id} did not arrive at ${tok.at}`); }
    }
    return out;
  });
  if (res.moving === 0) fail(f, 'no token was ever caught mid-move (teleport)');
  res.problems.forEach(p => fail(f, p));
  if (!res.problems.length && res.moving) console.log(`ok   ${f}: ${res.steps} steps, ${res.moving} mid-move samples on the arrow`);
}
if (errors.length) { failed++; console.log('FAIL page errors:\n  ' + errors.join('\n  ')); }
await browser.close();
process.exit(failed ? 1 : 0);
