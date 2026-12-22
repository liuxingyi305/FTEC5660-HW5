# FTEC5660 Homework 5: A Self-Improving Analyst

An equity research desk answers questions about company annual reports in its
own **house style**. For example, it may always answer "the change in revenue"
as a percentage, or "growth over three years" as an average per year. The
house style is **not written down anywhere**. New analysts learn it by being
corrected.

In this homework your LLM analyst learns the house style the same way. You
build a **self-improving loop** (Pattern 16, Learning and Adaptation; Tutorial
11, Part 3):

```
   instructions ──► answer last quarter's questions ──► compare with the desk
        ▲                                                       │
        │ keep the new version only if it scores better         ▼
   new instructions ◄────────── an optimizer LLM reads the mistakes
```

**We grade your loop, not your instructions.** Task 1 runs your `improve()`
on a different desk (also a research desk, with the same kinds of questions)
whose house style is different. Rules you copy by hand from this desk's
answers will not help there: only a loop that really learns will.

## The data

`public_desk/` is the Harbour Equity Research desk:

| File | Questions | What it is for |
| --- | --- | --- |
| `learn.json` | 80 | last quarter's questions **with the desk's answers**: find the mistakes here |
| `check.json` | 100 | more answered questions: test a new version here before you keep it |
| `test.json` | 100 | new questions, used only at the end to print your score |

Each question is about a **real** table and its notes from a company's annual
report (from the TAT-QA dataset, see below). One item looks like this (shortened):

```json
{
  "id": "L000",
  "report": "TABLE\n | 2019 | 2018\nPackaging | 110 | 102\n...\n\nTEXT\n[1] ...",
  "question": "What was the average Packaging over 2018 and 2019?",
  "answer": 106.0
}
```

`answer` is always a number: an amount in the units of the table, or a
percentage written as a number (12.5 means 12.5%). An answer is **correct** if
it is within 0.5% of the desk's number (or within 0.01). So **do not round**:
3.0 for 3.0221 is wrong. Watch for optimizer rules like "round to one decimal".

## Setup

You need **Python 3.10 or newer** (on a Mac, the built-in `python3` may be 3.9:
install a newer Python, e.g. from python.org, and use `python3.12 -m venv .venv`).

```bash
git clone <your fork's url>
cd FTEC5660-HW5
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
echo "DEEPSEEK_API_KEY=your_key_here" > .env
python3 hw5.py --desk public_desk
```

The starter runs as it is, without learning anything. It prints the score of
`INITIAL_INSTRUCTIONS` on `test.json` and writes:

- `best_instructions.txt`: the instructions your loop kept,
- `history.csv`: one row per round of your loop,
- `results.csv`: every test question with your answer and the desk's answer.

A full run with a working loop takes about 5-15 minutes and about US$0.30-0.50
of DeepSeek credit.

## What you write

In `hw5.py`:

