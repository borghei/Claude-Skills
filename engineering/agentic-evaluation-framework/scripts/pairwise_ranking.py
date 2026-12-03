#!/usr/bin/env python3
"""
pairwise_ranking.py - rank variants from pairwise win/loss records.

Reads head-to-head outcomes between variants (judged by an LLM or a human) and
computes a win-rate matrix, Elo ratings (order-sensitive), Bradley-Terry
strengths (order-independent) and a ranking. It does NOT call a model.
Ties count as half a win to each side.

Input JSON:
{
  "variants": ["model-a", "model-b"],          # optional; inferred from matches
  "matches": [
    {"a": "model-a", "b": "model-b", "winner": "model-a"},
    {"a": "model-b", "b": "model-a", "winner": "tie"}
  ]
}
"a" is the variant shown in position A. "winner" must be "a" name, "b" name or "tie".

Checks (thresholds are internal heuristics, not published benchmarks):
  * each compared pair needs >= 4 matches and both presentation orders
  * position bias: A-slot share of decisive wins outside 0.30-0.70 with >= 10 decisive matches
  * intransitive cycles (A>B, B>C, C>A by majority)
  * disconnected comparison graph, or a variant with no wins / no losses (Bradley-Terry
    strength is then undefined and is not shown)
  * top two variants not separated: two-sided exact binomial sign test p >= 0.05 on their
    decisive head-to-head matches (standard test, 0.05 is the conventional level)

Exit codes: 0 no findings; 1 findings; 2 unusable input.
"""
import argparse
import json
import math
import sys
from itertools import combinations

MIN_PER_PAIR = 4
BIAS_LOW, BIAS_HIGH, BIAS_MIN_DECISIVE = 0.30, 0.70, 10
ALPHA = 0.05


class InputError(Exception):
    pass


def parse(data):
    if not isinstance(data, dict) or not isinstance(data.get("matches"), list):
        raise InputError("input JSON must be an object with a 'matches' list")
    matches = data["matches"]
    if not matches:
        raise InputError("'matches' is empty (nothing to rank)")
    declared = data.get("variants")
    if declared is not None:
        if not isinstance(declared, list) or not all(isinstance(v, str) and v for v in declared):
            raise InputError("'variants' must be a list of non-empty names")
        if len(set(declared)) != len(declared):
            raise InputError("'variants' contains duplicates")
    out = []
    for i, m in enumerate(matches):
        if not isinstance(m, dict):
            raise InputError(f"matches[{i}]: not an object")
        a, b, w = m.get("a"), m.get("b"), m.get("winner")
        if not isinstance(a, str) or not isinstance(b, str) or not a or not b:
            raise InputError(f"matches[{i}]: needs text 'a' and 'b'")
        if a == b:
            raise InputError(f"matches[{i}]: variant {a!r} compared with itself")
        if declared is not None and (a not in declared or b not in declared):
            raise InputError(f"matches[{i}]: variant not in 'variants': {a!r} vs {b!r}")
        if not isinstance(w, str) or (w not in (a, b) and w.lower() not in ("tie", "draw")):
            raise InputError(f"matches[{i}]: winner {w!r} is not {a!r}, {b!r} or 'tie'")
        res = "tie" if w.lower() in ("tie", "draw") and w not in (a, b) else ("a" if w == a else "b")
        out.append((a, b, res))
    variants = declared if declared is not None else sorted({x for a, b, _ in out for x in (a, b)})
    return variants, out


def tally(variants, ms):
    idx = {v: k for k, v in enumerate(variants)}
    n = len(variants)
    wins = [[0.0] * n for _ in range(n)]
    games = [[0.0] * n for _ in range(n)]
    for a, b, r in ms:
        i, j = idx[a], idx[b]
        games[i][j] += 1
        games[j][i] += 1
        if r == "tie":
            wins[i][j] += 0.5
            wins[j][i] += 0.5
        elif r == "a":
            wins[i][j] += 1
        else:
            wins[j][i] += 1
    return wins, games


def elo(variants, ms, k, base):
    rating = {v: base for v in variants}
    for a, b, r in ms:
        ea = 1.0 / (1.0 + 10 ** ((rating[b] - rating[a]) / 400.0))
        sa = {"a": 1.0, "b": 0.0, "tie": 0.5}[r]
        rating[a] += k * (sa - ea)
        rating[b] += k * ((1 - sa) - (1 - ea))
    return {v: round(r, 1) for v, r in rating.items()}


def bradley_terry(variants, wins, games, iters=500, tol=1e-10):
    n = len(variants)
    p = [1.0] * n
    tw = [sum(wins[i]) for i in range(n)]
    for _ in range(iters):
        new = []
        for i in range(n):
            d = sum(games[i][j] / (p[i] + p[j]) for j in range(n) if j != i and games[i][j] > 0)
            new.append(tw[i] / d if d > 0 else p[i])
        gm = math.exp(sum(math.log(x) for x in new) / n)
        new = [x / gm for x in new]
        done = max(abs(new[i] - p[i]) for i in range(n)) < tol
        p = new
        if done:
            break
    return {variants[i]: round(p[i], 4) for i in range(n)}


