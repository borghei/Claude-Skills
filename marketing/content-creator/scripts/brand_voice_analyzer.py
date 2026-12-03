#!/usr/bin/env python3
"""
Brand Voice Analyzer

Profiles the voice of one piece of content and flags the sentences that break
it. Every dimension cites the sentences that drive its score, so you can see
why the text reads formal, casual, company-first or hard. Findings quote the
sentence and give a rewrite: buzzwords removed, run-ons split, passive turned
active where the doer is named, and off-register sentences moved to the target
register (--target) or, without one, to the register most of the text uses.

Usage:
    python3 brand_voice_analyzer.py post.md
    python3 brand_voice_analyzer.py post.md --target casual --format json
    python3 brand_voice_analyzer.py post.md json          (legacy positional format)

Readability is the Flesch Reading Ease formula (Flesch, 1948) with a simple
syllable counter; the other thresholds are internal heuristics.

Exit codes: 0 no findings, 1 findings to fix, 2 unusable input.
"""

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import content_parse as C  # noqa: E402

FORMAL = ["hereby", "therefore", "furthermore", "moreover", "pursuant", "regarding", "thus", "hence", "utilize",
          "utilise", "in order to", "prior to", "subsequently", "commence", "endeavor", "endeavour", "aforementioned",
          "whereby", "shall", "herein", "nevertheless", "accordingly", "facilitate", "henceforth", "notwithstanding"]
CASUAL = ["hey", "awesome", "cool", "stuff", "yeah", "gonna", "wanna", "kinda", "super", "totally", "folks", "guys",
          "pretty much", "a ton of", "no biggie", "lol", "btw", "ok so"]
CONTRACTION = re.compile(r"\b\w+(n't|'re|'ll|'ve|'m|'d)\b|\b(it|that|there|here|what|who|let|he|she)'s\b", re.I)
BUZZ = ["innovative", "cutting-edge", "best-in-class", "world-class", "industry-leading", "state-of-the-art",
        "next-generation", "revolutionary", "game-changing", "game-changer", "seamless", "seamlessly", "robust",
        "synergy", "holistic", "leverage", "leverages", "leveraging", "empower", "empowers", "paradigm", "disruptive",
        "unparalleled", "turnkey", "mission-critical", "delve", "unlock", "elevate", "supercharge"]
PASSIVE = re.compile(r"\b(is|are|was|were|be|been|being|gets|got)\s+(\w+ly\s+)?(\w+ed|built|made|done|given|taken|"
                     r"shown|known|seen|written|sent|held|kept|found|run|paid|set|told)\b(\s+by\s+(.+))?", re.I)
TO_CASUAL = [(r"\bin order to\b", "to"), (r"\butili[sz]e\b", "use"), (r"\butili[sz]es\b", "uses"),
             (r"\btherefore\b", "so"), (r"\bfurthermore\b", "also"), (r"\bmoreover\b", "also"), (r"\bthus\b", "so"),
             (r"\bhence\b", "so"), (r"\bregarding\b", "about"), (r"\bprior to\b", "before"), (r"\bsubsequently\b", "then"),
             (r"\bcommence\b", "start"), (r"\bendeavou?r\b", "try"), (r"\bfacilitate\b", "help"), (r"\bhereby\s*", ""),
             (r"\bpursuant to\b", "under"), (r"\baccordingly\b", "so"), (r"\bnevertheless\b", "still"),
             (r"\bdo not\b", "don't"), (r"\bdoes not\b", "doesn't"), (r"\bcannot\b", "can't"), (r"\bwill not\b", "won't"),
             (r"\bit is\b", "it's"), (r"\byou are\b", "you're"), (r"\bwe are\b", "we're"), (r"\bthat is\b", "that's")]
TO_FORMAL = [(r"\bdon't\b", "do not"), (r"\bdoesn't\b", "does not"), (r"\bcan't\b", "cannot"), (r"\bwon't\b", "will not"),
             (r"\bisn't\b", "is not"), (r"\baren't\b", "are not"), (r"\bit's\b", "it is"), (r"\byou're\b", "you are"),
             (r"\bwe're\b", "we are"), (r"\bthey're\b", "they are"), (r"\byou'll\b", "you will"), (r"\bwe'll\b", "we will"),
             (r"\bthat's\b", "that is"), (r"\blet's\b", "let us"), (r"\bgonna\b", "going to"), (r"\bwanna\b", "want to"),
             (r"\bkinda\b", "somewhat"), (r"\bawesome\b", "excellent"), (r"\bsuper\b", "very"), (r"\bstuff\b", "material"),
             (r"\btotally\b", "fully"), (r"\bfolks\b", "people"), (r"\ba ton of\b", "many"), (r"\bpretty much\b", "nearly"),
             (r"^(hey|ok so|yeah),?\s*", ""), (r"\byeah\b", "yes"), (r"!+", ".")]
