"""Exact 0/1 knapsack solver, built for speed.

Reads a batch of cases from /input/<id>.in and writes one answer per
case to /output/<id>.out. Input format: first integer T, then per case
N W followed by N pairs (weight, value). Each answer is the maximum
total value of a subset of the case's items whose total weight is at
most W.

Every case is solved exactly. The method is picked per case by cost:
- if every usable item fits, the answer is the total value;
- meet in the middle when the usable item count is small;
- a sparse DP over nondominated (weight, value) pairs while its
  frontier stays small, falling back to a dense DP if it grows;
- a DP over capacities when n * W is the cheapest dense cost, or a
  DP over values when n * total_value is, each grouped by equal
  weights or values with a divide-and-conquer transition when the
  items repeat enough for grouping to pay.
"""

import os
import sys
from bisect import bisect_right


def solve_capacity(items, W):
    """DP over capacities.

    The inner loop only runs up to the total weight of the items seen
    so far (capped at W): heavier capacities cannot be reached yet.
    With that cap dp[c] holds the best value of a subset weighing at
    most c that the updates have built, and the optimum is the best
    entry anywhere in the table, so the answer is max(dp).
    """
    dp = [0] * (W + 1)
    items.sort()
    reached = 0
    for w, v in items:
        reached += w
        hi = W if reached > W else reached
        for c in range(hi, w - 1, -1):
            nv = dp[c - w] + v
            if nv > dp[c]:
                dp[c] = nv
    return max(dp)


def solve_value(items, W, total_v):
    """DP over values: dp[x] = least weight achieving value x."""
    inf = W + 1
    dp = [inf] * (total_v + 1)
    dp[0] = 0
    items.sort(key=lambda p: p[1])
    reached = 0
    for w, v in items:
        reached += v
        for x in range(reached, v - 1, -1):
            nw = dp[x - v] + w
            if nw < dp[x]:
                dp[x] = nw
    for x in range(total_v, -1, -1):
        if dp[x] <= W:
            return x
    return 0


def _dc_transition(dp, ndp, step, prefix, count, size, want_max, cap):
    """One grouped-knapsack transition, divide-and-conquer optimized.

    For each residue r modulo step, ndp[r + j*step] combines
    dp[r + i*step] with prefix[j - i] over i in [j - count, j].
    prefix is concave (capacity DP, best values first) or convex
    (value DP, lightest weights first), which makes the best i
    monotone in j, so divide and conquer finds every optimum with
    far fewer candidate checks than the plain double loop.
    """
    for r in range(step):
        top = (size - r) // step
        if top < 0:
            continue
        stack = [(0, top, 0, top)]
        while stack:
            jlo, jhi, ilo, ihi = stack.pop()
            if jlo > jhi:
                continue
            jmid = (jlo + jhi) // 2
            istart = jmid - count
            if istart < ilo:
                istart = ilo
            if istart < 0:
                istart = 0
            iend = jmid if jmid < ihi else ihi
            best = None
            besti = istart
            if want_max:
                for i in range(istart, iend + 1):
                    cand = dp[r + i * step] + prefix[jmid - i]
                    if best is None or cand > best:
                        best = cand
                        besti = i
            else:
                for i in range(istart, iend + 1):
                    cand = dp[r + i * step] + prefix[jmid - i]
                    if best is None or cand < best:
                        best = cand
                        besti = i
                if best > cap:
                    best = cap
            ndp[r + jmid * step] = best
            stack.append((jlo, jmid - 1, ilo, besti))
            stack.append((jmid + 1, jhi, besti, ihi))


def solve_capacity_grouped(items, W):
    """Capacity DP grouped by weight: taking k items of one weight
    always means the k most valuable of them, so each weight class
    is one transition instead of one pass per item."""
    groups = {}
    for w, v in items:
        if w in groups:
            groups[w].append(v)
        else:
            groups[w] = [v]
    dp = [0] * (W + 1)
    for w, vals in groups.items():
        vals.sort(reverse=True)
        prefix = [0]
        for v in vals:
            prefix.append(prefix[-1] + v)
        ndp = dp[:]
        _dc_transition(dp, ndp, w, prefix, len(vals), W, True, 0)
        dp = ndp
    return dp[W]


def solve_value_grouped(items, W, total_v):
    """Value DP grouped by value: achieving k items of one value
    always means the k lightest of them."""
    groups = {}
    for w, v in items:
        if v in groups:
            groups[v].append(w)
        else:
            groups[v] = [w]
    inf = W + 1
    dp = [inf] * (total_v + 1)
    dp[0] = 0
    for v, weights in groups.items():
        weights.sort()
        prefix = [0]
        for w in weights:
            prefix.append(prefix[-1] + w)
        ndp = dp[:]
        _dc_transition(dp, ndp, v, prefix, len(weights), total_v, False, inf)
        dp = ndp
    for x in range(total_v, -1, -1):
        if dp[x] <= W:
            return x
    return 0


