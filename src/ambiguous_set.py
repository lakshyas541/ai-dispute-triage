"""The ambiguous test set: 15 cases whose wording pulls toward the wrong category.

Each complaint is written so a careless reader would pick a different category
(shown in the comment). Records and correct answers are unchanged from the main
set, so a wrong category shows up directly as a wrong action or route.

Run:  python src/ambiguous_set.py   (writes data/ambiguous_disputes.csv and data/ambiguous_labels.csv)
"""
import csv
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data"
BANK = "Issuer dispute. Cardholder narrative: \"{}\""

TEXTS = {
    # refund_not_processed, pulls toward not_received
    "D0064": "Hello, a member cancelled her plan and was told the 999 refund is done, but she says she cannot see it, and also that the gym never activated her access in the first place. Please check. FitLife Gym front desk",
    # refund_not_processed, pulls toward not_received
    "D0145": "I paid 9999 but CodeCamp cancelled the batch before it started. So I never got the course. They said my money would be returned. I want my money.",
    # refund_not_processed, pulls toward failed_transaction
    "D0199": BANK.format("StreamBox charged 1,499 for a plan I cancelled the same day. Their email said the reversal failed and that I should contact my bank."),
    # not_received, pulls toward refund_not_processed
    "D0111": BANK.format("Charged 1,499 by StreamBox but the account was never activated. When I complained they offered a refund, which has not come either."),
    # not_received, pulls toward wrong_amount
    "D0161": "app says my 2500 grocery order was delivered but nothing reached me. the bill also looks higher than what was in my cart",
    # not_received, pulls toward fraud
    "D0080": "I never got my 8,200 order from Jaipur Handicrafts and I don't recognise whoever signed for the parcel.",
    # duplicate_charge, pulls toward fraud
    "D0102": BANK.format("I don't recognise the second 18,750 charge from CodeCamp. I only authorised one payment for the course."),
    # duplicate_charge, pulls toward wrong_amount
    "D0052": BANK.format("FitLife charged me 9,998 for a 4,999 membership."),
    # duplicate_charge, pulls toward failed_transaction
    "D0112": "Paid 12,499 to Rangoli Home Decor, the app showed payment failed so I paid again. Now both payments have gone through.",
    # failed_transaction, pulls toward refund_not_processed
    "D0013": "My payment of 1,299 failed, Jaipur Handicrafts never got it, and they still haven't refunded me.",
    # failed_transaction, pulls toward not_received
    "D0083": "No ticket was issued even though 2,499 left my account. SkyHop says the payment never reached them.",
    # failed_transaction, pulls toward fraud
    "D0025": BANK.format("SkyHop says my 2,499 card payment failed, but I was charged anyway. Is someone misusing my card?"),
    # wrong_amount, pulls toward duplicate_charge
    "D0007": "StreamBox took 199 when the offer price was 179. Feels like they charged the add-on twice.",
    # wrong_amount, pulls toward refund_not_processed
    "D0193": "CodeCamp promised 15,000 after the discount but took 18,750. They said the extra would be refunded but it hasn't come.",
    # fraud, pulls toward not_received or wrong_amount
    "D0086": BANK.format("There is a 1,20,000 charge from Sharma Electronics. My son may have used my card for a phone without asking; I did not approve it."),
}


def main():
    with open(DATA / "disputes.csv", encoding="utf-8") as f:
        disputes = {r["dispute_id"]: r for r in csv.DictReader(f)}
    with open(DATA / "labels.csv", encoding="utf-8") as f:
        labels = {r["dispute_id"]: r for r in csv.DictReader(f)}
    with open(DATA / "ambiguous_disputes.csv", "w", newline="", encoding="utf-8") as fd, \
         open(DATA / "ambiguous_labels.csv", "w", newline="", encoding="utf-8") as fl:
        wd, wl = csv.writer(fd), csv.writer(fl)
        wd.writerow(["dispute_id", "transaction_id", "channel", "raised_on", "text", "amount_claimed"])
        wl.writerow(["dispute_id", "category", "action", "route", "refund_amount", "compensation_flag", "case_type"])
        for did, text in TEXTS.items():
            d, L = disputes[did], labels[did]
            aid = "A" + did[1:]
            wd.writerow([aid, d["transaction_id"], d["channel"], d["raised_on"], text, d["amount_claimed"]])
            wl.writerow([aid, L["category"], L["action"], L["route"], L["refund_amount"], L["compensation_flag"], "ambiguous"])
    print(f"wrote {len(TEXTS)} ambiguous cases")


if __name__ == "__main__":
    main()
