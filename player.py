from __future__ import annotations

from PySide6.QtCore import QEvent, QSizeF, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QBrush, QColor, QKeyEvent, QMouseEvent, QPainter
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtMultimediaWidgets import QGraphicsVideoItem
from PySide6.QtWidgets import (
    QFrame,
    QGraphicsScene,
    QGraphicsView,
    QHBoxLayout,
    QLabel,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)
from qfluentwidgets import (
    FluentIcon,
    Slider,
    TransparentPushButton,
    TransparentToolButton,
)


def _fmt_time(ms: int) -> str:
    if ms <= 0:
        return "00:00"
    secs = ms // 1000
    h, rem = divmod(secs, 3600)
    m, s = divmod(rem, 60)
    if h > 0:
        return f"{h}:{m:02d}:{s:02d}"
    return f"{m:02d}:{s:02d}"


class _VideoCanvas(QGraphicsView):
    """HiDPI-safe full-bleed centered video viewport using QGraphicsVideoItem."""

    toggle_play = Signal()
    seek_delta = Signal(int)
    toggle_fullscreen = Signal()
    exit_fullscreen = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._scene = QGraphicsScene(self)
        self.setScene(self._scene)
        self.setBackgroundBrush(QBrush(QColor("#000000")))
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)
        self.viewport().setMouseTracking(True)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

        self.video_item = QGraphicsVideoItem()
        self.video_item.setAspectRatioMode(Qt.AspectRatioMode.KeepAspectRatio)
        self._scene.addItem(self.video_item)
        self.video_item.nativeSizeChanged.connect(self._fit_video)

    def _fit_video(self, _size: QSizeF | None = None) -> None:
        vp = self.viewport().rect()
        if vp.width() <= 0 or vp.height() <= 0:
            return
        w, h = float(vp.width()), float(vp.height())
        self._scene.setSceneRect(0.0, 0.0, w, h)
        self.video_item.setPos(0.0, 0.0)
        self.video_item.setSize(QSizeF(w, h))
        self.resetTransform()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._fit_video()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._fit_video()

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.toggle_fullscreen.emit()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        key = event.key()
        if key == Qt.Key.Key_Space:
            self.toggle_play.emit()
            event.accept()
            return
        if key == Qt.Key.Key_Left:
            self.seek_delta.emit(-5000)
            event.accept()
            return
        if key == Qt.Key.Key_Right:
            self.seek_delta.emit(5000)
            event.accept()
            return
        if key == Qt.Key.Key_F:
            self.toggle_fullscreen.emit()
            event.accept()
            return
        if key == Qt.Key.Key_Escape:
            self.exit_fullscreen.emit()
            event.accept()
            return
        super().keyPressEvent(event)


