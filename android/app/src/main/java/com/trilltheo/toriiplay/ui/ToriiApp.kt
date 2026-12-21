package com.trilltheo.toriiplay.ui

import android.content.Intent
import android.net.Uri
import android.widget.Toast
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Favorite
import androidx.compose.material.icons.rounded.History
import androidx.compose.material.icons.rounded.Home
import androidx.compose.material.icons.rounded.Search
import androidx.compose.material.icons.rounded.Settings
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.trilltheo.toriiplay.data.AnimeApi
import com.trilltheo.toriiplay.data.AnimeItem
import com.trilltheo.toriiplay.data.EpisodeItem
import com.trilltheo.toriiplay.data.LocalStore
import com.trilltheo.toriiplay.data.PlayerMode
import com.trilltheo.toriiplay.data.SourceId
import kotlinx.coroutines.launch

private enum class NavTab(val label: String, val icon: ImageVector) {
    ONGOING("Онгоинги", Icons.Rounded.Home),
    SEARCH("Поиск", Icons.Rounded.Search),
    HISTORY("История", Icons.Rounded.History),
    FAVORITES("Избранное", Icons.Rounded.Favorite),
    SETTINGS("Настройки", Icons.Rounded.Settings),
}

@Composable
fun ToriiApp(store: LocalStore) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()

    var settings by remember { mutableStateOf(store.getSettings()) }
    var selectedTab by remember { mutableStateOf(NavTab.ONGOING) }
    var selectedSource by remember { mutableStateOf(settings.defaultSource) }

    // Catalog state
    var catalogItems by remember { mutableStateOf<List<AnimeItem>>(emptyList()) }
    var catalogLoading by remember { mutableStateOf(false) }
    var catalogError by remember { mutableStateOf<String?>(null) }
    var searchQuery by remember { mutableStateOf("") }

    // Detail & Player navigation state
    var activeAnime by remember { mutableStateOf<AnimeItem?>(null) }
    var episodes by remember { mutableStateOf<List<EpisodeItem>>(emptyList()) }
    var episodesLoading by remember { mutableStateOf(false) }
    var episodesError by remember { mutableStateOf<String?>(null) }
    var watchedOrdinals by remember { mutableStateOf<Set<String>>(emptySet()) }
    var isFavorite by remember { mutableStateOf(false) }
    var playingEpisodeIndex by remember { mutableIntStateOf(-1) }

    fun loadOngoing(src: SourceId) {
        scope.launch {
            catalogLoading = true
            catalogError = null
            runCatching { AnimeApi.getOngoing(src) }
                .onSuccess { catalogItems = it }
                .onFailure {
                    catalogItems = emptyList()
                    catalogError = "Ошибка загрузки: ${it.message}"
                }
            catalogLoading = false
        }
    }

    fun runSearch(query: String, src: SourceId) {
        val q = query.trim()
        if (q.isEmpty()) return
        scope.launch {
            catalogLoading = true
            catalogError = null
            runCatching { AnimeApi.search(q, src) }
                .onSuccess { catalogItems = it }
                .onFailure {
                    catalogItems = emptyList()
                    catalogError = "Ошибка поиска: ${it.message}"
                }
            catalogLoading = false
        }
    }

    fun openAnime(anime: AnimeItem) {
        activeAnime = anime
        episodes = emptyList()
        episodesLoading = true
        episodesError = null
        watchedOrdinals = store.getWatched(anime.key)
        isFavorite = store.isFavorite(anime.key)
        playingEpisodeIndex = -1

        scope.launch {
            runCatching { AnimeApi.getEpisodes(anime) }
                .onSuccess { episodes = it }
                .onFailure { episodesError = "Не удалось загрузить серии: ${it.message}" }
            episodesLoading = false
        }
    }

    fun launchExternalPlayer(anime: AnimeItem, ep: EpisodeItem) {
        val stream = if (settings.preferredQuality > 0) {
            ep.streams.firstOrNull { it.quality == settings.preferredQuality } ?: ep.streams.firstOrNull()
        } else {
            ep.streams.firstOrNull()
        } ?: return

        val mime = if (stream.type == "m3u8" || stream.url.contains(".m3u8")) {
            "application/x-mpegURL"
        } else {
            "video/*"
        }
        val title = "${anime.title} — Серия ${ep.ordinal}"
        val intent = Intent(Intent.ACTION_VIEW).apply {
            setDataAndType(Uri.parse(stream.url), mime)
            putExtra("title", title)
            addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        }
        runCatching {
            val chooser = Intent.createChooser(intent, "Открыть в плеере").apply {
                addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            }
            context.startActivity(chooser)
        }.onFailure {
            Toast.makeText(context, "Сторонний видеоплеер не найден", Toast.LENGTH_SHORT).show()
        }
    }

    fun playEpisode(index: Int) {
        val anime = activeAnime ?: return
        val ep = episodes.getOrNull(index) ?: return
        watchedOrdinals = store.markWatched(anime, ep.ordinal)
        if (settings.playerMode == PlayerMode.EXTERNAL) {
            launchExternalPlayer(anime, ep)
        } else {
            playingEpisodeIndex = index
        }
    }

    // Initial load
    LaunchedEffect(Unit) {
        loadOngoing(selectedSource)
    }

    // Fullscreen player takes over entire screen
    val curAnime = activeAnime
    if (curAnime != null && playingEpisodeIndex >= 0) {
        PlayerScreen(
            anime = curAnime,
            episodes = episodes,
            episodeIndex = playingEpisodeIndex,
            preferredQuality = settings.preferredQuality,
            onSelectEpisode = { idx -> playEpisode(idx) },
            onBack = { playingEpisodeIndex = -1 },
        )
        return
    }

    BackHandler(enabled = activeAnime != null) {
        activeAnime = null
    }

    BoxWithConstraints(
        modifier = Modifier
            .fillMaxSize()
            .background(BgObsidian)
    ) {
        val isTvLayout = maxWidth >= 600.dp

        if (isTvLayout) {
            // TV / Landscape: Left Navigation Rail + Content
            Row(modifier = Modifier.fillMaxSize()) {
                Column(
                    modifier = Modifier
                        .width(196.dp)
                        .fillMaxHeight()
                        .background(BgSurface)
                        .padding(horizontal = 12.dp, vertical = 18.dp),
                    verticalArrangement = Arrangement.spacedBy(6.dp),
                ) {
                    Text(
                        text = "ToriiPlay",
                        color = TextPrimary,
                        fontSize = 19.sp,
                        fontWeight = FontWeight.Bold,
                        modifier = Modifier.padding(horizontal = 10.dp, vertical = 6.dp),
                    )
                    Spacer(Modifier.height(8.dp))

                    NavTab.entries.forEach { tab ->
                        if (tab == NavTab.SETTINGS) {
                            Spacer(Modifier.weight(1f))
                        }
                        FocusableButton(
                            text = tab.label,
                            icon = tab.icon,
                            active = activeAnime == null && selectedTab == tab,
                            modifier = Modifier.fillMaxWidth(),
                            onClick = {
                                activeAnime = null
                                selectedTab = tab
                                when (tab) {
                                    NavTab.ONGOING -> loadOngoing(selectedSource)
                                    NavTab.HISTORY -> {
                                        catalogLoading = false
                                        catalogError = null
                                        catalogItems = store.getHistory()
                                    }
                                    NavTab.FAVORITES -> {
                                        catalogLoading = false
                                        catalogError = null
                                        catalogItems = store.getFavorites()
                                    }
                                    NavTab.SEARCH -> {
                                        if (searchQuery.isNotBlank()) runSearch(searchQuery, selectedSource)
                                        else catalogItems = emptyList()
                                    }
                                    NavTab.SETTINGS -> Unit
                                }
                            },
                            contentPadding = PaddingValues(horizontal = 12.dp, vertical = 10.dp),
                        )
                    }
                }

                Box(modifier = Modifier.weight(1f).fillMaxHeight()) {
                    MainContent(
                        activeAnime = activeAnime,
                        selectedTab = selectedTab,
                        selectedSource = selectedSource,
                        catalogItems = catalogItems,
                        catalogLoading = catalogLoading,
                        catalogError = catalogError,
                        searchQuery = searchQuery,
                        episodes = episodes,
                        episodesLoading = episodesLoading,
                        episodesError = episodesError,
                        watchedOrdinals = watchedOrdinals,
                        isFavorite = isFavorite,
                        settings = settings,
                        isTvLayout = true,
                        onSearchQueryChange = { searchQuery = it },
                        onSearchSubmit = { runSearch(searchQuery, selectedSource) },
                        onSourceChange = { src ->
                            selectedSource = src
                            if (selectedTab == NavTab.ONGOING) loadOngoing(src)
                            else if (selectedTab == NavTab.SEARCH && searchQuery.isNotBlank()) runSearch(searchQuery, src)
                        },
                        onAnimeClick = { openAnime(it) },
                        onBackFromDetail = { activeAnime = null },
                        onToggleFavorite = {
                            val a = activeAnime ?: return@MainContent
                            isFavorite = store.toggleFavorite(a)
                        },
                        onPlayEpisode = { playEpisode(it) },
                        onSettingsChange = { newSet ->
                            settings = newSet
                            selectedSource = newSet.defaultSource
                            store.saveSettings(newSet)
                        },
                        onClearHistory = {
                            store.clearHistory()
                            if (selectedTab == NavTab.HISTORY) catalogItems = emptyList()
                        },
                    )
                }
            }
        } else {
            // Phone Portrait: Content + Bottom Navigation Bar
            Column(modifier = Modifier.fillMaxSize()) {
                Box(modifier = Modifier.weight(1f).fillMaxWidth()) {
                    MainContent(
                        activeAnime = activeAnime,
                        selectedTab = selectedTab,
                        selectedSource = selectedSource,
                        catalogItems = catalogItems,
                        catalogLoading = catalogLoading,
                        catalogError = catalogError,
                        searchQuery = searchQuery,
                        episodes = episodes,
                        episodesLoading = episodesLoading,
                        episodesError = episodesError,
                        watchedOrdinals = watchedOrdinals,
                        isFavorite = isFavorite,
                        settings = settings,
                        isTvLayout = false,
                        onSearchQueryChange = { searchQuery = it },
                        onSearchSubmit = { runSearch(searchQuery, selectedSource) },
                        onSourceChange = { src ->
                            selectedSource = src
                            if (selectedTab == NavTab.ONGOING) loadOngoing(src)
                            else if (selectedTab == NavTab.SEARCH && searchQuery.isNotBlank()) runSearch(searchQuery, src)
                        },
                        onAnimeClick = { openAnime(it) },
                        onBackFromDetail = { activeAnime = null },
                        onToggleFavorite = {
                            val a = activeAnime ?: return@MainContent
                            isFavorite = store.toggleFavorite(a)
                        },
                        onPlayEpisode = { playEpisode(it) },
                        onSettingsChange = { newSet ->
                            settings = newSet
                            selectedSource = newSet.defaultSource
                            store.saveSettings(newSet)
                        },
                        onClearHistory = {
                            store.clearHistory()
                            if (selectedTab == NavTab.HISTORY) catalogItems = emptyList()
                        },
                    )
                }

                // Compact Bottom Bar
                Row(
                    modifier = Modifier
                        .fillMaxWidth()
                        .background(BgSurface)
                        .padding(horizontal = 8.dp, vertical = 8.dp),
                    horizontalArrangement = Arrangement.SpaceEvenly,
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    NavTab.entries.forEach { tab ->
                        FocusableButton(
                            text = "",
                            icon = tab.icon,
                            active = activeAnime == null && selectedTab == tab,
                            onClick = {
                                activeAnime = null
                                selectedTab = tab
                                when (tab) {
                                    NavTab.ONGOING -> loadOngoing(selectedSource)
                                    NavTab.HISTORY -> catalogItems = store.getHistory()
                                    NavTab.FAVORITES -> catalogItems = store.getFavorites()
                                    NavTab.SEARCH -> if (searchQuery.isNotBlank()) runSearch(searchQuery, selectedSource)
                                    NavTab.SETTINGS -> Unit
                                }
                            },
                            contentPadding = PaddingValues(horizontal = 12.dp, vertical = 8.dp),
                        )
                    }
                }
            }
        }
    }
}

