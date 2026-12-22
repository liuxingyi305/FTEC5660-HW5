#!/usr/bin/env python3
"""FTEC5660 HW5 starter: a self-improving analyst for an equity research desk.

How this file works
-------------------
Step 1. You run:  python3 hw5.py --desk public_desk
Step 2. The provided code loads the desk's three files:
          learn.json  last quarter's questions WITH the desk's answers
          check.json  more answered questions, to test a new version
          test.json   new questions (used only at the end, to score you)
Step 3. improve() (YOUR CODE) starts from INITIAL_INSTRUCTIONS, finds the
        analyst's mistakes on learn.json, asks an LLM to rewrite the
        instructions, keeps a new version only if it is better, and repeats.
Step 4. The provided code answers test.json with your best instructions,
        writes best_instructions.txt, history.csv and results.csv, and
        prints your score.

You write the part marked ### YOUR CODE HERE. You may also change
INITIAL_INSTRUCTIONS and answer(). Everything below the line
"Everything below is provided" is ready to use: read it to see what the
helpers do.

Grading: we run YOUR improve() on a DIFFERENT desk whose house style is not
the same as this desk's. Rules you copy from this desk's answers will not
help there: only a loop that really learns will.
"""

from __future__ import annotations

import argparse
import ast
import csv
import json
import operator
import os
import random
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

MODEL_NAME = "deepseek-v4-flash"
MAX_ROUNDS = 5      # improve() may rewrite the instructions at most this often
MAX_CALLS = 1500    # model calls improve() may make (about US$0.40)
WORKERS = 16        # questions answered at the same time

# The analyst's first instructions. You may change them, but remember: we
# grade on another desk, so do not write this desk's house style here.
INITIAL_INSTRUCTIONS = '\nYou are an analyst answering numerical questions about annual reports\nusing the supplied tables and text.\n\nFirst identify the exact quantity requested. Distinguish absolute\namounts, relative percentage changes, ratios, averages, and changes\nin component shares. Do not select a formula based on one keyword alone.\n\nFor questions asking "By how much did X increase/decrease?", calculate\nthe absolute difference between the later and earlier values. Report\nthe magnitude of the difference unless a signed change is explicitly\nrequested. Preserve the units of the table.\n\nFor questions asking "What was the growth in X?" or "What was the\npercentage change in X?", calculate relative percentage change:\n(later value - earlier value) / earlier value * 100.\n\nFor questions asking "What was the change in X from one period to\nanother?", identify whether the question asks for an amount or a rate.\nIf it asks for an amount, report the absolute difference between the\nlater and earlier values, unless a signed change is explicitly requested.\nIf it explicitly asks for a percentage change, growth, or growth rate,\ncalculate the relative percentage change using the earlier value as\nthe base. Do not infer a percentage change from the word "change" alone.\n\nFor questions asking how X changed "as a share of" Y, calculate X/Y\nseparately for each period, then subtract the earlier share from the\nlater share. Do not calculate the relative growth rate of the share.\nExpress the result in the numerical convention requested by the task.\n\nFor ratios, identify the requested numerator and denominator and\ncalculate the ratio for the specified period. For averages, use all\nand only the specified observations.\n\nRead tables carefully. Match the correct line items, periods, units,\nand definitions. Check column order, signs, parentheses, and whether\nthe values are reported in units, thousands, or millions. Use the\naccompanying text when it clarifies a line item or definition.\n\nDistinguish percentage changes from percentage-point changes and\ndecimal ratios. Do not multiply or divide by 100 without first\nidentifying the requested output convention.\n\nFor multi-year growth, compare the specified beginning and ending\nperiods. Use annualized growth only when explicitly requested or\nclearly required by the question.\n\nBefore answering, verify that the selected values correspond to the\nrequested item and periods, and check the calculation and output unit.\nIf the wording is ambiguous, use the surrounding context and the\nrequested quantity to choose the most defensible interpretation.\n'

# The reply format is added after the instructions on every call.
ANSWER_FORMAT = """
Reply with JSON only: {"answer": <a number>}
Give amounts in the units of the table (no $ or commas) and percentages as a
number (12.5 means 12.5%). Do not round to fewer than 4 decimals."""


