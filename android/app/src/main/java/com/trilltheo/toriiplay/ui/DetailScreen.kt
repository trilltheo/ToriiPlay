package com.trilltheo.toriiplay.ui

import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.focusable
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
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.GridItemSpan
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.itemsIndexed
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.ArrowBack
import androidx.compose.material.icons.rounded.Favorite
import androidx.compose.material.icons.rounded.FavoriteBorder
import androidx.compose.material.icons.rounded.PlayArrow
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.scale
import androidx.compose.ui.focus.onFocusChanged
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import coil.compose.AsyncImage
import com.trilltheo.toriiplay.data.AnimeItem
import com.trilltheo.toriiplay.data.EpisodeItem

@Composable
fun DetailScreen(
    anime: AnimeItem,
    episodes: List<EpisodeItem>,
    loading: Boolean,
    error: String?,
    watchedOrdinals: Set<String>,
    isFavorite: Boolean,
    isTvLayout: Boolean,
    onBack: () -> Unit,
    onToggleFavorite: () -> Unit,
    onPlayEpisode: (Int) -> Unit,
) {
    LazyVerticalGrid(
        columns = GridCells.Adaptive(minSize = if (isTvLayout) 118.dp else 96.dp),
        contentPadding = PaddingValues(bottom = 36.dp),
        horizontalArrangement = Arrangement.spacedBy(10.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp),
        modifier = Modifier
            .fillMaxSize()
            .background(BgObsidian),
    ) {
        // Hero header spanning full width
        item(span = { GridItemSpan(maxLineSpan) }) {
            Box(modifier = Modifier.fillMaxWidth()) {
                // Darkened backdrop poster
                AsyncImage(
                    model = anime.posterUrl,
                    contentDescription = null,
                    contentScale = ContentScale.Crop,
                    modifier = Modifier
                        .matchParentSize()
                        .alpha(0.24f),
                )
                Box(
                    modifier = Modifier
                        .matchParentSize()
                        .background(
                            Brush.verticalGradient(
                                colors = listOf(Color(0x88111113), BgObsidian)
                            )
                        )
                )

                Column(
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(horizontal = if (isTvLayout) 28.dp else 16.dp, vertical = 18.dp)
                ) {
                    FocusableButton(
                        text = "Назад",
                        icon = Icons.AutoMirrored.Rounded.ArrowBack,
                        onClick = onBack,
                        contentPadding = PaddingValues(horizontal = 12.dp, vertical = 7.dp),
                    )

                    Spacer(Modifier.height(18.dp))

                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.spacedBy(20.dp),
                    ) {
                        AsyncImage(
                            model = anime.posterUrl,
                            contentDescription = anime.title,
                            contentScale = ContentScale.Crop,
                            modifier = Modifier
                                .width(if (isTvLayout) 168.dp else 116.dp)
                                .height(if (isTvLayout) 240.dp else 168.dp)
                                .clip(RoundedCornerShape(12.dp))
                                .background(BgCard),
                        )

                        Column(modifier = Modifier.weight(1f)) {
                            Text(
                                text = anime.title,
                                color = TextPrimary,
                                fontSize = if (isTvLayout) 25.sp else 19.sp,
                                fontWeight = FontWeight.Bold,
                                maxLines = 2,
                                overflow = TextOverflow.Ellipsis,
                            )
                            Spacer(Modifier.height(6.dp))
                            val metaParts = buildList {
                                add(anime.source.label)
                                anime.year?.let { add(it.toString()) }
                                if (episodes.isNotEmpty()) add("${episodes.size} серий")
                            }
                            Text(
                                text = metaParts.joinToString("  ·  "),
                                color = TextSecondary,
                                fontSize = 13.sp,
                                fontWeight = FontWeight.SemiBold,
                            )
                            Spacer(Modifier.height(10.dp))
                            if (anime.description.isNotBlank()) {
                                Text(
                                    text = anime.description,
                                    color = Color(0xFFD4D4D8),
                                    fontSize = 13.sp,
                                    lineHeight = 19.sp,
                                    maxLines = if (isTvLayout) 5 else 4,
                                    overflow = TextOverflow.Ellipsis,
                                )
                            }
                            Spacer(Modifier.height(16.dp))
                            Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                                if (episodes.isNotEmpty()) {
                                    // Resume next unwatched or episode 1
                                    val firstIdx = episodes.indexOfFirst { it.ordinal !in watchedOrdinals }
                                        .takeIf { it >= 0 } ?: 0
                                    val btnLabel = if (firstIdx > 0) "Продолжить (${episodes[firstIdx].ordinal})" else "Смотреть"
                                    FocusableButton(
                                        text = btnLabel,
                                        icon = Icons.Rounded.PlayArrow,
                                        primary = true,
                                        onClick = { onPlayEpisode(firstIdx) },
                                    )
                                }
                                FocusableButton(
                                    text = if (isFavorite) "В избранном" else "В избранное",
                                    icon = if (isFavorite) Icons.Rounded.Favorite else Icons.Rounded.FavoriteBorder,
                                    active = isFavorite,
                                    onClick = onToggleFavorite,
                                )
                            }
                        }
                    }
                }
            }
        }

        // Episodes title
        item(span = { GridItemSpan(maxLineSpan) }) {
            Column(
                modifier = Modifier.padding(
                    horizontal = if (isTvLayout) 28.dp else 16.dp,
                    vertical = 8.dp,
                )
            ) {
                Text(
                    text = "Серии",
                    color = TextPrimary,
                    fontSize = 18.sp,
                    fontWeight = FontWeight.Bold,
                )
                if (loading) {
                    Spacer(Modifier.height(20.dp))
                    CircularProgressIndicator(color = AccentCrimson)
                } else if (!error.isNullOrBlank()) {
                    Spacer(Modifier.height(12.dp))
                    Text(error, color = Color(0xFFFCA5A5), fontSize = 14.sp)
                }
            }
        }

        // Episode tiles
        itemsIndexed(episodes) { idx, ep ->
            val isWatched = ep.ordinal in watchedOrdinals
            Box(
                modifier = Modifier.padding(
                    start = if (idx == 0) 0.dp else 0.dp,
                )
            ) {
                EpisodeTile(
                    label = "Серия ${ep.ordinal}" + if (isWatched) " ✓" else "",
                    watched = isWatched,
                    onClick = { onPlayEpisode(idx) },
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(horizontal = if (isTvLayout) 8.dp else 4.dp),
                )
            }
        }
    }
}

@Composable
private fun EpisodeTile(
    label: String,
    watched: Boolean,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
) {
    var focused by remember { mutableStateOf(false) }
    val scale by animateFloatAsState(if (focused) 1.05f else 1f, label = "epScale")

    val bg = when {
        focused -> AccentCrimson
        watched -> WatchedBg
        else -> BgCard
    }
    val border = when {
        focused -> Color.White
        watched -> WatchedBorder
        else -> BorderSubtle
    }
    val textColor = when {
        focused -> Color.White
        watched -> WatchedText
        else -> TextPrimary
    }

    Surface(
        modifier = modifier
            .scale(scale)
            .height(44.dp)
            .onFocusChanged { focused = it.isFocused }
            .clip(RoundedCornerShape(8.dp))
            .clickable(onClick = onClick)
            .focusable(),
        shape = RoundedCornerShape(8.dp),
        color = bg,
        border = BorderStroke(if (focused) 2.dp else 1.dp, border),
    ) {
        Box(contentAlignment = Alignment.Center) {
            Text(
                text = label,
                color = textColor,
                fontSize = 13.sp,
                fontWeight = FontWeight.SemiBold,
                maxLines = 1,
            )
        }
    }
}