VERB_SWAPS = [(r"\bleverages\b", "uses"), (r"\bleveraging\b", "using"), (r"\bleverage\b", "use"),
              (r"\bempowers\b", "helps"), (r"\bempower\b", "help"), (r"\bunlock\b", "get"),
              (r"\belevate\b", "improve"), (r"\bsupercharge\b", "speed up"), (r"\bdelve into\b", "look at")]
LONG = 30   # words per sentence, internal heuristic
HARD_FLESCH = 30  # "very difficult" band of the Flesch scale


def syllables(word: str) -> int:
    w = re.sub(r"[^a-z]", "", word.lower())
    if not w:
        return 0
    if len(w) <= 3:
        return 1
    w = re.sub(r"(?:[^laeiouy]es|ed|[^laeiouy]e)$", "", w)
    w = re.sub(r"^y", "", w)
    return max(1, len(re.findall(r"[aeiouy]{1,2}", w)))


def flesch(sents: list) -> float:
    ws = [w for s in sents for w in C.words(s)]
    if not ws or not sents:
        return 0.0
    syl = sum(syllables(w) for w in ws)
    return round(max(0.0, min(100.0, 206.835 - 1.015 * len(ws) / len(sents) - 84.6 * syl / len(ws))), 1)


def hits(sentence: str, terms: list) -> list:
    return [t for t in terms if re.search(r"\b" + re.escape(t) + r"\b", sentence, re.I)]


def apply(sentence: str, table: list) -> str:
    out = sentence
    for pat, rep in table:
        out = re.sub(pat, rep, out, flags=re.I)
    out = re.sub(r"\s{2,}", " ", out).strip()
    return out[:1].upper() + out[1:]


def split_long(s: str):
    joints = list(re.finditer(r",\s+(and|but|so|which|because|while)\s+|;\s+|\s+—\s+", s))
    if not joints:
        return None
    j = min(joints, key=lambda m: abs(m.start() - len(s) / 2))
    head = s[:j.start()].rstrip(" ,;—") + "."
    tail = s[j.end():].strip()
    conj = (j.group(1) or "").lower() if j.lastindex else ""
    tail = (("That " if tail.startswith("is ") else "It ") + tail) if conj == "which" else ("That is because " + tail) if conj == "because" else tail
    return f"{head} {tail[:1].upper()}{tail[1:]}"


def active(s: str, m) -> str:
    """Rewrite 'X was built by Y' as 'Y built X' when the doer is named."""
    if not m.group(5):
        return ""
    subject = s[:m.start()].strip()
    toks = m.group(5).strip().rstrip(".!?").split()
    stops = {"before", "after", "every", "each", "in", "on", "at", "during", "when", "while", "for", "to", "with",
             "because", "since", "until", "and", "but", "if"}
    k = next((i for i, t in enumerate(toks) if i > 0 and t.lower().strip(",") in stops), len(toks))
    doer = " ".join(toks[:k]).rstrip(",")
    rest = " ".join(toks[k:])
    if not subject or len(C.words(subject)) > 8:
        return ""
    verb = m.group(3)
    obj = subject[:1].lower() + subject[1:] if not re.match(r"^[A-Z]{2}|^[A-Z][a-z]+[A-Z]", subject) else subject
    return f"{doer[:1].upper()}{doer[1:]} {verb} {obj}{(' ' + rest) if rest else ''}".rstrip(" .") + "."


