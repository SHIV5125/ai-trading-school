# Decisions of the AI traders

Pretend money only. Every 4 hours, shortly before the candle closes, AI traders choose to buy, sell or wait. Each file in `rounds` holds one
round: what each trader chose and when. The time of each commit shows that a choice was made before the closing price was known.

`locked` holds the questions, reasons and headlines. They are locked because the headlines belong to news websites.

The program is on the branch `main`: `backend/app/analyst/cloud.py` and `.github/workflows/ai-traders.yml`.
