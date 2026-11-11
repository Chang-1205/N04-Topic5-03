#!/usr/bin/env bash
# Launch the single integrated application on port 8502.
set -e
cd "$(dirname "$0")"
[ -d .venv ] || python3 -m venv .venv
source .venv/bin/activate
if [ ! -f .venv/.installed-full ] || ! python -c "import faiss, langchain_google_genai, langchain_huggingface, langchain_text_splitters, sentence_transformers"; then
  pip install --upgrade pip
  pip install -r requirements.txt
  touch .venv/.installed-full
fi
[ -f .env ] || cp .env.example .env
streamlit run app.py --server.port 8502
