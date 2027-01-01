# Extending the Bench

A script on the same page as the Bench can add a panel beside the diagram and
work on the open model through `window.BPMNxBench`. With no extension loaded
the Bench looks and behaves the same.

```html
<!-- after the Bench's own script -->
<script type="module">
  const bench = window.BPMNxBench;
  await bench.ready;
  bench.addPanel({ id: 'notes', title: 'Notes', mount(el) {
    bench.on('change', s => { el.textContent = `${s.findings.length} finding(s)`; });
  }}).show();
</script>
```

| Member | What it does |
|---|---|
| `apiVersion` | `1`. Raised when a change breaks existing extensions. |
| `ready` | Promise, resolved once the Bench has started. |
| `getState()` | `{open, name, xml, dirty, editing, enhancing, canUndo, canRedo, findings, selection}`. `selection` is `{kind, id}` (`element`, `flow`, `lane`, `participant`) or `null`. |
| `check(xml)` | Conformance findings for any BPMN text without opening it: `{ok, error, findings}`. |
| `apply(xml, label)` | Replaces the document as **one undoable step**: `{ok, changed, error}`. Unreadable XML is refused and the model is left alone. |
| `edit(label, mutate)` | Changes a copy of the BPMN DOM (`mutate(doc)`) as one undoable step. Returns whether anything changed. |
| `undo()`, `redo()` | Same as the edit bar. |
| `checkpoint(note)` | Adds the working copy to the **Versions** tab, without a download and without marking it saved. Resolves to `{n, name, summary}`. |
| `open(xml, name)` | Opens a document as a new file, asking first when there are unsaved changes. `false` if it was not opened. |
| `select(id)` | Selects an element or arrow. |
| `on(event, fn)` | `load`, `change` (every edit, undo and redo) or `select`. `fn` gets the state; the return value unsubscribes. |
| `addPanel({id, title, mount})` | Adds a tab next to the inspector and returns `{el, show, remove}`. Keys pressed in the panel do not trigger Bench shortcuts. |
| `engine` | `{parseModel, validate, effectivePolicy}`, the parity-tested engine. Treat its results as read-only. |

**Diagrams.** If the document given to `apply` has no BPMNDI and has the same
elements, arrows and lanes as the open one, the current drawing is kept.
Otherwise the Bench lays it out again, and its automatic layout does not draw
lanes or pools, so include BPMNDI when the process structure changes.
