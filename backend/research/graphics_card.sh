#!/bin/bash
# Gets a computer with graphics cards ready (Linux, for example a private Kaggle notebook) and starts graphics_card.py with the same words.
#     git clone -q --depth 1 https://github.com/SHIV5125/ai-trading-school && cd ai-trading-school/backend && bash research/graphics_card.sh HOURS OUT NAME...
set -e
unset PYTHONPATH # Kaggle puts its own packages there, for another Python
pip install -q uv
uv venv -q --clear --python 3.13 /tmp/school-python # the version that GitHub uses for the school
uv pip install -q --python /tmp/school-python/bin/python -r requirements.txt
command -v zstd > /dev/null || (apt-get update -q && apt-get install -y -q zstd) > /tmp/zstd-install.log 2>&1 # Ollama comes packed with it, and Kaggle does not have it
command -v ollama > /dev/null || curl -fsSL https://ollama.com/install.sh | OLLAMA_VERSION=0.40.26 sh > /tmp/ollama-install.log 2>&1
exec /tmp/school-python/bin/python -u -m research.graphics_card "$@"
