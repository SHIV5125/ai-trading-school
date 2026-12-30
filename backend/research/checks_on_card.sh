#!/bin/bash
# What has to be known about the AI traders before one goes to the exam, on a computer with two graphics cards (Kaggle). Takes about an hour, results in the folder OUT.
#     git clone -q --depth 1 https://github.com/SHIV5125/ai-trading-school && cd ai-trading-school/backend && bash research/checks_on_card.sh OUT
# Plans and marks: docs/findings.md, "The thinking trader does not work as built" and "Do the AI traders do what they say?".
mkdir -p "$1"
export DB_PASSWORD=unused
bash research/graphics_card.sh 1 "$1/school" rule || exit 1 # gets everything ready and leaves a language model running on each card
python=/tmp/school-python/bin/python one=http://127.0.0.1:11434 two=http://127.0.0.1:11435
$python -W ignore -u -m research.think_check $one $two 2>&1 | tee "$1/think.txt"
curl -fsS $one/api/pull -d '{"model": "qwen3.5:4b", "stream": false}' && echo
OLLAMA_URL=$one $python -W ignore -u -m research.words_test "$1" qwen3.5:9b 2>&1 | tee "$1/words-9b.txt" &
sleep 30 # so that the two do not look for their models at the same moment
OLLAMA_URL=$two $python -W ignore -u -m research.words_test "$1" qwen3.5:4b 2>&1 | tee "$1/words-4b.txt" &
wait
ls -la "$1"
