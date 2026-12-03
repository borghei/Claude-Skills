# UX writing rules and formats

What `scripts/copy_audit.py` and `scripts/voice_sheet.py` read, what each rule means, and where the
figures come from. Rules marked "internal heuristic" are rules of thumb, not published standards.

## Inputs

| Input | Read as | Notes |
|---|---|---|
| `.html`, `.htm` | markup | static text, `placeholder`, `<input type="submit" value>`; `<script>` is scanned for `toast.error("...")`, `setError("...")`, `error: "..."` |
| `.jsx`, `.tsx`, `.js`, `.ts` | markup (JSX) | `{expr}` is dynamic and skipped; string-literal props (`placeholder="..."`, `error="..."`) are read |
| `.vue` | markup | `<template>` is read; `:prop="..."` bindings and `{{ expr }}` are dynamic |
| `.json` | strings file | a JSON object; kind comes from the key path (`errors.*`, `empty.*`, `*.cta`, `*.placeholder`, `*.label`, `*.title`) |
| `.yml`, `.yaml` | strings file | subset: nested `key: value`, `- item`, quoted values, `|` and `>` blocks; no anchors or flow style |
| other | sniffed | JSON if it starts with `{`, markup if it has tags, else the YAML subset |

Line numbers point at the string (JSON/YAML: the value line; markup: the line the text starts on).

## Glossary format

```json
{
  "_voice": {"name": "Quillfern", "casing": "sentence", "tone": "...", "person": "...",
             "principles": ["..." , {"name": "...", "means": "...", "example": "..."}],
             "do": ["..."], "dont": ["..."]},
  "workspace": {"avoid": ["team space"], "definition": "...", "example": "..."},
  "invoice": ["bill", "statement"]
}
```

A term maps to a list of banned variants or to an object with `avoid`, `definition`, `example`. Keys that
start with `_` are metadata. Matching is case-insensitive on whole words and allows a trailing `s` or `es`.
Rewrites keep the capitalisation of what they replace (`Log In` becomes `Sign In`).

## Rules

| Rule | Trigger | Rewrite pattern |
|---|---|---|
| `vague-label` | button or link text in: submit, click here, here, click, link, more, read more, learn more, go, press here | button: verb + object from the nearest heading ("Create your account" gives "Create account"); link: "See " + the last path segments of `href` |
| `destructive-generic-label` | a button named OK, Yes, Confirm, Continue, Done... when the text before it (or its key path, or a `danger` class) says delete, remove, discard, erase, revoke, deactivate, cancel subscription | "Delete" + the object named in the message |
| `error-blames-user` | "you entered/typed/failed/forgot/must/need to", "you didn't", "wrong" (not "went wrong"), "illegal", "mistake", "your fault" | field-specific sentence (email, password, phone, date, card, code, username), "Choose a client." for "You must choose a client.", else "We couldn't ..." |
| `error-no-next-step` | no action verb (try, check, enter, use, contact, retry...) in the error or its container, and no button or link inside the container | "We couldn't X. Try again, or contact support if it keeps happening." |
| `empty-state-no-action` | text such as "No invoices yet" / "Nothing here" with no button or link in its container (markup) or sibling `cta`/`action` key (strings) | "Add your first X", or "Clear filters" when the text mentions a filter or search |
| `term-inconsistent` | a banned variant from the glossary | the string with the preferred term |
| `case-inconsistent` | buttons, links, labels, headings of 2+ words: sentence vs title case. Forced by `--case` or `_voice.casing`, else the majority (3+ strings, 60% or more) | converted string; proper nouns and mixed-case words are kept, check the rest |
| `punctuation-inconsistent` | a final period on a button, link, label or heading; or a minority style among 3+ error (or empty-state) messages | add or drop the period |
| `overflow-risk` | length x expansion ratio over the slot budget for the kind | filler words removed ("please", "your", "the", "a"); else widen or wrap |
| `placeholder-as-label` | an input with a static placeholder, no `<label for>`, no wrapping label, no `aria-label`/`aria-labelledby`/`title` | `<label for="id">Label</label>` derived from the placeholder |

## Where the published rules come from

- WCAG 2.2 (W3C): SC 2.4.4 Link Purpose (In Context), SC 3.3.2 Labels or Instructions, SC 3.3.3 Error Suggestion.
  Check the current WCAG text; the tool cites the criterion, not its full wording.
- Translation growth: see the note in `ux-writing-limits.json`. The ratios are planning figures that were not
  re-verified when written; replace them with measured ratios from your own translation memory.

## Limits of a static reader

The audit cannot see runtime state, which error fires when, text inside images, or whether support exists.
A string that passes can still be wrong for its screen; a string that fails may be right for a locale or
a legal reason. Read each finding against the screen it came from.