| Part | Must you change it? | What it is |
| --- | --- | --- |
| `improve(llm, llm_creative, learn, check, max_rounds)` | **yes** (`### YOUR CODE HERE`) | your self-improving loop; returns `(best_instructions, history)` |
| `INITIAL_INSTRUCTIONS` | optional | where the loop starts (do **not** write this desk's house style here) |
| `answer(llm, instructions, item)` | optional | how the analyst answers one question; e.g. ask for a formula and compute it with `calc()` |

`llm` (temperature 0) answers the questions. `llm_creative` (temperature 0.8)
is for your optimizer, which writes new instructions. Useful helpers, all
provided:

| Helper | What it does |
| --- | --- |
| `score(llm, instructions, items)` | answers every item, returns `(accuracy %, rows)`; each row has `id`, `question`, `report`, `model_answer`, `correct_answer`, `correct` |
| `mistake_text(row)` | one wrong row as text, ready for your optimizer prompt |
| `ask(llm, system, user)` | one model call, returns the reply text |
| `parse_json(text)`, `to_float(x)` | read the model's JSON reply / a number |
| `calc(formula)` | a safe calculator: `calc("(169.8 - 157.5) / 157.5 * 100")` |

Limits (set in `hw5.py`, the same when we grade): at most **5 rounds** and
**1,500 model calls** in `improve()`. After 1,500 calls the model returns empty
replies, so stop before that. One `score()` on `check.json` is 100 calls.

## Data source

The tables and their notes come from TAT-QA (Zhu et al., "TAT-QA: A Question
Answering Benchmark on a Hybrid of Tabular and Textual Content in Finance",
ACL 2021, <https://github.com/NExTplusplus/TAT-QA>), licence CC BY 4.0. The
questions and the desks' answers were written for this course.

## Homework 5 solution

# FTEC5660 Homework 5: A Self-Improving Analyst

An equity research desk answers questions about company annual reports in its **house style**. For example, it may always answer "the change in revenue" as a percentage, or "growth over three years" as an average per year. The house style is **not written down anywhere**. New analysts learn it by being corrected.

In this homework your LLM analyst learns the house style the same way. You build a **self-improving loop** (Pattern 16, Learning and Adaptation; Tutorial 11, Part 3):

```text
   instructions ──► answer last quarter's questions ──► compare with the desk
        ▲                                                     │
        │ keep the new version only if it scores better       ▼
   new instructions ◄──────── an optimizer LLM reads the mistakes
```

**We grade your loop, not your instructions.** Task 1 runs your `improve()` on a different desk (also a research desk, with the same kinds of questions) whose house style is different. Rules you copy by hand from this desk's answers will not help there: only a loop that really learns will.

## The data

`public_desk/` is the Harbour Equity Research desk:

| File | Questions | What it is for |
|---|---:|---|
| `learn.json` | 80 | last quarter's questions **with the desk's answers**: find the mistakes here |
| `check.json` | 100 | more answered questions: test a new version here before you keep it |
| `test.json` | 100 | new questions, used only at the end to print your score |

Each question is about a **real** table and its notes from a company's annual report (from the TAT-QA dataset, see below). One item looks like this (shortened):

```json
{
  "id": "L000",
  "report": "TABLE\n | 2019 | 2018\nPackaging | 110 | 102\n...\n\nTEXT\n[1] ...",
  "question": "What was the average Packaging over 2018 and 2019?",
  "answer": 106.0
}
```

`answer` is always a number: an amount in the units of the table, or a percentage written as a number (12.5 means 12.5%). An answer is **correct** if it is within 0.5% of the desk's number (or within 0.01). So **do not round**: 3.0 for 3.0221 is wrong. Watch for optimizer rules like "round to one decimal".

## Setup

You need **Python 3.10 or newer** (on a Mac, the built-in `python3` may be 3.9: install a newer Python, e.g. from python.org, and use `python3.12 -m venv .venv`).

```bash
git clone <your fork's url>
cd FTEC5660-HW5
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
echo "DEEPSEEK_API_KEY=your_key_here" > .env
python3 hw5.py --desk public_desk
```

The starter runs as it is, without learning anything. It prints the score of `INITIAL_INSTRUCTIONS` on `test.json` and writes:

- `best_instructions.txt`: the instructions your loop kept,
- `history.csv`: one row per round of your loop,
- `results.csv`: every test question with your answer and the desk's answer.

A full run with a working loop takes about 5-15 minutes and about US$0.30-0.50 of DeepSeek credit.

## What you write

In `hw5.py`:

| Part | Must you change it? | What it is |
|---|---|---|
| `improve(llm, llm_creative, learn, check, max_rounds)` | **yes** (`### YOUR CODE HERE`) | your self-improving loop; returns `(best_instructions, history)` |
| `INITIAL_INSTRUCTIONS` | optional | where the loop starts (do **not** write this desk's house style here) |
| `answer(llm, instructions, item)` | optional | how the analyst answers one question; e.g. ask for a formula and compute it with `calc()` |

`llm` (temperature 0) answers the questions. `llm_creative` (temperature 0.8) is for your optimizer, which writes new instructions. Useful helpers, all provided:

| Helper | What it does |
|---|---|
| `score(llm, instructions, items)` | answers every item, returns `(accuracy %, rows)`; each row has `id`, `question`, `report`, `model_answer`, `correct_answer`, `correct` |
| `mistake_text(row)` | one wrong row as text, ready for your optimizer prompt |
| `ask(llm, system, user)` | one model call, returns the reply text |
| `parse_json(text)`, `to_float(x)` | read the model's JSON reply / a number |
| `calc(formula)` | a safe calculator: `calc("(169.8 - 157.5) / 157.5 * 100")` |

Limits (set in `hw5.py`, the same when we grade): at most **5 rounds** and **1,500 model calls** in `improve()`. After 1,500 calls the model returns empty replies, so stop before that. One `score()` on `check.json` is 100 calls.

## Data source

The tables and their notes come from TAT-QA (Zhu et al., "TAT-QA: A Question Answering Benchmark on a Hybrid of Tabular and Textual Content in Finance", ACL 2021, <https://github.com/NExTplusplus/TAT-QA>), licence CC BY 4.0. The questions and the desks' answers were written for this course.

---

# Homework 5 solution

## 1. Improvement Objective and Design

The objective of this implementation is to develop a self-improving financial analyst that can learn desk-specific analytical conventions from examples, rather than relying on manually hardcoded rules for a particular research desk.

The implementation follows four principles:

- **Generalizability:** The improvement process does not hardcode the house style of a particular desk.
- **Evidence-based learning:** Candidate instructions are generated from observed mistakes in the Learn set.
- **Independent validation:** Candidates are evaluated on the Check set before being accepted.
- **Conservative updates:** A candidate is retained only when it improves the Check score by at least 2 percentage points.

The process is also bounded by the assignment's maximum of five rounds and 1,500 model calls in `improve()`.

## 2. Improvement Workflow

The following diagram summarizes the iterative improvement process:

```mermaid
flowchart TD
    A[Load initial instructions] --> B[Evaluate Learn and Check]
    B --> C[Identify representative Learn errors]
    C --> D[Generate candidate instructions]
    D --> E{Candidate valid and useful?}
    E -- No --> H[Retain current instructions or stop]
    E -- Yes --> F[Evaluate candidate on full Check set]
    F --> G{Check improvement at least 2 percentage points?}
    G -- No --> H
    G -- Yes --> I[Accept candidate instructions]
    I --> J[Re-evaluate Learn performance]
    J --> K{More rounds allowed?}
    K -- Yes --> C
    K -- No --> L[Save best instructions and history]
```

At each round, the system examines incorrect Learn answers and uses representative errors to identify recurring patterns. The creative model then proposes supplementary instructions to address those patterns.

Each candidate is checked for validity and evaluated on the full Check set. It is accepted only if the Check score improves by at least 2 percentage points compared with the current instructions. Candidates that are invalid or fail this threshold are rejected.

The process stops when no useful instruction change is available, a candidate cannot be accepted, or the maximum number of rounds is reached.

In the final experiment reported below, one improvement round was accepted.

## 3. Optimization Results

The recorded performance was:

| Stage | Learn Score | Check Score |
|---|---:|---:|
| Initial baseline | 57.50% | 56.00% |
| After Round 1 | 98.75% | 99.00% |
| Improvement | +41.25 pp | +43.00 pp |

The candidate was accepted because its Check score increased from 56.00% to 99.00%, exceeding the required 2-percentage-point improvement threshold.

The final instructions were then evaluated on the independent Test set:

| Test Evaluation | Result |
|---|---:|
| Total questions | 100 |
| Correct answers | 98 |
| Accuracy | 98.00% |

The Test result is reported separately because the Test set is reserved for final evaluation, rather than for selecting candidate instructions.

These results demonstrate substantial improvement on the public Harbour Equity Research desk. However, they do not establish that the same instructions will perform equally well on a different desk with different house-style conventions.

## 4. Analysis of the Learned Instructions

The final instruction set retains general financial calculation principles and adds two supplementary conventions learned during the improvement process.

**Rule 1: Interpreting changes in individual line items**

For questions asking about the change in a single line item between two periods, the learned instruction favors a signed relative percentage change unless the question explicitly requests an absolute amount, currency-unit difference, or magnitude-only answer.

**Rule 2: Interpreting multi-year growth**

For questions referring to growth across more than one annual interval, the learned instruction favors CAGR unless the question explicitly asks for total or cumulative growth.

These conventions appear useful for the evaluated desk, but they require careful interpretation. In particular, they are more specific than the general principles that distinguish absolute changes, relative percentage changes, and annualized growth according to the full question wording.

They should therefore be understood as empirical conventions learned from this desk's examples, not universal financial reporting rules. A different desk may follow different conventions. Evaluation on other desks is necessary to establish whether the improvement process can learn those conventions reliably.

## 5. Analysis of Remaining Test Errors

The final Test accuracy was 98%, with two incorrect answers. Reviewing these cases reveals limitations that the aggregate score alone does not show.

**Error 1: Invalid JSON formatting (T031)**

The question asked for the change in Net cash provided by operating activities from 2018 to 2019.

The model generated the correct calculation and numerical result, but its JSON response contained an extra quotation mark at the end. As a result, the structured-output parser could not process the response, and no valid answer was recorded.

This was primarily a formatting and output-validation failure rather than a financial calculation error.

**Error 2: Percentage scale conversion (T069)**

The question asked how an expense category changed as a share of total integration and transformation costs and special items impacting Adjusted EBITDA.

The model correctly calculated the difference between the two ratios:

`(234 / 299) - (378 / 438)`

However, it returned the decimal ratio difference instead of converting it to the percentage-point scale expected by the answer format. It returned approximately `-0.080405` instead of `-8.0405`.

This illustrates the importance of distinguishing decimal ratios, percentages, and percentage-point differences, even when the underlying calculation is correct.

Together, these cases show that reliable financial analysis requires not only correct calculations, but also robust structured output and consistent interpretation of units.

## 6. Human-AI Collaboration Reflection

The development process combined automated instruction generation with human evaluation.

The AI models helped identify recurring error patterns and propose supplementary instructions. However, human judgment remained necessary to assess whether a proposed rule was sufficiently general, whether it conflicted with existing financial calculation principles, and whether its acceptance criterion was appropriate.

The Check set provided an independent validation mechanism during optimization, while the Test set was reserved for final evaluation. Reviewing the remaining incorrect answers also helped identify weaknesses that were not apparent from the overall accuracy score.

An important lesson is that a higher score does not automatically mean that an instruction set is universally correct. Learned conventions may reflect the preferences of a particular research desk, and overly broad rules may introduce errors in other contexts.

Overall, this project demonstrates a practical approach to self-improving LLM systems: use AI to propose improvements, use independent data to validate them, and retain human oversight to assess reliability and generalizability.
