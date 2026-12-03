#!/usr/bin/env python3
"""Rank internal communication channels against a message profile.

Usage:
    python3 channel_fit_scorer.py profile.json [--top 4] [--format text|json]
    python3 channel_fit_scorer.py --input profile.json

Input JSON shape (each value 1-5 unless noted):
    {"message": {"name": "...", "urgency": 4, "complexity": 3,
                 "audience_size": 800, "sensitivity": 5,
                 "needs_discussion": true, "needs_record": true}}

All six fields are required (urgency, complexity, sensitivity are integers 1-5;
audience_size is an integer >= 1; the two needs_* fields are true/false). Nothing is
defaulted: a missing or out-of-range field is an error.

Exit codes: 0 one channel satisfies every constraint, 1 no single channel does (use the
primary + record pairing printed), 2 unusable input.

The channel capability table and the fit weights are an internal heuristic, not
measured data; treat the ranking as a structured prompt for judgment.
"""

import argparse
import json
import sys
from typing import Any, Dict, List

# Channel capability profile. Each trait scored 1-5.
#   speed        - how fast it reaches people
#   depth        - how much complexity it carries
#   reach        - practical audience ceiling before it degrades
#   intimacy     - suitability for sensitive or personal news
#   two_way      - support for genuine discussion
#   durability   - whether it survives as a reference record
CHANNELS: Dict[str, Dict[str, Any]] = {
    "1:1 conversation": {"speed": 3, "depth": 5, "reach": 1, "intimacy": 5,
                         "two_way": 5, "durability": 1, "ceiling": 5},
    "team meeting": {"speed": 3, "depth": 4, "reach": 2, "intimacy": 4,
                     "two_way": 5, "durability": 1, "ceiling": 30},
    "all-hands": {"speed": 2, "depth": 3, "reach": 5, "intimacy": 3,
                  "two_way": 2, "durability": 2, "ceiling": 5000},
    "email": {"speed": 4, "depth": 4, "reach": 5, "intimacy": 2,
              "two_way": 1, "durability": 4, "ceiling": 100000},
    "chat announcement": {"speed": 5, "depth": 2, "reach": 4, "intimacy": 1,
                          "two_way": 3, "durability": 2, "ceiling": 5000},
    "intranet / wiki post": {"speed": 1, "depth": 5, "reach": 3, "intimacy": 1,
                             "two_way": 2, "durability": 5, "ceiling": 100000},
    "recorded video": {"speed": 2, "depth": 4, "reach": 5, "intimacy": 3,
                       "two_way": 1, "durability": 4, "ceiling": 100000},
    "manager cascade": {"speed": 2, "depth": 5, "reach": 4, "intimacy": 4,
                        "two_way": 5, "durability": 1, "ceiling": 5000},
    "office hours / AMA": {"speed": 2, "depth": 5, "reach": 3, "intimacy": 4,
                           "two_way": 5, "durability": 2, "ceiling": 500},
}


def validate_message(msg: Any) -> Dict[str, Any]:
    """Return a clean profile or raise ValueError naming every bad field."""
    if not isinstance(msg, dict):
        raise ValueError("input JSON must contain a 'message' object")
    problems: List[str] = []
    clean: Dict[str, Any] = {"name": str(msg.get("name") or "(unnamed message)")}
    for key in ("urgency", "complexity", "sensitivity"):
        v = msg.get(key)
        if isinstance(v, bool) or not isinstance(v, int) or not 1 <= v <= 5:
            problems.append(f"{key} must be an integer 1-5 (got {v!r})")
        else:
            clean[key] = v
    v = msg.get("audience_size")
    if isinstance(v, bool) or not isinstance(v, int) or v < 1:
        problems.append(f"audience_size must be an integer >= 1 (got {v!r})")
    else:
        clean["audience_size"] = v
    for key in ("needs_discussion", "needs_record"):
        v = msg.get(key)
        if not isinstance(v, bool):
            problems.append(f"{key} must be true or false (got {v!r})")
        else:
            clean[key] = v
    if problems:
        raise ValueError("invalid message profile: " + "; ".join(problems))
    return clean


def score_channel(name: str, traits: Dict[str, Any],
                  msg: Dict[str, Any]) -> Dict[str, Any]:
    """Score one channel against the message profile, with disqualification reasons."""
    urgency, complexity, sensitivity = msg["urgency"], msg["complexity"], msg["sensitivity"]
    size = msg["audience_size"]
    needs_discussion, needs_record = msg["needs_discussion"], msg["needs_record"]

    raw = 0.0
    raw += traits["speed"] * (urgency / 5.0) * 4
    raw += traits["depth"] * (complexity / 5.0) * 4
    raw += traits["intimacy"] * (sensitivity / 5.0) * 4
    raw += traits["two_way"] * (4 if needs_discussion else 1)
    raw += traits["durability"] * (4 if needs_record else 1)
    raw += traits["reach"] * 2

    disqualifiers: List[str] = []
    if size > traits["ceiling"]:
        disqualifiers.append(
            f"audience of {size} exceeds practical ceiling of {traits['ceiling']}")
    if sensitivity >= 4 and traits["intimacy"] <= 2:
        disqualifiers.append("too impersonal for a high-sensitivity message")
    if needs_record and traits["durability"] <= 2:
        disqualifiers.append("leaves no durable record")
    if needs_discussion and traits["two_way"] <= 2:
        disqualifiers.append("no path for real discussion")

    # Normalise against the theoretical maximum for this profile.
    max_raw = (5 * (urgency / 5.0) * 4 + 5 * (complexity / 5.0) * 4
               + 5 * (sensitivity / 5.0) * 4
               + 5 * (4 if needs_discussion else 1)
               + 5 * (4 if needs_record else 1) + 10)
    fit = round(100.0 * raw / max_raw, 1) if max_raw else 0.0
    if disqualifiers:
        fit = round(fit * 0.4, 1)

    return {
        "channel": name,
        "fit": fit,
        "durable": traits["durability"] >= 4,
        "disqualifiers": disqualifiers,
    }


