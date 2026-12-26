"""The human-written test set: collect, seal, run once. Rules in data/human/README.md.

    python -m eval.human seal data/human/responses.csv
    python -m eval.human run [--ai] [--flaky]

The point is that the tool, not a person, decides whether a score may be called independent.
"""
from __future__ import annotations

import csv
import hashlib
import json
import logging
import os
import sys
from datetime import datetime, timezone

from app.pii import EMAIL, PHONE
from app.templates import LANGS
from eval.metrics import table
from eval.run_eval import run

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
DIR = os.path.join(ROOT, "data", "human")
CODE = ("app/agent.py", "app/nlu.py", "app/llm.py", "app/templates.py", "app/explain.py", "config/brands.json")


def code_hash() -> str:
    """Everything that decides what the agent understands and does."""
    h = hashlib.sha256()
    for f in CODE:
        h.update(open(os.path.join(ROOT, f), "rb").read())
    return h.hexdigest()


def file_hash(path: str) -> str:
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


def read_cards(folder: str) -> dict:
    return {r["card"]: r for r in csv.DictReader(open(os.path.join(folder, "cards.csv"), encoding="utf-8"))}


def chat(i: int, row: dict, card: dict) -> dict:
    gold = {"action": card["action"]}
    if card["action"] == "reattempt":
        gold.update(day_offset=int(card["day_offset"]), slot=card["slot"])
    turns = [row["message"].strip()]
    if card["action"] in ("reattempt", "prepaid", "rto"):
        turns.append((row.get("yes_reply") or "").strip() or "yes")
    return {"conversation_id": f"HUM{i:04d}", "category": card["action"], "reason_code": card["reason_code"], "city": "Delhi",
            "brand": "Snitch", "language": row["language"].strip().lower(), "customer_turns": turns, "gold": gold,
            "intent": card["intent"], "writer": row["writer"].strip()}


def seal(path: str, folder: str = DIR) -> dict:
    target = os.path.join(folder, "human_test.jsonl")
    if os.path.exists(os.path.join(folder, "SEAL.json")):
        raise SystemExit("Already sealed. A sealed set is never edited: collect a new one in a new folder.")
    cards, rows, problems, seen = read_cards(folder), [], [], set()
    for n, r in enumerate(csv.DictReader(open(path, encoding="utf-8-sig")), 2):
        text = (r.get("message") or "").strip()
        bad = ("no message" if not text else "no writer" if not (r.get("writer") or "").strip()
               else "unknown card" if (r.get("card") or "").strip() not in cards
               else "unknown language" if (r.get("language") or "").strip().lower() not in LANGS
               else "holds a phone number or email" if PHONE.search(text) or EMAIL.search(text)
               else "same message for the same card twice" if (r["card"].strip(), text.lower()) in seen else "")
        if bad:
            problems.append(f"line {n}: {bad}")
            continue
        seen.add((r["card"].strip(), text.lower()))
        rows.append(chat(len(rows) + 1, r, cards[r["card"].strip()]))
    if problems or not rows:
        raise SystemExit("Not sealed.\n" + "\n".join(problems or ["the file has no chats"]))
    with open(target, "w", encoding="utf-8") as f:
        f.writelines(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)
    info = {"sealed_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "chats": len(rows),
            "writers": len({r["writer"] for r in rows}), "sha256": file_hash(target), "code_sha256": code_hash()}
    json.dump(info, open(os.path.join(folder, "SEAL.json"), "w"), indent=2)
    return info


def verdict(info: dict, runs: list[dict], code: str, mode: str) -> tuple[bool, str]:
    if code != info["code_sha256"]:
        return False, "NOT independent: the agent's code changed after the set was sealed"
    if any(r["code_sha256"] != code for r in runs):
        return False, "NOT independent: the set was already used on another version of the code"
    if any(r["mode"] == mode for r in runs):
        return False, "NOT independent: a repeat of an earlier run, quote the first one"
    return True, "INDEPENDENT: first run, code unchanged since the set was sealed"


def score(mode: str, flaky: bool = False, llm=None, folder: str = DIR) -> dict:
    target, log = os.path.join(folder, "human_test.jsonl"), os.path.join(folder, "RUNS.jsonl")
    if not os.path.exists(os.path.join(folder, "SEAL.json")):
        raise SystemExit("There is no sealed human test set yet. See data/human/README.md.")
    info = json.load(open(os.path.join(folder, "SEAL.json")))
    if file_hash(target) != info["sha256"]:
        raise SystemExit("The test file was edited after sealing. It can't be scored.")
    runs = [json.loads(x) for x in open(log)] if os.path.exists(log) else []
    code = code_hash()
    independent, why = verdict(info, runs, code, mode)
    m = run(target, flaky=flaky, llm=llm)["metrics"]
    if llm is not None and getattr(llm, "failed", 0):
        independent, why = False, f"INCOMPLETE: {llm.failed} AI calls failed, so this is not a rules + AI score"
    row = {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "mode": mode, "flaky": flaky, "independent": independent,
           "verdict": why, "code_sha256": code, "chats": info["chats"], "writers": info["writers"],
           "metrics": {k: v for k, v in m.items() if k != "intent_misses"}}
    with open(log, "a") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")
    return row


def main() -> None:
    logging.disable(logging.WARNING)
    args = sys.argv[1:]
    if args[:1] == ["seal"] and len(args) == 2:
        print("Sealed:", json.dumps(seal(args[1]), indent=2), "\nNow commit and push data/human before you run it.")
    elif args[:1] == ["run"]:
        from eval.suite import ai_or_exit
        ai = "--ai" in args
        r = score("rules + AI" if ai else "rules only", "--flaky" in args, ai_or_exit() if ai else None)
        print(f"{r['verdict']}\n{r['chats']} chats by {r['writers']} people · {r['mode']}\n\n{table(r['metrics'])}")
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
