# Does a bigger AI predict better?

Three free AIs answer the same questions about 289 past days that came after their files were published, so they cannot know what happened.

- `questions.jsonl`: what the AIs see. `answers.jsonl`: what happened, never shown to them.
- `picks`: what each AI chose, one file per day.

Nothing is judged before every day is answered. The plan is in `docs/findings.md` on the branch `main`, the program in `backend/research/past_days.py`.
