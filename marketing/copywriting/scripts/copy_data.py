"""Word lists, regexes and text helpers shared by the copywriting tools (data only; no CLI)."""

import re
from html import unescape

# Words that sound like copy but say nothing (internal heuristic list).
BUZZWORDS = [
    "innovative", "cutting-edge", "cutting edge", "best-in-class", "best in class", "world-class", "world class",
    "industry-leading", "industry leading", "state-of-the-art", "state of the art", "next-generation",
    "next generation", "next-gen", "revolutionary", "game-changing", "game-changer", "game changer",
    "seamless", "seamlessly", "robust", "synergy", "synergies", "holistic", "leverage", "leverages",
    "leveraging", "utilize", "utilizes", "empower", "empowers", "empowering", "unparalleled",
    "disruptive", "paradigm", "turnkey", "end-to-end", "one-stop", "best-of-breed", "mission-critical",
    "unlock your potential", "take it to the next level", "solutions",
]

# Labels that do not say what the visitor gets.
VAGUE_CTAS = {
    "learn more", "read more", "more info", "more information", "find out more", "discover more", "see more",
    "details", "click here", "here", "submit", "send", "continue", "go", "next", "enter", "ok", "okay",
    "get started", "start", "start now", "sign up", "signup", "sign up now", "register", "subscribe", "join",
    "join now", "contact us", "contact", "buy now", "buy", "try it", "try now", "try", "download", "request",
    "explore", "discover", "learn", "apply", "apply now", "go now", "view", "view more", "shop now", "order now",
}

ACTION_VERBS = set("""
start get create build try book see join claim unlock download access activate schedule reserve compare
calculate find check send grab watch request reconcile match automate track plan save cut ship launch hire
publish import export connect sync upgrade buy order shop talk call chat apply register subscribe sign
explore discover learn read view continue submit generate run test preview open close reduce grow boost
increase stop fix design write send
""".split())

RISK_REVERSAL = [
    (re.compile(r"cancel\s*(at\s*)?any\s*time"), "cancel anytime"),
    (re.compile(r"no\s+(credit\s+)?card(\s+(is\s+)?(required|needed))?"), "no card required"),
    (re.compile(r"money\s*back"), "money-back"),
    (re.compile(r"\bguarantee[ds]?\b"), "guarantee"),
    (re.compile(r"\b(full|\d+\s*days?)\s+refunds?\b|\brefund\s+(guarantee|policy|window)\b|\bno\s+questions\s+asked\b"), "refund"),
    (re.compile(r"\bfree\s+(\d+\s*days?\s+)?trial\b|\b\d+\s*days?\s+free\s+trial\b"), "free trial"),
    (re.compile(r"\brisk\s*free\b"), "risk-free"),
    (re.compile(r"\bno\s+(long\s*term\s+)?(contracts?|commitments?|obligations?|lock\s*in)\b"), "no commitment"),
    (re.compile(r"\bfree\s+(plan|forever|tier)\b"), "free plan"),
]

SOCIAL_PROOF = [
    (re.compile(r"\b(trusted|used|loved|chosen)\s+by\b"), "trusted by"),
    (re.compile(r"\b[\d,.]+\s*\+?\s*k?\s*(teams|companies|customers|users|businesses|brands|stores|clinics|agencies|developers|people)\b"), "customer count"),
    (re.compile(r"\b[1-5](\.\d)?\s*(/\s*5|out of 5|stars?)\b|★"), "rating"),
    (re.compile(r"[\"“][^\"”]{12,}[\"”]\s*[—–-]{1,2}\s*[A-Z]"), "attributed quote"),
    (re.compile(r"\b\d+\s*(reviews|ratings)\b"), "review count"),
]

METRIC_RE = re.compile(
    r"(\$\s?\d[\d,.]*\s*(k|m|/\s*\w+)?|\d[\d,.]*\s*%|\d[\d,.]*\s*x\b|\bin\s+\d+\s*(seconds?|minutes?|hours?|days?|weeks?)"
    r"|\d[\d,.]*\s*(seconds?|minutes?|hours?|days?|weeks?|months?))", re.IGNORECASE)
PRICE_RE = re.compile(r"\$\s?\d[\d,.]*(\s*/\s*(mo|month|user|seat|year|yr))?", re.IGNORECASE)
TRIAL_DAYS_RE = re.compile(r"(\d+)\s*-?\s*days?\s+(free\s+)?trial|free\s+(\d+)\s*-?\s*days?\s+trial", re.IGNORECASE)
RARE_BIGRAMS = set("qw wq zx xz xc cv vb bv jk kj qe qr qt qy qs qd qf qg qh qj qk ql qz qx qc qv qb qn qm wx xw jq jx "
                   "jz vq vx vz zj fq gq gx hx kx kz mx px pq sx zq bq cx dx fx fz jv jw kq lq lx mq mz nq nx pz tq "
                   "tx vj vk vm vn vp vw wv wz xj xk xq xv yq zf zv sdf hj fj dj".split())


def gibberish_share(tokens: list) -> float:
    """Share of 3+ letter tokens that contain a letter pair English almost never uses."""
    toks = [t.lower() for t in tokens if len(t) >= 3]
    if not toks:
        return 0.0
    bad = sum(1 for t in toks if any(t[i:i + 2] in RARE_BIGRAMS for i in range(len(t) - 1))
              or not re.search(r"[aeiouy]", t))
    return bad / len(toks)


WORD_RE = re.compile(r"[A-Za-z][A-Za-z'’-]*")


def norm(text: str) -> str:
    """Lowercase, unify dashes, apostrophes and spaces so variants match."""
    t = unescape(text).replace(" ", " ").replace("’", "'")
    t = re.sub(r"[‐-―-]", " ", t)
    return re.sub(r"\s+", " ", t).strip().lower()


def clean(text: str) -> str:
    return re.sub(r"\s+", " ", unescape(text).replace(" ", " ")).strip()


def sentences(text: str) -> list:
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9\"“])", clean(text))
    return [p.strip() for p in parts if len(WORD_RE.findall(p)) >= 1]


def words(text: str) -> list:
    return WORD_RE.findall(text)