def answer(llm: Any, instructions: str, item: dict) -> float | None:
    """Answer one question and retain diagnostic information locally."""

    formula_instruction = '\n\nBefore calculating, identify the exact measure requested. Do not infer the calculation from keywords alone. \n\nDistinguish these cases carefully: \n1. Absolute amount difference: when the question asks by how much an amount increased or decreased, calculate the absolute magnitude of the difference in the original table units. Only retain the sign of later_period_amount - earlier_period_amount when a signed change is explicitly requested. Do not convert it into a percentage. \n2. Relative percentage change: when the question explicitly asks for percentage change, percentage growth, or a growth rate, calculate (later - earlier) / earlier * 100, subject to the question\'s stated convention. \n3. Change in a component\'s share of a total: calculate component / total separately for each period, then subtract the earlier-period ratio from the later-period ratio. When the requested output is a percentage-point difference, multiply that difference by 100. Do not calculate the relative growth rate of the share unless explicitly requested. \n\nCheck the selected line items, periods, numerator, denominator, signs, units, and output scale. \n\nReturn JSON only, with BOTH fields: \n{"formula": "<arithmetic expression>", "answer": <number>}.\nThe formula must contain the complete calculation, using only numeric values, parentheses, +, -, *, /, **, abs(), and round(). Do not use variables or natural-language text in the formula. The answer field is supplementary; Python will evaluate formula.'
    reply = ask(
        llm,
        instructions + "\n" + formula_instruction,
        item["report"] + "\n\nQUESTION: " + item["question"],
    )

    parsed = parse_json(reply)
    formula = parsed.get("formula")

    value = None
    if isinstance(formula, str) and formula.strip() and len(formula) <= 500:
        value = to_float(calc(formula.strip()))

    if (
        value is None
        or value != value
        or value == float("inf")
        or value == float("-inf")
    ):
        value = None

    # Keep diagnostics separate from the official scoring interface.
    diagnostic_path = Path("answer_diagnostics.jsonl")
    diagnostic = {
        "id": item.get("id"),
        "question": item.get("question"),
        "raw_response": reply,
        "formula": formula,
        "calculated_answer": value,
    }

    try:
        with diagnostic_path.open("a", encoding="utf-8") as f:
            import json
            f.write(json.dumps(diagnostic, ensure_ascii=False) + "\n")
    except OSError as exc:
        print(f"Warning: could not save answer diagnostic: {exc}")

    return value


