package com.trilltheo.toriiplay.ui

import android.app.Activity
import android.view.ViewGroup
import android.view.WindowManager
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.focusable
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.ArrowBack
import androidx.compose.material.icons.rounded.FastForward
import androidx.compose.material.icons.rounded.FastRewind
import androidx.compose.material.icons.rounded.Pause
import androidx.compose.material.icons.rounded.PlayArrow
import androidx.compose.material.icons.rounded.SkipNext
import androidx.compose.material.icons.rounded.SkipPrevious
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Slider
import androidx.compose.material3.SliderDefaults
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.input.key.Key
import androidx.compose.ui.input.key.KeyEventType
import androidx.compose.ui.input.key.key
import androidx.compose.ui.input.key.onPreviewKeyEvent
import androidx.compose.ui.input.key.type
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.core.view.WindowCompat
import androidx.core.view.WindowInsetsCompat
import androidx.core.view.WindowInsetsControllerCompat
import androidx.media3.common.MediaItem
import androidx.media3.common.Player
import androidx.media3.exoplayer.ExoPlayer
import androidx.media3.ui.PlayerView
import com.trilltheo.toriiplay.data.AnimeItem
import com.trilltheo.toriiplay.data.EpisodeItem
import com.trilltheo.toriiplay.data.VideoStream
import kotlinx.coroutines.delay

private fun formatMs(ms: Long): String {
    if (ms <= 0L) return "00:00"
    val totalSec = ms / 1000
    val h = totalSec / 3600
    val m = (totalSec % 3600) / 60
    val s = totalSec % 60
    return if (h > 0) "%d:%02d:%02d".format(h, m, s) else "%02d:%02d".format(m, s)
}

