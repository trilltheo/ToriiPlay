from __future__ import annotations

import concurrent.futures
import ctypes
from pathlib import Path
import sys
import threading
from typing import Any

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QIcon
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)
from qfluentwidgets import (
    BodyLabel,
    ComboBox,
    FluentIcon,
    FluentWindow,
    IndeterminateProgressBar,
    InfoBar,
    InfoBarPosition,
    MessageBox,
    MessageBoxBase,
    NavigationItemPosition,
    PrimaryPushButton,
    ProgressBar,
    PushButton,
    SearchLineEdit,
    SmoothScrollArea,
    SpinBox,
    SubtitleLabel,
    Theme,
    ToggleButton,
    TransparentPushButton,
    setTheme,
    setThemeColor,
)

from backend import ToriiPlayAPI, SOURCES_META
from player import EmbeddedPlayerWidget
from widgets import (
    ACCENT_CRIMSON,
    BG_OBSIDIAN,
    HeroBackdrop,
    PosterCard,
    PosterWidget,
    FlowLayout,
    make_rounded_pixmap,
)


class AsyncBridge(QObject):
    """Thread-safe signal bridge to marshal background results onto the Qt main thread."""

    task_done = Signal(object, object)
    poster_loaded = Signal(int, object, bytes)
    progress_updated = Signal(str)
    mpv_install_progress = Signal(int, str)
    mpv_install_finished = Signal(dict)