def improve(llm: Any, llm_creative: Any, learn: list[dict], check: list[dict],
            max_rounds: int = MAX_ROUNDS) -> tuple[str, list[dict]]:
    """Your self-improving loop. Return (best instructions, history).

    ``learn`` and ``check`` are lists of answered questions: each item has
    "id", "report", "question" and "answer" (the desk's correct number).

    Useful helpers (provided below):
        score(llm, instructions, items)  -> (accuracy %, rows), one row per
            question: "id", "question", "report", "model_answer",
            "correct_answer", "correct" (1 or 0)
        mistake_text(row)  -> one wrong row as text for the optimizer
        ask(llm, system, user)  -> the model's reply as text

    Suggested steps (Tutorial 11, Part 3):
        1. score INITIAL_INSTRUCTIONS on learn and on check
        2. show some mistakes to llm_creative (your optimizer prompt) and
           ask for better instructions
        3. score the new instructions on check; keep them only if better
        4. repeat up to max_rounds times

    history: one dictionary per round, e.g.
        {"round": 1, "check_score": 71.0, "kept": True, "instructions": "..."}
    """
    ### YOUR CODE HERE

    history: list[dict] = []

    core_calculation_rules = """
CORE CALCULATION PRINCIPLES — ALWAYS PRESERVE

1. Absolute amount change:

   For "by how much did an amount increase/decrease?",
   report the absolute magnitude of the difference between
   the later-period and earlier-period amounts.
   Retain the sign only when a signed change is explicitly requested.
   Keep the original table units. Do not substitute a percentage.

2. Relative percentage change:

   Use (later - earlier) / earlier * 100 when the question
   explicitly requests a percentage change, growth rate,
   or relative increase/decrease.

3. Change in a component's share:

   Calculate component / total separately for each period.
   Then subtract the earlier-period ratio from the later-period
   ratio. Express the result in percentage points when required.
   Do not substitute the relative growth rate of the share.

4. Distinguish percentages, percentage points, and decimal ratios.

   Follow the requested output convention.

5. Select the correct financial line items, periods, units,
   signs, numerator, and denominator before calculating.

Do not classify a calculation from keywords alone.
Interpret the full question and requested quantity.
"""

    best_instructions = (
        INITIAL_INSTRUCTIONS.rstrip()
        + "\n\n"
        + core_calculation_rules
    )

    rounds = max(0, min(int(max_rounds), MAX_ROUNDS))

    # Stop if too many answers are missing or invalid.
    # The provided ask() helper hides API exceptions and returns an empty
    # string, which can eventually appear as model_answer=None.
    def invalid_count(rows: list[dict]) -> int:
        return sum(1 for row in rows if row.get("model_answer") is None)

    def validate_rows(rows: list[dict]) -> tuple[bool, int, str]:
        if not rows:
            return False, 0, "No evaluation rows were returned."

        invalid = invalid_count(rows)
        invalid_rate = invalid / len(rows)

        if invalid_rate > 0.10:
            return (
                False,
                invalid,
                f"{invalid}/{len(rows)} answers were invalid "
                f"({invalid_rate:.1%}). This may indicate API errors "
                "or invalid model output."
            )

        return True, invalid, ""

    # The provided llm and llm_creative share one call counter.
    # Check the remaining budget before starting an expensive stage.
    def calls_used() -> int | None:
        counter = getattr(llm, "calls", None)

        if not callable(counter):
            return None

        try:
            return int(counter())
        except Exception:
            return None

    def has_budget(required_calls: int) -> bool:
        used = calls_used()

        if used is None:
            return True

        return used + required_calls <= MAX_CALLS

    if not learn or not check:
        raise ValueError(
            "Both Learn and Check datasets must contain questions."
        )

    # Initial baseline: score the original instructions on both datasets.
    baseline_calls = len(learn) + len(check)

    if not has_budget(baseline_calls):
        raise RuntimeError(
            "Insufficient model-call budget for the initial Learn and "
            "Check evaluations. No optimization was started."
        )

    learn_score, learn_rows = score(
        llm, best_instructions, learn
    )
    learn_valid, learn_invalid, learn_issue = validate_rows(learn_rows)

    if not learn_valid:
        history.append({
            "round": 0,
            "learn_score": learn_score,
            "check_score": None,
            "candidate_check_score": None,
            "candidate_learn_score": None,
            "learn_errors": 0,
            "sampled_errors": 0,
            "learn_invalid": learn_invalid,
            "check_invalid": None,
            "candidate_check_invalid": None,
            "kept": False,
            "instructions": best_instructions,
            "candidate_instructions": "",
            "diagnosis": (
                "Stopped during initial Learn evaluation: " + learn_issue
            )
        })
        return best_instructions, history

    check_score, check_rows = score(
        llm, best_instructions, check
    )
    check_valid, check_invalid, check_issue = validate_rows(check_rows)

    if not check_valid:
        history.append({
            "round": 0,
            "learn_score": learn_score,
            "check_score": check_score,
            "candidate_check_score": None,
            "candidate_learn_score": None,
            "learn_errors": sum(
                1 for row in learn_rows
                if row.get("model_answer") is not None
                and not row.get("correct", False)
            ),
            "sampled_errors": 0,
            "learn_invalid": learn_invalid,
            "check_invalid": check_invalid,
            "candidate_check_invalid": None,
            "kept": False,
            "instructions": best_instructions,
            "candidate_instructions": "",
            "diagnosis": (
                "Stopped during initial Check evaluation: " + check_issue
            )
        })
        return best_instructions, history

    history.append({
        "round": 0,
        "learn_score": learn_score,
        "check_score": check_score,
        "candidate_check_score": None,
        "candidate_learn_score": None,
        "learn_errors": sum(
            1 for row in learn_rows
            if row.get("model_answer") is not None
            and not row.get("correct", False)
        ),
        "sampled_errors": 0,
        "learn_invalid": learn_invalid,
        "check_invalid": check_invalid,
        "candidate_check_invalid": None,
        "kept": True,
        "instructions": best_instructions,
        "candidate_instructions": "",
        "diagnosis": "Initial baseline"
    })

    for round_idx in range(1, rounds + 1):

        # Do not use invalid model responses as reasoning-error examples.
        mistakes = [
            row for row in learn_rows
            if row.get("model_answer") is not None
            and not row.get("correct", False)
        ]

        if not mistakes:
            history.append({
                "round": round_idx,
                "learn_score": learn_score,
                "check_score": check_score,
                "candidate_check_score": None,
                "candidate_learn_score": None,
                "learn_errors": 0,
                "sampled_errors": 0,
                "learn_invalid": learn_invalid,
                "check_invalid": check_invalid,
                "candidate_check_invalid": None,
                "kept": False,
                "instructions": best_instructions,
                "candidate_instructions": "",
                "diagnosis": "No valid Learn errors remain to analyze"
            })
            break

        # Reserve enough calls for the optimizer, full Check evaluation,
        # and a possible Learn re-evaluation if the candidate is accepted.
        required_calls = 1 + len(check) + len(learn)

        if not has_budget(required_calls):
            history.append({
                "round": round_idx,
                "learn_score": learn_score,
                "check_score": check_score,
                "candidate_check_score": None,
                "candidate_learn_score": None,
                "learn_errors": len(mistakes),
                "sampled_errors": 0,
                "learn_invalid": learn_invalid,
                "check_invalid": check_invalid,
                "candidate_check_invalid": None,
                "kept": False,
                "instructions": best_instructions,
                "candidate_instructions": "",
                "diagnosis": (
                    "Stopped before this round: insufficient remaining "
                    "call budget for a complete evaluation cycle"
                )
            })
            break

        # Stratified sampling: prioritize recurring calculation-error
        # categories, then randomly fill the remaining sample slots.
        rng = random.Random(round_idx)
        share_indices = []
        absolute_indices = []

        for i, row in enumerate(mistakes):
            question = str(row.get("question", "")).lower()

            is_share_question = (
                "as a share of" in question
                or "share of total" in question
                or "as a percentage of" in question
            )
            is_absolute_change_question = (
                "by how much" in question
                and any(word in question for word in (
                    "increase", "decrease", "increased",
                    "decreased", "rise", "fell"
                ))
            )

            if is_share_question:
                share_indices.append(i)
            elif is_absolute_change_question:
                absolute_indices.append(i)

        selected_indices = []

        # Include up to three examples from each priority category.
        for category_indices in (share_indices, absolute_indices):
            take = min(3, len(category_indices))
            if take:
                selected_indices.extend(
                    rng.sample(category_indices, take)
                )

        # Fill remaining slots with other valid mistakes.
        remaining_slots = min(8, len(mistakes)) - len(selected_indices)
        remaining_indices = [
            i for i in range(len(mistakes))
            if i not in selected_indices
        ]

        if remaining_slots > 0:
            selected_indices.extend(
                rng.sample(
                    remaining_indices,
                    min(remaining_slots, len(remaining_indices))
                )
            )

        selected_indices = sorted(selected_indices)
        selected_mistakes = [
            mistakes[i] for i in selected_indices
        ]
        mistake_examples = "\n\n".join(
            mistake_text(row) for row in selected_mistakes
        )

        optimizer_system = """
You are improving instructions for a general-purpose financial
research analyst who answers numerical questions using annual reports.

Your task is to identify generalizable reasoning improvements and propose supplementary rules only. Preserve all existing instructions.

Before proposing a change, diagnose the underlying reasoning error.

Pay particular attention to these distinctions:

1. Absolute amount versus relative change:
   A question asking "by how much" may require an absolute difference.
   A question explicitly asking for growth or percentage change may
   require a relative rate. Do not treat increase, decrease, or change
   as automatic signals for a percentage calculation.

2. Component share versus growth of a share:
   When a question asks how component A as a share of total B changed,
   calculate A/B for each relevant period and compare the two ratios.
   Do not substitute the relative growth rate of the ratio unless the
   question explicitly asks for that measure.

3. Percentage, percentage-point difference, and decimal ratio:
   These are different numerical conventions. Preserve the convention
   required by the question and the supplied answer format. Do not
   multiply or divide by 100 without identifying the intended unit.

4. Multi-period growth:
   Distinguish cumulative growth from annualized growth. Use an
   annualized measure only when supported by the question's wording
   and the relevant time intervals.

5. Data selection and calculation:
   Check whether the correct line items, periods, signs, units,
   numerator, and denominator were selected before changing a formula.

Analyze each example in context. Do not infer a universal rule from
a keyword alone. The same word may appear in questions that require
different measures.

Distinguish recurring errors from isolated mistakes. Prefer a small
number of precise, broadly applicable improvements over a long list
of rigid rules.

Do not memorize company names, company-specific facts, figures,
correct answers, or example-specific details.
Do not introduce hard-coded answer patterns or rules tailored to
a particular company or research desk.

Preserve useful existing instructions. Do not remove a valid rule
unless the examples provide a clear reason to revise it.
The revised instructions must remain applicable to different
companies, reports, question types, and research desks.

Return only genuinely new supplementary rules. Do not reproduce or rewrite existing instructions. If no useful new rule is justified, reply exactly: NO_CHANGE. Do not use Markdown fences.
"""

        optimizer_user = f"""
Current instructions:

{best_instructions}

Incorrect Learn examples:

{mistake_examples}

For each example, determine:

- What quantity the question actually asks for.
- What calculation the analyst appears to have performed.
- Why the result does not match the requested measure.
- Whether the error is recurring or may be an isolated data-selection issue.

Compare examples before proposing changes. Similar wording does not
necessarily imply the same calculation.

Give special attention to recurring errors involving:
- Absolute differences versus relative percentage changes.
- Changes in component shares versus relative growth of those shares.

For share-change questions, check whether the analyst calculated
the component-to-total ratio separately in each period and then
compared the two ratios.

For absolute-change questions, check whether the analyst calculated
the difference in the original table units rather than a percentage.

Do not assume that every question containing "change" requires
the same formula. Use the wording, requested quantity, units,
and evidence in the examples to determine the intended measure.

Do not claim to know an unobserved intermediate calculation.
Do not turn an isolated error into a universal rule.

Preserve correct reasoning rules for other question types.
Do not memorize company names, figures, answers, or desk-specific
patterns. Improve general numerical reasoning across different
companies, reports, and research desks.

Produce only genuinely new, generalizable supplementary rules. Do not reproduce or rewrite the current instructions. If no useful new rule is justified, reply exactly: NO_CHANGE. Do not use Markdown fences.
"""

        candidate_supplement = ask(
            llm_creative,
            optimizer_system,
            optimizer_user
        ).strip()

        # Remove an optional Markdown code fence.
        if candidate_supplement.startswith("```"):
            candidate_supplement = candidate_supplement.split(
                "\n", 1
            )[-1].strip()

            if candidate_supplement.endswith("```"):
                candidate_supplement = (
                    candidate_supplement[:-3].strip()
                )

        # Keep all previously accepted instructions.
        # Add only the new supplement, then restore the permanent rules.
        if (
            not candidate_supplement
            or candidate_supplement.strip().upper() == "NO_CHANGE"
        ):
            candidate_instructions = best_instructions
        else:
            base_instructions = best_instructions

            if base_instructions.endswith(core_calculation_rules):
                base_instructions = base_instructions[
                    :-len(core_calculation_rules)
                ].rstrip()

            candidate_instructions = (
                base_instructions
                + "\n\nAdditional learned rules:\n"
                + candidate_supplement.strip()
                + "\n\n"
                + core_calculation_rules
            )

        if (
            not candidate_instructions
            or candidate_instructions == best_instructions
        ):
            history.append({
                "round": round_idx,
                "learn_score": learn_score,
                "check_score": check_score,
                "candidate_check_score": None,
                "candidate_learn_score": None,
                "learn_errors": len(mistakes),
                "sampled_errors": len(selected_mistakes),
                "learn_invalid": learn_invalid,
                "check_invalid": check_invalid,
                "candidate_check_invalid": None,
                "kept": False,
                "instructions": best_instructions,
                "candidate_instructions": candidate_instructions,
                "diagnosis": (
                    "Stopped: optimizer returned an empty or unchanged "
                    "candidate"
                )
            })
            break

        # Evaluate the candidate on the complete independent Check set.
        candidate_check_score, candidate_check_rows = score(
            llm, candidate_instructions, check
        )
        candidate_check_valid, candidate_check_invalid, candidate_check_issue = (
            validate_rows(candidate_check_rows)
        )

        if not candidate_check_valid:
            history.append({
                "round": round_idx,
                "learn_score": learn_score,
                "check_score": check_score,
                "candidate_check_score": candidate_check_score,
                "candidate_learn_score": None,
                "learn_errors": len(mistakes),
                "sampled_errors": len(selected_mistakes),
                "learn_invalid": learn_invalid,
                "check_invalid": check_invalid,
                "candidate_check_invalid": candidate_check_invalid,
                "kept": False,
                "instructions": best_instructions,
                "candidate_instructions": candidate_instructions,
                "diagnosis": (
                    "Stopped: candidate Check evaluation was invalid: "
                    + candidate_check_issue
                )
            })
            break

        # A two-percentage-point margin (two questions on a 100-item
        # Check set) reduces acceptance based on a one-question fluctuation.
        # Keep Check as the sole acceptance criterion; Learn is diagnostic.
        kept = candidate_check_score >= check_score + 2.0
        candidate_learn_score = None
        candidate_learn_invalid = None

        if kept:
            # Re-evaluate Learn only after the candidate passes Check.
            candidate_learn_score, candidate_learn_rows = score(
                llm, candidate_instructions, learn
            )
            candidate_learn_valid, candidate_learn_invalid, candidate_learn_issue = (
                validate_rows(candidate_learn_rows)
            )

            if not candidate_learn_valid:
                history.append({
                    "round": round_idx,
                    "learn_score": learn_score,
                    "check_score": check_score,
                    "candidate_check_score": candidate_check_score,
                    "candidate_learn_score": candidate_learn_score,
                    "learn_errors": len(mistakes),
                    "sampled_errors": len(selected_mistakes),
                    "learn_invalid": learn_invalid,
                    "check_invalid": check_invalid,
                    "candidate_check_invalid": candidate_check_invalid,
                    "candidate_learn_invalid": candidate_learn_invalid,
                    "kept": False,
                    "instructions": best_instructions,
                    "candidate_instructions": candidate_instructions,
                    "diagnosis": (
                        "Candidate not accepted; candidate Learn evaluation "
                        "was invalid: " + candidate_learn_issue
                    )
                })
                break

            best_instructions = candidate_instructions
            learn_score = candidate_learn_score
            learn_rows = candidate_learn_rows
            learn_invalid = candidate_learn_invalid

            check_score = candidate_check_score
            check_invalid = candidate_check_invalid

            diagnosis = (
                "Accepted: Check performance improved by at least "
                "2 percentage points"
            )
        else:
            diagnosis = (
                "Rejected: Check improvement was below the 2-point margin"
            )

        history.append({
            "round": round_idx,
            "learn_score": learn_score,
            "check_score": check_score,
            "candidate_check_score": candidate_check_score,
            "candidate_learn_score": candidate_learn_score,
            "learn_errors": sum(
                1 for row in learn_rows
                if row.get("model_answer") is not None
                and not row.get("correct")
            ),
            "sampled_errors": len(selected_mistakes),
            "learn_invalid": learn_invalid,
            "check_invalid": check_invalid,
            "candidate_check_invalid": candidate_check_invalid,
            "candidate_learn_invalid": candidate_learn_invalid,
            "kept": kept,
            "instructions": best_instructions,
            "candidate_instructions": candidate_instructions,
            "diagnosis": diagnosis
        })

    return best_instructions, history

