"""How much the vision model has cost so far.

Reads every cached answer, so on a large cache it takes a while. The average is what matters:
the cost of one more answer is the number to watch.
"""
import json
import pathlib
import sys

cache = pathlib.Path(__file__).parent / "cache" / "vision"
step = max(1, int(sys.argv[1]) if len(sys.argv) > 1 else 1)
files = sorted(cache.glob("*.json"))
sample = files[::step]
answers = tokens = 0
cost = 0.0
for f in sample:
    try:
        d = json.loads(f.read_text(encoding="utf-8"))
    except Exception:
        continue
    answers += 1
    u = d.get("usage") or {}
    cost += u.get("cost") or 0
    tokens += u.get("total_tokens") or 0
per = cost / max(1, answers)
print(f"{len(files):,} answers cached; {answers:,} sampled")
print(f"average {per * 100:.3f} cents an answer")
print(f"so far about ${per * len(files):.2f} and {int(tokens / max(1, answers) * len(files)):,} tokens")
print("a cached answer costs nothing to read again, so a resumed run only pays for new pictures")
