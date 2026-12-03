"""
Content rules for copy_audit.py: vague labels, destructive actions with a generic label, error
messages (blame, no next step), empty states with no action, placeholder used as label.

Not a command itself. Each rule takes the extracted Entry list and returns findings; every finding
quotes the string, names the rule, and carries a proposed rewrite (`rewrite`) for the sheet.
"""

import re
from typing import Any, Dict, List, Optional

from uxw_cli import finding
from uxw_extract import Doc, Entry

VAGUE = {"submit", "click here", "here", "click", "link", "more", "read more", "learn more", "go",
         "this page", "press here", "tap here", "click this"}
GENERIC_CONFIRM = {"ok", "okay", "yes", "confirm", "submit", "continue", "proceed", "done", "sure", "accept",
                   "go", "yes im sure", "yes i am sure", "i understand", "got it"}
DESTR = re.compile(r"\b(delete|remove|discard|erase|permanently|cannot be undone|can['’]?t be undone|deactivate|"
                   r"cancel (?:your |the )?(?:subscription|plan|account)|close (?:your )?account|wipe|revoke|terminate)\b", re.I)
DESTR_NOUN = re.compile(r"\b(delete|remove|discard|erase|revoke|deactivate|cancel|close|wipe|terminate)\s+"
                        r"(?:this|your|the|all|these|my)?\s*([a-z][a-z-]+)", re.I)
VERBS = {"create", "add", "save", "invite", "reset", "sign", "log", "delete", "update", "change", "send", "join",
         "start", "book", "pay", "upgrade", "download", "export", "import", "set", "edit", "remove", "subscribe",
         "register", "request", "verify", "apply", "share", "publish", "schedule", "connect", "get", "buy"}
FILLER = {"your", "the", "a", "an", "new", "to", "for", "this", "my", "our"}
BLAME = [(re.compile(r"\byou(?:['’]ve| have)?\s+(?:entered|typed|provided|failed|forgot|made|used|selected|chose)\b", re.I), "accuses the user of an action"),
         (re.compile(r"\byou\s+(?:did not|didn['’]t|have not|haven['’]t|can['’]?t|cannot|must|need to|should have)\b", re.I), "tells the user what they did or must do wrong"),
         (re.compile(r"\b(?:your fault|illegal|(?<!went )(?<!gone )wrong|stupid|mistake|bad)\b", re.I), "judges the user's input")]
ACTION = re.compile(r"\b(try|check|enter|use|choose|select|contact|reload|refresh|retry|wait|add|update|sign in|log in|"
                    r"go to|return|reconnect|connect|open|upload|pick|fix|review|confirm|restart|come back|reach out|"
                    r"call|email|visit|see|type|remove|change|make sure|ensure)\b", re.I)
GENERIC_ERR = re.compile(r"^(?:oops\W*)?(?:something went wrong|an error (?:has )?occurred|error|unknown error|failed|"
                         r"an unexpected error(?: occurred)?|unexpected error|request failed)\W*$", re.I)
FIELD_FIX = [("email", 'Enter an email address in the format name@example.com.'),
             ("password", "Enter a password that meets the requirements shown under the field."),
             ("phone", "Enter a phone number including the country code."),
             ("date", "Enter a date in the format shown in the field."),
             ("card", "Check the card details and try again, or use a different card."),
             ("code", "Enter the code from your message, or request a new one if it expired."),
             ("username", "Choose a username with letters and numbers only; this one is not available.")]
SUPPORT = "Try again, or contact support if it keeps happening."


def cap(s: str) -> str:
    return s[:1].upper() + s[1:]


def norm(text: str) -> str:
    return re.sub(r"[^a-z' ]", "", text.lower().replace("’", "'")).replace("'", "").strip()


def mk(rule: str, e: Entry, where: str, value: str, thr: str, fix: str, rewrite: Optional[str], impact: int,
       heur: bool = True) -> Dict[str, Any]:
    f = finding(rule, where, value, thr, fix, impact, heur)
    f["rewrite"], f["before"] = rewrite, value
    return f