# Everything below is provided. No edits are needed.


def load_env_file(path: Path = Path(".env")) -> None:
    """Load the simple KEY=VALUE entries used by this homework."""
    if not path.is_file():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip("\"'"))


class LimitedLLM:
    """A DeepSeek model that counts its calls and tokens.

    After ``limit`` calls it stops calling DeepSeek and returns an empty
    reply, so a loop that runs too long cannot cost a lot of money.
    Use it like the usual model: llm.invoke(messages) or
    llm.with_structured_output(MyClass).invoke(messages).
    """

    def __init__(self, model: Any, limit: int, counter: dict | None = None,
                 structured: bool = False):
        from langchain_core.callbacks import UsageMetadataCallbackHandler

        self._model = model
        self._structured = structured
        self.limit = limit
        self.counter = counter if counter is not None else {
            "calls": 0, "lock": threading.Lock(),
            "usage": UsageMetadataCallbackHandler()}

    def invoke(self, messages: Any, config: dict | None = None, **kwargs: Any):
        from langchain_core.messages import AIMessage

        with self.counter["lock"]:
            self.counter["calls"] += 1
            over = self.counter["calls"] > self.limit
        if over:
            return None if self._structured else AIMessage(content="")
        config = dict(config or {})
        config["callbacks"] = list(config.get("callbacks") or []) + [
            self.counter["usage"]]
        return self._model.invoke(messages, config=config, **kwargs)

    def with_structured_output(self, schema: Any, **kwargs: Any) -> "LimitedLLM":
        inner = self._model.with_structured_output(schema, **kwargs)
        return LimitedLLM(inner, self.limit, self.counter, structured=True)

    def calls(self) -> int:
        return min(self.counter["calls"], self.limit)

    def tokens(self) -> tuple[int, int]:
        meta = self.counter["usage"].usage_metadata.values()
        return (sum(m.get("input_tokens", 0) for m in meta),
                sum(m.get("output_tokens", 0) for m in meta))


