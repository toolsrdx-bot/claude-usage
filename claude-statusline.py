#!/usr/bin/env python3
"""Claude Code statusline: official 5h/7d quota % + today cost.
Reads from the local ccusage-web dashboard service (cached, rate-limit safe)."""
import sys, json, urllib.request

BASE = "http://localhost:8754"
R = "\033[0m"; D = "\033[90m"; B = "\033[1m"
G = "\033[32m"; O = "\033[33m"; RED = "\033[31m"; C = "\033[36m"


def col(p):
    return RED if p >= 90 else O if p >= 70 else G


def get(path):
    try:
        with urllib.request.urlopen(BASE + path, timeout=4) as r:
            return json.load(r)
    except Exception:
        return None


def main():
    # session info from Claude Code on stdin (model name)
    model = "Claude"
    try:
        s = json.load(sys.stdin)
        model = (s.get("model") or {}).get("display_name") or model
    except Exception:
        pass

    parts = [f"{C}{B}🤖 {model}{R}"]

    q = get("/api/quota")
    if q and q.get("ok"):
        fh = (q.get("five_hour") or {}).get("utilization", 0) or 0
        sd = (q.get("seven_day") or {}).get("utilization", 0) or 0
        tag = f"{D}·cached{R}" if q.get("stale") else ""
        parts.append(f"{D}5h{R} {col(fh)}{fh:.0f}%{R}")
        parts.append(f"{D}7d{R} {col(sd)}{sd:.0f}%{R}{tag}")
    else:
        parts.append(f"{D}quota n/a{R}")

    d = get("/api/data")
    if d:
        parts.append(f"{D}today{R} {O}${d.get('today_cost',0):.2f}{R}")

    sys.stdout.write("  ".join(parts))


if __name__ == "__main__":
    main()