def binom_p(k, n):
    """Two-sided exact binomial sign test, p = 0.5."""
    if n == 0:
        return 1.0
    kk = min(k, n - k)
    tail = sum(math.comb(n, i) for i in range(kk + 1)) / 2 ** n
    return min(1.0, 2 * tail)


def components(variants, games):
    seen, comps = set(), []
    for s in range(len(variants)):
        if s in seen:
            continue
        stack, comp = [s], []
        seen.add(s)
        while stack:
            u = stack.pop()
            comp.append(u)
            for v in range(len(variants)):
                if games[u][v] > 0 and v not in seen:
                    seen.add(v)
                    stack.append(v)
        comps.append(comp)
    return comps


def build(variants, ms, k, base):
    wins, games = tally(variants, ms)
    n = len(variants)
    findings = []

    # coverage per pair
    for i, j in combinations(range(n), 2):
        g = int(games[i][j])
        if g == 0:
            continue
        vi, vj = variants[i], variants[j]
        orders = {(a, b) for a, b, _ in ms if {a, b} == {vi, vj}}
        if g < MIN_PER_PAIR:
            findings.append({"rule": "too-few-matches", "quote": f"{vi} vs {vj}: {g} matches (need >= {MIN_PER_PAIR})",
                             "fix": f"run {MIN_PER_PAIR - g} more {vi} vs {vj} comparisons, split across both orders"})
        if len(orders) < 2:
            a0, b0 = next(iter(orders))
            findings.append({"rule": "one-order-only", "quote": f"{vi} vs {vj}: {a0} always in position A",
                             "fix": f"re-run these {g} comparisons with {b0} in position A and count only wins that survive the swap"})

    # position bias
    dec = [(a, b, r) for a, b, r in ms if r != "tie"]
    a_wins = sum(1 for _, _, r in dec if r == "a")
    bias = None
    if dec:
        bias = round(a_wins / len(dec), 4)
        if len(dec) >= BIAS_MIN_DECISIVE and not (BIAS_LOW <= bias <= BIAS_HIGH):
            slot = "A" if bias > 0.5 else "B"
            findings.append({"rule": "position-bias", "quote": f"position A won {a_wins} of {len(dec)} decisive matches ({bias:.2f})",
                             "fix": f"the judge favours slot {slot}; swap the order of every pair, keep only wins that survive, and add a tie rule"})

    # winless/unbeaten and connectivity
    comps = components(variants, games)
    unreliable_bt = False
    played = [i for i in range(n) if sum(games[i]) > 0]
    for v in range(n):
        if sum(games[v]) == 0:
            findings.append({"rule": "no-matches", "quote": f"{variants[v]} appears in no match",
                             "fix": f"compare {variants[v]} against at least one other variant or remove it from 'variants'"})
            unreliable_bt = True
    if len([c for c in comps if any(sum(games[i]) > 0 for i in c)]) > 1:
        groups = ["{" + ", ".join(variants[i] for i in c) + "}" for c in comps if any(sum(games[i]) > 0 for i in c)]
        findings.append({"rule": "disconnected", "quote": "comparison groups never meet: " + " | ".join(groups),
                         "fix": f"add matches between {groups[0]} and {groups[1]} so all variants sit on one scale"})
        unreliable_bt = True
    for i in played:
        w, g = sum(wins[i]), sum(games[i])
        if w == 0 or w == g:
            kind = "never wins" if w == 0 else "is never beaten"
            findings.append({"rule": "unbounded-strength", "quote": f"{variants[i]} {kind} ({w:g}/{g:g})",
                             "fix": f"Bradley-Terry strength for {variants[i]} is not finite; add matches against closer variants (an extreme gap needs a harder test set)"})
            unreliable_bt = True

    # intransitive cycles by pair majority
    def beats(i, j):
        return games[i][j] > 0 and wins[i][j] > wins[j][i]
    cyc = set()
    for i, j, l in combinations(range(n), 3):
        for x, y, z in ((i, j, l), (i, l, j)):
            if beats(x, y) and beats(y, z) and beats(z, x):
                cyc.add(tuple(sorted((x, y, z))) + (x, y, z))
    for c in sorted(cyc):
        x, y, z = c[3:]
        findings.append({"rule": "intransitive", "quote": f"{variants[x]} > {variants[y]} > {variants[z]} > {variants[x]}",
                         "fix": "collect more matches for these three pairs, or have a human adjudicate them; the judge or the variants are not separable"})

    elo_r = elo(variants, ms, k, base)
    bt = None if unreliable_bt else bradley_terry(variants, wins, games)
    win_rate = {}
    matrix = {}
    for i, vi in enumerate(variants):
        won, pl = sum(wins[i]), sum(games[i])
        win_rate[vi] = round(won / pl, 4) if pl else None
        matrix[vi] = {vj: {"wins": wins[i][j], "games": games[i][j],
                           "rate": round(wins[i][j] / games[i][j], 4) if games[i][j] else None}
                      for j, vj in enumerate(variants) if j != i}
    ranking = sorted(variants, key=lambda v: (elo_r[v], bt[v] if bt else 0), reverse=True)
    table = [{"rank": r + 1, "variant": v, "elo": elo_r[v], "bradley_terry": bt[v] if bt else None,
              "overall_win_rate": win_rate[v]} for r, v in enumerate(ranking)]

    # top-two separation
    if len(ranking) >= 2:
        i, j = variants.index(ranking[0]), variants.index(ranking[1])
        pair = [(a, b, r) for a, b, r in ms if {a, b} == {ranking[0], ranking[1]} and r != "tie"]
        if pair:
            k0 = sum(1 for a, b, r in pair if (a == ranking[0] and r == "a") or (b == ranking[0] and r == "b"))
            p = binom_p(k0, len(pair))
            if p >= ALPHA:
                findings.append({"rule": "top-not-separated",
                                 "quote": f"{ranking[0]} won {k0} of {len(pair)} decisive matches against {ranking[1]} (p={p:.2f}, need < {ALPHA})",
                                 "fix": f"do not call {ranking[0]} the winner yet; add head-to-head matches until the gap is significant"})

    return {"variants": variants, "n_matches": len(ms), "decisive_matches": len(dec),
            "position_a_win_share": bias, "ranking": table, "win_rate_matrix": matrix,
            "findings": findings}


