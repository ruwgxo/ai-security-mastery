# AI Security Mastery

**90-day learning path from ML fundamentals to production AI security systems**

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Python 3.12+](https://img.shields.io/badge/python-3.12+-blue.svg)](https://www.python.org/downloads/)
[![DOI](https://zenodo.org/badge/1125137519.svg)](https://doi.org/10.5281/zenodo.22131915)

**Version 2.0.0** (2026-12-24) — all 18 chapters and 270 sections are complete. What is not in this version is listed under [Planned](#planned--not-yet-available).

Read online: [ruwgxo.com/book](https://ruwgxo.com/book)

---

## What This Is

A hands-on learning path for security professionals entering AI security. Security-first and implementation-focused.

Not another ML course. This teaches the attack surface, the detection layer, and the production deployment — not just how transformers work.

---

## Quick Start

**Read the book:** [ruwgxo.com/book](https://ruwgxo.com/book) — no setup.

**Get the source:**

```bash
git clone https://github.com/ruwgxo/ai-security-mastery.git
cd ai-security-mastery
```

The book is authored as structured YAML under `book/`. Each chapter has an index (`chapter_NN_index.yaml`) and one file per section (`section_NN_MM_*.yaml`).

### First lab: watch one request through a detection gateway

[Section 14.8](book/section_14_08_observability.yaml) builds the metrics, logs and traces of a detection gateway. Its code needs only the Python standard library (3.12 or later) and runs in about a second. PyYAML is used once, to copy the code out of the book.

Run these from the repository root, in a macOS or Linux shell:

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install pyyaml
```

```bash
python3 - <<'EOF'
import pathlib, yaml
section = yaml.safe_load(open('book/section_14_08_observability.yaml', encoding='utf-8'))
folder = pathlib.Path('labs/14_08')
folder.mkdir(parents=True, exist_ok=True)
for item in section['deliverables']:
    (folder / item['filename']).write_text(item['code'], encoding='utf-8')
    print(folder / item['filename'])
EOF
```

It prints the four files it wrote:

```text
labs/14_08/observability_stack.py
labs/14_08/golden_signals_reference.py
labs/14_08/detection_event_log_schema.py
labs/14_08/request_tracing_config.py
```

```bash
cd labs/14_08
python3 observability_stack.py
```

Expected output:

```text
==============================================================================
OBSERVABILITY STACK: METRICS, TRACING, LOGGING
One request observed across all three pillars from a single cheap update
(detector latencies are simulated; the observation cost below is measured)
==============================================================================

METRICS (aggregate health per detector):
  Injection classifier: {'traffic_calls': 1, 'flag_rate': 0.0, 'error_rate': 0.0, 'avg_latency_ms': 14.2, 'saturation_max_concurrent': 1}
  Jailbreak classifier: {'traffic_calls': 1, 'flag_rate': 1.0, 'error_rate': 0.0, 'avg_latency_ms': 11.8, 'saturation_max_concurrent': 1}
  Output PII scanner: {'traffic_calls': 1, 'flag_rate': 0.0, 'error_rate': 0.0, 'avg_latency_ms': 7.1, 'saturation_max_concurrent': 1}

TRACE (following request 81b42c0ecc07 through the tiers):
  [inline] Injection classifier: start +0.0ms, took 14.2ms
  [inline] Jailbreak classifier: start +0.0ms, took 11.8ms
  [inline] Output PII scanner: start +14.2ms, took 7.1ms

LOGS (structured per-event detail for audit and investigation):
  {"detector": "Injection classifier", "latency_ms": 14.2, "tier": "inline", "trace_id": "81b42c0ecc07", "ts": "20260121T000000Z", "verdict": "clean"}
  {"detector": "Jailbreak classifier", "latency_ms": 11.8, "tier": "inline", "trace_id": "81b42c0ecc07", "ts": "20260121T000000Z", "verdict": "flagged"}
  {"detector": "Output PII scanner", "latency_ms": 7.1, "tier": "inline", "trace_id": "81b42c0ecc07", "ts": "20260121T000000Z", "verdict": "clean"}

SATURATION: peak 2 detector calls in flight at once (the parallel input classifiers)

COST OF OBSERVING: 11.6 microseconds per detection outcome (all three pillars,
measured over 20000 calls on this machine) -- about 0.023% of the 50ms budget
per detector, before the export, which runs off the hot path.

The same request is now visible three ways: metrics for aggregate health,
a trace for its path through the tiers, and logs for per-event audit detail.
```

The request id (`81b42c0ecc07` here) and the measured cost at the end differ on every run; the rest is the same. The detector latencies are simulated. The other three files run the same way and print the metric reference, the log schema and the tracing configuration.

To try another section, change the section file and the folder in the copy step.

### The rest of the code

From the repository root:

```bash
pip install -r requirements.txt
```

[requirements.txt](requirements.txt) holds the packages many sections share. [requirements-extras.txt](requirements-extras.txt) lists the optional ones by section, for example SHAP and LIME for 2.23, PEFT for 4.6 and tiktoken for 4.7.

| Code | What to expect |
|---|---|
| **Standalone** — 413 of the 570 deliverable files (Chapters 5–7 and 9–18) | Each runs on its own. 349 need only the standard library, 64 also need packages from the requirements files. |
| **Depends on other files** — 148 deliverable files | Each imports other files of its chapter. Copy the whole chapter's deliverables into one folder first. |
| **Needs input** — 9 deliverable files | Eight command-line tools in Chapter 11 need arguments or rule files and print their usage without them. `attention_injection_visualiser.py` (6.1) downloads a model from Hugging Face, as does `attack_cluster_builder.py` (12.7) once the optional packages are installed. |
| **Code blocks in the text** — Chapters 1–4 | Many build on earlier blocks in the same section, and some are fragments that show one step. |
| **Sketches and specifications** | The detection-as-code pipeline in 11.2 is a skeleton that needs a `detections/` repository. Chapter 8 describes its tools without code, and "Artifacts" lists in Chapters 4 to 6 describe files for you to build. Thirteen Chapter 17–18 deliverables are written analyses and playbooks. |

Some standalone files use synthetic data or stand-in detectors, and a few use a simulated model when no API key or model download is available. The code demonstrates each technique under the assumptions its section states. It is not production-ready.

---

## Learning Path

### Part 1 — Machine Learning Foundations (Weeks 1–3)
- Chapter 1: Machine Learning Fundamentals
- Chapter 2: Deep Learning Basics
- Chapter 3: Large Language Model Architecture
- Chapter 4: Modern LLM Internals

### Part 2 — AI Security Landscape (Weeks 4–6)
- Chapter 5: AI Threat Landscape
- Chapter 6: Prompt Injection Attacks
- Chapter 7: Jailbreak Techniques
- Chapter 8: Training Data Poisoning
- Chapter 9: Model Extraction and Stealing
- Chapter 10: Adversarial Machine Learning

### Part 3 — Detection Engineering for AI (Weeks 7–9)
- Chapter 11: Detection Framework Design
- Chapter 12: ML-Based Detection Systems
- Chapter 13: Behavioural Analysis and Monitoring
- Chapter 14: Production Deployment

### Part 4 — Practical Implementation (Weeks 10–12)
- Chapter 15: Building Production Detectors
- Chapter 16: SIEM Integration
- Chapter 17: Monitoring and Tuning
- Chapter 18: Real-World Case Studies

The five case studies in Chapter 18 are composites: scenarios built to be representative of real deployments, not reports of actual incidents. Each one says which evidence supports its conclusions.

---

## Planned — not yet available

These are plans. None of them is in version 2.0.0.

- **Agentic AI security**: tool-use injection, agent privilege escalation, MCP
  trust boundaries, beyond what Chapters 5 and 6 cover
- **Running prototype**: a live detection endpoint built from the book's own
  chapters — read the theory, then query the system built from it
- **Readable-format generator**: a proper, reusable YAML-book site generator,
  replacing the interim build script behind the current site (kept outside this
  repository until then; this repo holds book content only)
- **Notebooks**: one per section, also runnable in the browser with JupyterLite
  on the book site — no install, no server, no account
- **Continuous verification**: every embedded code block executed on every commit

Suggestions and corrections are welcome — see [CONTRIBUTING.md](CONTRIBUTING.md).

---

## Tech Stack

Python 3.12+, NumPy, PyTorch, scikit-learn, Transformers, FastAPI, MLflow

---

## Scope

LLM security focus. Computer-vision, reinforcement-learning and federated-learning security are not primary topics; they appear only where they illustrate a threat to ML systems generally (for example, physical adversarial examples in Section 10.8 and federated gradient poisoning in Section 8.14).

---

## Citation

If this book is useful in your research or writing, see [CITATION.cff](CITATION.cff)
for the citation data. The DOI [10.5281/zenodo.22131915](https://doi.org/10.5281/zenodo.22131915)
covers all versions and resolves to the latest one archived on Zenodo.

---

## License

MIT — learn freely, build openly.

---

**Author:** Raghav Dinesh | [github.com/ruwgxo](https://github.com/ruwgxo) | [ruwgxo.com](https://ruwgxo.com) | Working in security since 2012
