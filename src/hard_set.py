"""The hard test set: 40 existing cases with the complaint rewritten by hand.

Records and correct answers are unchanged; only the wording is harder: indirect,
messy, Hinglish, or with misleading keywords (for example a duplicate-charge
complaint that asks for a "refund"). Any drop in score is caused by wording alone.

Run:  python src/hard_set.py   (writes data/hard_disputes.csv and data/hard_labels.csv)
"""
import csv
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data"
BANK = "Issuer dispute. Cardholder narrative: \"{}\""

TEXTS = {
    "D0002": "Sent back the phone I bought from Pixel Mobile Store three weeks ago because the screen kept flickering. They took it and gave me a return slip, and since then nothing. 55k is not a small amount for me, kindly check where it is stuck.",
    "D0004": BANK.format("Saw a 2,500 grocery charge from GreenBasket on my statement this morning. I live alone and was in Pune that whole week; nobody in my family uses this card. Please look into it."),
    "D0010": BANK.format("Bought one box of kaju katli, Rs 450. My bank app shows Kesar Sweets two times on the same evening. One of them should not be there, please refund that one."),
    "D0023": "Hi, one of our users wrote in to say the 32,000 course payment on their UPI was not done by them. Their phone was stolen last week and they only noticed now. Please advise. CodeCamp Online billing",
    "D0024": "medicines order cancelled by medplus itself (out of stock) and they said money would be back in 5-7 days. its way past that. 2100",
    "D0026": BANK.format("Paid 499 for an online Excel course on CodeCamp. The login link they emailed never works and support only sends auto-replies. I have learned nothing because I cannot get in."),
    "D0030": "Was paying 4500 at the GreenBasket billing counter, the machine kept spinning and the cashier said it didn't go through, so I paid again in cash. But my account still shows 4500 less. Pls sort.",
    "D0044": "StreamBox plan is 179 a month, that is what the app showed me. My bank SMS says 199. Small amount but this is not right, why extra 20?",
    "D0048": BANK.format("The groceries delivered were rotten so I sent the whole order back with the delivery boy. GreenBasket confirmed on chat that 4,500 will be credited. Still waiting."),
    "D0049": BANK.format("My annual StreamBox renewal of 999 went through, and then a minute later another 999 hit my card. I only have one account with them."),
    "D0050": "paid codecamp 1999 for the python bootcamp, no course access, no email, no nothing. been 2 weeks. what am I paying for",
    "D0059": "There is a 1250 UPI debit to MedPlus Pharmacy I know nothing about. I have not bought any medicine this month. Someone may have got my PIN, please check.",
    "D0061": BANK.format("Pharmacy bill printed 1,890 after discount. The card machine took 2,100. The pharmacist said it would adjust but it never did."),
    "D0068": BANK.format("Ordered a kurta from Urban Threads for 799. Tracking stopped updating after it left the warehouse and I never got the parcel."),
    "D0069": BANK.format("Tried to renew my FitLife gym membership, 8,999. The payment page threw an error and the gym says they have no payment from me, so my membership is not renewed. But the 8,999 is gone from my card."),
    "D0085": "Hello, forwarding from a student: 'I see CodeCamp twice in my UPI history for 9,999 on the same day, I enrolled only once in the data course.' Can your team check and revert. Thanks, CodeCamp Online finance",
    "D0091": BANK.format("One short ride, 149. My card shows the same 149 to QuickCab two times back to back."),
    "D0100": BANK.format("Cancelled my StreamBox add-on within the trial and they emailed that 149 is being returned. Nothing on my card yet."),
    "D0103": BANK.format("Tried buying earbuds and a charger online from Pixel Mobile Store for 15,999. The page said error and the order never got placed. Amount debited though."),
    "D0105": "I bought the 1999 interview prep pack on CodeCamp but it is not showing in my account at all. Kindly give me what I paid for or my money.",
    "D0106": "Team, a rider says the outstation trip fare of 2,499 got taken from her card twice. She took one trip only. Please check. QuickCab Rides support desk",
    "D0120": BANK.format("A 12,499 booking with Royal Rajasthan Tours appeared on my card. I have never booked any tour with them and my card is with me. Please block and reverse."),
    "D0122": "the cab app estimate showed around 1999 for the airport drop but i was debited 2499. driver didnt take any detour. overcharge",
    "D0129": "Booking a day tour for 4999, UPI app said 'transaction declined by bank' but money left my account. Tour company says no booking. Please return asap.",
    "D0131": "Hi, a customer says their 149 order of samosas was never delivered and is asking for the money back. Our records may differ, please verify. Regards, Kesar Sweets",
    "D0133": "Dear team, a customer returned a laptop worth 55,000 to our store last month and says the refund still hasn't reached them. Requesting status. Pixel Mobile Store accounts",
    "D0135": "Hello, a buyer called us very upset: she says the 24,999 UPI payment for a carpet was not made by her and her bank flagged it. We want to handle this properly. Jaipur Handicrafts",
    "D0142": "returned the jeans (size issue) through urban threads pickup, they marked return complete but my 1299 never came back to my account",
    "D0143": "Hi, our guest paid 7,499 for the heritage walk package and says their UPI shows it debited two times within a minute. Kindly check. Royal Rajasthan Tours",
    "D0149": BANK.format("Card got declined at Sharma Electronics for a 999 extension cord, the shopkeeper asked me to pay cash instead. Later I saw 999 deducted from the card too."),
    "D0150": "Hi, a member says the monthly plan is 799 but she was charged 999 on her card. Please confirm what was billed. FitLife Gym front desk",
    "D0152": "one course, one payment, but upi history has codecamp 1999 two times at almost the same minute. need the second one back",
    "D0156": "Hello, a subscriber reports the plan page showed 449 but UPI debited 499. Could you check the difference. StreamBox Plus support",
    "D0160": "Pustak Ghar cancelled my book order saying the edition is out of print, promised to return 2100. Not received yet.",
    "D0168": "UPI showed 'payment unsuccessful' when buying the codecamp sql course for 1999 but my bank balance reduced. Course not unlocked either.",
    "D0177": BANK.format("Ordered a brass lamp from Jaipur Handicrafts, 1,299. It's been a month, the parcel never showed up and the seller stopped replying."),
    "D0178": "tried paying 299 for a novel at pustak ghar, got 'something went wrong' on upi, shop didnt get it, but my bank shows 299 gone",
    "D0180": BANK.format("The festive sale price for the wall hanging was 3,999 and the invoice says the same, but my card was charged 4,999."),
    "D0181": "Just got an alert for 15,999 to Sharma Electronics. I didn't buy anything, my phone was in my pocket at the office. I think my UPI got compromised. Please help urgently.",
    "D0196": "Hi team, a customer is claiming the cushion set (2,499) never arrived. Please look into it. Rangoli Home Decor",
}


def main():
    with open(DATA / "disputes.csv", encoding="utf-8") as f:
        disputes = {r["dispute_id"]: r for r in csv.DictReader(f)}
    with open(DATA / "labels.csv", encoding="utf-8") as f:
        labels = {r["dispute_id"]: r for r in csv.DictReader(f)}
    with open(DATA / "hard_disputes.csv", "w", newline="", encoding="utf-8") as fd, \
         open(DATA / "hard_labels.csv", "w", newline="", encoding="utf-8") as fl:
        wd, wl = csv.writer(fd), csv.writer(fl)
        wd.writerow(["dispute_id", "transaction_id", "channel", "raised_on", "text", "amount_claimed"])
        wl.writerow(["dispute_id", "category", "action", "route", "refund_amount", "compensation_flag", "case_type"])
        for did, text in TEXTS.items():
            d, L = disputes[did], labels[did]
            hid = "H" + did[1:]
            wd.writerow([hid, d["transaction_id"], d["channel"], d["raised_on"], text, d["amount_claimed"]])
            wl.writerow([hid, L["category"], L["action"], L["route"], L["refund_amount"], L["compensation_flag"], "hard"])
    print(f"wrote {len(TEXTS)} hard cases")


if __name__ == "__main__":
    main()
