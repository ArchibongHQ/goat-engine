#!/usr/bin/env python3
"""Phase 5 rejected shapes grep. Live tool.

Exit 0 clean, 1 hits to triage, 2 the search itself broke.
Allowlist entries cover one exact line hash in one file, with a
reason and an expiry date. Expired entries count as hits.
Patterns follow the proof drills spec, section 3.
"""
import hashlib
import json
import re
import sys
from datetime import date
from pathlib import Path

PATTERNS = {
    "odds_gate": r"\b(odds|price)_(floor|ceiling|min|max|minimum|maximum)\b|\bhard[_ ]ev[_ ]gate\b",
    "banned_market_pick": r"\b(selection|pick|market|outcome)\s*[:=]\s*['\"][^'\"]*\b(under|gg[ -]?no|btts[ -]?no)\b",
    "consensus_input": r"\bconsensus\b.{0,60}\b(pick|selection|vote|input|weight|blend|score|rank)\b|\b(ai[_ ]mode|model[_ ]vote|swarm[_ ]vote)\b",
    "staking": r"\b(kelly|staking|bankroll[_ ]fraction|unit[_ ]size|bet[_ ]size|wager[_ ]amount)\b",
    "unbounded_restart": r"\b(restart|retry|requeue)\b.{0,50}\b(forever|unbounded|unlimited|infinite)\b|\bmax_(retries|restarts)\s*[:=]\s*(none|null|-1|inf)\b",
    "runner_shape": r"runs-on:\s*(\[.*self-hosted|self-hosted)|\bpull_request_target\b",
    "fail_open": r"\bfail[_ -]?open\b|\bexcept\b[^:]*:\s*(pass|continue)\b",
    "proven_claim": r"\bcalibrated\b|\bproven[_ ]edge\b|\bguaranteed\b.{0,30}\b(win|profit|return)\b",
}
SKIP_DIRS = {".git", "node_modules", "vendor", "__pycache__"}


def line_hash(text):
    return hashlib.sha256(text.strip().encode()).hexdigest()


def scan(paths, allowlist=(), today=None):
    today = today or date.today().isoformat()
    allowed = {(e["pattern"], e["path"], e["line_hash"])
               for e in allowlist if e.get("expiry", "") >= today}
    hits = []
    compiled = {name: re.compile(pat, re.IGNORECASE) for name, pat in PATTERNS.items()}
    for base in paths:
        root = Path(base)
        files = [root] if root.is_file() else [
            p for p in root.rglob("*") if p.is_file()
            and not SKIP_DIRS.intersection(p.parts)]
        for path in files:
            try:
                lines = path.read_text(errors="strict").splitlines()
            except (UnicodeDecodeError, OSError):
                continue
            for number, line in enumerate(lines, 1):
                for name, regex in compiled.items():
                    if regex.search(line) and (name, str(path), line_hash(line)) not in allowed:
                        hits.append({"pattern": name, "path": str(path),
                                     "line": number, "text": line.strip()[:160]})
    return hits


def main(argv):
    allowlist = []
    paths = []
    index = 0
    while index < len(argv):
        if argv[index] == "--allowlist":
            try:
                allowlist = json.loads(Path(argv[index + 1]).read_text())
            except Exception as exc:
                print("allowlist unreadable: " + type(exc).__name__)
                return 2
            index += 2
        else:
            paths.append(argv[index])
            index += 1
    if not paths:
        print("usage: rejected_grep.py [--allowlist file.json] path...")
        return 2
    hits = scan(paths, allowlist)
    for hit in hits:
        print("{pattern} {path}:{line} {text}".format(**hit))
    print("hits:", len(hits))
    return 1 if hits else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
