# Changelog

## 1.3 — unreleased

Tooling release: the BPMNx 1.1 language and namespace are unchanged.
Tracked in the [v1.3 milestone](https://github.com/SergioMEsteves/bpmnx.org/milestone/1).

- **Bench, simulation:** the live token now travels along the arrow it takes
  instead of jumping to the next element, and keeps moving through re-renders
  (auto-selecting an enhanced step used to redraw the diagram and reset it).
  Parallel joins wait for the last branch to arrive before the merged token
  leaves. `prefers-reduced-motion` keeps the instant move. (#6)
- **Bench, editor:** ✎ Edit (or `E`) switches the canvas to editing. The first
  edit writes the drawn layout into BPMNDI so every shape has a fixed place;
  from then on the file is drawn exactly as stored. (#7, #8)
  - drag elements (snap to a 10px grid, Alt for free placement), Shift-click or
    Shift-drag to select several, arrow keys nudge (Shift ×5);
  - boundary events ride with their host, or slide along its border when
    dragged alone; sub-process children move with their container;
  - dropping an element in another lane updates `flowNodeRef`, so the Policy
    tab shows the new inheritance immediately;
  - corner handles resize tasks and sub-processes; lane and pool edges resize
    lanes and pools and push what is below;
  - arrows re-route when their ends move; arrows routed by hand keep their
    shape and only their ends move;
  - undo/redo (Ctrl/Cmd+Z, Ctrl/Cmd+Shift+Z or Y), unsaved-changes marker and
    a warning before leaving or opening another file.
  - arrows: select one to drag its segments (ends slide along their shape or
    get a stub), drag an end onto another element to reconnect, double-click
    a segment to remove a bend, *Re-route* to hand it back to the router.
    Hand-made routes carry `bench:route="manual"` on their `BPMNEdge`. (#9)
  - palette: start, end, timer and message waits, task, user and service
    tasks, exclusive and parallel gateways; the drop point picks the process,
    lane and sub-process. Drag the ● beside a selected element onto another to
    connect (sequence flow, or message flow across pools), or into empty space
    to append a connected task. Double-click or F2 renames, Del deletes (with
    boundary events, arrows and every reference). The inspector's *edit* block
    sets name, type, event trigger, flow condition and default branch, and adds
    boundary events. (#10)
  - BPMNx enhancements have their own view, ✦ Enhance (or `N`), separate from
    ✎ Edit: Edit changes the process, Enhance adds BPMNx to it and can't move,
    add or delete anything. Its inspector edits the whole marker on
    an element, lane or pool (click a lane or pool band to select it): AI or
    Program, agent (role, model class, prompt, contracts), envelope (confidence,
    max steps, time budget, retry, audited, irreversible, allowed and denied
    tools, constraints), reviews, escalations and properties. Review and
    escalation targets are limited to reachable elements, so
    `E-REF-UNREACHABLE` is prevented rather than reported. Every change
    re-resolves the policy and re-validates. (#11)
  - saving: Ctrl/Cmd+S writes back to a file opened with *Open file…* where
    the browser allows (File System Access API), otherwise downloads; saved
    files carry full BPMNDI and `exporter="BPMNx Bench" exporterVersion="1.3"`.
    *＋ Version* (Ctrl/Cmd+Shift+S) writes `name.vN.bpmn` and keeps it, with a
    note and a change summary, in the new **Versions** tab, where any version
    can be restored. Unsaved edits are autosaved in the browser and offered
    back when the file is opened again. Storage sits behind one small interface
    so accounts and cloud storage can replace it. (#12)
  - after first review: the **?** button opens a help panel on click; the
    palette adds expanded sub-processes and pools (the first pool wraps the
    existing process in a collaboration); the pool and lane inspector in Edit splits a
    pool into lanes, adds and deletes lanes and deletes pools; arrow ends can be
    dragged along their element to move the entry or exit point, or dropped on
    another arrow to merge into it (or split from it) without a gateway; the
    connect handle can merge into an arrow too; a lane-less pool grows to fit
    new elements.
- **Bench, extension API:** a script on the same page can add a side panel, follow
  the open model and change it as undoable steps through `window.BPMNxBench`
  (`bench/EXTENSIONS.md`). Without an extension nothing changes.
- **Bench, fixes:** the speed selector had no effect (every speed ran at 0.5×).
- **Engine, fix:** a sub-process containing a sub-process with the same id froze the
  Bench and hung the validator. Both now finish reading the file.
- **Tests:** Playwright E2E for the token animation and the editor, saving
  and versions (`tests/e2e/`), run in CI; every edited file is re-checked with
  `tools/validate_bpmnx.py --strict`. New fixture
  `tests/fixtures/bench/parallel-join.bpmn`. (#13)
- **Docs:** README *Editing* section with every gesture and shortcut.

## 1.1 — 2026-11

Spec: see `spec/SPECIFICATION.md` §10 for the normative changes.

- **Namespace** `http://bpmnx.org/schema/1.1/bpmnx`, `version="1.1"`. 1.0
  documents are still accepted (`W-LEGACY-NS`); mixing is `E-NS-MIXED`.
- **Determinism** is now defined as AI (nondeterministic, model judgment) vs
  Program (deterministic logic an agent drives as a tool).
- **Typed boundary events** are enhanceable; `intermediateThrowEvent` is not.
- **Drawn routes:** `onFailRef`/`targetRef` must be reachable by sequence flow
  (`E-REF-UNREACHABLE`). AI gateway outcomes need named flows (`W-GW-OUTCOME`,
  `W-GW-FLOW`).
- **Nested lanes** (`childLaneSet`) inherit outer → inner.
- **Irreversible gate** is a human element immediately upstream.
- **Bench** moved to `bench/index.html` and is the reference implementation.
- **Tools** rebuilt on `tools/bpmnx_core.py`, a port of the Bench engine:
  - participant scope now resolved;
  - `timeBudget` merges by minimum;
  - pool contradictions and irreversible gating are checked.
  New: `migrate_1_0_to_1_1.py`, `add_bpmndi.py`.
- **Examples** migrated to 1.1 with BPMNDI. Example 01 now draws its escalation
  and review-failure routes, routes the `disqualified` outcome, and shows an
  irreversible Program step behind a human gate.
- **Repo:** README no longer duplicates the spec. Added `requirements.txt`,
  tests, parity check and CI.

## 1.0

Initial draft.
