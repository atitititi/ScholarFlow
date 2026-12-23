#!/usr/bin/env bash
# 在 WSL 内启动，仅监听本机。优先复用 Windows 上的 Hugging Face 缓存。
set -euo pipefail
export PATH="$HOME/.venv/bin:$PATH"
model=BAAI/bge-m3
revision=5617a9f61b028005a4858fdac845db406aefb181
if command -v cmd.exe >/dev/null; then
    profile=$(cmd.exe /c 'echo %USERPROFILE%' 2>/dev/null | tr -d '\r')
    snapshot="$(wslpath "$profile")/.cache/huggingface/hub/models--BAAI--bge-m3/snapshots/$revision"
    if [[ -s "$snapshot/pytorch_model.bin" ]]; then
        model=$snapshot
    fi
fi
exec vllm serve "$model" --served-model-name BAAI/bge-m3 --revision "$revision" \
    --runner pooling --dtype float16 --host 127.0.0.1 --port 8001 \
    --max-model-len 8192 --max-num-seqs 4 --gpu-memory-utilization 0.7 \
    --enforce-eager
