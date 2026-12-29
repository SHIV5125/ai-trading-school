# The second PC

A PC with a strong graphics card (16 GB) that its owner also works on. When the owner is free, it runs an AI that is too big for the laptop: it answers
questions about past days (`findings.md`, "Test on past days no AI can know"). It never trades, holds no passwords, and nothing starts by itself.

**Not needed at the moment** (30 December 2026): GitHub turned out to be able to run this test. If the owner wants to set the PC up now, tell them so first.
It becomes useful when an AI is too big for GitHub's computers (16 GB of memory). `next-steps.md` says whether that is the case.

## For Claude on that PC

The owner says one of these. They do not want to explain more, so do not ask what they mean.

| They say | Do |
|---|---|
| "This is my ... PC", or it is not set up yet | Set up, see below |
| "start" | `second-pc\start.cmd`, then say in one line how many days are left |
| "stop" | `second-pc\stop.cmd` **at once, before anything else**. Also stop everything you started yourself. Then say that it is stopped |
| "how is it going" | `python -m research.second_pc status` from `backend` |

They need this PC for work, so "stop" must leave nothing running. Check it: `status` says "Not running", and `nvidia-smi` shows the memory free again.
Never touch other programs or files on this PC, never add anything to Windows startup or the task list, and never start a trader, a worker or `publish` here.

### Set up, once

1. Look first: `nvidia-smi` (16 GB?), 25 GB of free disk space, and whether Git, Python 3.13 and Ollama are there.
   Tell the owner what is missing and how big it is (the AI is 14 GB), and install only after their yes:
   `winget install Git.Git`, `winget install Python.Python.3.13`, `winget install Ollama.Ollama`.
   If company rules block an installation, stop and tell them. Do not work around it.
2. Ollama adds itself to Windows startup. Switch that off again and close it: this project starts its own copy only when asked.
3. Get the project: `git clone https://github.com/SHIV5125/ai-trading-school`, best in the owner's own folder.
4. In `backend`: `py -3.13 -m venv .venv`, then `.venv\Scripts\python.exe -m pip install -r requirements.txt`.
5. Get the AI: `ollama serve` in the background, `ollama pull gpt-oss:20b`, then stop `ollama serve`.
6. Get the answers folder: `git clone --single-branch --branch past-days https://SHIV5125@github.com/SHIV5125/ai-trading-school.git data/past-days`,
   and in it set `user.name SHIV5125` and `user.email SHIV5125@users.noreply.github.com`.
7. `git -C data/past-days push --dry-run origin HEAD:past-days`. GitHub opens a sign-in page: the owner signs in themselves.
8. Run `second-pc\start.cmd`, wait for the first answered day, run `second-pc\stop.cmd`, and check that the graphics card is free. Then ask whether to start.
9. Write a note into your memory on that PC: "start", "stop" and "ai trading school" mean this page.

When all 289 days are answered, do not judge here. The main project does that once, for all three AIs together.