def _next_actions(findings):
    rank = ["one-order-only", "too-few-matches", "position-bias", "disconnected", "no-matches",
            "unbounded-strength", "intransitive", "top-not-separated"]
    out, seen = [], set()
    for r in rank:
        for f in findings:
            if f["rule"] == r and r not in seen:
                seen.add(r)
                out.append(f["fix"])
    return out[:3]


def _print_human(res):
    print("== Pairwise Ranking ==")
    print(f"read: {res['n_matches']} matches ({res['decisive_matches']} decisive), {len(res['variants'])} variants")
    if res["position_a_win_share"] is not None:
        print(f"position A share of decisive wins: {res['position_a_win_share']:.2f}")
    print("\nranking (by Elo, then Bradley-Terry):")
    print(f"    {'#':<3}{'variant':<18}{'elo':>8}{'bt':>10}{'win%':>9}")
    for r in res["ranking"]:
        wr = "n/a" if r["overall_win_rate"] is None else f"{r['overall_win_rate'] * 100:.1f}"
        bt = "n/a" if r["bradley_terry"] is None else r["bradley_terry"]
        print(f"    {r['rank']:<3}{r['variant']:<18}{r['elo']:>8}{str(bt):>10}{wr:>9}")
    print("\nwin-rate matrix (row beats column):")
    vs = res["variants"]
    print(f"    {'':<14}" + "".join(f"{v[:10]:>12}" for v in vs))
    for vi in vs:
        cells = ""
        for vj in vs:
            if vi == vj:
                cells += f"{'-':>12}"
            else:
                rt = res["win_rate_matrix"][vi][vj]["rate"]
                cells += f"{('n/a' if rt is None else f'{rt:.2f}'):>12}"
        print(f"    {vi[:14]:<14}{cells}")
    f = res["findings"]
    if f:
        print("\nfindings:")
        for x in f:
            print(f"  [{x['rule']}] {x['quote']}\n      fix: {x['fix']}")
        print("\nnext actions:")
        for i, a in enumerate(_next_actions(f), 1):
            print(f"  {i}. {a}")
        print(f"\nFIX {len(f)} issue{'s' if len(f) != 1 else ''}")
    else:
        print("\nPASS")


def main(argv=None):
    p = argparse.ArgumentParser(description="Rank variants from pairwise win/loss records. Exit 0 clean, 1 findings, 2 unusable input.")
    p.add_argument("input", nargs="?", help="pairwise matches JSON (or use --data)")
    p.add_argument("--data", help="pairwise matches JSON (alias for the positional argument)")
    p.add_argument("--k", type=float, default=32.0, help="Elo K-factor (default 32, the common chess default)")
    p.add_argument("--base", type=float, default=1500.0, help="Elo base rating (default 1500)")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    args = p.parse_args(argv)
    path = args.data or args.input
    if not path:
        print("error: give a pairwise matches JSON file", file=sys.stderr)
        return 2
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        variants, ms = parse(data)
    except (OSError, UnicodeDecodeError) as exc:
        print(f"error: could not read {path}: {exc}", file=sys.stderr)
        return 2
    except json.JSONDecodeError as exc:
        print(f"error: {path} is not valid JSON: {exc}", file=sys.stderr)
        return 2
    except InputError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    if args.k <= 0:
        print("error: --k must be > 0", file=sys.stderr)
        return 2
    res = build(variants, ms, args.k, args.base)
    res["verdict"] = "PASS" if not res["findings"] else f"FIX {len(res['findings'])} issues"
    res["next_actions"] = _next_actions(res["findings"])
    if args.json or args.format == "json":
        print(json.dumps(res, indent=2))
    else:
        _print_human(res)
    return 1 if res["findings"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
