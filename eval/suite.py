"""Run the 750 synthetic coverage chats and print the nine measures.

    python -m eval.suite [--flaky] [--ai] [--misses] [path.jsonl]

--ai uses the real model (GEMINI_API_KEY), paced for free-tier limits. The result is a coverage and
regression check, not independent accuracy: see eval/make_suite.py and eval/human.py.
"""
from __future__ import annotations

import logging
import os
import sys

from eval.metrics import table
from eval.run_eval import TODAY, run

PATH = os.path.join(os.path.dirname(__file__), "..", "data", "suite_synthetic.jsonl")


def ai_or_exit():
    """The real model, paced and told the harness's day. Exits when there is no key."""
    import app.llm as llm_module
    from eval.ai_lift import Counted
    base = llm_module.make_llm()
    if base is None:
        sys.exit("No AI key found. Set GEMINI_API_KEY, or run without --ai.")
    llm_module._weekday = lambda: TODAY.strftime("%A")
    return Counted(base, pause=float(os.environ.get("AI_PAUSE_SECONDS", "4.5")))


def main() -> None:
    logging.disable(logging.WARNING)
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    rep = run(args[0] if args else PATH, flaky="--flaky" in sys.argv, llm=ai_or_exit() if "--ai" in sys.argv else None)
    m = rep["metrics"]
    print(f"{rep['conversations']} chats · {'rules + AI' if '--ai' in sys.argv else 'rules only'} · {'flaky' if rep['flaky_tms'] else 'normal'} TMS\n")
    print(table(m), "\n\nOutcome by category:", ", ".join(f"{k} {v}" for k, v in m["outcome_by_category"].items()))
    if "--misses" in sys.argv:
        for f in rep["failures"]:
            print(" ", f["id"], f["lang"], "wanted", f["gold"], "|", f["why"])
        for x in m["intent_misses"]:
            print("  intent", x)


if __name__ == "__main__":
    main()
