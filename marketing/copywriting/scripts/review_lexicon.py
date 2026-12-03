"""Thresholds, column aliases and theme patterns for review_miner.py (data only; no CLI).

All patterns are internal heuristics, not a published taxonomy."""

DEFAULT_MIN_REVIEWS = 30   # below this, a theme seen 3 times is a big share of the data
DEFAULT_MIN_THEME = 3      # reviews a theme needs before it counts as recurring
DEFAULT_MIN_PHRASE = 3     # reviews a phrase needs before it is offered for reuse
MIN_BAND = 5               # reviews a rating band needs before it can carry a claim
MAX_UNRATED_SHARE = 0.20
MAX_SHORT_SHARE = 0.30     # share of reviews under 4 words
MAX_DUP_SHARE = 0.10
BANDS = ("positive", "mixed", "negative", "unrated")

ALIASES = {
    "text": ["text", "review", "review text", "review_text", "body", "review body", "review_body",
             "comment", "comments", "content"],
    "rating": ["rating", "stars", "star rating", "star_rating", "score", "overall rating", "review rating"],
    "source": ["source", "platform", "site", "store", "origin"],
    "date": ["date", "review date", "review_date", "created", "created at", "created_at", "posted",
             "submitted", "timestamp"],
}
G2_PREFIXES = ("what do you like", "what do you dislike", "what problems", "what benefits",
               "pros", "cons", "like best", "dislike")

# Each theme: (label, regex). Matched per sentence, case-insensitive.
PAINS = [
    ("manual, repeated work", r"\b(manual(ly)?|by hand|copy[- ]?past\w*|re-?enter\w*|retyp\w*|data entry)\b"),
    ("spreadsheet workarounds", r"\b(spreadsheets?|excel|google sheets)\b"),
    ("hours lost to the task", r"\b(hours|days)\s+(every|each|per|a|of|on|chasing|fixing)\b|\bspen[dt]\s+(hours|days|half|a whole|so much|way too|too much)|\btime[- ]consuming\b|\btedious\b|\bwasted?\b"),
    ("mistakes and mismatches", r"\b(human error|error[- ]prone|mistakes?|mismatch\w*|didn'?t (add|match) up|don'?t (add|match) up)\b"),
    ("no visibility", r"\b(no (idea|visibility)|couldn'?t see|lost track|no way to (see|tell|know)|didn'?t know|in the dark)\b"),
    ("scattered, messy process", r"\b(chaos|chaotic|messy|scattered|all over the place|juggl\w+|duct[- ]tape\w*|patchwork)\b"),
    ("stress and frustration", r"\b(stress\w*|frustrat\w*|painful|nightmare|headache|dread\w*|struggl\w*)\b"),
    ("the old way (before-state)", r"\b(before this|used to|we were|we had been|previously|our old)\b"),
]
OUTCOMES = [
    ("time saved", r"\b(saves?|saved|saving|cuts?|cut|reduced?)\b[^.]{0,40}\b(time|hours?|days?|minutes?|weeks?)\b|\bhours?\s+(back|saved)\b"),
    ("faster, in minutes", r"\b(faster|quicker|speeds?\s+up|sped up|in (a few )?minutes|within minutes)\b"),
    ("numbers you can trust", r"\b(accurate|accuracy|catches?|fewer (errors|mistakes)|trust the numbers|confident (in|that|about))\b"),
    ("one clear view", r"\b(at a glance|single (view|source of truth|place)|one place|clear (view|picture)|visibility|see (everything|exactly|where))\b"),
    ("relief", r"\b(finally|peace of mind|no more|stopped|stress[- ]free|off my plate|weight off|relief)\b"),
    ("whole team on board", r"\b(whole team|entire team|everyone|team (loves|adopted|uses))\b"),
    ("easy to start", r"\b(easy to (use|set up|learn|follow)|intuitive|straightforward|up and running|set up in)\b"),
    ("support that answers", r"\bsupport( team)?\b[^.]{0,25}\b(fast|quick\w*|great|helpful|excellent|amazing|responsive|friendly|within|answered|replied|helped|resolved|brilliant)\b"),
]
OBJECTIONS = [
    ("price", r"\b(expensive|pricey|overpriced|per[- ]seat|not cheap|price (is|was|went|jump)|pricing|steep)\b"),
    ("setup or learning curve", r"\b(learning curve|hard to (set up|learn|use)|difficult to|took (us )?(weeks|days|a while|forever)|setup (was|took)|onboarding (was|took)|confusing|complicated|overwhelming)\b"),
    ("missing integration", r"\b(integrat\w+)\b[^.]{0,40}\b(missing|lack\w*|doesn'?t|no|limited|wish)\b|\b(missing|lacks?|no)\b[^.]{0,30}\bintegrat\w+|\bdoesn'?t (connect|sync|integrate)\b"),
    ("missing feature", r"\b(wish|would be nice|missing|lacks?|lacking|no way to|can'?t (export|customi[sz]e|filter|edit)|limited)\b"),
    ("bugs and reliability", r"\b(bugs?|buggy|crash\w*|glitch\w*|outage|downtime|laggy|freez\w+|broken|slow to load|slow)\b"),
    ("slow or missing support", r"\b(unresponsive|slow support|no (reply|response)|never (heard|replied|responded)|waiting (days|weeks)|support (was|is|took|never|didn'?t)\s+(slow|unresponsive|useless|bad|days|a week|never|not))\b"),
    ("contract or cancelling", r"\b(contract|auto[- ]?renew\w*|locked in|lock[- ]in|cancel\w*|refund)\b"),
    ("too much product", r"\b(overkill|bloated|more than we need|too many features|not for (small|solo))\b"),
]
CATEGORY_USE = {
    "pains": "Open the problem line of the hero or section in this wording; do not paraphrase it into category language.",
    "outcomes": "Candidate headline or benefit bullet: promise this outcome in the customers' wording and prove it with a real number from you.",
    "objections": "Answer it on the page (FAQ or beside the CTA). If it is a real product gap, say what is true; do not write around it.",
}

STOP = set("""a an the and or but if then so to of in on at by for with from into onto over under as is are was were be
been being am do does did done have has had having it its it's this that these those there here what which who whom
when where why how all any both each few more most other some such no nor not only own same than too very can will
just should could would may might must shall about after again before between out off up down once your you you're
yours we our ours us we're they them their i me my he she his her him one get gets got make makes made also via per
now really great good love loved like nice best awesome amazing recommend highly product software tool app thing
things lot much many even still ever always""".split())
