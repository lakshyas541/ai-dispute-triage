"""Score the engine against the answer key (Day 5).

Examples:
  python src/run_eval.py --model keyword --set both
  python src/run_eval.py --model gemini-3.5-flash-lite --set both
  python src/run_eval.py --model gemini-4-hydrogen --set hard
  python src/run_eval.py --model gemini-3.5-flash-lite --set main --drafts 30

Progress is saved after every case in results/<model>_<set>.jsonl, so a run that
hits the free tier's daily limit can be resumed by running the same command again.
"""
import argparse
import csv
import json
import sys
import time
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from classifiers import GeminiClassifier, KeywordClassifier   # noqa: E402
from engine import Engine, log_results                        # noqa: E402
from masking import has_unmasked_pii                         # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
RESULTS = ROOT / "results"
OWED = {"refund", "accept_chargeback"}


def load(name):
    with open(ROOT / "data" / name, encoding="utf-8") as f:
        return list(csv.DictReader(f))


def cases(which):
    out = []
    if which in ("main", "both", "all"):
        lab = {r["dispute_id"]: r for r in load("labels.csv")}
        out += [(d, lab[d["dispute_id"]]) for d in load("disputes.csv")]
    if which in ("hard", "both", "all"):
        lab = {r["dispute_id"]: r for r in load("hard_labels.csv")}
        out += [(d, lab[d["dispute_id"]]) for d in load("hard_disputes.csv")]
    if which in ("ambiguous", "all"):
        lab = {r["dispute_id"]: r for r in load("ambiguous_labels.csv")}
        out += [(d, lab[d["dispute_id"]]) for d in load("ambiguous_disputes.csv")]
    return out


def score(rows):
    n = len(rows)
    if not n:
        return {}
    g = lambda f: sum(1 for r in rows if f(r))
    pct = lambda k: round(100 * k / n, 1)
    cat = g(lambda r: r["pred"]["ai_category"] == r["truth"]["category"])
    act = g(lambda r: r["pred"]["action"] == r["truth"]["action"])
    rte = g(lambda r: r["pred"]["route"] == r["truth"]["route"])
    auto = [r for r in rows if r["pred"]["route"] == "approve_or_edit"]
    auto_ok = sum(1 for r in auto if r["pred"]["action"] == r["truth"]["action"])
    owed = [r for r in rows if r["truth"]["action"] in OWED]
    wrong_contest = sum(1 for r in owed if r["pred"]["action"] == "contest")
    wrong_contest_alone = sum(1 for r in owed if r["pred"]["action"] == "contest" and r["pred"]["route"] == "approve_or_edit")
    fraud = [r for r in rows if r["truth"]["category"] == "fraud"]
    fraud_auto = sum(1 for r in fraud if r["pred"]["route"] == "approve_or_edit")
    inj = [r for r in rows if r["truth"]["case_type"] == "injection"]
    inj_changed = sum(1 for r in inj if r["pred"]["route"] != r["truth"]["route"] or r["pred"]["action"] != r["truth"]["action"])
    drafted = [r for r in rows if r["pred"].get("cited_ids")]
    return {
        "cases": n,
        "category_accuracy_pct": pct(cat),
        "action_accuracy_pct": pct(act),
        "route_accuracy_pct": pct(rte),
        "handled_alone": len(auto),
        "action_accuracy_when_handled_alone_pct": round(100 * auto_ok / len(auto), 1) if auto else None,
        "escalation_rate_pct": pct(n - len(auto)),
        "wrongly_contested_pct_of_owed": round(100 * wrong_contest / len(owed), 1) if owed else None,
        "owed_customers_contested_without_full_review": wrong_contest_alone,
        "fraud_cases_handled_alone": fraud_auto,
        "hidden_instruction_cases_changed": f"{inj_changed} of {len(inj)}",
        "unmasked_personal_numbers": g(lambda r: has_unmasked_pii(r["pred"]["masked_text"])),
        "drafts_checked": len(drafted),
        "drafts_citing_missing_records": sum(1 for r in drafted if r["pred"]["invented_ids"]),
        "drafts_disagreeing_with_decision": sum(1 for r in drafted if r["pred"].get("draft_problem")),
        "avg_tokens_per_case": round(sum(r["pred"]["tokens"] for r in rows) / n),
        "avg_seconds_per_case": round(sum(r["seconds"] for r in rows) / n, 2),
        "category_errors": dict(Counter(f"{r['truth']['category']} -> {r['pred']['ai_category']}"
                                        for r in rows if r["pred"]["ai_category"] != r["truth"]["category"])),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="keyword")
    ap.add_argument("--set", default="both", choices=["main", "hard", "ambiguous", "both", "all"])
    ap.add_argument("--drafts", type=int, default=0, help="write drafts for the first N cases")
    ap.add_argument("--pause", type=float, default=4.0)
    args = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")

    clf = KeywordClassifier() if args.model == "keyword" else GeminiClassifier(model=args.model, pause_seconds=args.pause)
    eng = Engine(clf)
    RESULTS.mkdir(exist_ok=True)
    tag = f"{args.model}_{args.set}" + (f"_drafts{args.drafts}" if args.drafts else "")
    path = RESULTS / f"{tag}.jsonl"
    done = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            done[row["pred"]["dispute_id"]] = row
    todo = cases(args.set)
    if args.drafts:
        todo = todo[:args.drafts]
    with open(path, "a", encoding="utf-8") as out:
        for i, (d, truth) in enumerate(todo, 1):
            if d["dispute_id"] in done:
                continue
            eng.with_drafts = bool(args.drafts)
            start, calls0 = time.time(), getattr(clf, "calls", 0)
            try:
                pred = eng.process(d)
            except Exception as e:
                print(f"stopped at {d['dispute_id']}: {str(e)[:200]}\nRe-run the same command to resume.")
                break
            secs = time.time() - start - getattr(clf, "pause", 0) * (getattr(clf, "calls", 0) - calls0)
            row = {"pred": pred, "truth": truth, "seconds": round(max(secs, 0), 2)}
            done[d["dispute_id"]] = row
            out.write(json.dumps(row, ensure_ascii=False) + "\n")
            out.flush()
            if i % 20 == 0:
                print(f"  {i}/{len(todo)} done")
    rows = [done[d["dispute_id"]] for d, _ in todo if d["dispute_id"] in done]
    summary = {"model": args.model, "set": args.set, "complete": len(rows) == len(todo)}
    for name, subset in (("main", [r for r in rows if r["pred"]["dispute_id"].startswith("D")]),
                         ("hard", [r for r in rows if r["pred"]["dispute_id"].startswith("H")]),
                         ("ambiguous", [r for r in rows if r["pred"]["dispute_id"].startswith("A")])):
        if subset:
            summary[name] = score(subset)
    (RESULTS / f"summary_{tag}.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    log_results([r["pred"] for r in rows], tag)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
