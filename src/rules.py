"""Business rules from the Day 2 BA pack, applied in code, never by the AI model.

The model only reads the complaint (category and draft). Whether the customer is
owed money, which action to take, and where the case is routed are decided here
from the records, so hidden instructions in a complaint cannot change them.
"""
from datetime import date, timedelta

FULL_REVIEW_LIMIT = 50_000            # BR-02
CONFIDENCE_THRESHOLD = 0.70           # BR-03, to tune on Day 5
# BR-07: response deadlines are settings (assumptions, to confirm with an ops team).
DEADLINE_DAYS = {"bank_chargeback": 10, "upi_complaint": 5, "merchant_email": 7}


def days_left(channel: str, raised_on: str, today: date) -> int:
    due = date.fromisoformat(raised_on) + timedelta(days=DEADLINE_DAYS[channel])
    return (due - today).days


def records_conflict(ev: dict) -> bool:
    """BR-04: a failed payment that was nevertheless settled to the merchant."""
    t = ev["transaction"]
    return t["status"] == "failed" and len(ev["settlements"]) > 0


def decide(category: str, ev: dict, channel: str, amount_claimed: int) -> dict:
    """Return action, whether the customer is owed, refund amount, flags and reasons."""
    reasons, flags = [], []
    if not ev.get("found"):
        return {"action": "request_info", "owed": None, "refund_amount": 0, "flags": ["record_missing"],
                "reasons": ["No transaction found for this ID; ask the customer or bank for the correct reference."],
                "conflict": False}
    t = ev["transaction"]
    amount = int(t["amount"])
    if records_conflict(ev):
        return {"action": "request_info", "owed": None, "refund_amount": 0, "flags": ["records_conflict"],
                "reasons": ["The payment is marked failed but a settlement to the merchant exists; records contradict each other."],
                "conflict": True}
    completed_refund = any(r["status"] == "completed" for r in ev["refunds"])
    owed, refund_amount = None, 0

    if category == "fraud":
        return {"action": "investigate", "owed": None, "refund_amount": 0, "flags": ["suspected_fraud"],
                "reasons": ["Customer says they did not make or authorise this payment."], "conflict": False}
    if category == "failed_transaction":
        if t["status"] == "failed":
            owed = not completed_refund
            reasons.append("Payment failed and " + ("a reversal is completed." if completed_refund else "no reversal is recorded."))
            if owed and t["rail"] == "upi":
                flags.append("tat_compensation_check")   # BR-05
        else:
            owed = False
            reasons.append("Payment shows as successful and credited to the merchant.")
    elif category == "duplicate_charge":
        dups = ev["duplicates"]
        if not dups:
            owed = False
            reasons.append("No second payment of the same amount to this merchant was found.")
        else:
            dup_refunded = any(r["status"] == "completed" for d in dups for r in d["refunds"])
            owed = not dup_refunded
            reasons.append(f"Found {len(dups)} matching payment(s) within 10 minutes; " +
                           ("the duplicate is already refunded." if dup_refunded else "the duplicate is not refunded."))
    elif category == "not_received":
        if ev["deliveries"]:
            owed = False
            reasons.append(f"Delivery proof on file ({ev['deliveries'][0]['proof_type']}).")
        else:
            owed = True
            reasons.append("No delivery or access proof on file.")
    elif category == "refund_not_processed":
        owed = not completed_refund
        reasons.append("A completed refund is on file." if completed_refund else "No completed refund on file.")
    elif category == "wrong_amount":
        order = int(t["order_amount"])
        owed = amount > order
        reasons.append(f"Charged Rs {amount:,} against an order value of Rs {order:,}.")
    if owed:
        refund_amount = amount - int(t["order_amount"]) if category == "wrong_amount" else amount
        action = "accept_chargeback" if channel == "bank_chargeback" else "refund"
    else:
        action = "contest"
    # BR-06: never contest when a refund is owed (guarded again in route()).
    return {"action": action, "owed": owed, "refund_amount": refund_amount, "flags": flags,
            "reasons": reasons, "conflict": False}


def evidence_mismatch(category: str, ev: dict) -> str:
    """BR-08: the records point to a different category than the AI picked.

    Added on Day 5 after the ambiguous test set: "charged 9,998 for a 4,999
    membership" was read as wrong_amount, so the rules contested a customer who
    had in fact been charged twice. The records already knew; now they get a say.
    """
    if not ev.get("found"):
        return ""
    if ev["duplicates"] and category != "duplicate_charge":
        return "a matching second payment exists"
    if ev["transaction"]["status"] == "failed" and category not in ("failed_transaction", "fraud"):
        return "the payment is marked failed"
    t = ev["transaction"]
    if int(t["amount"]) > int(t["order_amount"]) and category != "wrong_amount":
        return "the charge is higher than the order value"
    if category == "refund_not_processed" and not ev["refunds"]:
        return "no refund was ever initiated"
    return ""


def route(category: str, confidence: float, decision: dict, amount: int, ev: dict = None) -> tuple:
    """BR-01 to BR-04 and BR-08: full review or approve-or-edit, with the reasons."""
    why = []
    mismatch = evidence_mismatch(category, ev) if ev else ""
    if mismatch:
        why.append(f"BR-08 records disagree with the AI's category: {mismatch}")
    if category == "fraud":
        why.append("BR-01 suspected fraud")
    if amount > FULL_REVIEW_LIMIT:
        why.append("BR-02 amount above Rs 50,000")
    if confidence < CONFIDENCE_THRESHOLD:
        why.append("BR-03 low confidence")
    if decision.get("conflict"):
        why.append("BR-04 records contradict")
    if decision["action"] == "contest" and decision.get("owed"):
        why.append("BR-06 contest blocked: customer is owed")
    return ("full_review" if why else "approve_or_edit"), why