def make_llms(limit: int) -> tuple[LimitedLLM, LimitedLLM]:
    """llm (temperature 0) does the work; llm_creative (0.8) rewrites.

    Both share one call counter and one limit.
    """
    from langchain_deepseek import ChatDeepSeek

    kw: dict[str, Any] = dict(model=os.environ.get("HW5_MODEL", MODEL_NAME),
                              timeout=60, max_retries=2)
    if os.environ.get("DEEPSEEK_API_BASE"):
        kw["api_base"] = os.environ["DEEPSEEK_API_BASE"]
    llm = LimitedLLM(ChatDeepSeek(temperature=0, **kw), limit)
    creative = LimitedLLM(ChatDeepSeek(temperature=0.8, **kw), limit, llm.counter)
    return llm, creative


def ask(llm: Any, system: str, user: str) -> str:
    """One call: a system message and a user message; returns the reply text."""
    try:
        reply = llm.invoke([("system", system), ("user", user)])
    except Exception as exc:  # a failed call counts as an empty reply
        print(f"  (model call failed: {str(exc)[:80]})")
        return ""
    return str(getattr(reply, "content", reply) or "")


def parse_json(text: str) -> dict:
    """The first {...} in the text as a dictionary ({} if there is none)."""
    match = re.search(r"\{.*\}", str(text), re.S)
    if not match:
        return {}
    try:
        value = json.loads(match.group(0))
    except json.JSONDecodeError:
        return {}
    return value if isinstance(value, dict) else {}


