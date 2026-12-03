"""Order totals."""
import json


def total(items):
    return sum(i["price"] * i["qty"] for i in items)


def load(path):
    with open(path) as f:
        return json.load(f)


def summarize(items):
    t = total(items)
    return {"lines": len(items), "total": round(t, 2)}
