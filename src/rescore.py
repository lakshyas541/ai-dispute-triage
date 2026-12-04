"""Rescore stored model readings under the current business rules, with no API calls.

The model's job is only to read (category and confidence); everything after that is
code. So when a rule changes, the stored readings in results/*.jsonl can be replayed
through the current engine and rescored for free. Drafts are not replayed (they are
model output, not readings), so draft runs are skipped.

Run:  python src/rescore.py      (rewrites results/summary_<run>.json)
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from engine import Engine            # noqa: E402
from run_eval import RESULTS, load, score   # noqa: E402


class Replay:
    """Returns the reading the model gave when the run was made."""
    name = "replay"

    def classify(self, text):
        return {"category": self.category, "confidence": self.confidence, "summary": ""}


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    disputes = {}
    for f in ("disputes.csv", "hard_disputes.csv", "ambiguous_disputes.csv"):
        disputes.update({d["dispute_id"]: d for d in load(f)})
    clf = Replay()
    eng = Engine(clf)
    for path in sorted(RESULTS.glob("*.jsonl")):
        if "drafts" in path.name:
            continue
        rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
        if not rows:
            continue
        new = []
        for r in rows:
            old = r["pred"]
            clf.category, clf.confidence = old["ai_category"], old["ai_confidence"]
            pred = eng.process(disputes[old["dispute_id"]])
            pred.update(model=old["model"], tokens=old["tokens"], ai_summary=old["ai_summary"])
            new.append({"pred": pred, "truth": r["truth"], "seconds": r["seconds"]})
        model, _, which = path.stem.rpartition("_")
        summary = {"model": model, "set": which, "rescored_under_current_rules": True}
        for name, prefix in (("main", "D"), ("hard", "H"), ("ambiguous", "A")):
            subset = [x for x in new if x["pred"]["dispute_id"].startswith(prefix)]
            if subset:
                summary[name] = score(subset)
        (RESULTS / f"summary_{path.stem}.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
        for name in ("main", "hard", "ambiguous"):
            if name in summary:
                s = summary[name]
                print(f"{path.stem:34s} {name:9s} n={s['cases']:3d}  category {s['category_accuracy_pct']}%  "
                      f"action {s['action_accuracy_pct']}%  route {s['route_accuracy_pct']}%  "
                      f"escalated {s['escalation_rate_pct']}%  owed-contested-alone "
                      f"{s['owed_customers_contested_without_full_review']}")


if __name__ == "__main__":
    main()