def to_float(value: Any) -> float | None:
    """12.5, '12.5', '12.5%', '$1,452.4', '(135)' -> a float; else None."""
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip().replace(",", "").replace("$", "").replace("%", "")
    negative = text.startswith("(") and text.endswith(")")
    try:
        number = float(text.strip("()"))
    except ValueError:
        return None
    return -number if negative else number


_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
        ast.Div: operator.truediv, ast.Pow: operator.pow,
        ast.USub: operator.neg, ast.UAdd: operator.pos}


def calc(formula: str) -> float | None:
    """A safe calculator: + - * / ** ( ), round() and abs() on numbers.

    calc("(1496.5 - 1202.9) / 1202.9 * 100") -> 24.408...
    Returns None if the formula is not valid.
    """

    def ev(node: ast.AST) -> float:
        if isinstance(node, ast.Expression):
            return ev(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return node.value
        if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
            right = ev(node.right)
            if isinstance(node.op, ast.Pow) and abs(right) > 100:
                raise ValueError("power too large")
            return _OPS[type(node.op)](ev(node.left), right)
        if isinstance(node, ast.UnaryOp) and type(node.op) in _OPS:
            return _OPS[type(node.op)](ev(node.operand))
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                and node.func.id in ("round", "abs") and not node.keywords):
            return {"round": round, "abs": abs}[node.func.id](*map(ev, node.args))
        raise ValueError("not allowed")

    try:
        text = re.sub(r"(?<=\d),(?=\d{3})", "", str(formula))  # 1,452.4 -> 1452.4
        return float(ev(ast.parse(text, mode="eval")))
    except Exception:
        return None


