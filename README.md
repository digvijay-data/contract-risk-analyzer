# Contract & Agreement Risk Analyzer

**Upload a contract and get a clause-by-clause risk report in seconds, with the reason each clause is risky and wording you can send back to the other side.**

Built for freelancers, consultants and small businesses who get sent contracts they can't afford to have a lawyer read line by line. It reads PDF (including scans), DOCX or text, splits the contract into clauses, classifies each one, runs 28 explainable risk rules plus "missing protection" checks, and produces a 0-100 risk score. A clause model trained on **408 real commercial contracts** catches wording the rules miss, and the suggested edits export as **Word tracked changes**. An optional Claude layer adds a plain-English summary, extra risks the rules missed, and a negotiation checklist. Without an API key it still works fully offline.

[![Live demo](https://static.streamlit.io/badges/streamlit_badge_black_white.svg)](https://contract-risk-analyzer.streamlit.app)
![Tests](https://img.shields.io/badge/tests-85%20passing-brightgreen) ![Python](https://img.shields.io/badge/python-3.10%2B-blue) ![Streamlit](https://img.shields.io/badge/UI-Streamlit-FF4B4B) ![Claude](https://img.shields.io/badge/LLM-Claude%20(optional)-D97757) ![License](https://img.shields.io/badge/license-MIT-lightgrey)

**[🚀 Live demo](https://contract-risk-analyzer.streamlit.app)** · [Problem](#the-problem) · [Solution](#how-it-solves-it) · [Tech stack](#tech-stack) · [Results](#results--performance) · [Architecture](#architecture) · [Run it](#quick-start) · [Deploy](#deploy-your-own-live-demo)

![Overview of the Streamlit app analysing a risky freelance contract](docs/images/overview.png)

<details>
<summary>▶️ <b>Watch a 25-second demo</b> (risky contract → clause explorer → negotiation → fair contract → SaaS terms → export → .docx upload)</summary>

![Animated demo of the app](docs/images/demo.gif)

</details>

> ⚠️ This is an automated screening tool, not legal advice. Use it to spot what to ask about, then have a lawyer review contracts that matter.

---

## Tested on real contracts

Version 1 was only checked on contracts written for this project. Version 2 is scored on the 102-contract official test split of [CUAD](https://github.com/TheAtticusProject/cuad), a set of 510 real commercial contracts annotated by lawyers. The test contracts were not used for training, thresholds or rule changes.

| On 102 unseen real contracts | v1 (rules only) | v2 |
|---|---:|---:|
| Non-compete clauses found | 2 of 23 | **20 of 23** |
| Exclusivity clauses found | 0 of 33 | **30 of 33** |
| Renewal clauses found | 9 of 26 | **25 of 26** |
| Staff non-solicit clauses found | 1 of 10 | **8 of 10** |
| Governing law read correctly | 20 of 83 | **73 of 83** |
| All 26 terms, contract level | not available | **precision 0.87, recall 0.85, F1 0.86** |

The higher recall has a cost: 8 of the 28 contracts flagged for a non-compete and 5 of the 35 flagged for exclusivity did not have one, so the app shows the sentence and a confidence for you to check. When a term is found in a contract that has it, the highlighted passage is the right one 91% of the time. Weakest terms: customer non-solicit (F1 0.46, only 7 test examples) and volume limits (F1 0.51). Per-term numbers are in [`reports/cuad_metrics.json`](reports/cuad_metrics.json) and [`reports/real_contract_eval.json`](reports/real_contract_eval.json).

### How many flags are real?

The rules used to score 100% precision on the synthetic clauses below. On real contracts they did not: only 1 flag in 3 was genuine, because long real clauses mention "immediately", "assignment" or "sole discretion" for ordinary reasons. Version 3 checks the sentence that matched, not the whole clause, and ignores mutual wording, contents pages and indemnities limited to a party's own fault.

| Every rule flag, checked sentence by sentence | Flags | Genuine | Precision |
|---|---:|---:|---:|
| Version 2, 102 CUAD test contracts | 206 | 69 | 33% |
| Version 3, same contracts, first run | 100 | 59 | 59% |
| **Version 3 after one more round, 102 other contracts not used for the edits** | 98 | 69 | **70%** |

So about 3 flags in 10 still need to be waved away on a long commercial contract. Automatic renewal, jury waivers, penalties and warranty disclaimers are reliable. Broad indemnity, long payment window and subjective acceptance are the weak ones. The stricter rules also miss some genuine risks version 2 caught: 18 of its 69 on the test contracts. A few bugs found in the last round were fixed afterwards and are not in these numbers.

The labels were made with the help of a language model against a fixed definition per rule, not by a lawyer. All 368 sentences are in [`data/labels/real_rule_findings.jsonl`](data/labels/real_rule_findings.jsonl), and `python scripts/evaluate_rules.py` reproduces the table.

**Scanned PDFs** are read with Tesseract OCR. I printed the six sample contracts to slightly rotated, noisy page images: 45 of 46 findings were the same as from the text, at about 2 seconds a page. If Tesseract isn't installed the app says so instead of showing an empty "low risk" report.

| A real 1998 CNET contract | 26 key terms, located and explained |
|---|---|
| ![Real contract analysis](docs/images/real_contract.png) | ![Key terms tab](docs/images/key_terms.png) |

**Send back a redline, not a report.** Each risky sentence is struck out and the safer wording inserted as a real Word tracked change. For a .docx upload the edits go into your original file with its formatting kept.

![Word tracked changes](docs/images/word_redline.png)

---

## The problem

Freelancers, consultants and small businesses sign contracts written by the other side. A lawyer's review costs more than many small projects are worth, so most people skim and sign. The expensive surprises are usually in a handful of standard clauses:

- payment that only happens after the client "accepts" the work, at their sole discretion, 90 days later;
- IP that becomes the client's the moment it's written, including your own reusable code;
- unlimited liability and "any and all claims" indemnities for a ₹2 lakh project;
- non-competes and exclusivity that block your next client;
- termination at will with no payment for work already done.

## How it solves it

1. **Reads the contract** (PDF, DOCX, TXT or pasted text) and splits it into numbered clauses.
2. **Classifies every clause** (payment, IP, liability, termination and 13 other types).
3. **Runs 28 explainable rules** that look for risky wording *and* for protective wording that cancels the risk, then checks for protections that are missing altogether.
4. **Looks for 26 key terms** with a model trained on real contracts (non-compete, exclusivity, audit rights, change of control and more) and gives you a question to ask about each.
5. **Scores the contract 0-100** (Low / Moderate / High / Critical) and shows where the risk sits.
6. **Tells you what to do**: for every issue, the exact sentence, why it matters, what to ask for, and replacement wording you can paste into an email.
7. **Optionally asks Claude** for a plain-English summary, risks the rules missed, and a prioritised negotiation checklist.

The final output is an interactive report (see the screenshots below) plus a downloadable Word redline, Markdown or JSON report.

## Tech stack

| Layer | Tools |
|---|---|
| Language | Python 3.10+ |
| Document parsing | `pypdf` (PDF), Tesseract OCR via `pypdfium2` (scans), `python-docx` (Word, including tables), regex-based clause segmentation |
| NLP | Weighted legal lexicon classifier, regex entity extraction (parties, dates, ₹/$ amounts, durations, governing law), rule engine with mitigators |
| Machine learning | One logistic regression per term over word 1-2 grams (scikit-learn for training, NumPy only at runtime, 2 MB weights) |
| LLM (optional) | Anthropic Claude (`claude-opus-5-5`) with JSON-schema structured output and offline fallback |
| UI | Streamlit, Altair charts |
| Quality | pytest (85 tests incl. a Streamlit app test), ruff, GitHub Actions CI on Python 3.10/3.12/3.13 |
| Delivery | CLI (`python -m contract_risk`), Python API, Streamlit Community Cloud |

## What it catches

| Area | Examples of what gets flagged |
|---|---|
| 💰 Payment | Payment windows over 45 days (90 days = high), payment that depends on "sole discretion" approval, pay-when-paid, unlimited revisions, per-day delay penalties, unilateral price increases, no late-payment interest |
| ⚖️ Liability | Unlimited liability, one-sided liability exclusions, a liability cap of only 1-3 months of fees, "not liable for data loss", one-way "any and all claims" indemnities |
| 🧠 Intellectual property | IP transferring *before* you're paid, assignment of your pre-existing tools and code, moral-rights waivers, portfolio bans |
| 🚫 Restrictions | Non-competes (severity scales with duration: 6 months = medium, 3 years = critical), exclusivity, non-solicitation |
| 🔚 Termination | Termination at will by one side only, no payment for work done on termination, lock-in, unequal notice periods (e.g. 15 vs 60 days), auto-renewal with long opt-out windows |
| 🎛️ Control & law | Terms the other side can change by "posting an update", one-sided assignment, jury/class-action waivers, foreign governing law (your home jurisdiction is configurable; default India) |
| 🔒 Data | Unrestricted cross-border data transfers (with a note on India's DPDP Act, 2023), "as is" warranty disclaimers, perpetual confidentiality |
| 🕳️ Missing | No limitation of liability, no payment terms, no termination clause, no governing law, no dispute resolution |

Every finding comes with:
- the **exact sentence** that triggered it (highlighted in the clause explorer),
- **why it matters** in plain English,
- **what to ask for**, and
- **suggested replacement wording**.

## Results & performance

### Sample data

One real contract (from CUAD) and five synthetic contracts ship in [`data/samples/`](data/samples) (written for this project, covering Indian and international scenarios):

| Sample | Score | Level | Critical | High | Medium | Low |
|---|---:|---|---:|---:|---:|---:|
| Freelance web development (deliberately one-sided) | 99 | Critical | 5 | 8 | 6 | 4 |
| SaaS subscription terms (vendor-friendly) | 81 | Critical | 0 | 3 | 8 | 1 |
| Food-safety consulting agreement (India) | 64 | High | 0 | 3 | 2 | 2 |
| Brand design contract (balanced) | 0 | Low | 0 | 0 | 0 | 0 |
| Mutual NDA (balanced) | 0 | Low | 0 | 0 | 0 | 0 |

The fair contracts score 0 and the one-sided ones score high: the rules check for *mitigating* language too (for example "upon receipt of full payment", "each party shall indemnify", "either party may terminate"), so balanced clauses aren't flagged just for mentioning liability or IP.

A full generated report for the riskiest sample is in [`docs/sample_report.md`](docs/sample_report.md).

**Speed:** about 0.2 seconds per real contract on one CPU core (average over the 102 test contracts). The optional Claude review adds a single API call.

### Evaluation on synthetic clauses

`python scripts/evaluate.py` scores the engine against hand-labelled data:

| Dataset | Clauses | Clause-type accuracy | Risk precision | Risk recall | Risk F1 |
|---|---:|---:|---:|---:|---:|
| Sample contracts (dev set) | 48 | 100% | 100% | 100% | 1.00 |
| Clause benchmark, first run | 40 | 75% | 100% | 79% | 0.88 |
| Clause benchmark, after error analysis | 40 | 95% | 100% | 100% | 1.00 |

The clause benchmark ([`data/labels/clause_benchmark.jsonl`](data/labels/clause_benchmark.jsonl)) is 40 standalone clauses with no headings and different wording from the samples, labelled before the rules were run on them. The **first-run numbers are the honest held-out result**. I then used the misses for error analysis (vocabulary gaps such as "one hundred and twenty days", "Net 45", "reserves the right to amend", "without the Contractor's consent") and fixed them, so the second row is no longer a held-out measurement. Both datasets are small and synthetic; treat these as regression tests, not a claim of production accuracy. Precision here is 100%, but on real contracts it is much lower: see [How many flags are real?](#how-many-flags-are-real)

## Screenshots

| Clause explorer: risky sentences highlighted | Risk breakdown |
|---|---|
| ![Clause explorer](docs/images/clause_explorer.png) | ![Risk breakdown charts](docs/images/risk_breakdown.png) |

| Negotiation checklist with ready-to-send wording | SaaS terms review |
|---|---|
| ![Negotiation tab](docs/images/negotiation.png) | ![SaaS contract findings](docs/images/saas_contract.png) |

| Upload your own .docx / .pdf | A fair contract scores 0 |
|---|---|
| ![Uploading a DOCX consulting agreement](docs/images/upload_docx.png) | ![Balanced design contract with no issues](docs/images/balanced_contract.png) |

| Export: Markdown and JSON reports |  |
|---|---|
| ![Export tab with report preview](docs/images/export.png) |  |

## Quick start

```bash
git clone https://github.com/digvijay-data/contract-risk-analyzer.git
cd contract-risk-analyzer
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt

streamlit run app/streamlit_app.py
```

To read scanned PDFs, also install Tesseract (`apt install tesseract-ocr` or `brew install tesseract`; Streamlit Cloud picks it up from `packages.txt`).

Then pick a sample contract, upload your own PDF/DOCX/TXT, or paste text.

### Command line

```bash
python -m contract_risk analyze data/samples/consulting_agreement_india.txt
python -m contract_risk analyze contract.pdf --format markdown > report.md
python -m contract_risk analyze contract.docx --format json
python -m contract_risk analyze contract.pdf --fail-above 50   # exit code 2 if risky (batch/CI use)
python -m contract_risk analyze contract.pdf --jurisdiction ""  # don't flag foreign governing law
```

```
CONSULTING SERVICES AGREEMENT
Risk score: 64/100 (High)   type: services
Parties: Spice Route Foods Pvt. Ltd., Neha Iyer, Food Safety Consultant
Governing law: India

  [HIGH    ] Non-compete restriction  (Section 6 - Non-Compete)
  [HIGH    ] Broad one-way indemnity  (Section 7 - Indemnity)
  [HIGH    ] No limitation of liability  (Whole contract)
  [MEDIUM  ] Long payment window  (Section 2 - Fees)
  [MEDIUM  ] Unequal termination notice periods  (Section 8 - Termination)
  [LOW     ] Automatic renewal  (Section 3 - Term)
  [LOW     ] No late-payment interest  (Whole contract)
```

### Python API

```python
from contract_risk import analyze_file

report = analyze_file("contract.pdf", home_jurisdiction="India")
print(report.score.score, report.score.level)        # 64 High
for f in report.findings:
    print(f.severity.value, f.title, "->", f.suggested_redline)

report.to_dict()                                      # JSON-ready
from contract_risk.report import to_markdown
to_markdown(report)                                   # shareable report
```

### Optional: AI review with Claude

```bash
pip install anthropic
export ANTHROPIC_API_KEY=sk-ant-...     # or paste the key in the app sidebar
python -m contract_risk analyze contract.pdf --llm
```

Claude receives the contract plus the rule findings and returns (via a JSON schema, so the output is always parseable):
- an executive summary,
- additional risks the rules missed, each with quoted evidence, and
- 3-6 prioritised negotiation points with replacement wording.

It uses `claude-opus-5-5` by default (override with `CONTRACT_RISK_MODEL`) and opts into server-side refusal fallbacks. If the key is missing, invalid, rate-limited or the network is down, the app shows a warning and falls back to the deterministic summary; it never crashes and the rule findings are always shown.

## Architecture

![Architecture: parser → classifier and extractors → rules → scorer → optional Claude review → app, CLI and reports](docs/images/architecture.png)

<details>
<summary>Diagram source (Mermaid, renders on GitHub)</summary>

```mermaid
flowchart LR
    A["📄 Contract<br/>PDF · DOCX · TXT"] --> B["parser.py<br/>load, normalise,<br/>split into clauses"]
    B --> C["classifier.py<br/>17 clause types<br/>+ confidence"]
    B --> D["extractors.py<br/>parties · dates · ₹/$ amounts<br/>payment days · governing law"]
    C --> E["rules.py<br/>28 clause rules<br/>(triggers + mitigators)<br/>+ missing-protection checks"]
    D --> E
    E --> F["scorer.py<br/>0-100 score<br/>Low → Critical"]
    F --> G{"API key?"}
    G -- yes --> H["llm.py<br/>Claude review<br/>(structured JSON)"]
    G -- no --> I["Rule-based<br/>summary"]
    H --> J["📊 Streamlit app · CLI · Python API<br/>Markdown / JSON report"]
    I --> J
```

</details>

### Workflow

1. **Ingest:** `parser.load_text()` extracts text from PDF/DOCX/TXT (OCR for scanned pages) and normalises quotes and whitespace.
2. **Segment:** `parser.split_clauses()` splits on `1.`, `4.2`, `Section 5`, `Article IV`, and separates headings from body text.
3. **Classify:** `classifier.classify_clause()` scores each clause against heading terms (×3) and body phrases (×1).
4. **Extract:** `extractors.extract_entities()` pulls parties, effective date, amounts, payment window and governing law.
5. **Detect:** `rules.evaluate_clause()` fires rules whose trigger matches, when the sentence is on topic and no mitigator applies; severity can depend on parsed numbers (e.g. 60 vs 90 days). `rules.contract_rules()` adds whole-contract checks.
6. **Score:** `scorer.score_findings()` turns severity points into a 0-100 score.
7. **Review (optional):** `llm.llm_review()` sends the contract and findings to Claude; any failure falls back to the rule summary.
8. **Present:** Streamlit UI, CLI or `report.to_markdown()` / `AnalysisReport.to_dict()`.

**Training the clause model**

```bash
git clone --depth 1 https://github.com/TheAtticusProject/cuad ../cuad
pip install -r requirements-train.txt                              # Python 3.12+
python scripts/train_clause_model.py --cuad ../cuad/data.zip       # about 3 minutes on 4 cores
python scripts/evaluate_real.py --cuad ../cuad/data.zip
```

Contracts are cut into about 89,500 training passages with the same segmenter the app uses. Regularisation and the threshold for each term come from 5-fold cross-validation grouped by contract. Weights are saved as a plain `.npz`, so there is no pickle to trust or to break between versions.

**Design choices**

- **Rules first, model second.** Rules decide severity. The model only adds a medium finding for a non-compete or exclusivity clause when no rule saw one; its other terms are listed with a question and don't change the score.

- **Explainable first.** Every flag traces back to a rule ID, a regex and a quoted sentence. A freelancer can check the reasoning instead of trusting a black box, and the LLM is an add-on rather than the foundation.
- **Mitigators, not just triggers.** "Liability" isn't risky; "liability shall be unlimited" is. Rules are cancelled by protective language in the same clause, which is what keeps the balanced samples at 0.
- **Severity depends on the facts.** Payment windows, non-compete length and auto-renewal notice periods are parsed (including "ninety (90)", "one hundred and twenty", "Net 45") and the severity scales with them.
- **Scoring that saturates.** `score = 100 × (1 − e^(−points/60))` with critical = 24, high = 14, medium = 7, low = 3 points. One critical issue is clearly visible (~33), and a long contract full of minor issues doesn't hit 100.
- **Indian context built in.** INR / lakh amounts, GST, FSSAI, the Arbitration and Conciliation Act 1996, a note on Section 27 of the Indian Contract Act for non-competes, and DPDP Act 2023 for data transfers. The home jurisdiction is a parameter, so it works for anyone.

## Deploy your own live demo

The app is ready for [Streamlit Community Cloud](https://streamlit.io/cloud) (free):

1. Fork or push this repo to your GitHub account.
2. Go to [share.streamlit.io](https://share.streamlit.io) → **Create app** → pick the repo, branch `main`, main file `app/streamlit_app.py`.
3. Under **Advanced settings**, choose Python 3.12 and set the app URL to `contract-risk-analyzer`.
4. Optional: add `ANTHROPIC_API_KEY = "sk-ant-..."` under **Secrets** to turn on the Claude review for visitors.
5. Deploy. Dependencies install from `requirements.txt`; the app works without the API key.

## Project structure

```
contract_risk/
  parser.py        document loading and clause segmentation
  classifier.py    clause-type classification
  extractors.py    entity and number extraction
  rules.py         risk rules and contract-level checks
  clause_model.py  trained detector for 26 terms (NumPy inference)
  redline.py       Word export with tracked changes
  cuad.py          CUAD loader for training and evaluation
  scorer.py        risk score and levels
  llm.py           optional Claude review + offline fallback
  analyzer.py      analyze_text() / analyze_file() entry points
  report.py        Markdown report
  cli.py           command line interface
app/streamlit_app.py
data/samples/      5 synthetic contracts + 1 real one
data/labels/       gold labels for evaluation
scripts/           train_clause_model.py, evaluate_real.py, evaluate_rules.py, evaluate.py, screenshots.py
reports/           metrics on real contracts
tests/             85 tests (parser, extractors, rules, analyzer, CLI, app, evaluation)
```

## Development

```bash
pytest -q                     # 85 tests, no network or API key needed
ruff check .
python scripts/evaluate.py    # metrics + list of every miss
```

**Adding a rule** is a few lines in `contract_risk/rules.py`:

```python
Rule(
    "PAY_IN_CRYPTO", "Payment in cryptocurrency", "financial", Severity.MEDIUM,
    (r"paid in (?:crypto|bitcoin|usdt)",),
    "Crypto payments are volatile and hard to recover.",
    "Ask for payment in INR or USD by bank transfer.",
    "All fees are payable in INR by bank transfer.",
),
```

Add a labelled example to `data/labels/clause_benchmark.jsonl` and a test, and the evaluation script will tell you whether it causes false positives elsewhere.

## Limitations

- Rules are regex-based and English-only. Unusual drafting and poor scans can be missed, and about 3 in 10 flags on long commercial contracts are false alarms.
- Clause splitting relies on numbered sections; unnumbered documents are split by paragraph.
- Rules take the view of the party *receiving* the contract (the freelancer, consultant or customer).
- The clause model learned from US-style commercial contracts filed with the SEC. Indian freelance agreements are written differently, so expect lower accuracy there.
- The redline replaces the first risky sentence per rule and clause. Read the whole clause before sending it.

## Roadmap

- Compare with a fine-tuned transformer on the same CUAD split
- Hindi contract support

## License

MIT for the code and synthetic samples. The clause model is trained on, and `real_cnet_promotion_1998.txt` is taken from, CUAD v1 by The Atticus Project ([CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)): Hendrycks et al., *CUAD: An Expert-Annotated NLP Dataset for Legal Contract Review*, NeurIPS 2021.