def action_for(heading: str) -> Optional[str]:
    words = re.findall(r"[A-Za-z']+", heading)
    if not words or words[0].lower() not in VERBS:
        return None
    verb = words[0].lower()
    if verb in ("sign", "log") and len(words) > 1 and words[1].lower() in ("in", "up", "out"):
        return f"{cap(verb)} {words[1].lower()}"
    obj = next((w.lower() for w in words[1:] if w.lower() not in FILLER), "")
    return f"{cap(verb)} {obj}".strip()


def vague_and_destructive(entries: List[Entry]) -> List[Dict[str, Any]]:
    out = []
    for e in entries:
        if e.kind not in ("button", "link"):
            continue
        n = norm(e.text)
        danger = e.kind == "button" and (e.danger or bool(DESTR.search(e.ctx)))
        if danger and n in GENERIC_CONFIRM | VAGUE:
            m = DESTR_NOUN.search(e.ctx)
            noun = m.group(2).lower() if m and m.group(2).lower() not in ("permanently", "forever", "it", "them", "and", "now") else ""
            verb = cap(m.group(1).lower()) if m else "Delete"
            rewrite = f"{verb} {noun}".strip() if noun else f"{verb} <item>"
            out.append(mk("destructive-generic-label", e, e.where, e.text,
                          "a button that destroys data names the action and the object, not OK/Yes/Confirm",
                          f'Rename "{e.text}" to "{rewrite}" so the button says what will be lost.', rewrite, 5))
        elif n in VAGUE:
            if e.kind == "link":
                parts = [x for x in (e.href or "").split("#")[0].split("?")[0].split("/") if x and not x.isdigit()]
                seg = re.sub(r"[-_]+", " ", re.sub(r"\.\w+$", "", " ".join(parts[-2:])))
                rewrite = f"See {seg}" if len(seg.strip()) >= 3 else None
                fix = (f'Replace "{e.text}" with a label that names the destination: "{rewrite}".' if rewrite else
                       f'Replace "{e.text}" with a label that names the destination, e.g. "View billing history".')
                thr = 'link text should make sense out of context (WCAG 2.2 SC 2.4.4 Link Purpose, In Context)'
                out.append(mk("vague-label", e, e.where, e.text, thr, fix, rewrite or "View <destination>", 3, heur=False))
            else:
                act = action_for(getattr(e, "head", "") or "")
                rewrite = act or "Save changes"
                fix = (f'Replace "{e.text}" with the action the form performs, e.g. "{rewrite}"'
                       + (f' (from the heading "{e.head}").' if act else ", using the verb and object of this form."))
                out.append(mk("vague-label", e, e.where, e.text, "a button label is a verb plus its object, not Submit/Go/Click here",
                              fix, rewrite, 3))
    return out


def error_fix(text: str) -> str:
    low = text.lower().strip()
    for noun, tpl in FIELD_FIX:
        if re.search(r"\b%s\b" % noun, low):
            return tpl
    m = re.search(r"\b(?:could not|couldn['’]t|unable to|failed to|cannot|can['’]t)\s+(.+?)\W*$", text, re.I)
    if m:
        return f"We couldn't {m.group(1)}. {SUPPORT}"
    if GENERIC_ERR.match(text.strip()):
        return f"We couldn't finish that. {SUPPORT}"
    m = re.match(r"you\s+(?:must|need to|should)\s+(.+?)\W*$", text.strip(), re.I)
    if m:
        return cap(m.group(1)) + "."
    m = re.match(r"(?:an? )?invalid\s+(\w+)\W*$", low)
    if m:
        return f"Enter a valid {'value' if m.group(1) == 'input' else m.group(1)}."
    m = re.match(r"(?:the )?wrong\s+(.+?)\W*$", low)
    if m:
        return f"Enter the correct {m.group(1)}."
    m = re.match(r"(.+?)\s+(?:failed|error)\W*$", low)
    if m:
        return f"We couldn't complete that ({low.rstrip('.!')}). {SUPPORT}"
    return f"{text.rstrip('.!?: ')}. {SUPPORT}"


