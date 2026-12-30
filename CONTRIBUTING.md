# Join in

Everyone is welcome to test ideas or improve the program, with or without an AI helper. You do not need to ask first, and nothing has to be
installed to test an idea: GitHub's free computers do the work in your own copy.

**The goal:** find information that predicts Bitcoin or Ethereum by more than the trading costs, prove it on live prices with pretend money, and
only then think about real money. So far every idea has failed. A clean failure is a good contribution, because nobody has to try it again.

## Start

1. Press **Fork** on GitHub, then open the **Actions** tab of your copy and allow workflows.
2. Get your copy: `git clone https://github.com/YOUR-NAME/ai-trading-school`
3. Open the folder with your AI helper and say: *Read CONTRIBUTING.md, find an idea nobody has tested, and test it.*

## Test an idea

1. **Look first.** Read `docs/tested.md` (details in `docs/findings.md`), `docs/ideas/` and the open pull requests. A small change to a failed idea is not a new idea.
2. **Write the plan** in `docs/ideas/NAME.md` (copy `TEMPLATE.md`): what, why, which free data, one claim, and what counts as a pass. Commit it.
   Open a draft pull request now, so others see that the idea is taken.
3. **Write the program** `backend/research/NAME.py` (copy `example.py`; `toolkit.py` does the measuring).
4. **Run it:** `git push origin HEAD:research/NAME`. After a few minutes the answer is on a new branch `results/NAME-...` of your copy.
5. **Write down the result** in the same file under `## Result`, pass or fail, with the numbers. Mark the pull request as ready.

**Only want to watch AI traders at work?** Open the notebook [`notebooks/school.ipynb`](notebooks/school.ipynb) in [Kaggle](https://kaggle.com/kernels/welcome?src=https://github.com/SHIV5125/ai-trading-school/blob/main/notebooks/school.ipynb) or
[Google Colab](https://colab.research.google.com/github/SHIV5125/ai-trading-school/blob/main/notebooks/school.ipynb), switch on the free graphics card, and run it.

## Rules that keep the results honest

- The plan comes before the result, in its own commit. A check on every pull request looks for this.
- One claim, one look. After seeing the result, change nothing and try no other settings.
- Never load prices from 11 February 2025 onward. They are the exam, and an exam can be used only once.
- Use a value only from the moment it was really public. This is the most common mistake.
- The mark is t above 3, in both halves, and more profit than simply holding after costs. The more people test, the more lucky passes there
  are. So a pass is only a candidate: it goes to the reviewer in `.claude/agents/skeptic.md`, then the main project takes the exam once.
- Free data only. No passwords, keys or private information, because everything here is public.
- Pretend money only. Nothing may connect to an exchange account.

## Improve the program

Fixes, tests, speed and a clearer dashboard are welcome. Keep each pull request small, say what it changes, and add a test. `README.md` and
`CLAUDE.md` explain the parts and the commands.

Please leave these alone, because changing them ends experiments that are running: `backend/app/engine`, `backend/app/traders`,
`backend/app/analyst`, `backend/app/live/paper_trader.py`, `backend/app/training/evolution.py`, `evolve.py` and `fast.py`,
`backend/research/toolkit.py`, `past_days.py` and `second_pc.py`, `second-pc` and `.github`. Open an issue instead. The branches `decisions`, `contest`,
`past-days` and `evolution` are records and are never edited.

## What happens to a pull request

Every pull request is tested automatically. SHIV5125 then decides whether to merge it, because merged code runs on their computer.
