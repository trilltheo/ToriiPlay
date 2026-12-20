# ToriiPlay

Десктопный клиент для просмотра аниме под Windows на базе парсеров [anicli-api](https://github.com/vypivshiy/anicli-api).

## Скачать

Готовый `ToriiPlay.exe` (Windows x64, без установки Python) лежит в [Releases](https://github.com/trilltheo/ToriiPlay/releases/latest).

Настройки, история и избранное сохраняются в `toriiplay_data.json` рядом с программой.

## Что умеет

- Просмотр онгоингов и поиск по источникам из `anicli-api` (по умолчанию параллельно по AniLibria и AnimeVost, в списке доступны все остальные).
- Выбор озвучки и качества.
- Просмотр через внешний `mpv` (одна серия, весь сезон или диапазон серий плейлистом) либо через встроенный плеер (`QtMultimedia` / FFmpeg) — переключается в настройках.
- Если `mpv` не найден в системе, приложение может скачать его само в папку `bin/mpv`.
- Избранное, история и отметки просмотренных серий.

## Запуск из исходников

Нужен Python 3.11+:

```powershell
git clone https://github.com/trilltheo/ToriiPlay.git
cd ToriiPlay
pip install -r requirements.txt
python main.py
```

## Сборка `.exe`

```powershell
pip install pyinstaller
python -m PyInstaller --clean --noconfirm ToriiPlay.spec
```

Собранный файл окажется в `dist\ToriiPlay.exe`.

## Лицензия

MIT
