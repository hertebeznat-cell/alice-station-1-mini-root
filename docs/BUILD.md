# Сборка из исходников / Build from source

Это инструкция для разработчиков, а не для обычной установки root. Для пользователей: [README.md](../README.md), [README.en.md](../README.en.md); для агентов: [AGENTS.md](../AGENTS.md). Собирайте только для разрешённого личного использования или с разрешением правообладателя ([LICENSE](../LICENSE)).

## Windows x64 (PowerShell)

Установите Python 3.11–3.13 и Git. В корне исходников выполните:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt -r requirements-dev.txt pyinstaller==6.16.0
.\.venv\Scripts\python.exe scripts/prepare-homebrew.py
```

Для Windows обязательно подготовьте нативный `resources/station-driver-helper.exe` и его SHA-256-манифест по [native/README.md](../native/README.md). Не пропускайте эту стадию и не используйте неподтверждённый бинарник. Сценарий подготовки Homebrew скачивает закреплённый upstream-релиз и проверяет контрольную сумму.

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m ruff format --check .
.\.venv\Scripts\python.exe scripts/build-app.py
```

Результат: `dist/StationMiniRootCLI.exe` и `dist/StationMiniRoot.exe`. CLI использует WinUSB, GUI — прежний libusb. Проверки сборщика выполняют frozen smoke tests без записи флеш-памяти.

Запуск из подготовленных исходников: `.\.venv\Scripts\python.exe station_mini_root_cli.py --help`. До начала root нужны также runtime-ресурсы и настроенные зависимости. Для графического приложения сохранён `station_mini_root.py`.

## Linux x86_64 (Ubuntu/Debian)

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt -r requirements-dev.txt pyinstaller==6.16.0
.venv/bin/python scripts/prepare-homebrew.py
.venv/bin/python -m unittest discover -s tests -v
.venv/bin/python -m ruff check .
.venv/bin/python -m ruff format --check .
.venv/bin/python scripts/build-app.py
```

Результат: `dist/linux/StationMiniRootCLI` и `dist/linux/StationMiniRoot`. Для подготовки Linux-сборщика и правил udev при запуске используйте штатную установку зависимостей. При отсутствии `pkexec` установщик предложит `sudo bash scripts/setup-native-linux.sh` (из корня исходников). Автоматическая настройка Fedora, Arch, SteamOS не поддерживается. Оригинальная сборка Linux ориентирована на Ubuntu 24.04/glibc 2.39.

Ручная подготовка образа из **своего** бэкапа (не запись):

```bash
adb keygen /path/to/adbkey
bash scripts/build_image.sh system-backup.bin /path/to/adbkey.pub output.ubi
```

Для обычного пользователя предпочтителен полный guarded workflow CLI. Не записывайте образ вручную в обход проверок. См. [METHOD.md](METHOD.md).

## Структура кода / Code layout

| Модуль / Module | Назначение / Purpose |
| --- | --- |
| `station_mini_root_cli.py`, `station_root/cli.py` | CLI, подтверждения, JSON/JSONL |
| `station_root/mini1.py` | Модель, USB ID, размеры, UBI, пути |
| `station_root/data/known-firmware.json` | Известная прежняя заглушка OTA |
| `station_root/usb_transport.py` | Исходный USB-протокол и libusb |
| `station_root/winusb_transport.py` | Нативный WinUSB для Windows CLI |
| `station_root/image_builder.py` | Патч rootfs и сборка UBI в Linux/WSL |
| `station_root/dependencies.py`, `environment.py` | Драйверы, ADB, WSL и зависимости |
| `station_root/adb.py` | Проверка ADB root с изолированной сессией |
| `station_root/workflow.py` | Бэкап, сборка, запись, readback, root, Homebrew |
| `station_root/gui.py` | Оригинальный графический интерфейс |

Сохраняйте исходные лицензии и атрибуцию, не добавляйте бэкапы, образы, приватные ключи, логи и пользовательские данные. Полная аппаратная проверка была на одной Windows-станции Mini 1; сборки Linux и восстановление физической колонки не подтверждены этим тестом.
