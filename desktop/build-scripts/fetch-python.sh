#!/usr/bin/env bash
# Baixa e verifica o Python portátil (python-build-standalone / Astral)
# para um triple específico, extraindo em desktop/vendor/<pasta>/python.
#
# Uso: ./fetch-python.sh <triple>
#   triple: x86_64-unknown-linux-gnu | x86_64-pc-windows-msvc |
#           x86_64-apple-darwin | aarch64-apple-darwin
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DESKTOP_DIR="$(dirname "$SCRIPT_DIR")"
CHECKSUMS_FILE="$SCRIPT_DIR/checksums.txt"

# Release fixada deliberadamente - ver checksums.txt para o motivo.
RELEASE_TAG="20260623"
PY_VERSION="3.12.13"

TRIPLE="${1:-}"
if [ -z "$TRIPLE" ]; then
    echo "Uso: $0 <triple>"
    echo "  triples suportados: x86_64-unknown-linux-gnu, x86_64-pc-windows-msvc, x86_64-apple-darwin, aarch64-apple-darwin"
    exit 1
fi

case "$TRIPLE" in
    x86_64-unknown-linux-gnu) VENDOR_DIR="linux-x64" ;;
    x86_64-pc-windows-msvc)   VENDOR_DIR="win-x64" ;;
    x86_64-apple-darwin)      VENDOR_DIR="mac-x64" ;;
    aarch64-apple-darwin)     VENDOR_DIR="mac-arm64" ;;
    *)
        echo "Triple desconhecido: $TRIPLE"
        exit 1
        ;;
esac

FILENAME="cpython-${PY_VERSION}+${RELEASE_TAG}-${TRIPLE}-install_only.tar.gz"
URL="https://github.com/astral-sh/python-build-standalone/releases/download/${RELEASE_TAG}/${FILENAME}"

EXPECTED_SHA=$(awk -v t="$TRIPLE" '$2 == t {print $1}' "$CHECKSUMS_FILE")
if [ -z "$EXPECTED_SHA" ]; then
    echo "Checksum não encontrado para $TRIPLE em $CHECKSUMS_FILE"
    exit 1
fi

DEST_DIR="$DESKTOP_DIR/vendor/$VENDOR_DIR"
mkdir -p "$DEST_DIR"
TARBALL="$DEST_DIR/$FILENAME"

if [ -d "$DEST_DIR/python" ]; then
    echo "✔ Python já vendorizado em $DEST_DIR/python (apague a pasta para rebaixar)."
    exit 0
fi

echo "Baixando $FILENAME..."
curl -fL --retry 3 -o "$TARBALL" "$URL"

echo "Verificando checksum..."
if command -v sha256sum >/dev/null 2>&1; then
    ACTUAL_SHA=$(sha256sum "$TARBALL" | awk '{print $1}')
else
    ACTUAL_SHA=$(shasum -a 256 "$TARBALL" | awk '{print $1}')   # macOS
fi
if [ "$ACTUAL_SHA" != "$EXPECTED_SHA" ]; then
    echo "✗ Checksum não confere!"
    echo "  esperado: $EXPECTED_SHA"
    echo "  obtido:   $ACTUAL_SHA"
    rm -f "$TARBALL"
    exit 1
fi
echo "✔ Checksum confere."

echo "Extraindo..."
tar xzf "$TARBALL" -C "$DEST_DIR"
rm -f "$TARBALL"

echo "✔ Python portátil pronto em $DEST_DIR/python"
