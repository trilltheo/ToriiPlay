package com.trilltheo.toriiplay.data

enum class SourceId(val id: String, val label: String) {
    ALL("all", "Все (AniLibria + AnimeVost)"),
    ANILIBRIA("anilibria", "AniLibria"),
    ANIMEVOST("animevost", "AnimeVost");

    companion object {
        fun fromId(id: String): SourceId = entries.firstOrNull { it.id == id } ?: ALL
    }
}

data class VideoStream(
    val quality: Int,
    val type: String,
    val url: String,
)

data class EpisodeItem(
    val ordinal: String,
    val title: String,
    val streams: List<VideoStream>,
)

data class AnimeItem(
    val id: String,
    val source: SourceId,
    val title: String,
    val posterUrl: String,
    val description: String = "",
    val year: Int? = null,
    val lastEpisode: String? = null,
) {
    val key: String get() = "${source.id}:$id"
}

enum class PlayerMode(val id: String, val label: String) {
    BUILTIN("builtin", "Встроенный (ExoPlayer)"),
    EXTERNAL("external", "Сторонний (VLC / MPV / Vimu)");

    companion object {
        fun fromId(id: String): PlayerMode = entries.firstOrNull { it.id == id } ?: BUILTIN
    }
}

data class AppSettings(
    val defaultSource: SourceId = SourceId.ALL,
    val preferredQuality: Int = 0, // 0 = Auto (max), 1080, 720, 480
    val playerMode: PlayerMode = PlayerMode.BUILTIN,
)
