#!/usr/bin/env bash
# Instala as dependências de requirements.txt DENTRO do Python portátil já
# baixado por fetch-python.sh. Precisa rodar no MESMO sistema operacional e
# arquitetura do triple alvo (cryptography/onnxruntime são wheels nativos -
# não dá para instalar em Linux e usar em Windows/macOS).
#
# Uso: ./vendor-python.sh <triple> [--with-voice]
#   --with-voice: também instala openai-whisper (pesado - torch). Por padrão
#   o instalador base do Zane Desktop NÃO inclui voz; o recurso é instalado
#   sob demanda pelo próprio app (botão "Instalar voz" no painel).
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DESKTOP_DIR="$(dirname "$SCRIPT_DIR")"
REPO_ROOT="$(dirname "$DESKTOP_DIR")"

TRIPLE="${1:-}"
WITH_VOICE="${2:-}"

case "$TRIPLE" in
    x86_64-unknown-linux-gnu) VENDOR_DIR="linux-x64" ;;
    x86_64-pc-windows-msvc)   VENDOR_DIR="win-x64" ;;
    x86_64-apple-darwin)      VENDOR_DIR="mac-x64" ;;
    aarch64-apple-darwin)     VENDOR_DIR="mac-arm64" ;;
    *)
        echo "Uso: $0 <triple> [--with-voice]"
        exit 1
        ;;
esac

PYTHON_DIR="$DESKTOP_DIR/vendor/$VENDOR_DIR/python"
if [ "$TRIPLE" = "x86_64-pc-windows-msvc" ]; then
    PYTHON_BIN="$PYTHON_DIR/python.exe"
else
    PYTHON_BIN="$PYTHON_DIR/bin/python3"
fi

if [ ! -x "$PYTHON_BIN" ]; then
    echo "Python vendorizado não encontrado em $PYTHON_BIN - rode fetch-python.sh $TRIPLE antes."
    exit 1
fi

echo "Instalando dependências de requirements.txt em $PYTHON_DIR..."
"$PYTHON_BIN" -m pip install --no-cache-dir --upgrade pip
"$PYTHON_BIN" -m pip install --no-cache-dir -r "$REPO_ROOT/requirements.txt"

if [ "$WITH_VOICE" = "--with-voice" ]; then
    echo "Instalando openai-whisper (--with-voice)..."
    "$PYTHON_BIN" -m pip install --no-cache-dir -r "$REPO_ROOT/requirements-voice.txt"
fi

echo "✔ Dependências instaladas no Python vendorizado ($VENDOR_DIR)."
