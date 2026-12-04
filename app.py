"""Day 6: the analyst review screen.

The AI reads and drafts; the rules decide; a person approves, edits or overrides.
Every decision is written to logs/review_log.csv (FR-10, US-06).

Run:  streamlit run app.py

By default the screen replays the readings Gemini gave in the Day 5 test runs
through the current rules, so it costs nothing and runs without an API key.
"Re-read with Gemini" sends the open case to the model live (needs GEMINI_API_KEY).
"""
import csv
import json
import sys
from datetime import date, datetime
from pathlib import Path

import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))
from engine import Engine, draft_contradicts, template_draft   # noqa: E402
from rules import FULL_REVIEW_LIMIT, days_left   # noqa: E402

RESULTS, DATA, LOG = ROOT / "results", ROOT / "data", ROOT / "logs" / "review_log.csv"
SETS = {
    "Main set (200 disputes)": ("gemini-3.5-flash-lite_both.jsonl", "D", "disputes.csv", "labels.csv"),
    "Hard wording (40)": ("gemini-3.5-flash-lite_both.jsonl", "H", "hard_disputes.csv", "hard_labels.csv"),
    "Trap cases (15)": ("gemini-3.5-flash-lite_ambiguous.jsonl", "A", "ambiguous_disputes.csv", "ambiguous_labels.csv"),
}
DRAFTS = RESULTS / "gemini-3.5-flash-lite_main_drafts30.jsonl"
ACTIONS = {
    "refund": "Refund the customer",
    "accept_chargeback": "Accept the chargeback",
    "contest": "Contest the dispute",
    "request_info": "Ask for more information",
    "investigate": "Send to fraud team",
}
CATEGORY = {
    "failed_transaction": "Failed transaction", "duplicate_charge": "Duplicate charge",
    "not_received": "Not received", "refund_not_processed": "Refund not processed",
    "wrong_amount": "Wrong amount", "fraud": "Suspected fraud",
}
LOG_COLUMNS = ["dispute_id", "ai_category", "ai_confidence", "ai_action", "ai_refund_amount", "route",
               "route_reasons", "analyst_action", "final_refund_amount", "edited", "reason", "final_draft",
               "reviewer_role", "model_version", "tokens", "decided_at"]


class Replay:
    """Gives back the reading the model made during the Day 5 test run."""
    name = "replay"

    def classify(self, text):
        return {"category": self.category, "confidence": self.confidence, "summary": self.summary}


def read_csv(name):
    with open(DATA / name, encoding="utf-8") as f:
        return list(csv.DictReader(f))


@st.cache_data
def build_queue(set_name):
    """Run every case through the current engine, using the stored AI readings."""
    results_file, prefix, disputes_file, labels_file = SETS[set_name]
    readings = {}
    for line in (RESULTS / results_file).read_text(encoding="utf-8").splitlines():
        p = json.loads(line)["pred"]
        if p["dispute_id"].startswith(prefix):
            readings[p["dispute_id"]] = p
    drafts = {}
    if DRAFTS.exists():
        for line in DRAFTS.read_text(encoding="utf-8").splitlines():
            p = json.loads(line)["pred"]
            drafts[p["dispute_id"]] = p
    labels = {r["dispute_id"]: r for r in read_csv(labels_file)}
    clf = Replay()
    eng = Engine(clf)
    cases = {}
    for d in read_csv(disputes_file):
        old = readings.get(d["dispute_id"])
        if not old:
            continue
        clf.category, clf.confidence, clf.summary = old["ai_category"], old["ai_confidence"], old["ai_summary"]
        pred = eng.process(d)
        pred.update(model=old["model"], tokens=old["tokens"], draft_source="template")
        ai = drafts.get(d["dispute_id"])
        if ai and ai["action"] == pred["action"]:
            pred.update(draft=ai["draft"], cited_ids=ai["cited_ids"], draft_source="Gemini draft")
        pred["amount"] = int(d["amount_claimed"])
        pred["raised_on"], pred["transaction_id"] = d["raised_on"], d["transaction_id"]
        pred["truth"] = labels[d["dispute_id"]]
        cases[d["dispute_id"]] = pred
    return cases