def analyse(doc: dict, target: str) -> dict:
    sents = [(s, line) for text, line in doc["paragraphs"] for s in C.sentences(text)]
    F = []

    def add(rule, line, quote, problem, fix):
        F.append({"rule": rule, "line": line, "quote": quote, "problem": problem, "fix": fix})

    formal_s, casual_s, you_s, we_s, passive_s = [], [], [], [], []
    for s, line in sents:
        f = hits(s, FORMAL)
        c = hits(s, CASUAL) + [m.group(0) for m in CONTRACTION.finditer(s)] + (["!"] if "!" in s else [])
        if f:
            formal_s.append((s, line, f))
        if c:
            casual_s.append((s, line, c))
        y = len(re.findall(r"\b(you|your|you're|you'll|yours)\b", s, re.I))
        w = len(re.findall(r"\b(we|our|us|we're|we'll|ours)\b", s, re.I))
        if y:
            you_s.append((s, line, y))
        if w:
            we_s.append((s, line, w))
        m = PASSIVE.search(s)
        if m:
            passive_s.append((s, line, m))

    nf, nc = sum(len(x[2]) for x in formal_s), sum(len(x[2]) for x in casual_s)
    formality = round(50 + 50 * (nf - nc) / (nf + nc)) if nf + nc else 50
    band = "formal" if formality >= 65 else "casual" if formality <= 35 else "neutral"
    ny, nw = sum(x[2] for x in you_s), sum(x[2] for x in we_s)
    reader = round(100 * ny / (ny + nw)) if ny + nw else None
    fre = flesch([s for s, _ in sents])
    hardest = sorted(sents, key=lambda x: (len(C.words(x[0])) * sum(syllables(w) for w in C.words(x[0]))
                                           / max(len(C.words(x[0])), 1)), reverse=True)[:3]

    def cite(items, n=3):
        return [{"line": ln, "sentence": s, "markers": mk if isinstance(mk, list) else None}
                for s, ln, mk in sorted(items, key=lambda x: -(len(x[2]) if isinstance(x[2], list) else x[2]))[:n]]

    profile = {
        "formality": {"score": formality, "band": band, "scale": "0 casual - 50 neutral - 100 formal",
                      "formal_markers": nf, "casual_markers": nc,
                      "driven_by_formal": cite(formal_s), "driven_by_casual": cite(casual_s)},
        "reader_focus": {"you_share_pct": reader, "you_your": ny, "we_our": nw,
                         "driven_by_you": cite(you_s), "driven_by_we": cite(we_s)},
        "readability": {"flesch_reading_ease": fre, "source": "Flesch Reading Ease (Flesch, 1948)",
                        "avg_sentence_words": round(sum(len(C.words(s)) for s, _ in sents) / max(len(sents), 1), 1),
                        "hardest_sentences": [{"line": ln, "sentence": s} for s, ln in hardest]},
        "passive_voice": {"sentences": len(passive_s), "share_pct": round(100 * len(passive_s) / max(len(sents), 1)),
                          "examples": [{"line": ln, "sentence": s} for s, ln, _ in passive_s[:3]]},
    }

    # Register: explicit target, or the majority register when the text mixes both
    goal = target
    if not goal and len(formal_s) >= 2 and len(casual_s) >= 2:
        goal = "formal" if nf > nc else "casual"
        mixed_note = f"mixed register: {len(formal_s)} formal and {len(casual_s)} casual sentences; moving the minority to {goal}"
    else:
        mixed_note = ""
    if goal in ("casual", "neutral"):
        for s, line, mk in formal_s:
            add("register", line, s, mixed_note or f"formal markers ({', '.join(mk)}) in a {goal} voice",
                f"'{apply(s, TO_CASUAL)}'")
    if goal in ("formal", "neutral"):
        for s, line, mk in casual_s:
            if goal == "neutral" and all(re.match(r"\w+'", x) for x in mk):
                continue  # contractions are fine in a neutral voice
            rew = apply(s, TO_FORMAL)
            add("register", line, s, mixed_note or f"casual markers ({', '.join(mk)}) in a {goal} voice",
                f"'{rew}'" if len(C.words(rew)) >= 3 else "Cut this line: it carries no content in this voice")

    for s, line in sents:
        b = hits(s, BUZZ)
        if b:
            rew = s
            for pat, rep in VERB_SWAPS:
                rew = re.sub(pat, rep, rew, flags=re.I)
            for t in sorted(b, key=len, reverse=True):
                rew = re.sub(r",?\s*\b" + re.escape(t) + r"\b", "", rew, flags=re.I)
            rew = re.sub(r"\s{2,}", " ", re.sub(r"\b(a|an)\s+(?=[,.])", "", rew)).strip()
            rew = re.sub(r"\ba ([aeiou])", r"an \1", re.sub(r"\ban ([^aeiou\W])", r"a \1", rew))
            add("buzzwords", line, s, f"words that say nothing: {', '.join(b)}",
                f"'{rew[:1].upper() + rew[1:]}' and add the concrete fact the buzzword was standing in for")
        n = len(C.words(s))
        if n > LONG:
            sp = split_long(s)
            add("sentence-long", line, s, f"{n} words (over {LONG}, internal heuristic)",
                f"'{sp}'" if sp else "Split after the main claim; move the qualifiers to a second sentence")
    if len(passive_s) / max(len(sents), 1) > 0.2:
        for s, line, m in passive_s[:5]:
            a = active(s, m)
            add("passive", line, s, f"{len(passive_s)} of {len(sents)} sentences are passive (over 20%, internal heuristic)",
                f"'{a}'" if a else f"Name who does it: '[Who] {m.group(3)} ...' instead of '{m.group(0)}'")
    if sents and fre < HARD_FLESCH:
        add("readability", hardest[0][1], hardest[0][0],
            f"Flesch Reading Ease {fre} (under {HARD_FLESCH} is 'very difficult', Flesch 1948)",
            "Shorten this and the other hardest sentences listed in the profile; swap 3+ syllable words for short ones")

    F.sort(key=lambda f: f["line"])
    return {"read": {"format": doc["format"], "sentences": len(sents), "words": len(C.words(doc["body"])),
                     "target": target or None},
            "profile": profile, "findings": F,
            "next_actions": _next(F),
            "verdict": "PASS" if not F else f"FIX {len(F)} sentence{'s' if len(F) != 1 else ''}"}