class EmbeddedPlayerWidget(QWidget):
    """Full-window native cinema player with floating overlay controls (video never resizes)."""

    back_requested = Signal()
    prev_requested = Signal()
    next_requested = Signal()
    open_mpv_requested = Signal()
    fullscreen_requested = Signal(bool)
    playback_error = Signal(str)

    TOP_BAR_H = 54
    BOTTOM_BAR_H = 86

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setStyleSheet("background-color: #000000;")
        self._seeking = False
        self._duration = 0
        self._is_fullscreen = False
        self._controls_hidden = False

        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.setInterval(2500)
        self._hide_timer.timeout.connect(self._auto_hide_controls)

        self.setMouseTracking(True)

        self.media_player = QMediaPlayer(self)
        self.audio_output = QAudioOutput(self)
        self.audio_output.setVolume(0.85)
        self.media_player.setAudioOutput(self.audio_output)

        # Full-bleed video canvas occupies 100% of this widget at all times
        self.canvas = _VideoCanvas(self)
        self.media_player.setVideoOutput(self.canvas.video_item)

        # Floating TOP overlay bar
        self.top_bar = QWidget(self)
        self.top_bar.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.top_bar.setStyleSheet(
            "background: qlineargradient(x1:0, y1:0, x2:0, y2:1, "
            "stop:0 rgba(10, 10, 14, 225), stop:1 rgba(10, 10, 14, 0));"
        )
        top_lay = QHBoxLayout(self.top_bar)
        top_lay.setContentsMargins(16, 10, 16, 12)
        top_lay.setSpacing(12)

        self.back_btn = TransparentPushButton(FluentIcon.RETURN, "К аниме", self.top_bar)
        self.back_btn.clicked.connect(self._on_back)
        top_lay.addWidget(self.back_btn)

        self.title_lbl = QLabel("", self.top_bar)
        self.title_lbl.setStyleSheet(
            "color: #f4f4f5; font-family: 'Segoe UI'; font-size: 14px; font-weight: 600; background: transparent;"
        )
        top_lay.addWidget(self.title_lbl, 1)

        self.pop_mpv_btn = TransparentPushButton(FluentIcon.SHARE, "Открыть в MPV", self.top_bar)
        self.pop_mpv_btn.clicked.connect(self._on_pop_mpv)
        top_lay.addWidget(self.pop_mpv_btn)

        # Floating BOTTOM overlay bar (timeline + controls)
        self.bottom_bar = QWidget(self)
        self.bottom_bar.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.bottom_bar.setStyleSheet(
            "background: qlineargradient(x1:0, y1:0, x2:0, y2:1, "
            "stop:0 rgba(10, 10, 14, 0), stop:0.35 rgba(10, 10, 14, 195), stop:1 rgba(10, 10, 14, 238));"
        )
        bar_lay = QVBoxLayout(self.bottom_bar)
        bar_lay.setContentsMargins(18, 16, 18, 10)
        bar_lay.setSpacing(6)

        # Seek slider row
        seek_row = QHBoxLayout()
        seek_row.setSpacing(10)

        self.time_cur_lbl = QLabel("00:00")
        self.time_cur_lbl.setStyleSheet("color: #e4e4e7; font-size: 12px; background: transparent;")
        seek_row.addWidget(self.time_cur_lbl)

        self.seek_slider = Slider(Qt.Orientation.Horizontal, self.bottom_bar)
        self.seek_slider.setRange(0, 1000)
        self.seek_slider.sliderPressed.connect(self._on_seek_start)
        self.seek_slider.sliderReleased.connect(self._on_seek_end)
        self.seek_slider.sliderMoved.connect(self._on_seek_move)
        seek_row.addWidget(self.seek_slider, 1)

        self.time_tot_lbl = QLabel("00:00")
        self.time_tot_lbl.setStyleSheet("color: #e4e4e7; font-size: 12px; background: transparent;")
        seek_row.addWidget(self.time_tot_lbl)

        bar_lay.addLayout(seek_row)

        # Buttons row
        btn_row = QHBoxLayout()
        btn_row.setSpacing(6)

        self.prev_btn = TransparentToolButton(FluentIcon.PAGE_LEFT, self.bottom_bar)
        self.prev_btn.setToolTip("Предыдущая серия")
        self.prev_btn.clicked.connect(self.prev_requested.emit)
        btn_row.addWidget(self.prev_btn)

        self.play_btn = TransparentToolButton(FluentIcon.PLAY, self.bottom_bar)
        self.play_btn.setToolTip("Пауза / Воспроизведение (Space)")
        self.play_btn.clicked.connect(self.toggle_play_pause)
        btn_row.addWidget(self.play_btn)

        self.next_btn = TransparentToolButton(FluentIcon.PAGE_RIGHT, self.bottom_bar)
        self.next_btn.setToolTip("Следующая серия")
        self.next_btn.clicked.connect(self.next_requested.emit)
        btn_row.addWidget(self.next_btn)

        btn_row.addStretch(1)

        self.mute_btn = TransparentToolButton(FluentIcon.VOLUME, self.bottom_bar)
        self.mute_btn.setToolTip("Выключить звук")
        self.mute_btn.clicked.connect(self._toggle_mute)
        btn_row.addWidget(self.mute_btn)

        self.vol_slider = Slider(Qt.Orientation.Horizontal, self.bottom_bar)
        self.vol_slider.setRange(0, 100)
        self.vol_slider.setValue(85)
        self.vol_slider.setFixedWidth(100)
        self.vol_slider.valueChanged.connect(self._on_volume_changed)
        btn_row.addWidget(self.vol_slider)

        self.fs_btn = TransparentToolButton(FluentIcon.FULL_SCREEN, self.bottom_bar)
        self.fs_btn.setToolTip("На весь экран (F / двойной клик)")
        self.fs_btn.clicked.connect(self.toggle_fullscreen)
        btn_row.addWidget(self.fs_btn)

        bar_lay.addLayout(btn_row)

        # Ensure floating overlays sit on top of the video canvas
        self.top_bar.raise_()
        self.bottom_bar.raise_()

        # Media signals
        self.media_player.positionChanged.connect(self._on_position_changed)
        self.media_player.durationChanged.connect(self._on_duration_changed)
        self.media_player.playbackStateChanged.connect(self._on_state_changed)
        self.media_player.mediaStatusChanged.connect(self._on_media_status)
        self.media_player.errorOccurred.connect(self._on_error)

        self.canvas.toggle_play.connect(self.toggle_play_pause)
        self.canvas.seek_delta.connect(self._seek_by)
        self.canvas.toggle_fullscreen.connect(self.toggle_fullscreen)
        self.canvas.exit_fullscreen.connect(self._exit_fullscreen_if_active)

        # Track mouse movement anywhere on player/video/overlays for auto-hide
        self.canvas.viewport().installEventFilter(self)
        self.top_bar.setMouseTracking(True)
        self.top_bar.installEventFilter(self)
        self.bottom_bar.setMouseTracking(True)
        self.bottom_bar.installEventFilter(self)

    def _layout_overlays(self) -> None:
        w, h = self.width(), self.height()
        if w <= 0 or h <= 0:
            return
        self.canvas.setGeometry(0, 0, w, h)
        self.top_bar.setGeometry(0, 0, w, self.TOP_BAR_H)
        self.bottom_bar.setGeometry(0, max(0, h - self.BOTTOM_BAR_H), w, self.BOTTOM_BAR_H)
        self.top_bar.raise_()
        self.bottom_bar.raise_()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._layout_overlays()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._layout_overlays()

    def play_url(self, url: str, title: str = "", has_prev: bool = False, has_next: bool = False) -> None:
        self.title_lbl.setText(title)
        self.prev_btn.setEnabled(has_prev)
        self.next_btn.setEnabled(has_next)
        self._duration = 0
        self.seek_slider.setValue(0)
        self.time_cur_lbl.setText("00:00")
        self.time_tot_lbl.setText("00:00")

        self._show_controls_and_arm_timer()
        self.media_player.setSource(QUrl(url))
        self.media_player.play()
        self.canvas.setFocus()
        self._layout_overlays()

    def stop(self) -> None:
        self._hide_timer.stop()
        if self._is_fullscreen:
            self.set_fullscreen_state(False)
            self.fullscreen_requested.emit(False)
        self.media_player.stop()
        self.media_player.setSource(QUrl())

    def set_fullscreen_state(self, is_fs: bool) -> None:
        self._is_fullscreen = is_fs
        self._show_controls_and_arm_timer()
        self._layout_overlays()

    def _show_controls_and_arm_timer(self) -> None:
        self._controls_hidden = False
        self.top_bar.setVisible(not self._is_fullscreen)
        self.bottom_bar.show()
        self.top_bar.raise_()
        self.bottom_bar.raise_()
        self.canvas.viewport().unsetCursor()
        self.unsetCursor()
        self._hide_timer.start()

    def _auto_hide_controls(self) -> None:
        if self._seeking:
            self._hide_timer.start()
            return
        if self.bottom_bar.underMouse() or (self.top_bar.isVisible() and self.top_bar.underMouse()):
            self._hide_timer.start()
            return
        self._controls_hidden = True
        self.top_bar.hide()
        self.bottom_bar.hide()
        if self._is_fullscreen:
            self.canvas.viewport().setCursor(Qt.CursorShape.BlankCursor)

    def eventFilter(self, obj, event) -> bool:
        if event.type() in (
            QEvent.Type.MouseMove,
            QEvent.Type.MouseButtonPress,
            QEvent.Type.KeyPress,
        ):
            self._show_controls_and_arm_timer()
        return super().eventFilter(obj, event)

    def toggle_fullscreen(self) -> None:
        target = not self._is_fullscreen
        self.set_fullscreen_state(target)
        self.fullscreen_requested.emit(target)

    def _exit_fullscreen_if_active(self) -> None:
        if self._is_fullscreen:
            self.set_fullscreen_state(False)
            self.fullscreen_requested.emit(False)

    def _on_back(self) -> None:
        self.stop()
        self.back_requested.emit()

    def toggle_play_pause(self) -> None:
        if self.media_player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self.media_player.pause()
        else:
            self.media_player.play()
        self._show_controls_and_arm_timer()

    def _seek_by(self, delta_ms: int) -> None:
        if self._duration <= 0:
            return
        pos = max(0, min(self._duration, self.media_player.position() + delta_ms))
        self.media_player.setPosition(pos)
        self._show_controls_and_arm_timer()

    def _on_seek_start(self) -> None:
        self._seeking = True

    def _on_seek_move(self, val: int) -> None:
        if self._duration > 0:
            ms = int((val / 1000.0) * self._duration)
            self.time_cur_lbl.setText(_fmt_time(ms))

    def _on_seek_end(self) -> None:
        if self._duration > 0:
            ms = int((self.seek_slider.value() / 1000.0) * self._duration)
            self.media_player.setPosition(ms)
        self._seeking = False
        self._hide_timer.start()

    def _on_position_changed(self, pos: int) -> None:
        if not self._seeking and self._duration > 0:
            self.seek_slider.setValue(int((pos / self._duration) * 1000))
            self.time_cur_lbl.setText(_fmt_time(pos))

    def _on_duration_changed(self, dur: int) -> None:
        self._duration = dur
        self.time_tot_lbl.setText(_fmt_time(dur))

    def _on_state_changed(self, state: QMediaPlayer.PlaybackState) -> None:
        if state == QMediaPlayer.PlaybackState.PlayingState:
            self.play_btn.setIcon(FluentIcon.PAUSE)
        else:
            self.play_btn.setIcon(FluentIcon.PLAY)

    def _on_media_status(self, status: QMediaPlayer.MediaStatus) -> None:
        if status == QMediaPlayer.MediaStatus.EndOfMedia and self.next_btn.isEnabled():
            self.next_requested.emit()

    def _on_error(self, _err, err_str: str) -> None:
        if err_str:
            self.playback_error.emit(err_str)

    def _toggle_mute(self) -> None:
        muted = not self.audio_output.isMuted()
        self.audio_output.setMuted(muted)
        self.mute_btn.setIcon(FluentIcon.MUTE if muted else FluentIcon.VOLUME)

    def _on_volume_changed(self, val: int) -> None:
        self.audio_output.setVolume(val / 100.0)
        if val == 0:
            self.mute_btn.setIcon(FluentIcon.MUTE)
        else:
            self.audio_output.setMuted(False)
            self.mute_btn.setIcon(FluentIcon.VOLUME)

    def _on_pop_mpv(self) -> None:
        self.media_player.pause()
        self._exit_fullscreen_if_active()
        self.open_mpv_requested.emit()