def use_template(draft_key, decision, transaction_id):
    st.session_state[draft_key] = template_draft(decision, transaction_id)


def load_log():
    if not LOG.exists():
        return pd.DataFrame(columns=LOG_COLUMNS)
    return pd.read_csv(LOG, dtype=str).fillna("")


def write_decision(row):
    LOG.parent.mkdir(exist_ok=True)
    new = not LOG.exists()
    with open(LOG, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=LOG_COLUMNS)
        if new:
            w.writeheader()
        w.writerow(row)


def live_reread(case_id, set_name):
    """Send this one case to Gemini (classify and draft), through the same rules."""
    from classifiers import GeminiClassifier
    _, _, disputes_file, _ = SETS[set_name]
    d = next(x for x in read_csv(disputes_file) if x["dispute_id"] == case_id)
    eng = Engine(GeminiClassifier(pause_seconds=0), with_drafts=True)
    pred = eng.process(d)
    pred.update(draft_source="Gemini draft (live)", amount=int(d["amount_claimed"]), raised_on=d["raised_on"],
                transaction_id=d["transaction_id"])
    return pred


# ---------------------------------------------------------------- page
st.set_page_config(page_title="Dispute Review", page_icon="⚖️", layout="wide")

with st.sidebar:
    st.header("Dispute review")
    set_name = st.selectbox("Test set", list(SETS))
    role = st.radio("Signed in as", ["Analyst", "Senior analyst"], horizontal=True,
                    help="Only a senior analyst can close a suspected fraud case (US-03).")
    today = st.date_input("Queue date", date(2026, 10, 16), min_value=date(2026, 9, 25),
                          max_value=date(2026, 11, 20),
                          help="The test complaints are dated 25 Sep to 16 Nov 2026. The queue shows those "
                               "raised by this date, with days left counted from it.")
    route_filter = st.radio("Show", ["All open", "Full review", "Approve or edit"], horizontal=False)
    show_key = st.toggle("Demo: show answer key", value=False,
                         help="Test labels, for demonstrating the prototype. A real queue has none.")
    st.caption("AI readings are replayed from the Day 5 test run of Gemini 3.5 Flash-Lite "
               "and passed through the current rules. All data is synthetic.")

cases = build_queue(set_name)
for cid, live in st.session_state.get("live", {}).items():
    if cid in cases:
        cases[cid] = {**live, "truth": cases[cid]["truth"]}
cases = {cid: {**c, "days_left": days_left(c["channel"], c["raised_on"], today)}
         for cid, c in cases.items() if date.fromisoformat(c["raised_on"]) <= today}
log = load_log()
decided = set(log["dispute_id"])

tab_queue, tab_summary, tab_log = st.tabs(["Queue", "Daily summary", "Decision log"])

# ---------------------------------------------------------------- daily summary (US-08)
with tab_summary:
    mine = log[log["dispute_id"].isin(cases)]
    if mine.empty:
        st.info("No decisions yet for this set.")
    else:
        n = len(mine)
        changed = (mine["analyst_action"] != mine["ai_action"]) | (mine["final_refund_amount"] != mine["ai_refund_amount"])
        agreed = (~changed).sum()
        s1, s2, s3, s4 = st.columns(4)
        s1.metric("Decided", n)
        s2.metric("Agreed with AI", f"{100 * agreed / n:.0f}%")
        s3.metric("Drafts edited", f"{100 * (mine['edited'] == 'True').sum() / n:.0f}%")
        s4.metric("Sent to full review", f"{100 * (mine['route'] == 'full_review').sum() / n:.0f}%")
        tokens = pd.to_numeric(mine["tokens"], errors="coerce").fillna(0)
        st.caption(f"Model tokens used: {int(tokens.sum()):,} ({int(tokens.mean()):,} per case), free tier.")
        if show_key:
            truth = mine["dispute_id"].map(lambda i: cases[i]["truth"]["action"])
            st.metric("Final decisions matching the answer key", f"{100 * (mine['analyst_action'] == truth).sum() / n:.0f}%")
        st.markdown("**Overrides**: where the analyst changed the AI's recommendation")
        over = mine[changed]
        if over.empty:
            st.caption("None.")
        else:
            st.dataframe(over[["dispute_id", "ai_action", "ai_refund_amount", "analyst_action",
                               "final_refund_amount", "reason"]], hide_index=True,
                         width="stretch")

