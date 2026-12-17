#!/usr/bin/env python3
"""Generate BPMNDI (diagram interchange) for a BPMN/BPMNx file that lacks it.

Simple deterministic layered layout: each flow node goes in a column by its
longest-path depth from the process's start nodes; each lane (or each process
without lanes) is a horizontal band; pools stack vertically. Boundary events
sit on the bottom edge of their host. Message flows are drawn as straight
vertical-ish connectors. The output opens in bpmn.io / Camunda Modeler / the
BPMNx Bench; hand-tune positions there if you want a prettier diagram.

A sub-process that has flow-node children and no sequence flows of its own
(typically an event sub-process) is drawn expanded, as a block at the bottom of
its lane, with its children laid out inside it by the same rules.

Any existing <bpmndi:BPMNDiagram> is replaced.

Usage:
  python tools/add_bpmndi.py FILE.bpmn [--in-place]
"""
import argparse
import sys
from collections import defaultdict

from lxml import etree

BPMN = 'http://www.omg.org/spec/BPMN/20100524/MODEL'
BPMNDI = 'http://www.omg.org/spec/BPMN/20100524/DI'
DC = 'http://www.omg.org/spec/DD/20100524/DC'
DI = 'http://www.omg.org/spec/DD/20100524/DI'

SIZE = {'event': (36, 36), 'gateway': (50, 50), 'task': (110, 80)}
COL_W, ROW_H, POOL_HDR, LANE_HDR, PAD_X, BAND_PAD = 170, 120, 30, 30, 40, 20
SUB_HDR, SUB_GAP, SUB_MIN_W = 26, 16, 340   # expanded sub-process block: title strip, spacing, min width
SUBPROC = {'subProcess', 'transaction', 'adHocSubProcess'}
FLOW = {'task', 'serviceTask', 'userTask', 'businessRuleTask', 'scriptTask', 'sendTask',
        'receiveTask', 'manualTask', 'callActivity', 'subProcess', 'transaction', 'adHocSubProcess',
        'exclusiveGateway', 'inclusiveGateway', 'parallelGateway', 'eventBasedGateway', 'complexGateway',
        'startEvent', 'endEvent', 'intermediateCatchEvent', 'intermediateThrowEvent', 'boundaryEvent'}


def q(ns, local):
    return f'{{{ns}}}{local}'


# gateway notation: a decision keeps the diamond; a parallel split/join is a
# slim bar (noticeable, but not read as a condition); a pure exclusive merge
# carries no information and is a small dot
BAR, DOT = (12, 50), (14, 14)


def gw_style(local, nin, nout):
    if local == 'parallelGateway':
        return 'bar'
    if local in ('exclusiveGateway', 'inclusiveGateway') and nin > 1 and nout <= 1:
        return 'dot'
    return 'diamond'


def node_size(local, nid, deg):
    if kind(local) == 'gateway':
        st = gw_style(local, deg[0].get(nid, 0), deg[1].get(nid, 0))
        if st == 'bar':
            return BAR
        if st == 'dot':
            return DOT
    return SIZE[kind(local)]


def kind(local):
    if local.endswith('Event'):
        return 'event'
    if local.endswith('Gateway'):
        return 'gateway'
    return 'task'


def layout_process(proc):
    """Return {id: (col, band_key, local)}, ordered band keys, attached boundary map."""
    nodes = {n.get('id'): n for n in proc if isinstance(n.tag, str)
             and etree.QName(n).localname in FLOW}
    boundary = {i: n.get('attachedToRef') for i, n in nodes.items()
                if etree.QName(n).localname == 'boundaryEvent'}
    succ = defaultdict(list)
    indeg = defaultdict(int)
    for f in proc.iter(q(BPMN, 'sequenceFlow')):
        s, t = f.get('sourceRef'), f.get('targetRef')
        if s in nodes and t in nodes:
            succ[s].append(t)
            indeg[t] += 1
    # longest-path depth by bounded relaxation; a boundary event shares its
    # host's column (weight-0 edge), everything else is one column on
    # drop back-edges (loops such as "return for rework") so they don't push
    # the whole downstream graph to the right; found by DFS from the sources
    back, state = set(), {}
    kids = defaultdict(list)
    for u in succ:
        kids[u].extend(succ[u])
    for b, h in boundary.items():
        if h in nodes:
            kids[h].append(b)

    def dfs(root):
        stack = [(root, iter(kids[root]))]
        state[root] = 1
        while stack:
            u, it = stack[-1]
            v = next(it, None)
            if v is None:
                state[u] = 2
                stack.pop()
            elif state.get(v) == 1:
                back.add((u, v))
            elif v not in state:
                state[v] = 1
                stack.append((v, iter(kids[v])))

    for n in [n for n in nodes if indeg[n] == 0 and n not in boundary] + list(nodes):
        if n not in state:
            dfs(n)
    edges = [(u, v, 1) for u in succ for v in succ[u] if (u, v) not in back] + \
            [(h, b, 0) for b, h in boundary.items() if h in nodes]
    depth = {n: 0 for n in nodes}
    for _ in range(len(nodes)):
        changed = False
        for u, v, w in edges:
            if depth[u] + w > depth[v] and depth[u] + w <= len(nodes):
                depth[v] = depth[u] + w
                changed = True
        if not changed:
            break

    # lanes (innermost wins)
    lane_of = {}
    lanes = []

    def walk(ls, d):
        for lane in ls.findall(q(BPMN, 'lane')):
            lanes.append((lane.get('id'), d, lane))
            for r in lane.findall(q(BPMN, 'flowNodeRef')):
                lane_of[(r.text or '').strip()] = lane.get('id')
            for c in lane.findall(q(BPMN, 'childLaneSet')):
                walk(c, d + 1)

    for ls in proc.findall(q(BPMN, 'laneSet')):
        walk(ls, 0)
    leaf_lanes = [lid for lid, d, el in lanes if el.find(q(BPMN, 'childLaneSet')) is None]
    bands = leaf_lanes or [None]
    for b, host in boundary.items():
        lane_of[b] = lane_of.get(host)
    placed = {n: (depth[n], lane_of.get(n) if leaf_lanes else None,
                  etree.QName(nodes[n]).localname) for n in nodes}
    return placed, bands, boundary, lanes


