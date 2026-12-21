package com.trilltheo.toriiplay.data

import android.content.Context
import org.json.JSONArray
import org.json.JSONObject
import java.io.File

class LocalStore(context: Context) {
    private val file = File(context.filesDir, "toriiplay_state.json")

    private var root: JSONObject = load()

    private fun load(): JSONObject {
        if (file.isFile) {
            runCatching {
                return JSONObject(file.readText(Charsets.UTF_8))
            }
        }
        return JSONObject()
    }

    private fun save() {
        runCatching {
            file.writeText(root.toString(2), Charsets.UTF_8)
        }
    }

    fun getSettings(): AppSettings {
        val s = root.optJSONObject("settings") ?: return AppSettings()
        return AppSettings(
            defaultSource = SourceId.fromId(s.optString("defaultSource", "all")),
            preferredQuality = s.optInt("preferredQuality", 0),
            playerMode = PlayerMode.fromId(s.optString("playerMode", "builtin")),
        )
    }

    fun saveSettings(settings: AppSettings) {
        val obj = JSONObject()
        obj.put("defaultSource", settings.defaultSource.id)
        obj.put("preferredQuality", settings.preferredQuality)
        obj.put("playerMode", settings.playerMode.id)
        root.put("settings", obj)
        save()
    }

    fun getFavorites(): List<AnimeItem> = readAnimeArray("favorites")

    fun isFavorite(key: String): Boolean = getFavorites().any { it.key == key }

    fun toggleFavorite(anime: AnimeItem): Boolean {
        val list = getFavorites().toMutableList()
        val removed = list.removeAll { it.key == anime.key }
        if (!removed) list.add(0, anime)
        writeAnimeArray("favorites", list)
        return !removed
    }

    fun getHistory(): List<AnimeItem> = readAnimeArray("history")

    fun getWatched(animeKey: String): Set<String> {
        val map = root.optJSONObject("watched") ?: return emptySet()
        val arr = map.optJSONArray(animeKey) ?: return emptySet()
        val set = mutableSetOf<String>()
        for (i in 0 until arr.length()) {
            set.add(arr.optString(i))
        }
        return set
    }

    fun markWatched(anime: AnimeItem, episodeOrdinal: String): Set<String> {
        val map = root.optJSONObject("watched") ?: JSONObject().also { root.put("watched", it) }
        val current = getWatched(anime.key).toMutableSet()
        current.add(episodeOrdinal)
        val arr = JSONArray()
        current.forEach { arr.put(it) }
        map.put(anime.key, arr)

        val hist = getHistory().toMutableList()
        hist.removeAll { it.key == anime.key }
        hist.add(0, anime.copy(lastEpisode = episodeOrdinal))
        writeAnimeArray("history", hist.take(40))
        return current
    }

    fun clearHistory() {
        root.put("history", JSONArray())
        save()
    }

    private fun readAnimeArray(field: String): List<AnimeItem> {
        val arr = root.optJSONArray(field) ?: return emptyList()
        val out = ArrayList<AnimeItem>(arr.length())
        for (i in 0 until arr.length()) {
            val o = arr.optJSONObject(i) ?: continue
            out.add(
                AnimeItem(
                    id = o.optString("id"),
                    source = SourceId.fromId(o.optString("source", "anilibria")),
                    title = o.optString("title"),
                    posterUrl = o.optString("posterUrl"),
                    description = o.optString("description"),
                    year = o.optInt("year", 0).takeIf { it > 0 },
                    lastEpisode = o.optString("lastEpisode", "").takeIf { it.isNotBlank() },
                )
            )
        }
        return out
    }

    private fun writeAnimeArray(field: String, list: List<AnimeItem>) {
        val arr = JSONArray()
        for (a in list) {
            val o = JSONObject()
            o.put("id", a.id)
            o.put("source", a.source.id)
            o.put("title", a.title)
            o.put("posterUrl", a.posterUrl)
            o.put("description", a.description)
            if (a.year != null) o.put("year", a.year)
            if (a.lastEpisode != null) o.put("lastEpisode", a.lastEpisode)
            arr.put(o)
        }
        root.put(field, arr)
        save()
    }
}
