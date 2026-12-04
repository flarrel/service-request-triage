#!/bin/sh
set -eu

repo_dir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
project_dir=$(dirname -- "$repo_dir")
runtime="$project_dir/runtime"
python="$project_dir/.venv/bin/python"
mkdir -p "$runtime"

if [ "$(uname -s):$(uname -m)" != Darwin:arm64 ]; then
    echo "This setup script requires Apple Silicon macOS. See README for other platforms." >&2
    exit 1
fi
if [ ! -x "$python" ]; then
    python3 -m venv "$project_dir/.venv"
fi
"$python" -m pip --disable-pip-version-check --cache-dir "$runtime/pip-cache" \
    install -r "$repo_dir/requirements.txt" -c "$repo_dir/constraints.txt"

checksum() {
    printf '%s  %s\n' "$1" "$2" | shasum -a 256 -c -
}

download() {
    if [ -f "$3" ] && checksum "$2" "$3" >/dev/null 2>&1; then
        return
    fi
    curl --fail --location --silent --show-error --retry 2 "$1" -o "$3.part"
    checksum "$2" "$3.part"
    mv "$3.part" "$3"
}

download 'https://github.com/ggml-org/llama.cpp/releases/download/b12977/llama-b12977-bin-macos-arm64.tar.gz' \
    '3eca6041c3a4e1a42c56136c34b88c55f5dc52028b8947f3e688548de1d7b1c9' "$runtime/llama.tar.gz"
mkdir -p "$runtime/llama"
tar -xf "$runtime/llama.tar.gz" -C "$runtime/llama" --strip-components=1
download 'https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF/resolve/main/qwen2.5-0.5b-instruct-q4_k_m.gguf' \
    '74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db' \
    "$runtime/qwen2.5-0.5b-instruct-q4_k_m.gguf"