# ---------------------------------------------------------------- audit log (US-06)
with tab_log:
    st.caption("What the AI suggested and what the analyst decided, for every case (FR-10).")
    st.dataframe(log.iloc[::-1], hide_index=True, width="stretch")
    if not log.empty:
        st.download_button("Download log (CSV)", LOG.read_bytes(), "review_log.csv", "text/csv")


# ---------------------------------------------------------------- queue
with tab_queue:
    rows = []
    for cid, c in cases.items():
        if cid in decided:
            continue
        if route_filter == "Full review" and c["route"] != "full_review":
            continue
        if route_filter == "Approve or edit" and c["route"] != "approve_or_edit":
            continue
        rows.append({
            "Case": cid,
            "Days left": c["days_left"],
            "Channel": c["channel"].replace("_", " "),
            "Category (AI)": CATEGORY[c["ai_category"]],
            "Confidence": c["ai_confidence"],
            "Recommended": ACTIONS[c["action"]],
            "Amount (Rs)": c["amount"],
            "Route": "Full review" if c["route"] == "full_review" else "Approve or edit",
        })
    open_count = sum(1 for cid in cases if cid not in decided)
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Open cases", open_count)
    m2.metric("Full review", sum(1 for cid, c in cases.items() if cid not in decided and c["route"] == "full_review"))
    m3.metric("Overdue or due today", sum(1 for cid, c in cases.items() if cid not in decided and c["days_left"] <= 0))
    m4.metric("Decided", len([cid for cid in cases if cid in decided]))

    if not rows:
        st.success("Nothing left in this view.")
        st.stop()
    queue = pd.DataFrame(rows).sort_values(["Days left", "Route"], ascending=[True, False])   # US-04
    picked = st.dataframe(
        queue, hide_index=True, width="stretch", height=280,
        on_select="rerun", selection_mode="single-row",
        column_config={
            "Confidence": st.column_config.ProgressColumn(min_value=0, max_value=1, format="%.2f"),
            "Amount (Rs)": st.column_config.NumberColumn(format="%d"),
        },
    )
    sel = picked.selection.rows
    case_id = queue.iloc[sel[0]]["Case"] if sel else queue.iloc[0]["Case"]
    c = cases[case_id]
    is_fraud = c["ai_category"] == "fraud" or c["action"] == "investigate"

    st.divider()
    head_l, head_r = st.columns([3, 1])
    days = c["days_left"]
    due = "overdue" if days < 0 else "due today" if days == 0 else f"{days} days left"
    head_l.subheader(f"{case_id} · {c['channel'].replace('_', ' ')} · {due}")
    if head_r.button("Re-read with Gemini", help="Send this case to the model live. Needs an API key."):
        try:
            with st.spinner("Asking Gemini..."):
                st.session_state.setdefault("live", {})[case_id] = live_reread(case_id, set_name)
            st.session_state.pop(f"draft_{case_id}", None)     # show the new draft, not the old one
            st.rerun()
        except Exception as e:     # no key, quota, network
            if "GEMINI_API_KEY" in str(e):
                st.info("Live AI calls are switched off in this public demo, so nobody can use up the free quota. "
                        "Everything on screen comes from the model's real readings in the test runs. "
                        "To call Gemini live, run the app locally with your own free key (see the README).")
            else:
                st.error(f"Live call failed: {str(e)[:200]}")

    if c["route"] == "full_review":
        st.error("**Full review.** " + " · ".join(c["route_reasons"]))
    else:
        st.success("**Approve or edit.** Rules found no reason to escalate.")

    left, right = st.columns(2)
    with left:
        st.markdown("**Complaint** (personal numbers masked before the AI saw it)")
        st.info(c["masked_text"])
        st.markdown("**AI reading**")
        st.write(f"{CATEGORY[c['ai_category']]} · confidence {c['ai_confidence']:.2f}")
        if c.get("ai_summary"):
            st.caption(c["ai_summary"])
        st.markdown("**Evidence from records**")
        for line in c["evidence"]:
            st.markdown(f"- {line}")
    with right:
        st.markdown("**Rules decision**")
        amt = f" · Rs {c['refund_amount']:,}" if c["refund_amount"] else ""
        st.write(f"{ACTIONS[c['action']]}{amt}")
        for r in c["reasons"]:
            st.caption(r)
        if "tat_compensation_check" in c["flags"]:
            st.warning("Failed UPI transfer: check T+1 reversal and Rs 100/day compensation (BR-05).")
        if c["amount"] > FULL_REVIEW_LIMIT:
            st.warning(f"Amount above Rs {FULL_REVIEW_LIMIT:,} (BR-02).")
        st.markdown(f"**Draft response** ({c['draft_source']})")
        draft_key = f"draft_{case_id}"
        st.session_state.setdefault(draft_key, c["draft"])
        draft = st.text_area("Draft", height=170, key=draft_key, label_visibility="collapsed")
        if c.get("cited_ids"):
            st.caption("Cites: " + ", ".join(c["cited_ids"]))

    if show_key:
        t = c["truth"]
        ok = t["action"] == c["action"]
        st.caption(f"Answer key: {CATEGORY[t['category']]} → {ACTIONS[t['action']]}"
                   + (f" · Rs {int(t['refund_amount']):,}" if int(t["refund_amount"]) else "")
                   + ("  ✅ rules agree" if ok else "  ❌ rules disagree"))

    # ---- the analyst's decision
    st.markdown("#### Your decision")
    choices = list(ACTIONS)
    if is_fraud and role != "Senior analyst":
        choices = ["investigate", "request_info"]
        st.caption("Suspected fraud: you can send it to the fraud team or ask for information. "
                   "Only a senior analyst can close it (US-03).")
    d1, d2 = st.columns([2, 1])
    action = d1.selectbox("Action", choices, index=choices.index(c["action"]) if c["action"] in choices else 0,
                          format_func=ACTIONS.get, key=f"act_{case_id}")
    refund = d2.number_input("Refund amount (Rs)", min_value=0, step=1,
                             value=int(c["refund_amount"]) if action in ("refund", "accept_chargeback") else 0,
                             disabled=action not in ("refund", "accept_chargeback"), key=f"amt_{case_id}")
    overriding = action != c["action"] or (action in ("refund", "accept_chargeback") and refund != c["refund_amount"])
    edited = draft.strip() != c["draft"].strip()
    needs_reason = overriding or c["route"] == "full_review"
    if overriding and action == "contest" and c["action"] in ("refund", "accept_chargeback"):
        st.warning("The records say this customer is owed. Contesting needs a strong reason (BR-06).")
    reason = st.text_input("Reason" + (" (required)" if needs_reason else " (optional)"), key=f"why_{case_id}",
                           placeholder="What you checked, or why you changed the AI's recommendation")
    final = {"action": action, "refund_amount": refund, "reasons": c["reasons"]}
    clash = draft_contradicts(draft, final)          # the same check the engine runs on AI drafts
    if clash:
        st.error(f"The draft {clash.replace('the decision', 'your decision')}. Edit it, or use standard wording.")
        st.button("Use standard wording for my decision", on_click=use_template,
                  args=(draft_key, final, c["transaction_id"]))
    label = "Override and send" if overriding else ("Approve edited draft" if edited else "Approve")
    if st.button(label, type="primary", disabled=bool(clash) or (needs_reason and not reason.strip())):
        write_decision({
            "dispute_id": case_id, "ai_category": c["ai_category"], "ai_confidence": c["ai_confidence"],
            "ai_action": c["action"], "ai_refund_amount": c["refund_amount"], "route": c["route"],
            "route_reasons": "; ".join(c["route_reasons"]), "analyst_action": action,
            "final_refund_amount": refund, "edited": edited, "reason": reason.strip(), "final_draft": draft.strip(),
            "reviewer_role": role, "model_version": c["model"], "tokens": c["tokens"],
            "decided_at": datetime.now().isoformat(timespec="seconds"),
        })
        st.toast(f"{case_id} decided: {ACTIONS[action]}")
        st.rerun()
