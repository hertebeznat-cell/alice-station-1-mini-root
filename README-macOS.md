# Station Mini Root для macOS

Приложение запускается из исходников на Mac. Для работы с USB нужен libusb, для сборки UBI — Linux в Docker. USB в виртуальную машину передавать не нужно.

## Первый запуск

1. Установите зависимости через Homebrew для macOS.

   ```sh
   brew install uv libusb
   ```

2. Запустите Docker Desktop или Colima. Если Docker ещё не установлен, можно воспользоваться Colima.

   ```sh
   brew install docker colima
   colima start
   docker info
   ```

3. Откройте `start-macos.command` двойным щелчком в Finder или выполните `./start-macos.command` из каталога приложения. Запускать через sudo не нужно.
4. В окне приложения запустите настройку зависимостей. Дождитесь приглашения подключить Станцию по USB. Разрешите подключение аксессуара, если macOS покажет запрос.

При первом запуске нужен интернет. Скрипт создаёт окружение Python 3.13 в `~/Library/Application Support/StationMiniRoot/venv`, устанавливает PyUSB и проверяет загрузку libusb. Если папки `alice-homebrew` нет, скрипт скачивает и проверяет Alice Homebrew для колонки. Это отдельный компонент, не связанный с пакетным менеджером Mac.

Приложение ищет adb в PATH и при необходимости скачивает Android Platform-Tools для macOS. При настройке создаётся образ Docker `station-mini-builder:1`. Для последующих запусков оставляйте Docker включённым. Храните приложение и рабочую папку на локальном диске в домашнем каталоге, доступном Docker. По умолчанию резервные копии и ключи находятся в `~/.local/share/StationMiniRoot/work`.

## Проверка без колонки

После установки зависимостей Python можно проверить загрузку USB-библиотеки без обращения к устройствам повторным запуском скрипта. Результат записывается в `~/Library/Application Support/StationMiniRoot/venv/usb.json`. Для запуска модульных тестов выполните из каталога приложения

```sh
"$HOME/Library/Application Support/StationMiniRoot/venv/bin/python" -m unittest discover -s tests -v
```
