# Сетевой ADB (порт 5555) — например, для YaJarvis

Патч программы сознательно открывает **только USB-ADB**: в
`/etc/init.d/S89usbgadget` условие штатной сетевой ветки заменяется на
`if false; then # Station Mini Root: USB mode`, и `network_adbd_init`
не выполняется. Этого достаточно для самой программы и Alice Homebrew.

Но некоторым инструментам нужен **сетевой ADB на порту 5555** — прежде
всего установщику [YaJarvis](https://github.com/newfpv/YaJarvis)
(JarvisSetup), который копирует файлы по `adb connect <IP>:5555`. После
«Установить root» сетевого ADB на Мини 1 нет, и JarvisSetup сообщает
«Колонка отклонила подключение к порту ADB». DNS-рута, который даёт
сетевой ADB на других моделях, для Мини 1 не существует.

## Что не сработает

- Маркеры `/data/quasar/activate_adb_quasmodrom` / `activate_network_adb`
  — прошивка их не читает: ветка замкнута `if false`.
- `adb tcpip 5555` — демоном принимается («restarting in TCP mode port:
  5555»), но adbd после этого завершается: на Buildroot нет init, который
  перезапустил бы процесс. USB-сессия при этом тоже теряется и
  восстанавливается перезагрузкой колонки.
- Второй `/usr/bin/adbd &` поверх живого USB-инстанса порт 5555 не
  открывает (инстанс-конфликт).
- `sed` через `adb shell '…'` из Windows PowerShell молча ломается на
  вложенных кавычках («sed: unmatched '/'»), правка не применяется.
  Любые команды с кавычками доставлять на колонку только файлом через
  `adb push`.

## Включение пост-фактум, без пересборки образа

Колонка подключена USB-кабелем, USB-ADB работает (проверка root в
программе прошла), ключ — из рабочей папки (`work/keys/adbkey`).

1. Сохраните скрипт как `netadb-flip.sh`:

```sh
#!/bin/sh
# netadb-flip.sh - включить сетевой ADB (5555) на Мини 1 после Station Mini Root.
# Запуск НА КОЛОНКЕ:
#   adb push netadb-flip.sh /data/netadb-flip.sh
#   adb shell sh /data/netadb-flip.sh
# Откат: adb shell sh /data/restore-usb.sh

set -e

mount -o remount,rw /
cp /etc/init.d/S89usbgadget /data/S89usbgadget.bak
sed -i 's/if false; then/if true; then/' /etc/init.d/S89usbgadget
sh -n /etc/init.d/S89usbgadget && echo SYNTAX-OK
grep -n 'if true; then' /etc/init.d/S89usbgadget

cat > /data/restore-usb.sh <<'EOF'
#!/bin/sh
mount -o remount,rw /
cp /data/S89usbgadget.bak /etc/init.d/S89usbgadget
sync
mount -o remount,ro /
reboot
EOF
chmod +x /data/restore-usb.sh

sync
mount -o remount,ro /
echo FLIP-DONE
```

2. Выполните:

```
adb push netadb-flip.sh /data/netadb-flip.sh
adb shell sh /data/netadb-flip.sh
```

3. Перезагрузите колонку (например, `adb shell reboot` до отключения
   кабеля). После загрузки adbd слушает 5555 при каждом старте:

```
adb connect <IP-КОЛОНКИ>:5555
adb -s <IP-КОЛОНКИ>:5555 shell id
```

IP колонки — в списке клиентов роутера.

Скрипт перед перезагрузкой сохраняет оригинал (`/data/S89usbgadget.bak`),
проверяет синтаксис изменённого файла (`sh -n`) и создаёт скрипт отката.

## Откат к USB-режиму

```
adb shell sh /data/restore-usb.sh
```

Вернёт оригинальный `S89usbgadget` и перезагрузит колонку (работает,
пока доступен сетевой ADB). Крайний вариант — «Восстановить бэкап» в
программе: он вернёт исходный system, root пропадёт.

## Важно: adbd не проверяет ключи

Подтверждено на колонке с обычным рутом этой программы (см. issue #17):
в сетевом режиме adbd принимает подключение с **любым** ключом —
свежесгенерированный посторонний ключ получает `uid=0(root)`. Порт 5555
равноценен root-шеллу для любого устройства в LAN. Держите колонку в
сетевом режиме в изолированном сегменте роутера и не открывайте порт
наружу.

## Проверено

Мини 1 (YNDX-0004), прошивка декабря 2026 (ядро 4.9.68 от 17.12.2026),
Station Mini Root 0.3.15, JarvisSetup — декабрь 2026. Контекст и
обсуждение: issue #17.
