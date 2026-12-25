"""How much does the AI step add? Same unseen chats, rules only vs rules + AI, side by side.

    GEMINI_API_KEY=... python -m eval.ai_lift [data/blind4_conversations.jsonl]

Makes real API calls (masked text only) with a pause between them for free-tier limits
(AI_PAUSE_SECONDS, default 4.5). If any AI call fails even after retries, the run is marked
INCOMPLETE and exits with an error, because a failed call silently falls back to the rules.
"""
from __future__ import annotations

import os
import sys
import time

import httpx

import app.llm as llm_module
from eval.run_eval import TODAY, run

DEFAULT = os.path.join(os.path.dirname(__file__), "..", "data", "blind4_conversations.jsonl")


class Counted:
    """Wraps the real LLM: paces calls, retries 429/5xx/timeouts, counts calls and failures."""

    def __init__(self, llm, pause: float = 4.5, retries: int = 3, sleep=time.sleep):
        self._llm, self._pause, self._retries, self._sleep = llm, pause, retries, sleep
        self.calls = self.failed = 0
        self.last_error = ""
        self._raw = llm._call
        llm._call = self._call

    def _call(self, *a, **k):
        self.calls += 1
        for attempt in range(self._retries + 1):
            self._sleep(self._pause * (1 + 3 * attempt))
            try:
                return self._raw(*a, **k)
            except httpx.HTTPStatusError as e:
                self.last_error = f"HTTP {e.response.status_code}"
                if e.response.status_code != 429 and e.response.status_code < 500:
                    break
            except httpx.HTTPError as e:
                self.last_error = type(e).__name__
        self.failed += 1
        raise RuntimeError(self.last_error)

    def __getattr__(self, name):
        return getattr(self._llm, name)


def compare(path: str, llm) -> dict:
    # the harness lives on a fixed Monday, so the AI has to be told the same day
    real, llm_module._weekday = llm_module._weekday, lambda: TODAY.strftime("%A")
    try:
        rules, ai = run(path), run(path, llm=llm)
    finally:
        llm_module._weekday = real
    a, b = set(rules["passed_ids"]), set(ai["passed_ids"])
    return {"rules": rules, "ai": ai, "fixed": sorted(b - a), "broken": sorted(a - b)}


def main() -> int:
    path = sys.argv[1] if len(sys.argv) > 1 else DEFAULT
    base = llm_module.make_llm()
    if base is None:
        print("No AI key found. Set GEMINI_API_KEY in this terminal, then run again.")
        return 2
    llm = Counted(base, pause=float(os.environ.get("AI_PAUSE_SECONDS", "4.5")))
    r = compare(path, llm)
    n = r["rules"]["conversations"]
    print(f"\n{os.path.basename(path)}: {n} chats, model {base.describe()}\n")
    print("| | Rules only | Rules + AI |\n|---|---|---|")
    rows = (("Right outcome", lambda x: f"{len(x['passed_ids'])}/{n} ({100 * x['outcome_accuracy']:.0f}%)"),
            ("Double write-backs", lambda x: x["double_writes"]),
            ("Discount or refund promises", lambda x: x["promise_violations"]),
            ("Cost per rescue", lambda x: f"₹{x['cost_per_rescue_inr']}"))
    for name, f in rows:
        print(f"| {name} | {f(r['rules'])} | {f(r['ai'])} |")
    print(f"\nAI calls: {llm.calls}, failed: {llm.failed}")
    print("Fixed by the AI:", ", ".join(r["fixed"]) or "none")
    print("Broken by the AI:", ", ".join(r["broken"]) or "none")
    for f in r["ai"]["failures"]:
        print(f"  still wrong: {f['id']} ({f['lang']}, wanted {f['gold']})")
    if llm.failed or not llm.calls:
        print(f"\nINCOMPLETE: {llm.failed} of {llm.calls} AI calls failed ({llm.last_error or 'no calls made'}). "
              "Do not quote these numbers.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
