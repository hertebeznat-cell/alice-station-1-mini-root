#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
export PATH="/opt/homebrew/bin:/usr/local/bin:$HOME/.local/bin:$PATH"
export DYLD_FALLBACK_LIBRARY_PATH="/opt/homebrew/opt/libusb/lib:/usr/local/opt/libusb/lib:${DYLD_FALLBACK_LIBRARY_PATH:-/usr/local/lib:/usr/lib}"
if ! command -v uv >/dev/null || ! command -v docker >/dev/null; then
    echo "Установите uv, libusb и Docker. См. README-macOS.md"
    exit 1
fi
venv="$HOME/Library/Application Support/StationMiniRoot/venv"
echo "Проверяю Python, Tk и USB…"
if [[ ! -x "$venv/bin/python" ]]; then
    uv venv --managed-python --python 3.13 "$venv"
fi
python="$venv/bin/python"
"$python" -c 'import tkinter, ctypes; ctypes.CDLL("libusb-1.0.dylib")' || {
    echo "Проверьте Tk и libusb (brew install libusb)"
    exit 1
}
# uv stores Tcl/Tk scripts with the base interpreter, outside the venv.
lib="$("$python" -c 'import sys; print(sys.base_prefix)')/lib"
export TCL_LIBRARY="$lib/tcl8.6"
export TK_LIBRARY="$lib/tk8.6"
"$python" -c 'import usb; assert usb.__version__ == "1.3.1"' 2>/dev/null ||
    uv pip install --python "$python" 'pyusb==1.3.1'
"$python" station_mini_root.py --check-usb "$venv/usb.json" || { cat "$venv/usb.json"; exit 1; }
if [[ ! -e alice-homebrew ]]; then
    echo "Скачиваю Alice Homebrew для колонки (59 МБ)…"
    "$python" scripts/prepare-homebrew.py
fi
"$python" -c 'from station_root.homebrew import resources; resources(".")'
echo "Открываю окно Station Mini Root. Терминал останется занят до закрытия окна."
exec "$python" station_mini_root.py