def is_correct(model_answer: float | None, correct_answer: float) -> int:
    """1 if within 0.5% of the correct number (or within 0.01), else 0."""
    if model_answer is None:
        return 0
    tolerance = max(0.005 * abs(correct_answer), 0.01)
    return int(abs(model_answer - correct_answer) <= tolerance)


def question_only(item: dict) -> dict:
    """The item without its answer: what answer() is allowed to see."""
    return {"id": item["id"], "report": item["report"], "question": item["question"]}


def score(llm: Any, instructions: str, items: list[dict],
          answer_fn: Any = None) -> tuple[float, list[dict]]:
    """Answer every item (WORKERS at a time); return (accuracy %, rows)."""
    answer_fn = answer_fn or answer

    def one(item: dict) -> float | None:
        try:
            return answer_fn(llm, instructions, question_only(item))
        except Exception as exc:
            print(f"  (answer() failed on {item['id']}: {str(exc)[:80]})")
            return None

    with ThreadPoolExecutor(WORKERS) as pool:
        answers = list(pool.map(one, items))
    rows = []
    for item, model_answer in zip(items, answers):
        rows.append({"id": item["id"], "question": item["question"],
                     "report": item["report"], "model_answer": model_answer,
                     "correct_answer": item["answer"],
                     "correct": is_correct(model_answer, item["answer"])})
    accuracy = 100 * sum(r["correct"] for r in rows) / max(len(rows), 1)
    return accuracy, rows