def assign_rows(placed, boundary, flows):
    """Rows within each (band, column): a node inherits the row of its first-placed
    predecessor; a gateway's k-th branch goes k rows down, a boundary event's
    successor one row down; collisions in a column bump downward. One pass per
    column, so a node inherits the row its predecessor actually got after
    collision bumps (not the row it wanted). Returns (slot, rows per (band, col))."""
    outs_of = defaultdict(list)
    for s_, t_ in flows:
        outs_of[s_].append(t_)
    rows_in_band = defaultdict(set)
    slot = {}
    by_col = defaultdict(list)
    for nid in placed:
        if nid not in boundary:
            by_col[placed[nid][0]].append(nid)
    order = {n: i for i, n in enumerate(placed)}
    for c in sorted(by_col):
        want = {}
        for nid in by_col[c]:
            best = None
            for s_, t_ in flows:
                if t_ != nid:
                    continue
                if s_ in boundary:
                    if boundary[s_] not in slot:
                        continue
                    base = slot[boundary[s_]] + 1
                elif s_ in slot:
                    base = slot[s_] + (outs_of[s_].index(nid) if placed[s_][2].endswith('Gateway') else 0)
                else:
                    continue
                best = base if best is None else min(best, base)
            want[nid] = best or 0
        for nid in sorted(by_col[c], key=lambda n: (want[n], order[n])):
            band = placed[nid][1]
            r = want[nid]
            while r in rows_in_band[(band, c)]:
                r += 1
            slot[nid] = r
            rows_in_band[(band, c)].add(r)
    return slot, {k: max(v) + 1 for k, v in rows_in_band.items()}