@Composable
fun PlayerScreen(
    anime: AnimeItem,
    episodes: List<EpisodeItem>,
    episodeIndex: Int,
    preferredQuality: Int,
    onSelectEpisode: (Int) -> Unit,
    onBack: () -> Unit,
) {
    val context = LocalContext.current
    val activity = context as? Activity
    val episode = episodes.getOrNull(episodeIndex) ?: return

    var selectedStream by remember(episodeIndex) {
        val pick = if (preferredQuality > 0) {
            episode.streams.firstOrNull { it.quality == preferredQuality } ?: episode.streams.first()
        } else {
            episode.streams.first()
        }
        mutableStateOf(pick)
    }

    var isPlaying by remember { mutableStateOf(true) }
    var isBuffering by remember { mutableStateOf(true) }
    var positionMs by remember { mutableLongStateOf(0L) }
    var durationMs by remember { mutableLongStateOf(0L) }
    var overlayVisible by remember { mutableStateOf(true) }
    var lastInteraction by remember { mutableLongStateOf(System.currentTimeMillis()) }

    val rootFocus = remember { FocusRequester() }
    val playBtnFocus = remember { FocusRequester() }

    val exoPlayer = remember {
        ExoPlayer.Builder(context).build().apply {
            playWhenReady = true
        }
    }

    // Immersive fullscreen + keep screen awake
    DisposableEffect(Unit) {
        activity?.window?.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        val controller = activity?.window?.let { WindowCompat.getInsetsController(it, it.decorView) }
        controller?.systemBarsBehavior = WindowInsetsControllerCompat.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE
        controller?.hide(WindowInsetsCompat.Type.systemBars())

        onDispose {
            activity?.window?.clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
            controller?.show(WindowInsetsCompat.Type.systemBars())
            exoPlayer.release()
        }
    }

    // Load media when stream changes
    LaunchedEffect(selectedStream.url) {
        val resumePos = if (exoPlayer.currentPosition > 0 && durationMs > 0) exoPlayer.currentPosition else 0L
        exoPlayer.setMediaItem(MediaItem.fromUri(selectedStream.url))
        exoPlayer.prepare()
        if (resumePos > 0L && episode.streams.any { it.url == selectedStream.url }) {
            // Only keep position if switching quality within same episode
        }
        exoPlayer.playWhenReady = true
    }

    // Listen to player events
    DisposableEffect(exoPlayer, episodeIndex, episodes.size) {
        val listener = object : Player.Listener {
            override fun onIsPlayingChanged(playing: Boolean) {
                isPlaying = playing
            }

            override fun onPlaybackStateChanged(state: Int) {
                isBuffering = state == Player.STATE_BUFFERING
                if (state == Player.STATE_ENDED && episodeIndex < episodes.lastIndex) {
                    onSelectEpisode(episodeIndex + 1)
                }
            }
        }
        exoPlayer.addListener(listener)
        onDispose { exoPlayer.removeListener(listener) }
    }

    // Poll position & auto-hide overlay
    LaunchedEffect(Unit) {
        while (true) {
            positionMs = exoPlayer.currentPosition.coerceAtLeast(0L)
            durationMs = exoPlayer.duration.coerceAtLeast(0L)
            if (overlayVisible && isPlaying && System.currentTimeMillis() - lastInteraction > 3800L) {
                overlayVisible = false
            }
            delay(400L)
        }
    }

    LaunchedEffect(overlayVisible) {
        if (overlayVisible) {
            runCatching { playBtnFocus.requestFocus() }
        } else {
            runCatching { rootFocus.requestFocus() }
        }
    }

    fun touchOverlay() {
        overlayVisible = true
        lastInteraction = System.currentTimeMillis()
    }

    BackHandler {
        if (overlayVisible) {
            overlayVisible = false
        } else {
            onBack()
        }
    }

    Box(
        modifier = Modifier
            .fillMaxSize()
            .background(Color.Black)
            .focusRequester(rootFocus)
            .focusable()
            .onPreviewKeyEvent { ev ->
                if (ev.type != KeyEventType.KeyDown) return@onPreviewKeyEvent false
                when (ev.key) {
                    Key.DirectionCenter, Key.Enter, Key.Spacebar -> {
                        if (!overlayVisible) {
                            if (exoPlayer.isPlaying) exoPlayer.pause() else exoPlayer.play()
                            touchOverlay()
                            true
                        } else {
                            lastInteraction = System.currentTimeMillis()
                            false // let focused overlay button handle click
                        }
                    }
                    Key.DirectionLeft -> {
                        if (!overlayVisible) {
                            exoPlayer.seekTo((exoPlayer.currentPosition - 10_000L).coerceAtLeast(0L))
                            touchOverlay()
                            true
                        } else {
                            lastInteraction = System.currentTimeMillis()
                            false
                        }
                    }
                    Key.DirectionRight -> {
                        if (!overlayVisible) {
                            val max = if (durationMs > 0) durationMs else Long.MAX_VALUE
                            exoPlayer.seekTo((exoPlayer.currentPosition + 10_000L).coerceAtMost(max))
                            touchOverlay()
                            true
                        } else {
                            lastInteraction = System.currentTimeMillis()
                            false
                        }
                    }
                    Key.DirectionUp, Key.DirectionDown -> {
                        if (!overlayVisible) {
                            touchOverlay()
                            true
                        } else {
                            lastInteraction = System.currentTimeMillis()
                            false
                        }
                    }
                    Key.MediaPlayPause -> {
                        if (exoPlayer.isPlaying) exoPlayer.pause() else exoPlayer.play()
                        touchOverlay()
                        true
                    }
                    else -> false
                }
            }
            .clickable(
                interactionSource = remember { MutableInteractionSource() },
                indication = null,
            ) {
                if (overlayVisible) {
                    overlayVisible = false
                } else {
                    touchOverlay()
                }
            }
    ) {
        // Full-bleed ExoPlayer surface (video NEVER resizes when overlay appears)
        AndroidView(
            factory = { ctx ->
                PlayerView(ctx).apply {
                    player = exoPlayer
                    useController = false
                    layoutParams = ViewGroup.LayoutParams(
                        ViewGroup.LayoutParams.MATCH_PARENT,
                        ViewGroup.LayoutParams.MATCH_PARENT,
                    )
                }
            },
            modifier = Modifier.fillMaxSize(),
        )

        if (isBuffering) {
            CircularProgressIndicator(
                color = AccentCrimson,
                modifier = Modifier.align(Alignment.Center),
            )
        }

        // Floating top + bottom cinema overlays
        if (overlayVisible) {
            // Top overlay
            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .align(Alignment.TopCenter)
                    .background(
                        Brush.verticalGradient(listOf(Color(0xDD0A0A0E), Color.Transparent))
                    )
                    .padding(horizontal = 24.dp, vertical = 18.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.SpaceBetween,
            ) {
                Row(
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(14.dp),
                ) {
                    FocusableButton(
                        text = "Назад",
                        icon = Icons.AutoMirrored.Rounded.ArrowBack,
                        onClick = onBack,
                        contentPadding = PaddingValues(horizontal = 12.dp, vertical = 7.dp),
                    )
                    Column {
                        Text(
                            text = anime.title,
                            color = TextPrimary,
                            fontSize = 16.sp,
                            fontWeight = FontWeight.Bold,
                        )
                        Text(
                            text = "Серия ${episode.ordinal}" +
                                if (episode.title.isNotBlank()) " — ${episode.title}" else "",
                            color = TextSecondary,
                            fontSize = 12.sp,
                        )
                    }
                }

                // Quality chips
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    episode.streams.forEach { st: VideoStream ->
                        FocusableButton(
                            text = "${st.quality}p",
                            active = selectedStream.url == st.url,
                            onClick = {
                                val pos = exoPlayer.currentPosition
                                selectedStream = st
                                exoPlayer.setMediaItem(MediaItem.fromUri(st.url))
                                exoPlayer.prepare()
                                exoPlayer.seekTo(pos)
                                exoPlayer.playWhenReady = true
                                lastInteraction = System.currentTimeMillis()
                            },
                            contentPadding = PaddingValues(horizontal = 10.dp, vertical = 6.dp),
                        )
                    }
                }
            }

            // Bottom overlay (timeline + controls)
            Column(
                modifier = Modifier
                    .fillMaxWidth()
                    .align(Alignment.BottomCenter)
                    .background(
                        Brush.verticalGradient(
                            listOf(Color.Transparent, Color(0xCC0A0A0E), Color(0xEE0A0A0E))
                        )
                    )
                    .padding(horizontal = 24.dp, vertical = 16.dp)
            ) {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Text(formatMs(positionMs), color = TextPrimary, fontSize = 12.sp)
                    Spacer(Modifier.width(10.dp))
                    val progress = if (durationMs > 0) (positionMs.toFloat() / durationMs.toFloat()).coerceIn(0f, 1f) else 0f
                    Slider(
                        value = progress,
                        onValueChange = { frac ->
                            if (durationMs > 0) {
                                exoPlayer.seekTo((frac * durationMs).toLong())
                            }
                            lastInteraction = System.currentTimeMillis()
                        },
                        modifier = Modifier.weight(1f),
                        colors = SliderDefaults.colors(
                            thumbColor = AccentCrimson,
                            activeTrackColor = AccentCrimson,
                            inactiveTrackColor = Color(0x44FFFFFF),
                        ),
                    )
                    Spacer(Modifier.width(10.dp))
                    Text(formatMs(durationMs), color = TextPrimary, fontSize = 12.sp)
                }

                Spacer(Modifier.height(6.dp))

                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.Center,
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    if (episodeIndex > 0) {
                        FocusableButton(
                            text = "Пред.",
                            icon = Icons.Rounded.SkipPrevious,
                            onClick = { onSelectEpisode(episodeIndex - 1) },
                            contentPadding = PaddingValues(horizontal = 12.dp, vertical = 8.dp),
                        )
                        Spacer(Modifier.width(10.dp))
                    }

                    FocusableButton(
                        text = "-10с",
                        icon = Icons.Rounded.FastRewind,
                        onClick = {
                            exoPlayer.seekTo((exoPlayer.currentPosition - 10_000L).coerceAtLeast(0L))
                            lastInteraction = System.currentTimeMillis()
                        },
                        contentPadding = PaddingValues(horizontal = 12.dp, vertical = 8.dp),
                    )

                    Spacer(Modifier.width(10.dp))

                    FocusableButton(
                        text = if (isPlaying) "Пауза" else "Играть",
                        icon = if (isPlaying) Icons.Rounded.Pause else Icons.Rounded.PlayArrow,
                        primary = true,
                        modifier = Modifier.focusRequester(playBtnFocus),
                        onClick = {
                            if (exoPlayer.isPlaying) exoPlayer.pause() else exoPlayer.play()
                            lastInteraction = System.currentTimeMillis()
                        },
                        contentPadding = PaddingValues(horizontal = 18.dp, vertical = 10.dp),
                    )

                    Spacer(Modifier.width(10.dp))

                    FocusableButton(
                        text = "+10с",
                        icon = Icons.Rounded.FastForward,
                        onClick = {
                            val max = if (durationMs > 0) durationMs else Long.MAX_VALUE
                            exoPlayer.seekTo((exoPlayer.currentPosition + 10_000L).coerceAtMost(max))
                            lastInteraction = System.currentTimeMillis()
                        },
                        contentPadding = PaddingValues(horizontal = 12.dp, vertical = 8.dp),
                    )

                    if (episodeIndex < episodes.lastIndex) {
                        Spacer(Modifier.width(10.dp))
                        FocusableButton(
                            text = "След.",
                            icon = Icons.Rounded.SkipNext,
                            onClick = { onSelectEpisode(episodeIndex + 1) },
                            contentPadding = PaddingValues(horizontal = 12.dp, vertical = 8.dp),
                        )
                    }
                }
            }
        }
    }
}