def rank(data: Dict[str, Any], top: int) -> Dict[str, Any]:
    """Rank all channels for the message and pick a primary and a record channel."""
    if not isinstance(data, dict):
        raise ValueError("input JSON must be an object with a 'message' field")
    msg = validate_message(data.get("message"))

    size = msg["audience_size"]
    scored = [score_channel(name, traits, msg) for name, traits in CHANNELS.items()]
    # Clean channels always outrank disqualified ones, regardless of raw fit.
    scored.sort(key=lambda c: (bool(c["disqualifiers"]), -c["fit"], c["channel"]))
    clean = [c for c in scored if not c["disqualifiers"]]

    def fits_audience(entry: Dict[str, Any]) -> bool:
        return size <= CHANNELS[entry["channel"]]["ceiling"]

    reachable = [c for c in scored if fits_audience(c)]
    notes: List[str] = []

    if clean:
        primary = clean[0]["channel"]
        durable_pool = [c for c in clean if c["durable"]]
    else:
        # No single channel satisfies every constraint, which is normal for
        # high-sensitivity messages at scale. Recommend a pairing instead.
        # Prefer genuine two-way delivery; break ties toward the wider-reaching
        # channel, since a 5-person format cannot carry a 200-person message.
        two_way = sorted(
            reachable,
            key=lambda c: (-CHANNELS[c["channel"]]["two_way"],
                           -CHANNELS[c["channel"]]["reach"], -c["fit"]))
        primary = two_way[0]["channel"] if two_way else scored[0]["channel"]
        durable_pool = [c for c in reachable if c["durable"]]
        notes.append(
            "No single channel satisfies this profile. Deliver live via the primary "
            "channel, then publish the same content to the record channel within the hour.")

    durable_pool = durable_pool or [c for c in scored if c["durable"]]
    if CHANNELS[primary]["durability"] >= 4:
        # The primary channel already leaves a record; no second channel needed.
        record = primary
    else:
        record = durable_pool[0]["channel"] if durable_pool else "intranet / wiki post"

    return {
        "message": msg["name"],
        "profile": {k: msg[k] for k in ("urgency", "complexity", "sensitivity",
                                        "audience_size", "needs_discussion", "needs_record")},
        "single_channel_sufficient": bool(clean),
        "primary_channel": primary,
        "record_channel": record,
        "notes": notes,
        "ranked": scored[:max(top, 1)],
        "disqualified": [c for c in scored if c["disqualifiers"]],
    }


def output(result: Dict[str, Any], fmt: str) -> None:
    """Print the ranking as JSON or human-readable text."""
    if result["single_channel_sufficient"]:
        result["verdict"] = f"PASS: send via {result['primary_channel']}"
    else:
        result["verdict"] = (f"FIX 1 issue: no single channel fits; deliver via "
                             f"{result['primary_channel']}, then record in {result['record_channel']}")
    if fmt == "json":
        print(json.dumps(result, indent=2))
        return

    prof = result["profile"]
    print(f"Channel fit: {result['message']}")
    print(f"  urgency={prof['urgency']} complexity={prof['complexity']} "
          f"sensitivity={prof['sensitivity']} audience={prof['audience_size']}")
    print(f"  needs_discussion={prof['needs_discussion']} needs_record={prof['needs_record']}")
    print(f"\nPrimary channel: {result['primary_channel']}")
    print(f"System of record: {result['record_channel']}")
    for note in result["notes"]:
        print(f"  ! {note}")
    print("\nRanked:")
    for entry in result["ranked"]:
        flag = " [DISQUALIFIED]" if entry["disqualifiers"] else ""
        print(f"  {entry['fit']:>5}  {entry['channel']}{flag}")
        for reason in entry["disqualifiers"]:
            print(f"         - {reason}")
    print("\nFit is an internal heuristic ranking, not measured data.")
    if not result["single_channel_sufficient"]:
        print("\nNext actions:")
        print(f"  - Deliver live via {result['primary_channel']}.")
        print(f"  - Publish the same content to {result['record_channel']} within the hour.")
        print("  - Re-run with a smaller audience slice if one group can be handled separately.")
    print(result["verdict"])


def main() -> None:
    """Parse arguments, rank the channels, and emit the report."""
    parser = argparse.ArgumentParser(
        description="Rank internal communication channels against a message profile.")
    parser.add_argument("path", nargs="?", help="JSON file containing a 'message' profile object")
    parser.add_argument("--input", help="same as the positional path")
    parser.add_argument("--top", type=int, default=5,
                        help="how many ranked channels to show (default: 5)")
    parser.add_argument("--format", choices=["text", "json"], default="text",
                        help="output format (default: text)")
    parser.add_argument("--json", action="store_true", help="alias for --format json")
    args = parser.parse_args()
    fmt = "json" if args.json else args.format
    path = args.input or args.path
    if not path:
        print("Error: no input file given (pass a path or --input)", file=sys.stderr)
        sys.exit(2)

    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        result = rank(data, args.top)
    except OSError as exc:
        print(f"Error: cannot read {path}: {exc.strerror}", file=sys.stderr)
        sys.exit(2)
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        print(f"Error: {path} is not valid JSON ({exc})", file=sys.stderr)
        sys.exit(2)
    except (ValueError, TypeError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        sys.exit(2)

    output(result, fmt)
    sys.exit(0 if result["single_channel_sufficient"] else 1)


if __name__ == "__main__":
    main()