def build(root):
    for d in root.findall(q(BPMNDI, 'BPMNDiagram')):
        root.remove(d)
    collab = root.find(q(BPMN, 'collaboration'))
    procs = {p.get('id'): p for p in root.findall(q(BPMN, 'process'))}
    parts = collab.findall(q(BPMN, 'participant')) if collab is not None else []

    diagram = etree.SubElement(root, q(BPMNDI, 'BPMNDiagram'), id='BPMNDiagram_1')
    plane_ref = collab.get('id') if collab is not None else next(iter(procs))
    plane = etree.SubElement(diagram, q(BPMNDI, 'BPMNPlane'), id='BPMNPlane_1', bpmnElement=plane_ref)

    def shape(el_id, x, y, w, h, **extra):
        s = etree.SubElement(plane, q(BPMNDI, 'BPMNShape'), id=f'{el_id}_di', bpmnElement=el_id, **extra)
        etree.SubElement(s, q(DC, 'Bounds'), x=str(int(x)), y=str(int(y)), width=str(int(w)), height=str(int(h)))

    bounds = {}
    y = 40
    pool_specs = [(p.get('id'), p.get('processRef')) for p in parts] or [(None, pid) for pid in procs]
    # black-box pools span the full diagram width and sit above the white-box
    # pools if their message flows mostly touch the top lane, otherwise below
    white = [s for s in pool_specs if procs.get(s[1]) is not None]
    black = [s for s in pool_specs if procs.get(s[1]) is None]
    if collab is not None and white and black:
        first = procs[white[0][1]]
        leaf = [ln for ln in first.iter(q(BPMN, 'lane')) if ln.find(q(BPMN, 'childLaneSet')) is None]
        lane_ix = {(r.text or '').strip(): i for i, ln in enumerate(leaf) for r in ln.iter(q(BPMN, 'flowNodeRef'))}
        half = (len(leaf) - 1) / 2 if leaf else 0
        mfs = collab.findall(q(BPMN, 'messageFlow'))

        def ends(pid):
            return [f.get('targetRef') if f.get('sourceRef') == pid else f.get('sourceRef')
                    for f in mfs if pid in (f.get('sourceRef'), f.get('targetRef'))]

        def votes(pid):  # endpoints in the upper half of the lanes pull the pool above
            return sum(1 if lane_ix.get(e, 0) <= half else -1 for e in ends(pid))
        above = [s for s in black if votes(s[0]) > 0]
        below = [s for s in black if s not in above]
        # the busiest counterparty sits next to the process
        above.sort(key=lambda s: len(ends(s[0])))
        below.sort(key=lambda s: -len(ends(s[0])))
        pool_specs = above + white + below
    deferred_black = []
    for part_id, pref in pool_specs:
        proc = procs.get(pref)
        if proc is None:  # black-box pool: header bar only, width fixed up below
            shape(part_id, 40, y, 700, 80, isHorizontal='true')
            bounds[part_id] = (40, y, 700, 80)
            deferred_black.append(part_id)
            y += 80 + 40
            continue
        placed, bands, boundary, lanes = layout_process(proc)
        # expanded sub-process blocks (children, no sequence flows of their own)
        # are taken out of the grid and drawn at the bottom of their lane
        flows_all = [(f.get('sourceRef'), f.get('targetRef')) for f in proc.iter(q(BPMN, 'sequenceFlow'))]
        deg = (defaultdict(int), defaultdict(int))
        for s_, t_ in flows_all:
            deg[1][s_] += 1
            deg[0][t_] += 1
        wired = {v for st in flows_all for v in st}
        blocks = {}
        for nid, (c, band, local) in list(placed.items()):
            el = next((n for n in proc if isinstance(n.tag, str) and n.get('id') == nid), None)
            if local in SUBPROC and nid not in wired and el is not None and \
                    any(isinstance(k.tag, str) and etree.QName(k).localname in FLOW for k in el):
                iplaced, _, iboundary, _ = layout_process(el)
                iplaced = {k: (v[0], None, v[2]) for k, v in iplaced.items()}
                islot, irows = assign_rows(iplaced, iboundary, flows_all)
                icols = max((v[0] for v in iplaced.values()), default=0) + 1
                w = max(SUB_MIN_W, icols * COL_W + 2 * PAD_X)
                h = SUB_HDR + max(irows.values(), default=1) * ROW_H + 2 * BAND_PAD
                blocks[nid] = dict(band=band, w=w, h=h, placed=iplaced, slot=islot, boundary=iboundary)
                del placed[nid]
        ncols = max((c for c, _, _ in placed.values()), default=0) + 1
        slot, rows_in_band = assign_rows(placed, boundary, flows_all)
        rows_in_band = defaultdict(int, rows_in_band)
        band_rows = {b: max([rows_in_band[(b, c)] for c in range(ncols)] + [1]) for b in bands}
        x0 = 40 + (POOL_HDR if part_id else 0) + (LANE_HDR if bands != [None] else 0)
        # each block takes whole grid columns so its children line up with the
        # main columns (shared gutters for routing)
        block_w = defaultdict(int)
        for bk in blocks.values():
            bk['stride'] = -(-(bk['w'] + SUB_GAP) // COL_W) * COL_W
            block_w[bk['band']] += bk['stride']
        width = max([ncols * COL_W] + list(block_w.values())) + 2 * PAD_X
        extra_h = defaultdict(int)
        for bk in blocks.values():   # blocks sit side by side, so a lane grows by its tallest one
            extra_h[bk['band']] = max(extra_h[bk['band']], bk['h'] + SUB_GAP)
        band_h = {b: band_rows[b] * ROW_H + 2 * BAND_PAD + extra_h[b] for b in bands}
        total_h = sum(band_h.values())
        if part_id:
            shape(part_id, 40, y, width + (x0 - 40), total_h, isHorizontal='true')
            bounds[part_id] = (40, y, width + (x0 - 40), total_h)
        by = y
        band_y = {}
        for b in bands:
            h = band_h[b]
            band_y[b] = by
            if b:
                lx = 40 + (POOL_HDR if part_id else 0)
                shape(b, lx, by, width + LANE_HDR, h, isHorizontal='true')
            by += h
        # parent lanes span their children
        for lid, d, el in sorted(lanes, key=lambda t: -t[1]):
            if lid in bands:
                continue
            kids = [k for k in bands if k and any(k == r.get('id') for r in el.iter(q(BPMN, 'lane')))]
            if kids:
                top = min(band_y[k] for k in kids)
                bot = max(band_y[k] + band_h[k] for k in kids)
                lx = 40 + (POOL_HDR if part_id else 0)
                shape(lid, lx, top, width + LANE_HDR, bot - top, isHorizontal='true')
        for nid, (c, band, local) in placed.items():
            if nid in boundary:
                continue
            w, h = node_size(local, nid, deg)
            cx = x0 + PAD_X + c * COL_W + COL_W / 2
            cy = band_y[band] + BAND_PAD + slot[nid] * ROW_H + ROW_H / 2
            extra = {'isMarkerVisible': 'true'} if local == 'exclusiveGateway' else {}
            shape(nid, cx - w / 2, cy - h / 2, w, h, **extra)
            bounds[nid] = (cx - w / 2, cy - h / 2, w, h)
        # expanded sub-process blocks: side by side at the bottom of their lane,
        # right-aligned (the right end is where the upper lanes are emptiest, so
        # message flows can reach the blocks' start events)
        # ... shifted left to the columns where the fewest sequence flows must
        # pass through the block's area on their way to a lane below it
        bidx = {b: i for i, b in enumerate(bands)}
        crossing = []
        for s_, t_ in flows_all:
            if s_ in placed and t_ in placed:
                (cs, bs, _), (ct, bt, _) = placed[s_], placed[t_]
                crossing.append((min(cs, ct), max(cs, ct), bidx[bs], bidx[bt]))

        def passes(bi, c0, c1):
            return sum(lo <= c1 and hi >= c0 and (min(i, j) < bi < max(i, j) or
                       (bi in (i, j) and max(i, j) > bi))
                       for lo, hi, i, j in crossing)
        block_x = {}
        for b in bands:
            ncb = block_w[b] // COL_W
            if not ncb:
                continue
            last = max(0, (width - 2 * PAD_X - block_w[b]) // COL_W)
            start = min(range(last, -1, -1), key=lambda c0: passes(bidx[b], c0, c0 + ncb - 1))
            block_x[b] = x0 + start * COL_W
        for nid, bk in blocks.items():
            bx, byy = block_x[bk['band']], band_y[bk['band']] + BAND_PAD + band_rows[bk['band']] * ROW_H
            block_x[bk['band']] += bk['stride']
            shape(nid, bx, byy, bk['w'], bk['h'], isExpanded='true')
            bounds[nid] = (bx, byy, bk['w'], bk['h'])
            for cid, (c, _, local) in bk['placed'].items():
                if cid in bk['boundary']:
                    continue
                w, h = node_size(local, cid, deg)
                cx = bx + PAD_X + c * COL_W + COL_W / 2   # = a main-grid column centre
                cy = byy + SUB_HDR + BAND_PAD + bk['slot'][cid] * ROW_H + ROW_H / 2
                extra = {'isMarkerVisible': 'true'} if local == 'exclusiveGateway' else {}
                shape(cid, cx - w / 2, cy - h / 2, w, h, **extra)
                bounds[cid] = (cx - w / 2, cy - h / 2, w, h)
            boundary = dict(boundary, **bk['boundary'])
        n_on_host = defaultdict(int)
        for b, host in boundary.items():
            hx, hy, hw, hh = bounds[host]
            k = n_on_host[host]
            n_on_host[host] += 1
            bx = hx + 4 + k * 40  # bottom-left: exits stay clear of the main outgoing flow
            shape(b, bx, hy + hh - 18, 36, 36)
            bounds[b] = (bx, hy + hh - 18, 36, 36)
        y = by + 40

    full_w = max([b[2] for k, b in bounds.items() if k not in deferred_black and k in {p.get('id') for p in parts}] + [700])
    for pid in deferred_black:
        x_, y_, _, h_ = bounds[pid]
        bounds[pid] = (x_, y_, full_w, h_)
        for s in plane.findall(q(BPMNDI, 'BPMNShape')):
            if s.get('bpmnElement') == pid:
                s.find(q(DC, 'Bounds')).set('width', str(int(full_w)))

    def center(i):
        x, yy, w, h = bounds[i]
        return x + w / 2, yy + h / 2

    boundary = {n.get('id'): n.get('attachedToRef') for p_ in procs.values()
                for n in p_.iter(q(BPMN, 'boundaryEvent'))}
    nodes_by_id = {n.get('id'): n for p_ in procs.values() for n in p_.iter()
                   if isinstance(n.tag, str) and n.get('id')}
    pool_ids = {p.get('id') for p in parts}
    # expanded sub-process blocks are obstacles like any shape, except for
    # flows of their own children; ancestors[i] = containing sub-processes
    ancestors = defaultdict(set)
    for i, el in nodes_by_id.items():
        p_ = el.getparent()
        while p_ is not None and etree.QName(p_).localname in SUBPROC:
            ancestors[i].add(p_.get('id'))
            p_ = p_.getparent()
    sub_ids = {a for v in ancestors.values() for a in v}

    def shape_kind(i):
        if i in sub_ids:
            return 'task'
        if i in pool_ids or bounds[i][2] >= 300:
            return 'pool'
        el = nodes_by_id.get(i)
        return kind(etree.QName(el).localname) if el is not None else 'task'

    # ---- 1. candidate routes --------------------------------------------
    def default_route(s, t):
        (sx, sy), (tx, ty) = center(s), center(t)
        x1, y1, w1, h1 = bounds[s]
        x2, y2, w2, h2 = bounds[t]
        if shape_kind(s) == 'gateway' and abs(sy - ty) >= 1 and tx > sx + 1 and outdeg.get(s, 0) > 1:
            # gateway branch to another row: leave from the top/bottom vertex so
            # each branch has its own horizontal run (and label) into its target
            return [(sx, y1 + h1 if ty > sy else y1), (sx, ty), (x2, ty)]
        if abs(sy - ty) < 1:
            return [(x1 + w1, sy), (x2, ty)] if tx >= sx else [(x1, sy), (x2 + w2, ty)]
        if shape_kind(t) == 'gateway' and tx > sx + 1 and shape_kind(s) != 'event' \
                and indeg.get(t, 0) > 1:
            # merge from another row: enter at the top/bottom vertex so arrowheads
            # from different rows never stack on the left vertex
            return [(x1 + w1, sy), (tx, sy), (tx, y2 if sy < ty else y2 + h2)]
        if tx > sx + 1 and shape_kind(s) == 'event' and ty > sy:
            # event (e.g. boundary) dropping to a lower row: leave from the bottom
            return [(sx, y1 + h1), (sx, ty), (x2, ty)]
        if tx > sx + 1:
            mid = x1 + w1 + 20
            return [(x1 + w1, sy), (mid, sy), (mid, ty), (x2, ty)]
        # backward or same column: route below/above
        return [(sx, y1 + h1 if ty > sy else y1), (sx, ty), (x2 + w2 if tx < sx else x2, ty)]

    def obstacles(s, t):
        host = boundary.get(s)
        return [b for k, b in bounds.items()
                if (b[2] < 300 or k in sub_ids) and k not in (s, t, host) and boundary.get(k) not in (s, t)
                and k not in ancestors[s] | ancestors[t]]

    def segs(pts):
        return list(zip(pts, pts[1:]))

    def hits(pts, obs, pad=-2):
        n = 0
        for (ax, ay), (bx, by) in segs(pts):
            lx, hx = sorted((ax, bx)); ly, hy = sorted((ay, by))
            n += sum(lx < ox + ow + pad and hx > ox - pad and ly < oy + oh + pad and hy > oy - pad
                     for ox, oy, ow, oh in obs)
        return n

    def plen(pts):
        return sum(abs(bx - ax) + abs(by - ay) for (ax, ay), (bx, by) in segs(pts))

    def alternatives(s, t, obs, side=False):
        """Z-routes through column gutters and U-routes through row channels."""
        x1, y1, w1, h1 = bounds[s]
        x2, y2, w2, h2 = bounds[t]
        sx, sy, tx, ty = x1 + w1 / 2, y1 + h1 / 2, x2 + w2 / 2, y2 + h2 / 2
        cands = []
        # gutter tracks: beside each obstacle, and a few parallel tracks next to
        # either end so a busy gutter still has a free lane
        xs = sorted({v for ox, oy, ow, oh in obs for v in (ox - 14, ox + ow + 14)} |
                    {x1 + w1 + 20 + 14 * k for k in range(4)} | {x2 - 20 - 14 * k for k in range(4)})
        ys = sorted({v for ox, oy, ow, oh in obs for v in (oy - 14, oy + oh + 14)} |
                    {y1 - 20, y1 + h1 + 20, y2 - 20, y2 + h2 + 20})
        if tx > sx:  # forward: right side out, left side in, vertical in a gutter
            for mx in xs:
                if x1 + w1 < mx < x2:
                    cands.append([(x1 + w1, sy), (mx, sy), (mx, ty), (x2, ty)])
        # L-routes: out the side and straight into the target's top/bottom, or
        # out the top/bottom and straight into the target's side
        if abs(tx - sx) > (w1 + w2) / 2 and abs(ty - sy) > (h1 + h2) / 2:
            right = tx > sx
            cands.append([(x1 + w1 if right else x1, sy), (tx, sy), (tx, y2 if ty > sy else y2 + h2)])
            cands.append([(sx, y1 + h1 if ty > sy else y1), (sx, ty), (x2 if right else x2 + w2, ty)])
        for cy in ys:  # channel: out top/bottom, across, in top/bottom
            a = (sx, y1 if cy < sy else y1 + h1)
            b = (tx, y2 if cy < ty else y2 + h2)
            cands.append([a, (sx, cy), (tx, cy), b])
            # ... or across, then down the gutter beside the target into its side
            # (keeps clear of edges using the target's top/bottom vertex)
            if abs(cy - ty) > 1 and abs(cy - (y2 if cy < ty else y2 + h2)) < ROW_H:
                for mx, ex in ((x2 - 20, x2), (x2 + w2 + 20, x2 + w2)):
                    cands.append([a, (sx, cy), (mx, cy), (mx, ty), (ex, ty)])
            if side:   # fallback: out the side into a nearby column gutter first,
                # for a node whose own column is blocked above/below it
                for mx in xs:
                    if 0 < abs(mx - sx) < 2 * COL_W:
                        a2 = (x1 + w1 if mx > sx else x1, sy)
                        cands.append([a2, (mx, sy), (mx, cy), (tx, cy), b])
        return cands

    def crossings(pts, used):
        n = 0
        for (ax, ay), (bx, by) in segs(pts):
            for (cx, cy), (dx, dy) in used:
                if abs(ax - bx) < .5 and abs(cy - dy) < .5:      # mine vertical, theirs horizontal
                    n += min(cx, dx) + 1 < ax < max(cx, dx) - 1 and min(ay, by) + 1 < cy < max(ay, by) - 1
                elif abs(ay - by) < .5 and abs(cx - dx) < .5:    # mine horizontal, theirs vertical
                    n += min(ax, bx) + 1 < cx < max(ax, bx) - 1 and min(cy, dy) + 1 < ay < max(cy, dy) - 1
        return n

    def shared(pts, used):
        tot = 0
        for (ax, ay), (bx, by) in segs(pts):
            for (cx, cy), (dx, dy) in used:
                # overlap length; collinear runs that only touch end-to-end still
                # read as one line, so a touch costs as much as 60px of overlap
                if abs(ax - bx) < .5 and abs(cx - dx) < .5 and abs(ax - cx) < .5:
                    o = min(max(ay, by), max(cy, dy)) - max(min(ay, by), min(cy, dy))
                    tot += o if o > 0 else (60 if o > -4 else 0)
                elif abs(ay - by) < .5 and abs(cy - dy) < .5 and abs(ay - cy) < .5:
                    o = min(max(ax, bx), max(cx, dx)) - max(min(ax, bx), min(cx, dx))
                    tot += o if o > 0 else (60 if o > -4 else 0)
        return tot

    indeg, outdeg = defaultdict(int), defaultdict(int)
    for p_ in procs.values():
        for f in p_.iter(q(BPMN, 'sequenceFlow')):
            indeg[f.get('targetRef')] += 1
            outdeg[f.get('sourceRef')] += 1
    BEND, CROSS, SHARE, STACK = 30, 220, 0.6, 2000
    TRACK_R = 12   # = nudging TRACK below
    routes = {}  # fid -> [s, t, [[x, y], ...]]   (insertion order = output order)

    def route_flow(fid, s, t):
        """Sequential routing: cheapest shape-free candidate given the edges
        already routed (length + bends + crossings + shared track)."""
        d = default_route(s, t)
        obs = obstacles(s, t)
        cands = [d] + alternatives(s, t, obs)
        if s in boundary:
            by = bounds[s][1] + bounds[s][3]
            cands = [c for c in cands if abs(c[0][1] - by) < 1 and c[1][1] > c[0][1]] or cands
        clear = [c for c in cands if not hits(c, obs, 10)] or \
                [c for c in cands if not hits(c, obs)]
        if not clear:
            cands = [d] + alternatives(s, t, obs, side=True)
            clear = [c for c in cands if not hits(c, obs, 10)] or \
                [c for c in cands if not hits(c, obs)] or [min(cands, key=lambda c: hits(c, obs))]
        others = {k: v for k, v in routes.items() if k != fid}
        used = [sg for _, _, p in others.values() for sg in segs([tuple(v) for v in p])]
        # arrowheads already landing on this target (same point = stacked heads)
        heads = {tuple(map(round, p[-1])) for s_, t_, p in others.values() if t_ == t}
        # the last segment ends on the target outline (fixed on a gateway vertex),
        # so nudging can't pull it off another edge: overlapping there costs a
        # stack (fan-outs sharing a first segment are fine, nudging spreads them)
        def grow(a, b, d=2 * TRACK_R):   # nudging may still move neighbours this far
            if abs(a[0] - b[0]) < .5:
                lo, hi = sorted((a[1], b[1])); return [(a[0], lo - d), (a[0], hi + d)]
            lo, hi = sorted((a[0], b[0])); return [(lo - d, a[1]), (hi + d, a[1])]

        # likewise the first segment, against edges that don't share the source
        # (fan-out siblings share it legitimately; nudging spreads those)
        alien = [sg for k, (s_, _, p) in others.items() if s_ != s for sg in segs([tuple(v) for v in p])]

        # an edge leaving and an edge entering through the same gateway vertex
        # draw on top of each other: those ports are taken
        ports = {tuple(map(round, p[0])) for k, (s_, _, p) in others.items() if s_ == t} | \
                {tuple(map(round, p[-1])) for k, (_, t_, p) in others.items() if t_ == s}

        def end_overlap(c):
            sg = segs(c)
            return int(shared(grow(*sg[-1]), used) > 2) + int(shared(list(sg[0]), alien) > 2) \
                + (tuple(map(round, c[-1])) in ports) + (tuple(map(round, c[0])) in ports)
        cost = lambda c: plen(c) + BEND * (len(c) - 2) \
            + CROSS * crossings(c, used) + SHARE * shared(c, used) \
            + STACK * (tuple(map(round, c[-1])) in heads) + STACK * end_overlap(c)
        best = min(clear, key=cost)
        if fid in routes:   # second pass: keep the original insertion order
            routes[fid][2] = [list(v) for v in best]
        else:
            routes[fid] = [s, t, [list(v) for v in best]]

    def route_message(fid, s, t):
        (sx, sy), (tx, ty) = center(s), center(t)
        sxx, syy, sw, sh = bounds[s]
        txx, tyy, tw, th = bounds[t]
        x = sx if sw < 300 else tx  # vertical connector at the flow-node end
        grp = msg_in.get(s if sw < 300 else t, [fid])
        if len(grp) > 1:
            x += (grp.index(fid) - (len(grp) - 1) / 2) * 14
        y1 = syy + sh if ty > sy else syy
        y2 = tyy if ty > sy else tyy + th
        lo, hi = sorted((y1, y2))
        node_end = s if sw < 300 else t
        nx, ny, nw, nh = bounds[node_end]
        blocked = any(k not in (s, t) and k not in pool_ids and b[2] < 300 and
                      b[0] - 4 <= x <= b[0] + b[2] + 4 and lo < b[1] + b[3] and b[1] < hi
                      for k, b in bounds.items())
        if blocked:  # leave the node from its side and climb in the column gutter
            gx = nx + nw / 2 + COL_W / 2 - 6
            ncy = ny + nh / 2
            far = y2 if node_end == s else y1
            # exit below/above the centre line so the message flow never shares
            # the first segment with a sequence flow leaving the same side
            ey = ncy + (12 if far > ncy else -12)
            side = [(nx + nw, ey), (gx, ey), (gx, far)]
            pts = side if node_end == s else side[::-1]
            if node_end == t and far < ny:
                # the side of a catch event is where its own sequence flow leaves:
                # come down the gutter and drop in from above (spread when several)
                k = grp.index(fid) if len(grp) > 1 else 0
                ncx = nx + nw / 2 + ((k - (len(grp) - 1) / 2) * 10 if len(grp) > 1 else 0)
                top = ny - 12 - 8 * k
                pts = [(gx + 14 * k, far), (gx + 14 * k, top), (ncx, top), (ncx, ny)]
        else:
            pts = [(x, y1), (x, y2)]
        routes[fid] = [s, t, [list(v) for v in pts]]

    for proc in procs.values():
        for f in proc.iter(q(BPMN, 'sequenceFlow')):
            if f.get('sourceRef') in bounds and f.get('targetRef') in bounds:
                route_flow(f.get('id'), f.get('sourceRef'), f.get('targetRef'))
    # second pass: an edge routed early could not see the ones after it; re-route
    # any edge whose arrowhead lands on the same point as another edge's
    ends = defaultdict(list)
    for fid, (s, t, p) in routes.items():
        ends[(t, tuple(map(round, p[-1])))].append(fid)
    for group in ends.values():
        for fid in group[:-1]:
            route_flow(fid, routes[fid][0], routes[fid][1])
    # third pass: re-route edges still drawn on top of another edge
    # (fan-out siblings sharing a first segment are spread by nudging, so only
    # edges with a different source count)
    for fid in list(routes) * 2:   # twice: a re-route can free its partner's best track
        s0 = routes[fid][0]
        mine = [tuple(v) for v in routes[fid][2]]
        used = [sg for k, (s_, _, p) in routes.items() if k != fid and s_ != s0 for sg in segs([tuple(v) for v in p])]
        if shared(mine, used) > 2:
            route_flow(fid, routes[fid][0], routes[fid][1])
            mine = [tuple(v) for v in routes[fid][2]]
            # still on top of someone: re-route the partner instead (it may have
            # a free alternative this edge lacks); keep it only if that helps
            for k, (s_, t_, p) in list(routes.items()):
                if k == fid or s_ == s0 or shared(mine, segs([tuple(v) for v in p])) <= 2:
                    continue
                before = [s_, t_, [list(v) for v in routes[k][2]]]
                route_flow(k, s_, t_)
                kp = segs([tuple(v) for v in routes[k][2]])
                rest = [sg for j, (sj, _, pj) in routes.items() if j not in (k, fid) and sj != s_
                        for sg in segs([tuple(v) for v in pj])]
                if shared(mine, kp) > 2 or shared([tuple(v) for v in routes[k][2]], rest) > 2:
                    routes[k] = before
    # fourth pass: local search on what is still drawn on top of each other.
    # Re-route a stuck pair together with the edges sharing their end nodes, in
    # a few orders; keep a move only if the number of collisions drops.
    def collisions():
        items = [(k, s_, t_, segs([tuple(v) for v in p]), p) for k, (s_, t_, p) in routes.items()]
        bad = []
        for i, (k, s_, t_, sg, p) in enumerate(items):
            for k2, s2, t2, sg2, p2 in items[i + 1:]:
                if s_ == s2:
                    continue
                if shared([pt for a in sg for pt in a][:2], sg2) > 2 or shared([pt for a in sg for pt in a][-2:], sg2) > 2 \
                        or shared([pt for a in sg2 for pt in a][:2], sg) > 2 or shared([pt for a in sg2 for pt in a][-2:], sg) > 2:
                    bad.append((k, k2))
        return bad
    bad = collisions()
    for _ in range(3):
        if not bad:
            break
        for a, b in list(bad):
            ends_ = {routes[a][0], routes[a][1], routes[b][0], routes[b][1]}
            nbrs = [k for k, (s_, t_, _) in routes.items() if k not in (a, b) and (s_ in ends_ or t_ in ends_)]
            for order in ([a, b], [b, a], nbrs + [a, b], nbrs + [b, a], [a] + nbrs + [b], [b] + nbrs + [a]):
                saved = {k: [v[0], v[1], [list(w) for w in v[2]]] for k, v in routes.items()}
                for k in order:
                    route_flow(k, routes[k][0], routes[k][1])
                nb = collisions()
                if len(nb) < len(bad):
                    bad = nb
                    break
                routes.clear(); routes.update(saved)
    msg_in = defaultdict(list)   # several message flows on one flow node: spread them
    if collab is not None:
        for f in collab.findall(q(BPMN, 'messageFlow')):
            s_, t_ = f.get('sourceRef'), f.get('targetRef')
            if s_ in bounds and t_ in bounds:
                msg_in[t_ if bounds[s_][2] >= 300 and t_ not in pool_ids else s_].append(f.get('id'))
    if collab is not None:
        for f in collab.findall(q(BPMN, 'messageFlow')):
            if f.get('sourceRef') in bounds and f.get('targetRef') in bounds:
                route_message(f.get('id'), f.get('sourceRef'), f.get('targetRef'))

    # ---- 2. nudging (track assignment) ----------------------------------
    # Parallel segments of different edges that share a line are spread
    # across the channel, ordered so that where each one turns next does not
    # cross its neighbours (Wybrow, Marriott & Stuckey 2009, simplified).
    # Endpoints that sit on a node slide along its outline (port spreading).
    TRACK = 12

    def snap(node, pt, axis):
        x, y, w, h = bounds[node]
        k = shape_kind(node)
        if k == 'pool':
            return
        if k == 'gateway' and (w, h) == BAR:
            k = 'task'
        elif k == 'gateway' and (w, h) == DOT:
            k = 'event'
        cx, cy = x + w / 2, y + h / 2
        if axis == 'v':   # x moved; pt is on the top or bottom of the node
            d = pt[0] - cx
            ext = h / 2 - abs(d) * h / w if k == 'gateway' else \
                (max(0.0, (w / 2) ** 2 - d * d) ** .5 if k == 'event' else h / 2)
            pt[1] = cy - ext if pt[1] < cy else cy + ext
        else:             # y moved; pt is on the left or right side
            d = pt[1] - cy
            ext = w / 2 - abs(d) * w / h if k == 'gateway' else \
                (max(0.0, (h / 2) ** 2 - d * d) ** .5 if k == 'event' else w / 2)
            pt[0] = cx - ext if pt[0] < cx else cx + ext

    def port_room(fid, i, axis):
        """How far a segment may move along a node outline (None = free)."""
        s, t, p = routes[fid]
        room = None
        for idx, node in ((0, s), (len(p) - 1, t)):
            if idx in (i, i + 1) and shape_kind(node) == 'gateway' and idx == len(p) - 1 \
                    and tuple(bounds[node][2:]) not in (BAR, DOT):
                return (0.0, 0.0)   # arrowheads stay on the gateway vertex; fan-outs may spread
            if idx in (i, i + 1) and shape_kind(node) != 'pool':
                x, y, w, h = bounds[node]
                half, c = (w / 2, x + w / 2) if axis == 'v' else (h / 2, y + h / 2)
                coord = p[idx][0] if axis == 'v' else p[idx][1]
                r = (c - coord, c + half * 0.6 - coord, c - half * 0.6 - coord)
                lim = (r[2], r[1])
                room = lim if room is None else (max(room[0], lim[0]), min(room[1], lim[1]))
        return room

    def order_key(fid, i, axis, hi_end):
        p = routes[fid][2]
        a = 1 if axis == 'v' else 0        # coordinate along the segment
        o = 1 - a                          # coordinate across it
        far = i if p[i][a] > p[i + 1][a] else i + 1   # bottom / right end
        nb = far + 1 if far == i + 1 else far - 1
        d = 0
        if 0 <= nb < len(p):
            diff = p[nb][o] - p[far][o]
            d = (diff > .5) - (diff < -.5)
        return (d, -d * hi_end)

    for _ in range(3):
        sl = []
        for fid, (_, _, p) in routes.items():
            for i in range(len(p) - 1):
                (ax, ay), (bx, by) = p[i], p[i + 1]
                if abs(ax - bx) < .5 and abs(ay - by) > .5:
                    sl.append((fid, i, 'v', ax, min(ay, by), max(ay, by)))
                elif abs(ay - by) < .5 and abs(ax - bx) > .5:
                    sl.append((fid, i, 'h', ay, min(ax, bx), max(ax, bx)))
        parent = list(range(len(sl)))

        def find(a):
            while parent[a] != a:
                parent[a] = parent[parent[a]]
                a = parent[a]
            return a
        line = defaultdict(list)
        for k, sg in enumerate(sl):
            line[(sg[2], round(sg[3]))].append(k)
        for ks in line.values():
            for ia in range(len(ks)):
                for ib in range(ia + 1, len(ks)):
                    A, B = sl[ks[ia]], sl[ks[ib]]
                    if A[0] != B[0] and min(A[5], B[5]) - max(A[4], B[4]) > 2:
                        parent[find(ks[ia])] = find(ks[ib])
        groups = defaultdict(list)
        for k in range(len(sl)):
            groups[find(k)].append(k)
        moved = False
        for ks in groups.values():
            if len({sl[k][0] for k in ks}) < 2:
                continue
            ks.sort(key=lambda k: order_key(sl[k][0], sl[k][1], sl[k][2], sl[k][5]))
            n = len(ks)
            for step in (TRACK, 6, 4, 3):
                offs = [(j - (n - 1) / 2) * step for j in range(n)]
                ok = True
                for k, off in zip(ks, offs):
                    room = port_room(sl[k][0], sl[k][1], sl[k][2])
                    if room and not (room[0] - .01 <= off <= room[1] + .01):
                        ok = False
                if ok:
                    break
            else:
                continue
            for k, off in zip(ks, offs):
                if abs(off) < .01:
                    continue
                fid, i, axis, coord = sl[k][:4]
                s, t, p = routes[fid]
                a = 0 if axis == 'v' else 1
                for idx in (i, i + 1):
                    p[idx][a] = coord + off
                if i == 0:
                    snap(s, p[0], axis)
                if i + 1 == len(p) - 1:
                    snap(t, p[-1], axis)
                moved = True
        if not moved:
            break

    for fid, (_, _, p) in routes.items():
        e = etree.SubElement(plane, q(BPMNDI, 'BPMNEdge'), id=f'{fid}_di', bpmnElement=fid)
        for px, py in p:
            etree.SubElement(e, q(DI, 'waypoint'), x=str(int(round(px))), y=str(int(round(py))))
    return root


def main(argv=None):
    ap = argparse.ArgumentParser(description='Add BPMNDI layout')
    ap.add_argument('file')
    ap.add_argument('--in-place', action='store_true')
    a = ap.parse_args(argv)
    with open(a.file, 'rb') as fh:
        raw = fh.read()
    parser = etree.XMLParser(remove_blank_text=False)
    root = etree.fromstring(raw, parser)
    nsmap = dict(root.nsmap)
    if not all(u in nsmap.values() for u in (BPMNDI, DC, DI)):
        # rebuild root with DI prefixes declared (lxml can't add nsmap in place)
        nsmap.update({k: v for k, v in (('bpmndi', BPMNDI), ('dc', DC), ('di', DI)) if v not in nsmap.values()})
        new = etree.Element(root.tag, nsmap=nsmap, attrib=dict(root.attrib))
        new.text = root.text
        for c in list(root):
            new.append(c)
        prev = root.getprevious()
        comments = []
        while prev is not None:
            comments.insert(0, prev)
            prev = prev.getprevious()
        root = new
        for cm in comments:
            root.addprevious(cm)
    build(root)
    for el in root.iter(q(BPMNDI, 'BPMNDiagram')):
        etree.indent(el, space='  ', level=1)
        el.tail = '\n'
        prev = el.getprevious()
        if prev is not None:
            prev.tail = '\n\n  '
    out = etree.tostring(root.getroottree(), xml_declaration=True, encoding='UTF-8').decode('utf-8')
    out = out.replace("<?xml version='1.0' encoding='UTF-8'?>", '<?xml version="1.0" encoding="UTF-8"?>')
    if not out.endswith('\n'):
        out += '\n'
    if a.in_place:
        with open(a.file, 'w', encoding='utf-8', newline='\n') as fh:
            fh.write(out)
    else:
        sys.stdout.write(out)
    return 0


if __name__ == '__main__':
    sys.exit(main())
