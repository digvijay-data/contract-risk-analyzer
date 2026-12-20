# Contract & Agreement Risk Analyzer

**Upload a contract and get a clause-by-clause risk report in seconds, with the reason each clause is risky and wording you can send back to the other side.**

Built for freelancers, consultants and small businesses who get sent contracts they can't afford to have a lawyer read line by line. It reads PDF, DOCX or text, splits the contract into clauses, classifies each one, runs 28 explainable risk rules plus contract-level "missing protection" checks, and produces a 0-100 risk score. An optional Claude layer adds a plain-English summary, extra risks the rules missed, and a negotiation checklist. Without an API key it still works fully offline.

![CI](https://img.shields.io/badge/tests-54%20passing-brightgreen) ![Python](https://img.shields.io/badge/python-3.10%2B-blue) ![License](https://img.shields.io/badge/license-MIT-lightgrey)

![Overview of the Streamlit app analysing a risky freelance contract](docs/images/overview.png)

<details>
<summary>▶️ <b>Watch a 25-second demo</b> (risky contract → clause explorer → negotiation → fair contract → SaaS terms → export → .docx upload)</summary>

![Animated demo of the app](docs/images/demo.gif)

</details>

> ⚠️ This is an automated screening tool, not legal advice. Use it to spot what to ask about, then have a lawyer review contracts that matter.

---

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

## Results on the included contracts

Five synthetic contracts ship in [`data/samples/`](data/samples) (written for this project, covering Indian and international scenarios):

| Sample | Score | Level | Critical | High | Medium | Low |
|---|---:|---|---:|---:|---:|---:|
| Freelance web development (deliberately one-sided) | 99 | Critical | 5 | 8 | 6 | 4 |
| SaaS subscription terms (vendor-friendly) | 81 | Critical | 0 | 3 | 8 | 1 |
| Food-safety consulting agreement (India) | 64 | High | 0 | 3 | 2 | 2 |
| Brand design contract (balanced) | 0 | Low | 0 | 0 | 0 | 0 |
| Mutual NDA (balanced) | 0 | Low | 0 | 0 | 0 | 0 |

The fair contracts score 0 and the one-sided ones score high: the rules check for *mitigating* language too (for example "upon receipt of full payment", "each party shall indemnify", "either party may terminate"), so balanced clauses aren't flagged just for mentioning liability or IP.

A full generated report for the riskiest sample is in [`docs/sample_report.md`](docs/sample_report.md).

### Evaluation

`python scripts/evaluate.py` scores the engine against hand-labelled data:

| Dataset | Clauses | Clause-type accuracy | Risk precision | Risk recall | Risk F1 |
|---|---:|---:|---:|---:|---:|
| Sample contracts (dev set) | 48 | 100% | 100% | 100% | 1.00 |
| Clause benchmark, first run | 40 | 75% | 100% | 79% | 0.88 |
| Clause benchmark, after error analysis | 40 | 95% | 100% | 100% | 1.00 |

The clause benchmark ([`data/labels/clause_benchmark.jsonl`](data/labels/clause_benchmark.jsonl)) is 40 standalone clauses with no headings and different wording from the samples, labelled before the rules were run on them. The **first-run numbers are the honest held-out result**. I then used the misses for error analysis (vocabulary gaps such as "one hundred and twenty days", "Net 45", "reserves the right to amend", "without the Contractor's consent") and fixed them, so the second row is no longer a held-out measurement. Both datasets are small and synthetic; treat these as regression tests, not a claim of production accuracy. Precision stayed at 100% throughout, which was the design goal: a false alarm costs trust faster than a miss.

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

## How it works

```
PDF / DOCX / TXT
      │  parser.py        load + normalise text, split on "1.", "4.2", "Section 5", "Article IV"
      ▼
   Clauses ── classifier.py   weighted legal lexicon → 17 clause types + confidence
      │
      ├── extractors.py        parties, date, amounts (INR/₹/USD/…), payment days, governing law, durations
      ├── rules.py             28 clause rules (triggers + mitigators + dynamic severity)
      │                        + contract-level checks (missing protections, foreign law)
      ▼
   scorer.py                   severity points → 0-100 score (saturating curve) → Low / Moderate / High / Critical
      │
      ├── llm.py (optional)    Claude review with structured output, graceful fallback
      ▼
   report.py / app / cli       Markdown, JSON, Streamlit UI
```

**Design choices**

- **Explainable first.** Every flag traces back to a rule ID, a regex and a quoted sentence. A freelancer can check the reasoning instead of trusting a black box, and the LLM is an add-on rather than the foundation.
- **Mitigators, not just triggers.** "Liability" isn't risky; "liability shall be unlimited" is. Rules are cancelled by protective language in the same clause, which is what keeps the balanced samples at 0.
- **Severity depends on the facts.** Payment windows, non-compete length and auto-renewal notice periods are parsed (including "ninety (90)", "one hundred and twenty", "Net 45") and the severity scales with them.
- **Scoring that saturates.** `score = 100 × (1 − e^(−points/60))` with critical = 24, high = 14, medium = 7, low = 3 points. One critical issue is clearly visible (~33), and a long contract full of minor issues doesn't hit 100.
- **Indian context built in.** INR / lakh amounts, GST, FSSAI, the Arbitration and Conciliation Act 1996, a note on Section 27 of the Indian Contract Act for non-competes, and DPDP Act 2023 for data transfers. The home jurisdiction is a parameter, so it works for anyone.

## Project structure

```
contract_risk/
  parser.py        document loading and clause segmentation
  classifier.py    clause-type classification
  extractors.py    entity and number extraction
  rules.py         risk rules and contract-level checks
  scorer.py        risk score and levels
  llm.py           optional Claude review + offline fallback
  analyzer.py      analyze_text() / analyze_file() entry points
  report.py        Markdown report
  cli.py           command line interface
app/streamlit_app.py
data/samples/      5 synthetic contracts
data/labels/       gold labels for evaluation
scripts/evaluate.py
tests/             54 tests (parser, extractors, rules, analyzer, CLI, app, evaluation)
```

## Development

```bash
pytest -q                     # 54 tests, no network or API key needed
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

- Rules are regex-based and English-only. Unusual drafting, tables and scanned PDFs (no OCR) can be missed.
- Clause splitting relies on numbered sections; unnumbered documents are split by paragraph.
- Rules take the view of the party *receiving* the contract (the freelancer, consultant or customer).
- The evaluation data is small and synthetic.

## Roadmap

- OCR for scanned PDFs
- Side-by-side redline (.docx with tracked changes) export
- A small fine-tuned clause classifier trained on a public dataset such as CUAD, compared against the lexicon baseline
- Hindi contract support

## License

MIT. Sample contracts are synthetic and free to reuse.
