"""Load the dispute and payment tables, and find the evidence for one dispute.

The engine reads only these tables. labels.csv (the correct answers) is never
loaded here.
"""
import csv
from datetime import datetime
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data"


def _load(name):
    with open(DATA / name, encoding="utf-8") as f:
        return list(csv.DictReader(f))


def delivery_id(d: dict) -> str:
    """Delivery proofs have no ID column; derive one so drafts can cite them."""
    return "DL" + d["transaction_id"].removeprefix("TXN")


class Records:
    def __init__(self):
        self.disputes = _load("disputes.csv")
        self.transactions = {r["transaction_id"]: r for r in _load("transactions.csv")}
        self.merchants = {r["merchant_id"]: r for r in _load("merchants.csv")}
        self.settlements, self.refunds, self.deliveries = {}, {}, {}
        for r in _load("settlements.csv"):
            self.settlements.setdefault(r["transaction_id"], []).append(r)
        for r in _load("refunds.csv"):
            self.refunds.setdefault(r["transaction_id"], []).append(r)
        for r in _load("deliveries.csv"):
            self.deliveries.setdefault(r["transaction_id"], []).append(r)

    def evidence(self, transaction_id: str) -> dict:
        """Every record linked to the transaction, plus possible duplicates."""
        t = self.transactions.get(transaction_id)
        if t is None:
            return {"found": False, "transaction_id": transaction_id}
        merchant = self.merchants.get(t["merchant_id"], {})
        return {
            "found": True,
            "transaction": t,
            "merchant": merchant,
            "settlements": self.settlements.get(transaction_id, []),
            "refunds": self.refunds.get(transaction_id, []),
            "deliveries": self.deliveries.get(transaction_id, []),
            "duplicates": self._duplicates(t),
        }

    def _duplicates(self, t):
        """Other successful payments to the same merchant, same amount, within 10 minutes."""
        when = datetime.fromisoformat(t["debited_at"])
        out = []
        for other in self.transactions.values():
            if other["transaction_id"] == t["transaction_id"]:
                continue
            if (other["merchant_id"] == t["merchant_id"] and other["amount"] == t["amount"]
                    and other["status"] == "success"
                    and abs((datetime.fromisoformat(other["debited_at"]) - when).total_seconds()) <= 600):
                dup = dict(other)
                dup["refunds"] = self.refunds.get(other["transaction_id"], [])
                out.append(dup)
        return out

    def record_ids(self, ev: dict) -> set:
        """IDs a draft may cite (used to catch made-up evidence)."""
        if not ev.get("found"):
            return set()
        ids = {ev["transaction"]["transaction_id"]}
        ids |= {s["settlement_id"] for s in ev["settlements"]}
        ids |= {r["refund_id"] for r in ev["refunds"]}
        ids |= {delivery_id(d) for d in ev["deliveries"]}
        for d in ev["duplicates"]:
            ids.add(d["transaction_id"])
            ids |= {r["refund_id"] for r in d["refunds"]}
        return ids
