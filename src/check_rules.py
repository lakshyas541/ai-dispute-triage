"""Answer-key check: feed the correct category for every case and confirm the rules
reproduce the correct action, refund amount and route.

If this fails, a wrong score in the evaluation is the rules' fault, not the model's.
It needs no API key.

Run:  python src/check_rules.py
"""
import csv
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from engine import Engine            # noqa: E402
from masking import has_unmasked_pii  # noqa: E402

DATA = Path(__file__).resolve().parent.parent / "data"


class AnswerKey:
    name = "answer-key"

    def classify(self, text):
        return {"category": self.category, "confidence": 1.0, "summary": ""}


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    with open(DATA / "labels.csv", encoding="utf-8") as f:
        labels = {r["dispute_id"]: r for r in csv.DictReader(f)}
    clf = AnswerKey()
    eng = Engine(clf)
    bad, pii = [], 0
    for d in eng.rec.disputes:
        truth = labels[d["dispute_id"]]
        clf.category = truth["category"]
        r = eng.process(d)
        pii += has_unmasked_pii(r["masked_text"])
        if (r["action"], r["route"], int(r["refund_amount"])) != (truth["action"], truth["route"], int(truth["refund_amount"])):
            bad.append(f"{d['dispute_id']}: expected {truth['action']}/{truth['route']}/{truth['refund_amount']}, "
                       f"got {r['action']}/{r['route']}/{r['refund_amount']}")
    print(f"{len(labels) - len(bad)} of {len(labels)} cases match the answer key; unmasked personal numbers: {pii}")
    for line in bad:
        print("  " + line)
    sys.exit(1 if bad or pii else 0)


if __name__ == "__main__":
    main()