def errors(entries: List[Entry]) -> List[Dict[str, Any]]:
    out, seen = [], set()
    for e in entries:
        if e.kind != "error":
            continue
        blamed = False
        for rx, why in BLAME:
            m = rx.search(e.text)
            if m:
                out.append(mk("error-blames-user", e, e.where, e.text,
                              f'error text "{m.group(0)}" {why}; say what the system could not do',
                              f'Rewrite without blame and with a next step: "{error_fix(e.text)}"', error_fix(e.text), 4))
                blamed = True
                break
        if blamed:
            continue
        g = e.group
        gid = id(g) if g is not None else id(e)
        if gid in seen:
            continue
        seen.add(gid)
        combined = " ".join(g.texts) if g is not None else e.text
        if ACTION.search(combined) or (g is not None and g.actions > 0):
            continue
        fixed = error_fix(e.text)
        out.append(mk("error-no-next-step", e, e.where, e.text,
                      "an error message says what happened and what to do next (WCAG 2.2 SC 3.3.3 Error Suggestion)",
                      f'Add a next step: "{fixed}"', fixed, 4, heur=False))
    return out


def empty_states(entries: List[Entry]) -> List[Dict[str, Any]]:
    out, seen = [], set()
    for e in entries:
        if e.kind != "empty" or e.group is None or id(e.group) in seen:
            continue
        seen.add(id(e.group))
        if e.group.actions > 0:
            continue
        m = re.search(r"\b(?:no|any)\s+([a-z-]+)", e.text, re.I)
        noun = m.group(1).lower() if m else "item"
        noun = noun[:-3] + "y" if noun.endswith("ies") else noun[:-1] if noun.endswith("s") and not noun.endswith("ss") else noun
        cta = "Clear filters" if re.search(r"\b(match|filter|search)", e.text, re.I) else f"Add your first {noun}"
        where = e.key.rsplit(".", 1)[0] if e.key else ""
        fix = (f'Add a button or link after "{e.text}" labelled "{cta}"' +
               (f', as a sibling string such as "{where}.cta".' if where else "."))
        out.append(mk("empty-state-no-action", e, e.where, e.text,
                      "an empty state offers the next action, not only the absence", fix, cta, 3))
    return out


def placeholders(doc: Doc) -> List[Dict[str, Any]]:
    out = []
    for inp in doc.inputs:
        if inp["labelled"] or inp["wrapped"] or (inp["id"] and inp["id"] in doc.label_for):
            continue
        ph = inp["ph"]
        label = re.sub(r"^(?:enter|type|add|input)\s+(?:your|the|a|an)?\s*", "", ph, flags=re.I).strip(" .:…")
        if not label or re.search(r"[@\d]|e\.g\.|\.com", label):
            label = re.sub(r"[-_]+", " ", inp["name"] or inp["id"] or "field name")
        label = cap(label)
        where = f"{doc.entries[0].file}:{inp['line']}"
        if inp["key"]:
            where = f"{doc.entries[0].file}:{inp['line']}"
            fix = f'Add a label string next to "{inp["key"]}" (e.g. "{inp["key"].rsplit(".", 1)[0]}.label": "{label}") and render it as a visible label.'
        else:
            fid = inp["id"] or label.lower().replace(" ", "-")
            fix = (f'Add a visible label: <label for="{fid}">{label}</label>' +
                   ("" if inp["id"] else f' and give the field id="{fid}"') +
                   "; keep the placeholder only as an example of the format.")
        e0 = Entry(doc.entries[0].file, inp["line"], ph, "placeholder")
        out.append(mk("placeholder-as-label", e0, where, ph or "(dynamic placeholder)",
                      "a placeholder disappears on input and is not a label (WCAG 2.2 SC 3.3.2 Labels or Instructions)",
                      fix, label, 4, heur=False))
    return out
