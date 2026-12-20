<p align="center">
  <img src="assets/toriiplay.png" width="112" alt="ToriiPlay Icon" />
</p>

<h1 align="center">ToriiPlay</h1>

<p align="center">
  Нативное десктопное приложение для Windows для просмотра аниме в кинотеатральном стиле на базе <code>PySide6</code>, <code>QFluentWidgets</code> и парсеров <code>anicli-api</code>.
</p>

---

## Скачать

Готовый автономный файл **`ToriiPlay.exe`** (без установки Python и зависимостей) доступен в разделе **[Releases](https://github.com/trilltheo/ToriiPlay/releases/latest)**.

> Все настройки, история просмотра, избранное (`toriiplay_data.json`) и при необходимости автоустановленный `mpv` (`bin/mpv/`) хранятся портативно рядом с `ToriiPlay.exe`.

## Возможности

- **Нативный кинотеатральный интерфейс Windows 11** — глубокий графит `#111113`, скруглённые чёткие постеры (`2x` HiDPI), адаптивная сетка `FlowLayout`, hero-шапка с размытым фоном (никакого браузерного движка / Electron).
- **Два плеера на выбор в «Настройках»:**
  - **Внешний `mpv`** — запуск одной серии, всего сезона или выбранного диапазона серий плейлистом (`<` и `>` для переключения серий). Если `mpv` не установлен, приложение предложит скачать и установить его автоматически прямо внутри окна (без браузера и прав администратора).
  - **Встроенный нативный плеер (`QtMultimedia` / FFmpeg)** — полноэкранный режим, плавающие полупрозрачные оверлеи управления с автоскрытием, горячие клавиши (`Space`, `←`/`→`, `F`, `Esc`), автопереход на следующую серию и кнопка быстрого открытия текущей серии в `mpv`.
- **Онгоинги и поиск** — параллельный поиск по рабочим источникам (`AniLibria` + `AnimeVost`) либо выбор любого из парсеров `anicli-api`.
- **Избранное, история и отметки просмотренных серий** — сохраняются локально.

## Запуск из исходников

Требуется Python 3.11+:

```powershell
git clone https://github.com/trilltheo/ToriiPlay.git
cd ToriiPlay
pip install -r requirements.txt
python main.py
```

Или двойным кликом по `run.bat` (запуск без окна консоли через `pythonw`).

## Сборка в один `.exe`

```powershell
pip install pyinstaller
python -m PyInstaller --clean --noconfirm ToriiPlay.spec
```

Готовый файл появится в `dist\ToriiPlay.exe`.

## Лицензия

[MIT](LICENSE)