class MpvInstallDialog(MessageBoxBase):
    """Modal Fluent progress dialog for automatic in-app MPV installation."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.title_lbl = SubtitleLabel("Установка плеера MPV", self)
        self.status_lbl = BodyLabel("Подготовка к загрузке...", self)
        self.status_lbl.setStyleSheet("color: #a1a1aa;")

        self.bar = ProgressBar(self)
        self.bar.setRange(0, 100)
        self.bar.setValue(0)
        self.bar.setFixedWidth(360)

        self.viewLayout.addWidget(self.title_lbl)
        self.viewLayout.addWidget(self.status_lbl)
        self.viewLayout.addSpacing(8)
        self.viewLayout.addWidget(self.bar)

        self.yesButton.hide()
        self.cancelButton.setText("Скрыть")
        self.cancelButton.setEnabled(False)
        self.widget.setMinimumWidth(400)

    def set_progress(self, pct: int, text: str) -> None:
        self.bar.setValue(max(0, min(100, pct)))
        self.status_lbl.setText(text)


class ToriiPlayWindow(FluentWindow):
    def __init__(self) -> None:
        super().__init__()

        setTheme(Theme.DARK)
        setThemeColor(ACCENT_CRIMSON)

        self.setWindowTitle("ToriiPlay")
        self.setMinimumSize(900, 580)
        self._center_on_screen()
        self._saved_normal_geo = None
        self._saved_widget_margins = None
        self._saved_hbox_margins = None

        self.api = ToriiPlayAPI()
        self.config_data = self.api.get_config()
        self.poster_pool = concurrent.futures.ThreadPoolExecutor(max_workers=6)
        self.bridge = AsyncBridge()
        self.bridge.task_done.connect(self._on_task_done)
        self.bridge.poster_loaded.connect(self._on_poster_loaded)
        self.bridge.progress_updated.connect(self._on_progress_text)
        self.bridge.mpv_install_progress.connect(self._on_mpv_install_progress)
        self.bridge.mpv_install_finished.connect(self._on_mpv_install_finished)

        self._mpv_dialog: MpvInstallDialog | None = None
        self._mpv_after_install: Any = None

        self._render_gen = 0
        self._settings = self.api.get_settings()
        self._player_mode = self._settings.get("player_mode", "mpv")
        self._source_id = self._settings.get("default_source", "all")
        self._preferred_quality = self._settings.get("default_quality", "Авто")
        self._active_section = "ongoing"
        self._last_search_query = ""

        # Current anime detail state
        self._current_anime: dict[str, Any] | None = None
        self._current_ep_index: int = -1
        self._current_sources_token: str | None = None
        self._current_sources: list[dict[str, Any]] = []
        self._current_videos: list[dict[str, Any]] = []
        self._selected_video: dict[str, Any] | None = None

        self._source_options: list[tuple[str, str]] = [("Все рабочие", "all")] + [
            (s["label"], s["id"]) for s in SOURCES_META
        ]

        # Build main host container (stacked: Catalog vs Detail)
        self.main_host = QWidget(self)
        self.main_host.setObjectName("toriiplay_main_host")
        self.main_host.setStyleSheet(f"QWidget#toriiplay_main_host {{ background-color: {BG_OBSIDIAN}; }}")
        host_lay = QVBoxLayout(self.main_host)
        host_lay.setContentsMargins(0, 0, 0, 0)
        host_lay.setSpacing(0)

        self.progress_bar = IndeterminateProgressBar(self.main_host)
        self.progress_bar.setFixedHeight(3)
        self.progress_bar.hide()
        host_lay.addWidget(self.progress_bar)

        self.pages = QStackedWidget(self.main_host)
        self.pages.setStyleSheet(f"background-color: {BG_OBSIDIAN};")
        host_lay.addWidget(self.pages)

        self._build_catalog_page()
        self._build_detail_page()
        self._build_player_page()
        self._build_settings_page()

        # Register in FluentWindow navigation
        self.stackedWidget.addWidget(self.main_host)
        self.stackedWidget.setCurrentWidget(self.main_host)

        self.navigationInterface.setExpandWidth(200)
        self.navigationInterface.addItem(
            routeKey="ongoing",
            icon=FluentIcon.HOME,
            text="Онгоинги",
            onClick=self.load_ongoing,
            position=NavigationItemPosition.TOP,
        )
        self.navigationInterface.addItem(
            routeKey="search",
            icon=FluentIcon.SEARCH,
            text="Поиск",
            onClick=self._focus_search,
            position=NavigationItemPosition.TOP,
        )
        self.navigationInterface.addItem(
            routeKey="history",
            icon=FluentIcon.HISTORY,
            text="История",
            onClick=self.show_history,
            position=NavigationItemPosition.TOP,
        )
        self.navigationInterface.addItem(
            routeKey="favorites",
            icon=FluentIcon.HEART,
            text="Избранное",
            onClick=self.show_favorites,
            position=NavigationItemPosition.TOP,
        )
        self.navigationInterface.addItem(
            routeKey="settings",
            icon=FluentIcon.SETTING,
            text="Настройки",
            onClick=self.show_settings,
            position=NavigationItemPosition.BOTTOM,
        )
        self.navigationInterface.setCurrentItem("ongoing")

        # Initial load
        self.load_ongoing()

        # Check MPV availability shortly after window opens (only if MPV mode is selected)
        if self._player_mode == "mpv" and not self.config_data.get("has_mpv"):
            QTimer.singleShot(350, self._prompt_install_mpv)

    # ---------------- Catalog Page ----------------

    def _build_catalog_page(self) -> None:
        self.catalog_page = QWidget()
        self.catalog_page.setStyleSheet(f"background-color: {BG_OBSIDIAN};")
        lay = QVBoxLayout(self.catalog_page)
        lay.setContentsMargins(28, 22, 28, 0)
        lay.setSpacing(16)

        # Header row: Title + Search + Source + Quality
        hdr = QHBoxLayout()
        hdr.setSpacing(12)

        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        self.catalog_title = QLabel("Онгоинги")
        self.catalog_title.setStyleSheet(
            "color: #f4f4f5; font-family: 'Segoe UI'; font-size: 26px; font-weight: 700; background: transparent;"
        )
        self.catalog_subtitle = QLabel("")
        self.catalog_subtitle.setStyleSheet(
            "color: #a1a1aa; font-family: 'Segoe UI'; font-size: 12.5px; background: transparent;"
        )
        title_col.addWidget(self.catalog_title)
        title_col.addWidget(self.catalog_subtitle)
        hdr.addLayout(title_col)
        hdr.addStretch(1)

        self.search_input = SearchLineEdit()
        self.search_input.setPlaceholderText("Найти аниме...")
        self.search_input.setFixedWidth(300)
        self.search_input.searchSignal.connect(self.run_search)
        self.search_input.returnPressed.connect(lambda: self.run_search(self.search_input.text()))
        hdr.addWidget(self.search_input)

        self.source_combo = ComboBox()
        self.source_combo.setFixedWidth(155)
        src_init_idx = 0
        for i, (label, sid) in enumerate(self._source_options):
            self.source_combo.addItem(label)
            if sid == self._source_id:
                src_init_idx = i
        self.source_combo.setCurrentIndex(src_init_idx)
        self.source_combo.currentIndexChanged.connect(self._on_source_changed)
        hdr.addWidget(self.source_combo)

        self.pref_quality_combo = ComboBox()
        self.pref_quality_combo.setFixedWidth(96)
        self.pref_quality_combo.addItems(["Авто", "1080p", "720p", "480p"])
        q_idx = self.pref_quality_combo.findText(self._preferred_quality)
        if q_idx >= 0:
            self.pref_quality_combo.setCurrentIndex(q_idx)
        self.pref_quality_combo.currentTextChanged.connect(self._on_pref_quality_changed)
        hdr.addWidget(self.pref_quality_combo)

        lay.addLayout(hdr)

        # Scrollable Flow Grid
        self.catalog_scroll = SmoothScrollArea()
        self.catalog_scroll.setWidgetResizable(True)
        self.catalog_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.catalog_scroll.setStyleSheet(f"background-color: {BG_OBSIDIAN}; border: none;")

        self.catalog_grid_host = QWidget()
        self.catalog_grid_host.setStyleSheet(f"background-color: {BG_OBSIDIAN};")
        self.catalog_flow = FlowLayout(self.catalog_grid_host, margin=0, h_spacing=20, v_spacing=24)
        self.catalog_scroll.setWidget(self.catalog_grid_host)
        lay.addWidget(self.catalog_scroll, 1)

        self.pages.addWidget(self.catalog_page)

    # ---------------- Detail Page ----------------

    def _build_detail_page(self) -> None:
        self.detail_page = QWidget()
        self.detail_page.setStyleSheet(f"background-color: {BG_OBSIDIAN};")
        root_lay = QVBoxLayout(self.detail_page)
        root_lay.setContentsMargins(0, 0, 0, 0)
        root_lay.setSpacing(0)

        self.detail_scroll = SmoothScrollArea()
        self.detail_scroll.setWidgetResizable(True)
        self.detail_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.detail_scroll.setStyleSheet(f"background-color: {BG_OBSIDIAN}; border: none;")
        root_lay.addWidget(self.detail_scroll)

        self.detail_body = QWidget()
        self.detail_body.setStyleSheet(f"background-color: {BG_OBSIDIAN};")
        body_lay = QVBoxLayout(self.detail_body)
        body_lay.setContentsMargins(0, 0, 0, 36)
        body_lay.setSpacing(0)

        # Hero Backdrop
        self.hero_backdrop = HeroBackdrop()
        hero_lay = QVBoxLayout(self.hero_backdrop)
        hero_lay.setContentsMargins(28, 16, 28, 22)
        hero_lay.setSpacing(18)

        # Top back row
        back_row = QHBoxLayout()
        self.back_btn = TransparentPushButton(FluentIcon.RETURN, "Назад")
        self.back_btn.clicked.connect(self._show_catalog_page)
        back_row.addWidget(self.back_btn)
        back_row.addStretch(1)

        self.detail_status_lbl = QLabel("")
        self.detail_status_lbl.setStyleSheet(
            "color: #a1a1aa; font-family: 'Segoe UI'; font-size: 12.5px; background: transparent;"
        )
        back_row.addWidget(self.detail_status_lbl)
        hero_lay.addLayout(back_row)

        # Hero main content (poster left, info + CTAs right)
        hero_main = QHBoxLayout()
        hero_main.setSpacing(26)

        self.detail_poster = PosterWidget(width=176, height=252, radius=12)
        hero_main.addWidget(self.detail_poster, 0, Qt.AlignmentFlag.AlignTop)

        info_col = QVBoxLayout()
        info_col.setSpacing(10)

        self.detail_title = QLabel("")
        self.detail_title.setWordWrap(True)
        self.detail_title.setStyleSheet(
            "color: #fafafa; font-family: 'Segoe UI'; font-size: 26px; font-weight: 700; background: transparent;"
        )
        info_col.addWidget(self.detail_title)

        self.detail_meta = QLabel("")
        self.detail_meta.setStyleSheet(
            "color: #a1a1aa; font-family: 'Segoe UI'; font-size: 13px; font-weight: 600; background: transparent;"
        )
        info_col.addWidget(self.detail_meta)

        self.detail_desc = QLabel("")
        self.detail_desc.setWordWrap(True)
        self.detail_desc.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.detail_desc.setStyleSheet(
            "color: #d4d4d8; font-family: 'Segoe UI'; font-size: 13.5px; line-height: 1.45; background: transparent;"
        )
        info_col.addWidget(self.detail_desc)
        info_col.addStretch(1)

        # Primary CTA row
        cta_row = QHBoxLayout()
        cta_row.setSpacing(10)

        self.play_primary_btn = PrimaryPushButton(FluentIcon.PLAY, "Смотреть")
        self.play_primary_btn.setFixedHeight(38)
        self.play_primary_btn.clicked.connect(self._on_primary_play)
        cta_row.addWidget(self.play_primary_btn)

        self.play_season_btn = PushButton(FluentIcon.LIBRARY, "Весь сезон в MPV")
        self.play_season_btn.setFixedHeight(38)
        self.play_season_btn.clicked.connect(self._play_full_season_mpv)
        cta_row.addWidget(self.play_season_btn)

        self.fav_btn = ToggleButton(FluentIcon.HEART, "В избранное")
        self.fav_btn.setFixedHeight(38)
        self.fav_btn.clicked.connect(self._toggle_favorite)
        cta_row.addWidget(self.fav_btn)

        cta_row.addStretch(1)
        info_col.addLayout(cta_row)

        hero_main.addLayout(info_col, 1)
        hero_lay.addLayout(hero_main)
        body_lay.addWidget(self.hero_backdrop)

        # Controls & Episodes container
        lower = QWidget()
        lower.setStyleSheet(f"background-color: {BG_OBSIDIAN};")
        lower_lay = QVBoxLayout(lower)
        lower_lay.setContentsMargins(28, 18, 28, 0)
        lower_lay.setSpacing(18)

        # Controls strip (voice, quality, custom range playlist)
        ctrl_row = QHBoxLayout()
        ctrl_row.setSpacing(10)

        self.voice_combo = ComboBox()
        self.voice_combo.setFixedWidth(210)
        self.voice_combo.currentIndexChanged.connect(self._on_voice_changed)
        ctrl_row.addWidget(self.voice_combo)

        self.quality_combo = ComboBox()
        self.quality_combo.setFixedWidth(130)
        self.quality_combo.currentIndexChanged.connect(self._on_quality_changed)
        ctrl_row.addWidget(self.quality_combo)

        ctrl_row.addStretch(1)

        lbl_from = QLabel("Серии с")
        lbl_from.setStyleSheet("color: #a1a1aa; font-size: 12.5px; background: transparent;")
        ctrl_row.addWidget(lbl_from)

        self.pl_from_spin = SpinBox()
        self.pl_from_spin.setRange(1, 9999)
        self.pl_from_spin.setFixedWidth(92)
        ctrl_row.addWidget(self.pl_from_spin)

        lbl_to = QLabel("по")
        lbl_to.setStyleSheet("color: #a1a1aa; font-size: 12.5px; background: transparent;")
        ctrl_row.addWidget(lbl_to)

        self.pl_to_spin = SpinBox()
        self.pl_to_spin.setRange(1, 9999)
        self.pl_to_spin.setFixedWidth(92)
        ctrl_row.addWidget(self.pl_to_spin)

        self.pl_range_btn = PushButton(FluentIcon.PLAY, "Плейлист")
        self.pl_range_btn.clicked.connect(self._play_range_playlist_mpv)
        ctrl_row.addWidget(self.pl_range_btn)

        self.pl_from_cur_btn = TransparentPushButton("С текущей до конца")
        self.pl_from_cur_btn.clicked.connect(self._play_from_current_playlist_mpv)
        ctrl_row.addWidget(self.pl_from_cur_btn)

        lower_lay.addLayout(ctrl_row)

        # Episodes header
        ep_hdr = QLabel("Серии")
        ep_hdr.setStyleSheet(
            "color: #f4f4f5; font-family: 'Segoe UI'; font-size: 17px; font-weight: 700; background: transparent;"
        )
        lower_lay.addWidget(ep_hdr)

        # Episodes flow grid
        self.episodes_host = QWidget()
        self.episodes_host.setStyleSheet(f"background-color: {BG_OBSIDIAN};")
        self.episodes_flow = FlowLayout(self.episodes_host, margin=0, h_spacing=10, v_spacing=10)
        lower_lay.addWidget(self.episodes_host)

        body_lay.addWidget(lower)
        self.detail_scroll.setWidget(self.detail_body)
        self.pages.addWidget(self.detail_page)

    # ---------------- Full-Window Player Page ----------------

    def _build_player_page(self) -> None:
        self.embedded_player = EmbeddedPlayerWidget(self.pages)
        self.embedded_player.back_requested.connect(self._return_to_detail_page)
        self.embedded_player.prev_requested.connect(self._play_prev_ep)
        self.embedded_player.next_requested.connect(self._play_next_ep)
        self.embedded_player.open_mpv_requested.connect(self._launch_current_video_mpv)
        self.embedded_player.fullscreen_requested.connect(self._set_player_fullscreen)
        self.embedded_player.playback_error.connect(
            lambda err: self._toast(
                "Ошибка встроенного плеера",
                f"{err}. Попробуйте «Открыть в MPV».",
                error=True,
            )
        )
        self.pages.addWidget(self.embedded_player)

    def _center_on_screen(self) -> None:
        screen = QApplication.primaryScreen()
        if not screen:
            self.resize(1180, 740)
            return
        avail = screen.availableGeometry()
        w = min(1200, max(900, avail.width() - 80))
        h = min(760, max(580, avail.height() - 60))
        self.resize(w, h)
        x = avail.x() + (avail.width() - w) // 2
        y = avail.y() + (avail.height() - h) // 2
        self.move(x, y)

    def _return_to_detail_page(self) -> None:
        self._set_player_fullscreen(False)
        self.pages.setCurrentWidget(self.detail_page)

    def _set_player_fullscreen(self, is_fs: bool) -> None:
        if is_fs:
            if not self.isFullScreen():
                self._saved_normal_geo = self.geometry()
            if self._saved_widget_margins is None:
                self._saved_widget_margins = self.widgetLayout.contentsMargins()
            if self._saved_hbox_margins is None:
                self._saved_hbox_margins = self.hBoxLayout.contentsMargins()
            self.navigationInterface.hide()
            self.titleBar.hide()
            self.widgetLayout.setContentsMargins(0, 0, 0, 0)
            self.hBoxLayout.setContentsMargins(0, 0, 0, 0)
            self.showFullScreen()
        else:
            if self.isFullScreen():
                self.showNormal()
            if self._saved_widget_margins is not None:
                self.widgetLayout.setContentsMargins(self._saved_widget_margins)
                self._saved_widget_margins = None
            if self._saved_hbox_margins is not None:
                self.hBoxLayout.setContentsMargins(self._saved_hbox_margins)
                self._saved_hbox_margins = None
            self.navigationInterface.show()
            self.titleBar.show()
            if self._saved_normal_geo is not None:
                self.setGeometry(self._saved_normal_geo)
                self._saved_normal_geo = None
        self.embedded_player.set_fullscreen_state(is_fs)
        QTimer.singleShot(60, self.embedded_player.canvas._fit_video)

    # ---------------- Settings Page ----------------

    def _build_settings_page(self) -> None:
        self.settings_page = QWidget()
        self.settings_page.setStyleSheet(f"background-color: {BG_OBSIDIAN};")
        lay = QVBoxLayout(self.settings_page)
        lay.setContentsMargins(32, 26, 32, 32)
        lay.setSpacing(18)

        title = QLabel("Настройки")
        title.setStyleSheet(
            "color: #f4f4f5; font-family: 'Segoe UI'; font-size: 26px; font-weight: 700; background: transparent;"
        )
        lay.addWidget(title)

        def make_row(label_text: str, desc_text: str, right_widget: QWidget) -> QFrame:
            card = QFrame()
            card.setStyleSheet(
                "QFrame { background-color: #18181b; border: 1px solid #26262c; border-radius: 10px; }"
            )
            rlay = QHBoxLayout(card)
            rlay.setContentsMargins(18, 14, 18, 14)
            rlay.setSpacing(16)

            left = QVBoxLayout()
            left.setSpacing(2)
            l1 = QLabel(label_text)
            l1.setStyleSheet(
                "color: #f4f4f5; font-family: 'Segoe UI'; font-size: 14px; font-weight: 600; "
                "border: none; background: transparent;"
            )
            l2 = QLabel(desc_text)
            l2.setStyleSheet(
                "color: #a1a1aa; font-family: 'Segoe UI'; font-size: 12px; "
                "border: none; background: transparent;"
            )
            left.addWidget(l1)
            left.addWidget(l2)
            rlay.addLayout(left, 1)
            rlay.addWidget(right_widget)
            return card

        # Player mode selector
        self.settings_player_combo = ComboBox()
        self.settings_player_combo.setFixedWidth(240)
        self.settings_player_combo.addItems(["MPV (внешний плеер)", "Встроенный плеер (Qt / FFmpeg)"])
        self.settings_player_combo.setCurrentIndex(0 if self._player_mode == "mpv" else 1)
        self.settings_player_combo.currentIndexChanged.connect(self._on_settings_player_changed)
        lay.addWidget(
            make_row(
                "Плеер для просмотра",
                "Выберите внешний MPV или встроенный нативный плеер прямо в окне приложения",
                self.settings_player_combo,
            )
        )

        # Default source
        self.settings_source_combo = ComboBox()
        self.settings_source_combo.setFixedWidth(240)
        s_idx = 0
        for i, (lbl, sid) in enumerate(self._source_options):
            self.settings_source_combo.addItem(lbl)
            if sid == self._source_id:
                s_idx = i
        self.settings_source_combo.setCurrentIndex(s_idx)
        self.settings_source_combo.currentIndexChanged.connect(self._on_settings_source_changed)
        lay.addWidget(
            make_row(
                "Источник по умолчанию",
                "Парсер, который используется для поиска и онгоингов при запуске",
                self.settings_source_combo,
            )
        )

        # Default quality
        self.settings_quality_combo = ComboBox()
        self.settings_quality_combo.setFixedWidth(240)
        self.settings_quality_combo.addItems(["Авто", "1080p", "720p", "480p"])
        qi = self.settings_quality_combo.findText(self._preferred_quality)
        if qi >= 0:
            self.settings_quality_combo.setCurrentIndex(qi)
        self.settings_quality_combo.currentTextChanged.connect(self._on_settings_quality_changed)
        lay.addWidget(
            make_row(
                "Качество видео по умолчанию",
                "Предпочитаемое разрешение при выборе серии и сборке плейлистов",
                self.settings_quality_combo,
            )
        )

        # MPV status & installer button
        mpv_right = QWidget()
        mpv_right.setStyleSheet("border: none; background: transparent;")
        mpv_rlay = QHBoxLayout(mpv_right)
        mpv_rlay.setContentsMargins(0, 0, 0, 0)
        mpv_rlay.setSpacing(10)

        self.settings_mpv_btn = PushButton(FluentIcon.DOWNLOAD, "Установить MPV")
        self.settings_mpv_btn.clicked.connect(lambda: self._start_mpv_install())
        mpv_rlay.addWidget(self.settings_mpv_btn)

        self.settings_mpv_card = make_row(
            "Статус плеера MPV",
            self._mpv_status_text(),
            mpv_right,
        )
        # Keep reference to description label for live updates
        self._settings_mpv_desc = self.settings_mpv_card.findChildren(QLabel)[1]
        self._refresh_settings_mpv_ui()
        lay.addWidget(self.settings_mpv_card)

        lay.addStretch(1)
        self.pages.addWidget(self.settings_page)

    def _mpv_status_text(self) -> str:
        if self.config_data.get("has_mpv"):
            return f"Установлен: {self.config_data.get('mpv_path', '')}"
        return "Не найден — можно установить автоматически прямо из приложения (~33 МБ)"

    def _refresh_settings_mpv_ui(self) -> None:
        if hasattr(self, "_settings_mpv_desc"):
            self._settings_mpv_desc.setText(self._mpv_status_text())
        if hasattr(self, "settings_mpv_btn"):
            if self.config_data.get("has_mpv"):
                self.settings_mpv_btn.setText("Переустановить MPV")
            else:
                self.settings_mpv_btn.setText("Установить MPV")

    def show_settings(self) -> None:
        self._active_section = "settings"
        self.embedded_player.stop()
        self._refresh_settings_mpv_ui()
        self.pages.setCurrentWidget(self.settings_page)

    def _on_settings_player_changed(self, idx: int) -> None:
        self._player_mode = "mpv" if idx == 0 else "builtin"
        self.api.save_settings(player_mode=self._player_mode)
        if self._player_mode == "mpv":
            self.embedded_player.stop()
        label = "MPV (внешний)" if self._player_mode == "mpv" else "Встроенный плеер"
        self._toast("Настройки сохранены", f"Активный плеер: {label}")

    def _on_settings_source_changed(self, idx: int) -> None:
        if 0 <= idx < len(self._source_options):
            self._source_id = self._source_options[idx][1]
            self.api.save_settings(default_source=self._source_id)
            self.source_combo.blockSignals(True)
            self.source_combo.setCurrentIndex(idx)
            self.source_combo.blockSignals(False)

    def _on_settings_quality_changed(self, text: str) -> None:
        self._preferred_quality = text
        self.api.save_settings(default_quality=text)
        self.pref_quality_combo.blockSignals(True)
        qi = self.pref_quality_combo.findText(text)
        if qi >= 0:
            self.pref_quality_combo.setCurrentIndex(qi)
        self.pref_quality_combo.blockSignals(False)

    # ---------------- Async helpers ----------------

    def _run_bg(self, fn, callback) -> None:
        self.progress_bar.show()
        self.progress_bar.start()

        def worker():
            res = fn()
            try:
                self.bridge.task_done.emit(callback, res)
            except RuntimeError:
                pass

        threading.Thread(target=worker, daemon=True).start()

    def _on_task_done(self, callback, res) -> None:
        self.progress_bar.stop()
        self.progress_bar.hide()
        callback(res)

    def _on_poster_loaded(self, gen: int, target: Any, raw: bytes) -> None:
        if gen != self._render_gen:
            return
        if isinstance(target, PosterCard):
            try:
                target.set_poster_bytes(raw)
            except RuntimeError:
                pass
        elif target == "detail_hero":
            pm = make_rounded_pixmap(raw, 176, 252, radius=12)
            if pm is not None:
                self.detail_poster.set_pixmap(pm)
            self.hero_backdrop.set_image_bytes(raw)

    def _on_progress_text(self, text: str) -> None:
        self.detail_status_lbl.setText(text)

    def _fetch_poster_async(self, url: str, target: Any, gen: int) -> None:
        if not url:
            return

        def job():
            raw = self.api.fetch_poster_bytes(url)
            if raw and gen == self._render_gen:
                self.bridge.poster_loaded.emit(gen, target, raw)

        self.poster_pool.submit(job)

    def _toast(self, title: str, content: str = "", error: bool = False) -> None:
        fn = InfoBar.error if error else InfoBar.success
        fn(
            title=title,
            content=content,
            orient=Qt.Orientation.Horizontal,
            isClosable=True,
            position=InfoBarPosition.BOTTOM_RIGHT,
            duration=2800,
            parent=self,
        )

    # ---------------- Catalog Actions ----------------

    def _show_catalog_page(self) -> None:
        self.embedded_player.stop()
        self.pages.setCurrentWidget(self.catalog_page)

    def _focus_search(self) -> None:
        self._active_section = "search"
        self._show_catalog_page()
        self.catalog_title.setText("Поиск")
        self.search_input.setFocus()

    def _on_source_changed(self, idx: int) -> None:
        if 0 <= idx < len(self._source_options):
            self._source_id = self._source_options[idx][1]
            self.api.save_settings(default_source=self._source_id)
            if hasattr(self, "settings_source_combo"):
                self.settings_source_combo.blockSignals(True)
                self.settings_source_combo.setCurrentIndex(idx)
                self.settings_source_combo.blockSignals(False)
            if self._active_section == "ongoing":
                self.load_ongoing()
            elif self._active_section == "search" and self._last_search_query:
                self.run_search(self._last_search_query)

    def _on_pref_quality_changed(self, text: str) -> None:
        self._preferred_quality = text
        self.api.save_settings(default_quality=text)
        if hasattr(self, "settings_quality_combo"):
            self.settings_quality_combo.blockSignals(True)
            qi = self.settings_quality_combo.findText(text)
            if qi >= 0:
                self.settings_quality_combo.setCurrentIndex(qi)
            self.settings_quality_combo.blockSignals(False)

    def _clear_flow(self, flow: FlowLayout) -> None:
        while flow.count():
            item = flow.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

    def _render_catalog(
        self,
        items: list[dict[str, Any]],
        title: str,
        subtitle: str = "",
        saved_mode: bool = False,
    ) -> None:
        self._render_gen += 1
        gen = self._render_gen

        self.catalog_title.setText(title)
        self.catalog_subtitle.setText(subtitle)
        self._clear_flow(self.catalog_flow)

        if not items:
            empty = QLabel("Ничего не найдено")
            empty.setStyleSheet(
                "color: #71717a; font-family: 'Segoe UI'; font-size: 15px; padding: 48px 0; background: transparent;"
            )
            self.catalog_flow.addWidget(empty)
            return

        for item in items:
            card = PosterCard(item, self.catalog_grid_host)
            if saved_mode:
                card.clicked.connect(lambda it: self.open_saved_anime(it["source_id"], it["title"]))
            else:
                card.clicked.connect(lambda it: self.open_anime(it["token"]))
            self.catalog_flow.addWidget(card)
            self._fetch_poster_async(item.get("thumbnail", ""), card, gen)

    def load_ongoing(self) -> None:
        self._active_section = "ongoing"
        self._show_catalog_page()
        src = "anilibria" if self._source_id == "all" else self._source_id
        label = next((s["label"] for s in SOURCES_META if s["id"] == src), src)
        self.catalog_title.setText("Онгоинги")
        self.catalog_subtitle.setText(f"Загрузка из {label}...")

        def done(res: dict[str, Any]):
            if not res.get("ok"):
                self._render_catalog([], "Онгоинги", f"Ошибка: {res.get('error', '')}")
                self._toast("Ошибка загрузки", res.get("error", ""), error=True)
            else:
                items = res.get("items", [])
                self._render_catalog(items, "Онгоинги", f"{label}  ·  {len(items)} релизов")

        self._run_bg(lambda: self.api.get_ongoing(src), done)

    def run_search(self, query: str) -> None:
        query = (query or "").strip()
        if not query:
            return
        self._last_search_query = query
        self._active_section = "search"
        self.navigationInterface.setCurrentItem("search")
        self._show_catalog_page()
        self.catalog_title.setText(f"«{query}»")
        self.catalog_subtitle.setText("Поиск...")

        def done(res: dict[str, Any]):
            items = res.get("items", [])
            errs = res.get("errors", [])
            self._render_catalog(items, f"«{query}»", f"Найдено: {len(items)}")
            if errs:
                self._toast("Часть источников недоступна", " | ".join(errs), error=True)

        self._run_bg(lambda: self.api.search(query, self._source_id), done)

    def show_history(self) -> None:
        self._active_section = "history"
        self._show_catalog_page()
        hist = self.api.get_state().get("history", [])
        self._render_catalog(hist, "История", f"{len(hist)} тайтлов", saved_mode=True)

    def show_favorites(self) -> None:
        self._active_section = "favorites"
        self._show_catalog_page()
        favs = self.api.get_state().get("favorites", [])
        self._render_catalog(favs, "Избранное", f"{len(favs)} тайтлов", saved_mode=True)

    # ---------------- Detail & Playback ----------------

    def open_anime(self, token: str) -> None:
        self._run_bg(lambda: self.api.get_anime_details(token), self._on_anime_loaded)

    def open_saved_anime(self, source_id: str, title: str) -> None:
        self._run_bg(lambda: self.api.open_saved_anime(source_id, title), self._on_anime_loaded)

    def _on_anime_loaded(self, res: dict[str, Any]) -> None:
        if not res.get("ok"):
            self._toast("Не удалось открыть", res.get("error", ""), error=True)
            return

        anime = res["anime"]
        self._current_anime = anime
        self._current_ep_index = -1
        self._current_sources_token = None
        self._current_sources = []
        self._current_videos = []
        self._selected_video = None

        self._render_gen += 1
        gen = self._render_gen

        self.embedded_player.stop()
        self.detail_poster.set_pixmap(None)
        self.hero_backdrop.clear_image()
        if anime.get("thumbnail"):
            self._fetch_poster_async(anime["thumbnail"], "detail_hero", gen)

        self.detail_title.setText(anime["title"])
        ep_count = len(anime["episodes"])
        self.detail_meta.setText(f"{anime['source_label']}  ·  {ep_count} серий")

        desc = (anime.get("description") or "").strip()
        if len(desc) > 460:
            desc = desc[:457] + "…"
        self.detail_desc.setText(desc or "Описание отсутствует.")
        self.detail_status_lbl.setText("")

        # Favorite state
        favs = self.api.get_state().get("favorites", [])
        is_fav = any(f.get("anime_key") == anime["anime_key"] for f in favs)
        self.fav_btn.setChecked(is_fav)
        self.fav_btn.setText("В избранном" if is_fav else "В избранное")

        # Voice/quality reset
        self.voice_combo.blockSignals(True)
        self.voice_combo.clear()
        self.voice_combo.addItem("Озвучка (авто)")
        self.voice_combo.blockSignals(False)

        self.quality_combo.blockSignals(True)
        self.quality_combo.clear()
        self.quality_combo.addItem(f"Качество ({self._preferred_quality})")
        self.quality_combo.blockSignals(False)

        # Playlist range bounds
        max_ep = max(1, ep_count)
        self.pl_from_spin.setRange(1, max_ep)
        self.pl_to_spin.setRange(1, max_ep)
        self.pl_from_spin.setValue(1)
        self.pl_to_spin.setValue(max_ep)

        has_eps = ep_count > 0
        self.play_primary_btn.setEnabled(has_eps)
        self.play_season_btn.setEnabled(has_eps)
        self.pl_range_btn.setEnabled(has_eps)
        self.pl_from_cur_btn.setEnabled(has_eps)

        self._render_episodes()
        self.detail_scroll.verticalScrollBar().setValue(0)
        self.pages.setCurrentWidget(self.detail_page)

    def _render_episodes(self) -> None:
        self._clear_flow(self.episodes_flow)
        a = self._current_anime
        if not a:
            return
        watched = set(a.get("watched", []))

        for idx, ep in enumerate(a["episodes"]):
            is_active = idx == self._current_ep_index
            is_watched = ep["ordinal"] in watched
            label = f"Серия {ep['ordinal']}" + ("  ✓" if is_watched and not is_active else "")

            btn = QPushButton(label, self.episodes_host)
            btn.setFixedSize(108, 38)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)

            if is_active:
                style = (
                    f"QPushButton {{ background-color: {ACCENT_CRIMSON}; color: #ffffff; border: none; "
                    "border-radius: 8px; font-family: 'Segoe UI'; font-size: 13px; font-weight: 600; }"
                    "QPushButton:hover { background-color: #f43f5e; }"
                )
            elif is_watched:
                style = (
                    "QPushButton { background-color: #16241d; color: #86efac; border: 1px solid #1f3d2e; "
                    "border-radius: 8px; font-family: 'Segoe UI'; font-size: 13px; font-weight: 600; }"
                    "QPushButton:hover { background-color: #1c3127; }"
                )
            else:
                style = (
                    "QPushButton { background-color: #1c1c21; color: #e4e4e7; border: 1px solid #27272e; "
                    "border-radius: 8px; font-family: 'Segoe UI'; font-size: 13px; font-weight: 600; }"
                    "QPushButton:hover { background-color: #27272f; border-color: #3f3f46; color: #ffffff; }"
                )

            btn.setStyleSheet(style)
            btn.clicked.connect(lambda _checked=False, i=idx: self._select_episode(i, autoplay=True))
            self.episodes_flow.addWidget(btn)

    def _on_primary_play(self) -> None:
        if not self._current_anime or not self._current_anime["episodes"]:
            return
        if self._selected_video and self._current_ep_index >= 0:
            self._play_current_video()
        else:
            idx = self._current_ep_index if self._current_ep_index >= 0 else 0
            self._select_episode(idx, autoplay=True)

    def _play_prev_ep(self) -> None:
        if self._current_ep_index > 0:
            self._select_episode(self._current_ep_index - 1, autoplay=True)

    def _play_next_ep(self) -> None:
        if self._current_anime and self._current_ep_index < len(self._current_anime["episodes"]) - 1:
            self._select_episode(self._current_ep_index + 1, autoplay=True)

    def _select_episode(self, ep_index: int, autoplay: bool = True) -> None:
        a = self._current_anime
        if not a or ep_index < 0 or ep_index >= len(a["episodes"]):
            return
        self._current_ep_index = ep_index
        ep = a["episodes"][ep_index]
        self._render_episodes()
        self.detail_status_lbl.setText(f"Загрузка серии {ep['ordinal']}...")

        def done(res: dict[str, Any]):
            if not res.get("ok") or not res.get("sources"):
                err = res.get("error", "Нет доступных озвучек")
                self.detail_status_lbl.setText("")
                self._toast("Ошибка", err, error=True)
                return

            self._current_sources_token = res["sources_token"]
            self._current_sources = res["sources"]
            self.voice_combo.blockSignals(True)
            self.voice_combo.clear()
            for s in self._current_sources:
                self.voice_combo.addItem(s["title"])
            self.voice_combo.setCurrentIndex(0)
            self.voice_combo.blockSignals(False)

            self._load_videos_for_source(0, autoplay=autoplay)

        self._run_bg(lambda: self.api.get_episode_sources(a["anime_token"], ep_index), done)

    def _on_voice_changed(self, idx: int) -> None:
        if self._current_sources_token and 0 <= idx < len(self._current_sources):
            self._load_videos_for_source(idx, autoplay=False)

    def _load_videos_for_source(self, src_idx: int, autoplay: bool = True) -> None:
        if not self._current_sources_token:
            return
        self.detail_status_lbl.setText("Получение видео...")

        def done(res: dict[str, Any]):
            if not res.get("ok") or not res.get("videos"):
                err = res.get("error", "Видео не найдено")
                self.detail_status_lbl.setText("")
                self._toast("Ошибка видео", err, error=True)
                return

            self._current_videos = res["videos"]
            self.quality_combo.blockSignals(True)
            self.quality_combo.clear()
            for v in self._current_videos:
                lbl = f"{v['quality']}p ({v['type']})" if v["quality"] else f"Auto ({v['type']})"
                self.quality_combo.addItem(lbl)

            chosen = 0
            target_q = self._target_quality_int()
            if target_q:
                for i, v in enumerate(self._current_videos):
                    if v["quality"] == target_q:
                        chosen = i
                        break

            self.quality_combo.setCurrentIndex(chosen)
            self.quality_combo.blockSignals(False)
            self._selected_video = self._current_videos[chosen]
            self.detail_status_lbl.setText("")

            if autoplay:
                self._play_current_video()

        self._run_bg(lambda: self.api.get_source_videos(self._current_sources_token, src_idx), done)

    def _on_quality_changed(self, idx: int) -> None:
        if 0 <= idx < len(self._current_videos):
            self._selected_video = self._current_videos[idx]
            if self._player_mode == "builtin" and self.pages.currentWidget() is self.embedded_player:
                self._play_current_video()

    def _play_current_video(self) -> None:
        if not self._selected_video or not self._current_anime:
            return
        if self._player_mode == "builtin":
            self._play_current_video_builtin()
        else:
            self._launch_current_video_mpv()

    def _play_current_video_builtin(self) -> None:
        if not self._selected_video or not self._current_anime:
            return
        a = self._current_anime
        ep = a["episodes"][self._current_ep_index]
        title = f"{a['title']} — Серия {ep['ordinal']}"
        has_prev = self._current_ep_index > 0
        has_next = self._current_ep_index < len(a["episodes"]) - 1

        self.pages.setCurrentWidget(self.embedded_player)
        self.embedded_player.play_url(
            self._selected_video["url"],
            title=title,
            has_prev=has_prev,
            has_next=has_next,
        )
        m = self.api.mark_watched(
            a["anime_key"],
            a["source_id"],
            a["source_label"],
            a["title"],
            a["thumbnail"],
            ep["ordinal"],
        )
        if m.get("ok"):
            a["watched"] = m["watched"]
            self._render_episodes()

    def _target_quality_int(self) -> int | None:
        if self._preferred_quality and self._preferred_quality != "Авто":
            try:
                return int(self._preferred_quality.replace("p", ""))
            except Exception:
                return None
        return None

    def _launch_current_video_mpv(self) -> None:
        if not self._selected_video or not self._current_anime:
            return
        if not self._ensure_mpv(self._launch_current_video_mpv):
            return
        a = self._current_anime
        ep = a["episodes"][self._current_ep_index]
        title = f"{a['title']} — Серия {ep['ordinal']}"

        res = self.api.play_in_mpv(
            self._selected_video["url"],
            title=title,
            headers=self._selected_video.get("headers") or {},
        )
        if res.get("ok"):
            self._toast("Запущено в MPV", f"Серия {ep['ordinal']}")
            m = self.api.mark_watched(
                a["anime_key"],
                a["source_id"],
                a["source_label"],
                a["title"],
                a["thumbnail"],
                ep["ordinal"],
            )
            if m.get("ok"):
                a["watched"] = m["watched"]
                self._render_episodes()
        else:
            self._toast("Ошибка MPV", res.get("error", ""), error=True)

    # ---------------- Playlist Actions ----------------

    def _play_full_season_mpv(self) -> None:
        if not self._current_anime or not self._current_anime["episodes"]:
            return
        self._launch_playlist_range(0, len(self._current_anime["episodes"]) - 1)

    def _play_range_playlist_mpv(self) -> None:
        if not self._current_anime or not self._current_anime["episodes"]:
            return
        total = len(self._current_anime["episodes"])
        s = max(0, min(self.pl_from_spin.value() - 1, total - 1))
        e = max(s, min(self.pl_to_spin.value() - 1, total - 1))
        self._launch_playlist_range(s, e)

    def _play_from_current_playlist_mpv(self) -> None:
        if not self._current_anime or not self._current_anime["episodes"]:
            return
        s = self._current_ep_index if self._current_ep_index >= 0 else 0
        e = len(self._current_anime["episodes"]) - 1
        self._launch_playlist_range(s, e)

    def _launch_playlist_range(self, start_idx: int, end_idx: int) -> None:
        a = self._current_anime
        if not a:
            return
        if not self._ensure_mpv(lambda: self._launch_playlist_range(start_idx, end_idx)):
            return
        total_sel = end_idx - start_idx + 1
        self.play_season_btn.setEnabled(False)
        self.pl_range_btn.setEnabled(False)
        self.pl_from_cur_btn.setEnabled(False)
        self.detail_status_lbl.setText(f"Сборка плейлиста: 0/{total_sel}...")

        voice_title = self.voice_combo.currentText()
        if not voice_title or voice_title.startswith("Озвучка"):
            voice_title = None
        pref_q = self._target_quality_int()

        def on_prog(done: int, total: int) -> None:
            self.bridge.progress_updated.emit(f"Сборка плейлиста: {done}/{total}...")

        def done(res: dict[str, Any]) -> None:
            self.play_season_btn.setEnabled(True)
            self.pl_range_btn.setEnabled(True)
            self.pl_from_cur_btn.setEnabled(True)
            self.detail_status_lbl.setText("")

            if res.get("ok"):
                self._toast(
                    "Плейлист запущен в MPV",
                    f"{res['count']} из {res['total']} серий (переключение: < и >)",
                )
                m = self.api.mark_watched(
                    a["anime_key"],
                    a["source_id"],
                    a["source_label"],
                    a["title"],
                    a["thumbnail"],
                    res["first_ordinal"],
                )
                if m.get("ok"):
                    a["watched"] = m["watched"]
                    self._render_episodes()
            else:
                self._toast("Ошибка плейлиста", res.get("error", ""), error=True)

        self._run_bg(
            lambda: self.api.play_playlist_in_mpv(
                a["anime_token"],
                a["title"],
                start_idx,
                end_idx,
                preferred_quality=pref_q,
                preferred_voice=voice_title,
                progress_cb=on_prog,
            ),
            done,
        )

    def _toggle_favorite(self) -> None:
        a = self._current_anime
        if not a:
            return
        res = self.api.toggle_favorite(
            a["anime_key"], a["source_id"], a["source_label"], a["title"], a["thumbnail"]
        )
        if res.get("ok"):
            is_fav = res["is_favorite"]
            self.fav_btn.setChecked(is_fav)
            self.fav_btn.setText("В избранном" if is_fav else "В избранное")
            self._toast("Избранное", "Добавлено" if is_fav else "Удалено")

    # ---------------- Automatic MPV Installer ----------------

    def _ensure_mpv(self, on_ready=None) -> bool:
        if self.config_data.get("has_mpv"):
            return True
        refreshed = self.api.refresh_mpv()
        if refreshed.get("has_mpv"):
            self.config_data.update(refreshed)
            return True
        self._prompt_install_mpv(on_success=on_ready)
        return False

    def _prompt_install_mpv(self, on_success=None) -> None:
        box = MessageBox(
            "Плеер MPV не найден",
            "Для воспроизведения аниме требуется плеер MPV.\n"
            "Скачать и установить его автоматически прямо сейчас (~33 МБ, без браузера и прав администратора)?",
            self,
        )
        box.yesButton.setText("Установить MPV")
        box.cancelButton.setText("Позже")
        if box.exec():
            self._start_mpv_install(on_success=on_success)

    def _start_mpv_install(self, on_success=None) -> None:
        self._mpv_after_install = on_success
        self._mpv_dialog = MpvInstallDialog(self)
        self._mpv_dialog.show()

        def worker():
            res = self.api.install_mpv(
                progress_cb=lambda pct, msg: self.bridge.mpv_install_progress.emit(pct, msg)
            )
            self.bridge.mpv_install_finished.emit(res)

        threading.Thread(target=worker, daemon=True).start()

    def _on_mpv_install_progress(self, pct: int, text: str) -> None:
        if self._mpv_dialog is not None:
            self._mpv_dialog.set_progress(pct, text)

    def _on_mpv_install_finished(self, res: dict[str, Any]) -> None:
        if self._mpv_dialog is not None:
            self._mpv_dialog.close()
            self._mpv_dialog = None

        if res.get("ok"):
            self.config_data["has_mpv"] = True
            self.config_data["mpv_path"] = res.get("mpv_path", "")
            self._refresh_settings_mpv_ui()
            self._toast("MPV установлен", "Плеер готов к работе")
            cb = self._mpv_after_install
            self._mpv_after_install = None
            if callable(cb):
                cb()
        else:
            self._mpv_after_install = None
            self._toast("Не удалось установить MPV", res.get("error", ""), error=True)

    def closeEvent(self, event) -> None:
        self.embedded_player.stop()
        self.poster_pool.shutdown(wait=False, cancel_futures=True)
        super().closeEvent(event)


def _resource_path(rel_path: str) -> Path:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    return base / rel_path


def main() -> None:
    if sys.platform == "win32":
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("toriiplay.desktop.app")
        except Exception:
            pass
    app = QApplication(sys.argv)
    app.setFont(QFont("Segoe UI", 10))
    ico_path = _resource_path("assets/toriiplay.ico")
    if ico_path.is_file():
        icon = QIcon(str(ico_path))
        app.setWindowIcon(icon)
    else:
        icon = QIcon()
    win = ToriiPlayWindow()
    if not icon.isNull():
        win.setWindowIcon(icon)
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