def subsets(half, W):
    """All subset (weight, value) pairs of half with weight <= W."""
    out = [(0, 0)]
    for w, v in half:
        out += [(sw + w, sv + v) for sw, sv in out if sw + w <= W]
    return out


def solve_mitm(items, W):
    """Meet in the middle with a Pareto-pruned second half."""
    mid = len(items) // 2
    left = subsets(items[:mid], W)
    right = subsets(items[mid:], W)
    right.sort()
    weights = []
    values = []
    best = -1
    for w, v in right:
        if v > best:
            if weights and weights[-1] == w:
                values[-1] = v
            else:
                weights.append(w)
                values.append(v)
            best = v
    ans = 0
    for w, v in left:
        i = bisect_right(weights, W - w) - 1
        cand = v + values[i]
        if cand > ans:
            ans = cand
    return ans


def solve_pareto(items, W, abort_above=None):
    """Sparse DP over nondominated (weight, value) pairs.

    Exact for any case. The frontier stays sorted by weight with
    strictly increasing values (only the best value per weight is
    kept), so each merge is a sort of two already-sorted runs plus a
    linear prune, and the frontier never exceeds min(W, total value)
    entries. With abort_above set, returns None as soon as the
    frontier grows past it, so the caller can fall back to a dense
    DP when the frontier turns out large.
    """
    frontier = [(0, 0)]
    for w, v in items:
        shifted = [(fw + w, fv + v) for fw, fv in frontier if fw + w <= W]
        merged = frontier + shifted
        merged.sort()
        frontier = []
        best = -1
        for fw, fv in merged:
            if fv > best:
                if frontier and frontier[-1][0] == fw:
                    frontier[-1] = (fw, fv)
                else:
                    frontier.append((fw, fv))
                best = fv
        if abort_above is not None and len(frontier) > abort_above:
            return None
    return frontier[-1][1]


def solve_case(items, W):
    usable = []
    base = 0
    total_w = 0
    total_v = 0
    for w, v in items:
        if v <= 0 or w > W:
            continue
        if w == 0:
            base += v
            continue
        usable.append((w, v))
        total_w += w
        total_v += v
    if not usable:
        return base
    if total_w <= W:
        return base + total_v
    n = len(usable)
    cap_cost = n * W
    val_cost = n * total_v
    dense_cost = cap_cost if cap_cost <= val_cost else val_cost
    if n <= 34 and (1 << (n // 2 + 1)) * 4 <= dense_cost:
        return base + solve_mitm(usable, W)
    if dense_cost > 4_000_000:
        return base + solve_pareto(usable, W)
    if cap_cost <= val_cost:
        if len({w for w, _ in usable}) * 6 < n:
            return base + solve_capacity_grouped(usable, W)
        if W <= 30_000:
            ans = solve_pareto(usable, W, abort_above=W // 2 + 8)
            if ans is not None:
                return base + ans
        return base + solve_capacity(usable, W)
    if len({v for _, v in usable}) * 6 < n:
        return base + solve_value_grouped(usable, W, total_v)
    if total_v <= 30_000:
        ans = solve_pareto(usable, W, abort_above=total_v // 2 + 8)
        if ans is not None:
            return base + ans
    return base + solve_value(usable, W, total_v)


def main():
    try:
        names = os.listdir("/input")
    except OSError:
        names = []
    if names:
        name = names[0]
        with open("/input/" + name, "rb") as fh:
            data = fh.read()
    else:
        name = None
        data = sys.stdin.buffer.read()
    nums = list(map(int, data.split()))
    if not nums:
        return
    t = nums[0]
    pos = 1
    answers = []
    for _ in range(t):
        n = nums[pos]
        W = nums[pos + 1]
        pos += 2
        items = []
        for _ in range(n):
            items.append((nums[pos], nums[pos + 1]))
            pos += 2
        answers.append(str(solve_case(items, W)))
    out = "\n".join(answers) + "\n"
    if name is not None:
        out_name = name[:-3] + ".out" if name.endswith(".in") else name + ".out"
        try:
            os.makedirs("/output", exist_ok=True)
        except OSError:
            pass
        with open("/output/" + out_name, "w") as fh:
            fh.write(out)
    else:
        sys.stdout.write(out)


if __name__ == "__main__":
    main()
