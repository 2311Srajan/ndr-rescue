# The human-written test set

This is the only set whose first score may be called **independent accuracy**. Status: **no chats collected yet, so there is no independent number yet.**

The other sets can't give that number: `holdout` and `blind2` to `blind6` were written by the AI coding assistant or used for fixes, and `suite_synthetic` (750 chats) is generated.

## Rules
1. Writers are people who have not seen the code, the replies or the other test sets.
2. They get a situation card (`cards.csv`), never an example sentence. The right answer comes from the card, so it is fixed before anyone writes.
3. Collect everything first. Don't try any message on the agent while collecting.
4. `seal` checks the file, freezes it with a SHA-256 and records the hash of the agent's code. Commit and push the seal **before** running, so the git history shows the order.
5. `run` scores it. The first run with unchanged code is the independent number. Every later run, or a first run after a code change, is logged in `RUNS.jsonl` as **not independent**.
6. Fixing a miss is fine. After that the set is a regression set and a new independent number needs new writers.

## How
```
# fill responses.csv with the columns of responses_template.csv
python -m eval.human seal data/human/responses.csv
git add data/human && git commit -m "Seal human test set" && git push
python -m eval.human run          # rules only
python -m eval.human run --ai     # rules + Gemini, needs GEMINI_API_KEY (logged as its own first run)
```

`language` is one of en, hinglish, hi, ta, bn, te, kn, ml, gu, mr, pa, or. `yes_reply` is how the writer would say yes when we read the booking back (empty = "yes"). No real names, phone numbers or addresses.

Address corrections are left out: they are scored word for word, and real addresses should not be in a public repo.
