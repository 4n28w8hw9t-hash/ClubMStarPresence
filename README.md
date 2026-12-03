# Club MStar Presence

Показывает в Discord, чем вы заняты в Club MStar: где вы находитесь, какую песню танцуете, режим, ник и уровень.

Сайт и загрузка: https://mstar-presence.pages.dev/

## Что делает программа

- **Читает лог игры** (`Launch.log`), чтобы понять, на каком вы экране, в какой комнате и какая песня играет.
- **Только читает память игры**, чтобы найти ваш ник и уровень. Процесс открывается с правами
  `PROCESS_QUERY_INFORMATION | PROCESS_VM_READ` — запись в память игры невозможна.
  Ищите в коде `OpenProcess` и класс `GameMemory`.
- **Передаёт статус в Discord** через локальное подключение (библиотека `pypresence`).
- **Проверяет обновления** на https://mstar-presence.pages.dev/version.json и берёт оттуда иконки.
  Больше программа ни с какими сайтами не связывается и никаких данных о вас никуда не отправляет.

## Как собрать самому

Нужен Python 3 для Windows. Запустите `build.bat` — он поставит зависимости
(`pypresence`, `psutil`, `pystray`, `pillow`, `pyinstaller`) и соберёт `dist\ClubMStarPresence.exe`.

Можно и не собирать: `python club_mstar_presence.py` запускает программу прямо из исходника.

## Файлы

- `club_mstar_presence.py` — вся программа
- `build.bat` — сборка .exe
- `config.ini` — пример настроек
- `icon.ico` — значок
