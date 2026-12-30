#!/bin/bash
# Does the largest free model that fits on Kaggle's cards do what it says? About half an hour, results in the folder OUT. Plan and marks: docs/findings.md, "A clearly better model".
#     git clone -q --depth 1 https://github.com/SHIV5125/ai-trading-school && cd ai-trading-school/backend && bash research/big_check.sh OUT
mkdir -p "$1"
export DB_PASSWORD=unused
bash research/graphics_card.sh 1 "$1/school" rule || exit 1 # gets everything ready and leaves a language model running on each card
python=/tmp/school-python/bin/python one=http://127.0.0.1:11434 two=http://127.0.0.1:11435
curl -fsS $one/api/pull -d '{"model": "gpt-oss:20b", "stream": false}' && echo
OLLAMA_URL=$one $python -W ignore -u -m research.words_test "$1" gpt-oss:20b 2>&1 | tee "$1/words-20b.txt" &
sleep 30 # so that the two do not look for their models at the same moment
OLLAMA_URL=$two $python -W ignore -u -m research.words_test "$1" qwen3.5:9b 2>&1 | tee "$1/words-9b-again.txt" &
wait
ls -la "$1"
