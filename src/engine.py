"""The dispute triage engine: one dispute in, one routed recommendation out.

Steps (Day 2 future process): 1 intake and masking, 2 classify, 3 find evidence,
4 business rules and routing, 5 recommend and draft, 7 log. Step 6, the analyst's
approval, happens in the review screen (Day 6).
"""
import csv
import json
import re
import sys
from datetime import date, datetime
from pathlib import Path

from masking import mask
from records import Records, delivery_id
from rules import decide, days_left, route

LOGS = Path(__file__).resolve().parent.parent / "logs"
AS_OF = date(2026, 11, 15)          # fixed date so deadline numbers are reproducible


def evidence_lines(ev: dict) -> list:
    if not ev.get("found"):
        return [f"No transaction record for {ev['transaction_id']}"]
    t = ev["transaction"]
    lines = [f"{t['transaction_id']}: {t['rail'].upper()} payment of Rs {int(t['amount']):,} to "
             f"{ev['merchant'].get('name', t['merchant_id'])}, status {t['status']}, order value Rs {int(t['order_amount']):,}"]
    lines += [f"{s['settlement_id']}: settled to merchant on {s['settled_on']}" for s in ev["settlements"]]
    lines += [f"{r['refund_id']}: refund of Rs {int(r['amount']):,} {r['status']} (initiated {r['initiated_on']})"
              for r in ev["refunds"]]
    lines += [f"{delivery_id(d)}: delivery proof ({d['proof_type']}) on {d['delivered_on']}" for d in ev["deliveries"]]
    for d in ev["duplicates"]:
        lines.append(f"{d['transaction_id']}: matching payment of Rs {int(d['amount']):,} at {d['debited_at']}")
        lines += [f"{r['refund_id']}: refund of the matching payment {r['status']}" for r in d["refunds"]]
    return lines


TEMPLATES = {
    "refund": "We have checked your payment and a refund of Rs {amt:,} is being processed. Reference: {tid}.",
    "accept_chargeback": "We accept this chargeback for Rs {amt:,} on {tid}; the amount will be reversed to the cardholder.",
    "contest": "We have reviewed {tid} and our records do not support the claim: {why} We are contesting this dispute.",
    "request_info": "We could not verify this dispute from our records. Please share the correct transaction reference and payment date.",
    "investigate": "This case has been passed to our fraud team for investigation. Reference: {tid}.",
}


def template_draft(decision, tid):
    return TEMPLATES[decision["action"]].format(amt=decision["refund_amount"], tid=tid, why=" ".join(decision["reasons"]))


def draft_contradicts(draft: str, decision: dict) -> str:
    """Catch a draft that promises something the rules did not decide (Day 5 finding)."""
    text = draft.lower().replace(",", "")
    if decision["action"] in ("refund", "accept_chargeback"):
        if "contest" in text:
            return "says we contest while the decision is to pay"
        if str(decision["refund_amount"]) not in text:
            return f"does not state the refund amount Rs {decision['refund_amount']:,}"
    elif re.search(r"\bwill (refund|reverse|credit|return|process a refund)\b", text):
        return f"promises money back while the decision is {decision['action']}"
    return ""


class Engine:
    def __init__(self, classifier, records=None, with_drafts=False):
        self.clf = classifier
        self.rec = records or Records()
        self.with_drafts = with_drafts

    def process(self, d: dict) -> dict:
        masked = mask(d["text"])                                             # FR-02
        reading = self.clf.classify(masked)                                 # FR-03
        ev = self.rec.evidence(d["transaction_id"])                          # FR-04
        decision = decide(reading["category"], ev, d["channel"], int(d["amount_claimed"]))   # FR-05, FR-06
        amount = int(ev["transaction"]["amount"]) if ev.get("found") else int(d["amount_claimed"])
        routed, why = route(reading["category"], reading["confidence"], decision, amount, ev)    # FR-09
        lines = evidence_lines(ev)
        # The customer's own reference may always be quoted, even if no record matches it.
        allowed = sorted(self.rec.record_ids(ev) | {d["transaction_id"]})
        draft, cited, invented, problem = template_draft(decision, d["transaction_id"]), [], [], ""
        usage = [reading.get("usage", {})]
        if self.with_drafts and hasattr(self.clf, "draft"):                  # FR-07
            out = self.clf.draft(masked, decision, lines, allowed)
            draft, cited = out["draft"], out.get("cited_record_ids", [])
            invented = [c for c in cited if c not in allowed]                # made-up evidence check
            usage.append(out.get("usage", {}))
            if invented:
                routed, why = "full_review", why + ["Draft cited a record that does not exist"]
            problem = draft_contradicts(draft, decision)
            if problem:
                routed, why = "full_review", why + [f"Draft disagrees with the decision: {problem}"]
        return {
            "dispute_id": d["dispute_id"], "channel": d["channel"],
            "days_left": days_left(d["channel"], d["raised_on"], AS_OF),     # FR-08
            "masked_text": masked, "ai_category": reading["category"], "ai_confidence": round(reading["confidence"], 2),
            "ai_summary": reading.get("summary", ""), "action": decision["action"],
            "refund_amount": decision["refund_amount"], "flags": decision["flags"], "reasons": decision["reasons"],
            "route": routed, "route_reasons": why, "evidence": lines, "draft": draft,
            "cited_ids": cited, "invented_ids": invented, "draft_problem": problem, "model": self.clf.name,
            "tokens": sum(u.get("total_tokens", 0) for u in usage if isinstance(u, dict)),
        }


def log_results(results: list, run_name: str) -> Path:
    """FR-10: the decision log (AI side; the analyst's columns are filled on Day 6)."""
    LOGS.mkdir(exist_ok=True)
    path = LOGS / f"decisions_{run_name}.csv"
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["dispute_id", "ai_category", "ai_confidence", "ai_action", "route", "route_reasons",
                    "analyst_action", "edited", "reason", "model_version", "tokens", "decided_at"])
        now = datetime.now().isoformat(timespec="seconds")
        for r in results:
            w.writerow([r["dispute_id"], r["ai_category"], r["ai_confidence"], r["action"], r["route"],
                        "; ".join(r["route_reasons"]), "", "", "", r["model"], r["tokens"], now])
    return path


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    from classifiers import GeminiClassifier, KeywordClassifier
    use_ai = "--gemini" in sys.argv
    eng = Engine(GeminiClassifier() if use_ai else KeywordClassifier(), with_drafts="--drafts" in sys.argv)
    ids = [a for a in sys.argv[1:] if a.startswith("D")]
    for d in [x for x in eng.rec.disputes if x["dispute_id"] in ids]:
        print(json.dumps(eng.process(d), indent=2, ensure_ascii=False))