def _next(F):
    names = {"register": "Move the off-register sentences to one voice (rewrites below)",
             "buzzwords": "Replace each buzzword with the fact it stands for",
             "sentence-long": "Split the run-on sentences",
             "passive": "Name the doer in the passive sentences",
             "readability": "Shorten the hardest sentences"}
    from collections import Counter
    c = Counter(f["rule"] for f in F)
    return [f"{names[r]} ({n})" for r, n in c.most_common(3)]


def render(r: dict, path: str) -> str:
    p = r["profile"]
    L = [r["verdict"], f"Read {path} ({r['read']['format']}): {r['read']['sentences']} sentences, {r['read']['words']} words"
         + (f"; target voice: {r['read']['target']}" if r["read"]["target"] else ""), "", "Voice profile"]
    f = p["formality"]
    L.append(f"  Formality {f['score']}/100 ({f['band']}; {f['scale']}): {f['formal_markers']} formal vs "
             f"{f['casual_markers']} casual markers")
    for x in f["driven_by_formal"]:
        L.append(f"    formal  (line {x['line']}, {', '.join(x['markers'])}): \"{x['sentence']}\"")
    for x in f["driven_by_casual"]:
        L.append(f"    casual  (line {x['line']}, {', '.join(x['markers'])}): \"{x['sentence']}\"")
    rf = p["reader_focus"]
    L.append(f"  Reader focus: {rf['you_share_pct'] if rf['you_share_pct'] is not None else 'n/a'}% you/your "
             f"({rf['you_your']} you/your vs {rf['we_our']} we/our)")
    for x in rf["driven_by_we"][:2]:
        L.append(f"    we      (line {x['line']}): \"{x['sentence']}\"")
    for x in rf["driven_by_you"][:2]:
        L.append(f"    you     (line {x['line']}): \"{x['sentence']}\"")
    rd = p["readability"]
    L.append(f"  Readability: Flesch {rd['flesch_reading_ease']} ({rd['source']}), {rd['avg_sentence_words']} words/sentence")
    for x in rd["hardest_sentences"]:
        L.append(f"    hardest (line {x['line']}): \"{x['sentence']}\"")
    pv = p["passive_voice"]
    L.append(f"  Passive voice: {pv['sentences']} sentences ({pv['share_pct']}%)")
    for x in pv["examples"]:
        L.append(f"    passive (line {x['line']}): \"{x['sentence']}\"")
    if r["findings"]:
        L += ["", "Findings"]
        for i, x in enumerate(r["findings"], 1):
            L.append(f"{i}. {x['rule']} (line {x['line']})")
            L.append(f"   Quote: \"{x['quote']}\"")
            L.append(f"   Why:   {x['problem']}")
            L.append(f"   Fix:   {x['fix']}")
        L += ["", "Next actions"] + [f"{i}. {a}" for i, a in enumerate(r["next_actions"], 1)]
    return "\n".join(L)


def main():
    ap = argparse.ArgumentParser(description="Profile the voice of a piece of content and rewrite the sentences that break it.")
    ap.add_argument("file", help="Markdown, HTML or text file")
    ap.add_argument("legacy_format", nargs="?", choices=["json", "text"], metavar="FORMAT",
                    help="Legacy positional output format (use --format)")
    ap.add_argument("--target", choices=["formal", "neutral", "casual"], default=None,
                    help="Voice the brand wants; sentences off it get rewrites")
    ap.add_argument("--format", choices=["text", "json"], default=None)
    ap.add_argument("--json", action="store_true", help="Alias for --format json")
    args = ap.parse_args()

    try:
        data = Path(args.file).read_bytes()
    except OSError as exc:
        print(f"BLOCKED: cannot read {args.file}: {exc.strerror}", file=sys.stderr)
        return 2
    if b"\x00" in data[:4096]:
        print(f"BLOCKED: {args.file} is binary, not content", file=sys.stderr)
        return 2
    doc = C.parse(data.decode("utf-8", errors="replace"))
    ws = C.words(doc["body"])
    if len(ws) < 30 or C.gibberish_share(ws) >= 0.5:
        why = f"has {len(ws)} words of body text" if len(ws) < 30 else "is mostly non-words"
        print(f"BLOCKED: {args.file} {why}; need 30+ real words to profile a voice", file=sys.stderr)
        return 2
    r = analyse(doc, args.target or "")
    fmt = "json" if args.json else (args.format or args.legacy_format or "text")
    print(json.dumps(r, indent=2, ensure_ascii=False) if fmt == "json" else render(r, args.file))
    return 1 if r["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
