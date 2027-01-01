# BPMNx

**BPMNx 1.1** is an open extension to the OMG BPMN 2.0 standard for modeling
agentic workflows. It declares, inside BPMN's own `<bpmn:extensionElements>`,
which parts of a process are operated by agents, whether each one runs on
model judgment (**AI**) or fixed logic (**Program**), and the guardrails that
bound them.

A BPMNx file **is** a BPMN 2.0 file. It opens in bpmn.io, Camunda Modeler or
any BPMN 2.0 tool; tools that don't know BPMNx ignore the extension.

```xml
<bpmn:serviceTask id="Task_Classify" name="Classify &amp; Score">
  <bpmn:extensionElements>
    <bpmnx:enhancement version="1.1" determinism="nondeterministic">
      <bpmnx:agent role="qualifier"/>
      <bpmnx:envelope confidenceThreshold="0.7" audited="true">
        <bpmnx:toolAllow ref="crm.read"/>
        <bpmnx:toolDeny ref="email.send"/>
      </bpmnx:envelope>
    </bpmnx:enhancement>
  </bpmn:extensionElements>
</bpmn:serviceTask>
```

## What's here

| Path | What |
|---|---|
| [`spec/SPECIFICATION.md`](spec/SPECIFICATION.md) | The specification (normative). Changes from 1.0 are in §10. |
| [`bench/index.html`](bench/index.html) | **BPMNx Bench**: open in a browser, load a `.bpmn`, see the diagram, conformance report, resolved policy, layout check and per-step one-pagers, and step tokens through it. It is the reference implementation. |
| [`schema/bpmnx-1.1.xsd`](schema/bpmnx-1.1.xsd) | XSD for the extension vocabulary (`bpmnx-1.0.xsd` kept for legacy files). |
| [`tools/`](tools) | Python CLI: validator, policy resolver, 1.0 → 1.1 migrator, BPMNDI layout generator. |
| [`examples/`](examples) | Element scope, lane inheritance (one deliberately failing), black-box participant. |
| [`tests/`](tests) | Parity test (Bench engine vs Python port) and fixture tests. |

## Use

```bash
pip install -r requirements.txt

python tools/validate_bpmnx.py examples/*.bpmn          # conformance (§7)
python tools/resolve_policy.py examples/02b-lane-inheritance-clean.bpmn   # effective policy (§6)
python tools/migrate_1_0_to_1_1.py --in-place old.bpmn  # 1.0 -> 1.1
python tools/add_bpmndi.py --in-place file.bpmn         # generate a diagram layout
```

Or skip the scripts: open `bench/index.html` and drag a file in. The Bench does all of it in the browser:

| In the Bench | Replaces |
|---|---|
| **Validate** tab | `validate_bpmnx.py` (same engine, parity-tested) |
| **Policy** tab, *Export .txt / .json* | `resolve_policy.py` (identical text output) |
| **Layout** tab: through / overlap / touch / cross / covered | `check_layout.py` |
| **Tools ▾ › Save .bpmn with diagram layout** | `add_bpmndi.py` (writes the layout the Bench draws into BPMNDI) |
| **Tools ▾ › Migrate BPMNx 1.0 → 1.1** | `migrate_1_0_to_1_1.py` |
| **Tools ▾ › Step one-pager(s)**, or *Step one-pager* in the inspector | per-step brief: what, who, actions, inputs, outputs, AI guardrails, one Letter page per step; print to PDF |

The Python tools stay for CI and batch use. To add a panel to the Bench from your own script, see
[`bench/EXTENSIONS.md`](bench/EXTENSIONS.md).

### Editing (Bench 1.3)

Press **✎ Edit** (or `E`); the **?** in the edit bar lists every gesture. The first edit writes the layout the Bench draws
into BPMNDI, so every shape has a fixed place; from then on the file is drawn
exactly as stored. Every change re-validates and re-resolves the policy, so
the Conformance and Policy tabs follow along.

| To | Do |
|---|---|
| Move | drag an element (centre snaps to a 10px grid, hold Alt for free placement); arrow keys nudge, Shift ×5 |
| Select several | Shift-click, or Shift-drag a box on empty canvas |
| Resize | corner handles on tasks and sub-processes; drag a lane's or pool's bottom edge, or a pool's right edge |
| Change lane | drop the element in the other lane (updates `flowNodeRef`, so lane guardrails follow) |
| Add | pick a shape in the palette, click the canvas (⊞ sub-process, ▤ pool; the first pool also wraps the existing process in one) |
| Connect | drag the ● beside a selected element onto another element (sequence flow, or message flow across pools), onto an arrow to merge into it, or into empty space to append a task |
| Reshape an arrow | select it, drag a segment; drag an end along its element to move the entry or exit point, onto another element to reconnect, or onto another arrow to merge (end) or split (start) there without a gateway; double-click a segment to remove a bend; *Re-route* hands it back to the router |
| Lanes and pools | click a lane or pool band: the inspector splits a pool into lanes, adds lanes, renames and deletes (a lane only when empty) |
| Rename | double-click, F2 or Enter; or the inspector's *edit* block |
| Change type / trigger / condition / default branch, add boundary events | inspector, *edit* block |
| Delete | Del or Backspace (takes boundary events, arrows and references with it) |
| Undo / redo | Ctrl/Cmd+Z, Ctrl/Cmd+Shift+Z (or Y) |
| Save | Ctrl/Cmd+S or 💾: writes back to the file when it was opened with *Open file…* in a Chromium browser, otherwise downloads it |
| Save a version | Ctrl/Cmd+Shift+S or *＋ Version*: downloads `name.vN.bpmn` and lists it in the **Versions** tab with your note and a change summary; *Restore* loads any version back (undoable) |

### Enhancing (Bench 1.3)

Press **✦ Enhance** (or `N`) to add the BPMNx layer to a process that is already modeled. Click an element and the
inspector offers AI or Program, agent, envelope, tools, constraints, reviews, escalations and properties; click a lane or
pool band for its guardrails. Enhance never changes the process itself, and Edit never shows BPMNx. Undo, save and
versions work the same in both.

### Saved work

Unsaved work is autosaved in the browser; reopening the same file offers to
restore it. Versions and drafts stay in this browser (IndexedDB) and are not
uploaded anywhere.

Saved files are plain BPMN 2.0 + BPMNx 1.1 with BPMNDI for every shape and
arrow (`exporter="BPMNx Bench" exporterVersion="1.3"`). Arrows you routed by
hand carry `bench:route="manual"` (namespace `http://bpmnx.org/schema/bench`)
on their `BPMNEdge`, which other tools ignore.

## Develop

```bash
pip install -r requirements.txt pytest
(cd tests && npm ci)
pytest -q tests          # fixtures + expected diagnostics
node tests/parity.mjs    # Bench and Python must agree on every file
(cd tests && npx playwright install chromium)
node tests/e2e/token-animation.mjs   # simulation token follows its arrows
node tests/e2e/editor.mjs            # editor, saving and versions, end to end
```

The Bench is authoritative. A rule change goes into the Bench's engine region
(between `@engine:begin` and `@engine:end`) first, then into
`tools/bpmnx_core.py`; CI fails until both agree. The editor lives outside the
engine region: it changes the XML and lets the engine read it again.

## License

Apache-2.0
