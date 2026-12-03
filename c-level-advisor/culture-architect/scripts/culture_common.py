"""Shared helpers for the culture-architect tools (library module, not a command)."""
import json
import sys


class Unusable(Exception):
    """Input cannot be analysed; the message is printed as one line and the tool exits 2."""


def load_json_object(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            text = f.read()
    except (OSError, UnicodeDecodeError) as e:
        raise Unusable(f"cannot read {path}: {e}")
    if not text.strip():
        raise Unusable(f"{path} is empty")
    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        raise Unusable(f"{path} is not valid JSON: {e}")
    if not isinstance(data, dict):
        raise Unusable(f"{path}: top level must be a JSON object")
    return data


def is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def add_format_args(parser, input_help):
    parser.add_argument("input_pos", nargs="?", metavar="INPUT", help=input_help)
    parser.add_argument("--input", dest="input_opt", help=input_help)
    parser.add_argument("--format", choices=["text", "json"], default="text",
                        help="output format (default: text)")
    parser.add_argument("--json", action="store_true", help="alias for --format json")


def resolve_input(parser, args):
    path = args.input_opt or args.input_pos
    if not path:
        print("error: no input file given (pass a path or --input PATH)", file=sys.stderr)
        sys.exit(2)
    return path


def run(args, path, analyze, render):
    try:
        data = load_json_object(path)
        result = analyze(data)
    except Unusable as e:
        print(f"UNUSABLE INPUT: {e}", file=sys.stderr)
        return 2
    if args.json or args.format == "json":
        print(json.dumps(result, indent=2))
    else:
        print(render(result))
    return 1 if result["findings"] else 0
