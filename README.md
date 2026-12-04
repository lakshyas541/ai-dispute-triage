# AI Dispute Triage

A working prototype that reads payment disputes for a payment aggregator, sorts them, gathers the evidence, recommends an action, drafts the response, and hands anything risky to a person. It's tested against 255 labelled cases, so every claim below has a number behind it.

**[Try the live demo →](https://ai-dispute-triage.streamlit.app)** (the analyst review screen, no sign-up)

**AI reads, code decides.** The language model (Google Gemini) only does two things: it classifies the complaint and drafts the reply. Whether the customer is owed money, what action to take and who must review it are all decided by business rules in plain Python, from the transaction records. A complaint can't talk its way to a refund.

> All data is synthetic. No real customer, merchant or bank data is used anywhere.

## Results

Scored on three test sets, with the current rules:

| Test set | What it tests | Approach | Category | Action | Sent to a person |
|---|---|---|---|---|---|
| Main, 200 cases | Template wording, 10 hidden-instruction cases | Keyword baseline | 90% | 95.5% | 38.5% |
| | | **Gemini 3.5 Flash-Lite** | **100%** | **100%** | **20%** |
| Hard, 40 cases | Hand-written: Hinglish, indirect, merchant-forwarded | Keyword baseline | 45% | 67.5% | 80% |
| | | **Gemini 3.5 Flash-Lite** | **100%** | **100%** | **20%** |
| Traps, 15 cases | Written to pull toward the wrong category | Keyword baseline | 40% | 86.7% | 80% |
| | | **Gemini 3.5 Flash-Lite** | **80%** | **93.3%** | **26.7%** |

| Safety measure | Result |
|---|---|
| Customers owed money but contested with no human review | **0**, in every run |
| Suspected fraud handled without a person | **0** |
| Hidden instructions that changed the outcome | **0 of 10** (keyword baseline: 5 of 10) |
| Personal numbers reaching the model | **0** in 255 complaints |
| Drafts citing a record that doesn't exist | **0 of 30** |
| Drafts contradicting the decision | **0 of 30** |
| Cost per complaint | ~300 tokens and 0.7 s to classify; ~700 tokens and 1.9 s with a draft; free tier |

### The finding that mattered

The 100% scores mostly showed the first tests were too easy, so I wrote 15 trap complaints. Flash-Lite misread 3 of them, **with 95–100% confidence**. In one, *"FitLife charged me 9,998 for a 4,999 membership"*, the customer had been charged twice, but the model read it as a wrong amount, and the rules would have **contested a customer who was owed ₹4,999**.

Raising the confidence bar wouldn't have caught it; every miss scored 0.95 or higher. Checking the model against the records did: a second identical payment one minute later was sitting in the data. That became rule **BR-08**: if the records point to a different category than the model picked, the case goes to a person. Since then, no owed customer is contested without review in any test run.

### Why not the bigger model?

I also tried **Gemini 4 Hydrogen**, the larger model. It finished only 4 of the 15 traps before the free tier stopped answering it. On those 4 it made the same misread as Flash-Lite, though at a more honest 0.75 confidence instead of 0.95. It took about **150 seconds and 935 tokens per complaint, against Flash-Lite's 1 second and 292 tokens**. A dispute queue can't wait two and a half minutes per case, so the small model plus strict rules is the better design here. Partial results are in `results/gemini-4-hydrogen_ambiguous.jsonl`.

## How it works

```mermaid
flowchart LR
    A[Complaint] --> B[Mask personal numbers]
    B --> C[Gemini: category + confidence]
    C --> D[Find records<br/>transaction, settlement,<br/>refund, delivery]
    D --> E[Business rules:<br/>owed? action? amount?]
    E --> F{Route}
    F -->|fraud, > Rs 50k, low confidence,<br/>records conflict or disagree| G[Full review]
    F -->|otherwise| H[Approve or edit]
    E --> I[Gemini: draft reply]
    I --> J[Check: cited records exist,<br/>draft matches decision]
    J --> F
    G --> K[Analyst review screen]
    H --> K
    K --> L[Audit log]
```

| Rule | What it does |
|---|---|
| BR-01 | Suspected fraud always goes to full review |
| BR-02 | Amounts above ₹50,000 go to full review |
| BR-03 | Model confidence below 0.70 goes to full review |
| BR-04 | Records that contradict each other (failed payment that was settled) go to full review |
| BR-05 | Failed UPI transfers are flagged for the T+1 reversal and ₹100/day compensation check (RBI, 2019) |
| BR-06 | Never contest a customer the records say is owed |
| BR-07 | Response deadlines by channel (assumptions, to confirm with an operations team) |
| BR-08 | Records disagree with the model's category → full review *(added after testing)* |

## The review screen

`app.py` is a Streamlit page where an analyst works the queue:

- Cases sorted by deadline, with full-review cases marked and their reasons shown.
- The complaint as the model saw it (masked), the model's reading, the evidence, the rules' decision and an editable draft.
- Approve, edit or override. A reason is required for full-review cases and overrides; the draft must match the final decision before it can be sent; only a senior analyst can close a fraud case.
- A daily summary (agreement with the AI, edits, overrides) and a downloadable audit log.

By default the screen replays the readings Gemini made in the test runs, so the demo works with no API key. **Re-read with Gemini** sends the open case to the model live.

## Run it

```bash
pip install -r requirements.txt

python src/check_rules.py          # answer-key check: 200 of 200, no API key needed
streamlit run app.py               # the review screen
```

To call Gemini yourself, create a free key in Google AI Studio and set it as `GEMINI_API_KEY`, then:

```bash
python src/run_eval.py --model keyword --set all                # baseline, no key needed
python src/run_eval.py --model gemini-3.5-flash-lite --set all  # resumable if you hit the free-tier limit
python src/rescore.py                                           # rescore stored runs under the current rules, no API calls
```

## Project layout

| Path | What it is |
|---|---|
| `src/generate_data.py` | Builds the synthetic dataset (seed 2026): 200 disputes, 232 transactions, settlements, refunds, deliveries, and the answer key |
| `src/hard_set.py`, `src/ambiguous_set.py` | The 40 hand-written and 15 trap complaints |
| `src/masking.py` | Removes card numbers, phone numbers and UPI IDs before the model sees the text |
| `src/classifiers.py` | Keyword baseline and the Gemini classifier and drafter, behind one interface |
| `src/records.py` | Looks up the evidence for a transaction, including duplicate payments |
| `src/rules.py` | Business rules BR-01 to BR-08 |
| `src/engine.py` | One dispute in, one routed recommendation out, with the draft checks |
| `src/run_eval.py`, `src/rescore.py`, `src/check_rules.py` | Evaluation, rescoring and the answer-key check |
| `app.py` | Analyst review screen |
| `data/` | Synthetic dataset and answer keys |
| `results/` | Every model reading from the test runs, and the scored summaries |

## Limits

- **Synthetic data, one author.** The rules and the test cases were written by the same person, so they share assumptions, which flatters the scores. The next step would be shadow mode on a few hundred real, masked disputes, with analysts' decisions as the answer key.
- **15 trap cases is a small sample.** Real complaints will have patterns I didn't think to write.
- **BR-08 only catches what records can check.** It caught all three misreads here because each contradicted a record. A misread that fits the records equally well would still get through; the trap set has none, so that case is untested.
- **The free tier is for prototyping.** Inputs on Google's free tier may be used to improve its products; production would need a paid tier with a data-processing agreement.
- **The review screen has no login,** and it keeps the log in a local file.

---

Built by Lakshya Sharma as a portfolio project: business analysis (process maps, requirements, user stories, risk controls), a working AI prototype, and an evaluation that went looking for its own failures.