@Composable
private fun MainContent(
    activeAnime: AnimeItem?,
    selectedTab: NavTab,
    selectedSource: SourceId,
    catalogItems: List<AnimeItem>,
    catalogLoading: Boolean,
    catalogError: String?,
    searchQuery: String,
    episodes: List<EpisodeItem>,
    episodesLoading: Boolean,
    episodesError: String?,
    watchedOrdinals: Set<String>,
    isFavorite: Boolean,
    settings: com.trilltheo.toriiplay.data.AppSettings,
    isTvLayout: Boolean,
    onSearchQueryChange: (String) -> Unit,
    onSearchSubmit: () -> Unit,
    onSourceChange: (SourceId) -> Unit,
    onAnimeClick: (AnimeItem) -> Unit,
    onBackFromDetail: () -> Unit,
    onToggleFavorite: () -> Unit,
    onPlayEpisode: (Int) -> Unit,
    onSettingsChange: (com.trilltheo.toriiplay.data.AppSettings) -> Unit,
    onClearHistory: () -> Unit,
) {
    if (activeAnime != null) {
        DetailScreen(
            anime = activeAnime,
            episodes = episodes,
            loading = episodesLoading,
            error = episodesError,
            watchedOrdinals = watchedOrdinals,
            isFavorite = isFavorite,
            isTvLayout = isTvLayout,
            onBack = onBackFromDetail,
            onToggleFavorite = onToggleFavorite,
            onPlayEpisode = onPlayEpisode,
        )
        return
    }

    when (selectedTab) {
        NavTab.SETTINGS -> SettingsScreen(
            settings = settings,
            isTvLayout = isTvLayout,
            onSettingsChange = onSettingsChange,
            onClearHistory = onClearHistory,
        )
        NavTab.ONGOING -> CatalogScreen(
            title = "Онгоинги",
            subtitle = "${if (selectedSource == SourceId.ANIMEVOST) "AnimeVost" else "AniLibria"} · ${catalogItems.size} релизов",
            items = catalogItems,
            loading = catalogLoading,
            error = catalogError,
            showSearchBar = false,
            searchQuery = searchQuery,
            onSearchQueryChange = onSearchQueryChange,
            onSearchSubmit = onSearchSubmit,
            selectedSource = selectedSource,
            onSourceChange = onSourceChange,
            onAnimeClick = onAnimeClick,
            isTvLayout = isTvLayout,
        )
        NavTab.SEARCH -> CatalogScreen(
            title = "Поиск",
            subtitle = if (catalogItems.isNotEmpty()) "Найдено: ${catalogItems.size}" else "Введите название аниме",
            items = catalogItems,
            loading = catalogLoading,
            error = catalogError,
            showSearchBar = true,
            searchQuery = searchQuery,
            onSearchQueryChange = onSearchQueryChange,
            onSearchSubmit = onSearchSubmit,
            selectedSource = selectedSource,
            onSourceChange = onSourceChange,
            onAnimeClick = onAnimeClick,
            isTvLayout = isTvLayout,
        )
        NavTab.HISTORY -> CatalogScreen(
            title = "История",
            subtitle = "${catalogItems.size} тайтлов",
            items = catalogItems,
            loading = false,
            error = null,
            showSearchBar = false,
            searchQuery = searchQuery,
            onSearchQueryChange = onSearchQueryChange,
            onSearchSubmit = onSearchSubmit,
            selectedSource = selectedSource,
            onSourceChange = onSourceChange,
            onAnimeClick = onAnimeClick,
            isTvLayout = isTvLayout,
        )
        NavTab.FAVORITES -> CatalogScreen(
            title = "Избранное",
            subtitle = "${catalogItems.size} тайтлов",
            items = catalogItems,
            loading = false,
            error = null,
            showSearchBar = false,
            searchQuery = searchQuery,
            onSearchQueryChange = onSearchQueryChange,
            onSearchSubmit = onSearchSubmit,
            selectedSource = selectedSource,
            onSourceChange = onSourceChange,
            onAnimeClick = onAnimeClick,
            isTvLayout = isTvLayout,
        )
    }
}