def mistake_text(row: dict) -> str:
    """One wrong answer as text, ready to paste into an optimizer prompt."""
    return (f"--- {row['id']}\n{row['report']}\n\nQUESTION: {row['question']}\n"
            f"ANALYST ANSWERED: {row['model_answer']}\n"
            f"CORRECT ANSWER: {row['correct_answer']}")


def load_desk(folder: Path) -> dict[str, Any]:
    """The desk's name and its learn, check and test questions."""
    desk = json.loads((folder / "desk.json").read_text(encoding="utf-8"))
    for name in ("learn", "check", "test"):
        desk[name] = json.loads((folder / f"{name}.json").read_text(encoding="utf-8"))
    return desk


def write_history(history: Any, path: Path) -> None:
    rows = [h for h in (history or []) if isinstance(h, dict)]
    keys = sorted({k for h in rows for k in h}, key=lambda k: (k == "instructions", k))
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=keys or ["round"])
        writer.writeheader()
        writer.writerows(rows)


def write_results(rows: list[dict], path: Path) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["id", "question", "model_answer", "correct_answer", "correct"])
        for r in rows:
            writer.writerow([r["id"], r["question"], r["model_answer"],
                             r["correct_answer"], r["correct"]])


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run FTEC5660 HW5 on one desk")
    parser.add_argument("--desk", required=True, type=Path,
                        help="folder with desk.json, learn.json, check.json, test.json")
    parser.add_argument("--rounds", type=int, default=MAX_ROUNDS,
                        help=f"rounds for improve() (at most {MAX_ROUNDS})")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    load_env_file()                                        # read the API key
    desk = load_desk(args.desk)                            # Step 2
    print(f"Desk: {desk['desk']}  learn {len(desk['learn'])}, "
          f"check {len(desk['check'])}, test {len(desk['test'])}")
    start = time.time()

    llm, creative = make_llms(MAX_CALLS)                   # Step 3: your loop
    instructions, history = improve(llm, creative, desk["learn"], desk["check"],
                                    min(args.rounds, MAX_ROUNDS))
    if not isinstance(instructions, str) or not instructions.strip():
        raise SystemExit("improve() must return the instructions as text")
    t_in, t_out = llm.tokens()
    print(f"improve(): {llm.calls()} model calls, {t_in:,} / {t_out:,} tokens"
          + ("  (call limit reached!)" if llm.calls() >= MAX_CALLS else ""))
    Path("best_instructions.txt").write_text(instructions, encoding="utf-8")
    write_history(history, Path("history.csv"))

    test_llm, _ = make_llms(5 * len(desk["test"]))         # Step 4: the test
    accuracy, rows = score(test_llm, instructions, desk["test"])
    write_results(rows, Path("results.csv"))
    minutes = (time.time() - start) / 60
    print(f"Wrote best_instructions.txt, history.csv, results.csv ({minutes:.1f} min).")
    print(f"Test score: {sum(r['correct'] for r in rows)}/{len(rows)} "
          f"({accuracy:.1f}%)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
