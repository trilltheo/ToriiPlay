package com.trilltheo.toriiplay.data

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.async
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.withContext
import okhttp3.FormBody
import okhttp3.HttpUrl.Companion.toHttpUrl
import okhttp3.OkHttpClient
import okhttp3.Request
import org.json.JSONArray
import org.json.JSONObject
import java.util.concurrent.TimeUnit

object AnimeApi {
    private const val ANILIBRIA_BASE = "https://aniliberty.top"
    private const val ANILIBRIA_API = "$ANILIBRIA_BASE/api/v1"
    private const val ANIMEVOST_API = "https://api.animevost.org/v1"

    private val client: OkHttpClient = OkHttpClient.Builder()
        .connectTimeout(15, TimeUnit.SECONDS)
        .readTimeout(20, TimeUnit.SECONDS)
        .followRedirects(true)
        .build()

    private fun getString(url: String): String {
        val req = Request.Builder()
            .url(url)
            .header("User-Agent", "ToriiPlay-Android/1.0")
            .get()
            .build()
        client.newCall(req).execute().use { resp ->
            if (!resp.isSuccessful) error("HTTP ${resp.code}")
            return resp.body?.string().orEmpty()
        }
    }

    private fun postForm(url: String, params: Map<String, String>): String {
        val form = FormBody.Builder()
        params.forEach { (k, v) -> form.add(k, v) }
        val req = Request.Builder()
            .url(url)
            .header("User-Agent", "ToriiPlay-Android/1.0")
            .post(form.build())
            .build()
        client.newCall(req).execute().use { resp ->
            if (!resp.isSuccessful) error("HTTP ${resp.code}")
            return resp.body?.string().orEmpty()
        }
    }

    // ---------------- Public API ----------------

    suspend fun getOngoing(source: SourceId): List<AnimeItem> = withContext(Dispatchers.IO) {
        when (source) {
            SourceId.ANIMEVOST -> animevostOngoing()
            SourceId.ANILIBRIA, SourceId.ALL -> anilibriaOngoing()
        }
    }

    suspend fun search(query: String, source: SourceId): List<AnimeItem> = coroutineScope {
        val q = query.trim()
        if (q.isEmpty()) return@coroutineScope emptyList()

        when (source) {
            SourceId.ANILIBRIA -> withContext(Dispatchers.IO) { runCatching { anilibriaSearch(q) }.getOrDefault(emptyList()) }
            SourceId.ANIMEVOST -> withContext(Dispatchers.IO) { runCatching { animevostSearch(q) }.getOrDefault(emptyList()) }
            SourceId.ALL -> {
                val a1 = async(Dispatchers.IO) { runCatching { anilibriaSearch(q) }.getOrDefault(emptyList()) }
                val a2 = async(Dispatchers.IO) { runCatching { animevostSearch(q) }.getOrDefault(emptyList()) }
                a1.await() + a2.await()
            }
        }
    }

    suspend fun getEpisodes(anime: AnimeItem): List<EpisodeItem> = withContext(Dispatchers.IO) {
        when (anime.source) {
            SourceId.ANILIBRIA -> anilibriaEpisodes(anime.id)
            SourceId.ANIMEVOST -> animevostEpisodes(anime.id)
            SourceId.ALL -> emptyList()
        }
    }

    // ---------------- AniLibria (Aniliberty v1) ----------------

    private fun normalizeAnilibriaPoster(poster: JSONObject?): String {
        if (poster == null) return ""
        val opt = poster.optJSONObject("optimized")
        val raw = opt?.optString("preview").takeIf { !it.isNullOrBlank() }
            ?: poster.optString("preview").takeIf { !it.isNullOrBlank() }
            ?: opt?.optString("src").takeIf { !it.isNullOrBlank() }
            ?: poster.optString("src").takeIf { !it.isNullOrBlank() }
            ?: poster.optString("thumbnail").orEmpty()
        if (raw.isBlank()) return ""
        return when {
            raw.startsWith("http://") || raw.startsWith("https://") -> raw
            raw.startsWith("//") -> "https:$raw"
            raw.startsWith("/") -> "$ANILIBRIA_BASE$raw"
            else -> raw
        }
    }

    private fun parseAnilibriaReleases(jsonStr: String): List<AnimeItem> {
        val root = JSONObject(jsonStr)
        val arr = root.optJSONArray("data") ?: return emptyList()
        val out = ArrayList<AnimeItem>(arr.length())
        for (i in 0 until arr.length()) {
            val obj = arr.optJSONObject(i) ?: continue
            val id = obj.optInt("id", 0)
            if (id == 0) continue
            val nameObj = obj.optJSONObject("name")
            val title = nameObj?.optString("main").orEmpty().ifBlank { "Без названия" }
            val desc = obj.optString("description", "").orEmpty()
            val year = obj.optInt("year", 0).takeIf { it > 0 }
            val poster = normalizeAnilibriaPoster(obj.optJSONObject("poster"))
            out.add(
                AnimeItem(
                    id = id.toString(),
                    source = SourceId.ANILIBRIA,
                    title = title,
                    posterUrl = poster,
                    description = desc,
                    year = year,
                )
            )
        }
        return out
    }

    private fun anilibriaOngoing(): List<AnimeItem> {
        val url = "$ANILIBRIA_API/anime/catalog/releases".toHttpUrl().newBuilder()
            .addQueryParameter("limit", "28")
            .build()
            .toString()
        return parseAnilibriaReleases(getString(url))
    }

    private fun anilibriaSearch(query: String): List<AnimeItem> {
        val url = "$ANILIBRIA_API/anime/catalog/releases".toHttpUrl().newBuilder()
            .addQueryParameter("f[search]", query)
            .addQueryParameter("limit", "25")
            .build()
            .toString()
        return parseAnilibriaReleases(getString(url))
    }

    private fun anilibriaEpisodes(releaseId: String): List<EpisodeItem> {
        val url = "$ANILIBRIA_API/anime/releases/$releaseId?include=id,episodes"
        val root = JSONObject(getString(url))
        val eps = root.optJSONArray("episodes") ?: return emptyList()
        val out = ArrayList<EpisodeItem>(eps.length())
        for (i in 0 until eps.length()) {
            val ep = eps.optJSONObject(i) ?: continue
            val ordVal = ep.opt("ordinal")
            val ordinal = ordVal?.toString()?.removeSuffix(".0") ?: (i + 1).toString()
            val name = ep.optString("name", "").orEmpty().takeIf { it != "null" }.orEmpty()
            val streams = mutableListOf<VideoStream>()
            ep.optString("hls_1080", "").takeIf { it.startsWith("http") }?.let {
                streams.add(VideoStream(1080, "m3u8", it))
            }
            ep.optString("hls_720", "").takeIf { it.startsWith("http") }?.let {
                streams.add(VideoStream(720, "m3u8", it))
            }
            ep.optString("hls_480", "").takeIf { it.startsWith("http") }?.let {
                streams.add(VideoStream(480, "m3u8", it))
            }
            if (streams.isNotEmpty()) {
                out.add(EpisodeItem(ordinal = ordinal, title = name, streams = streams))
            }
        }
        return out
    }

    // ---------------- AnimeVost v1 ----------------

    private fun parseAnimevostItems(jsonStr: String): List<AnimeItem> {
        val root = JSONObject(jsonStr)
        val arr = root.optJSONArray("data") ?: return emptyList()
        val out = ArrayList<AnimeItem>(arr.length())
        for (i in 0 until arr.length()) {
            val obj = arr.optJSONObject(i) ?: continue
            val id = obj.optInt("id", 0)
            if (id == 0) continue
            val title = obj.optString("title", "Без названия")
            val desc = obj.optString("description", "")
                .replace("<br />", "\n")
                .replace("<br>", "\n")
                .replace(Regex("<[^>]*>"), "")
                .trim()
            val poster = obj.optString("urlImagePreview", "")
            val year = obj.optString("year", "").toIntOrNull()
            out.add(
                AnimeItem(
                    id = id.toString(),
                    source = SourceId.ANIMEVOST,
                    title = title,
                    posterUrl = poster,
                    description = desc,
                    year = year,
                )
            )
        }
        return out
    }

    private fun animevostOngoing(): List<AnimeItem> {
        val url = "$ANIMEVOST_API/last?page=1&quantity=24"
        return parseAnimevostItems(getString(url))
    }

    private fun animevostSearch(query: String): List<AnimeItem> {
        val body = postForm("$ANIMEVOST_API/search", mapOf("name" to query))
        return parseAnimevostItems(body)
    }

    private fun animevostEpisodes(releaseId: String): List<EpisodeItem> {
        val body = postForm("$ANIMEVOST_API/playlist", mapOf("id" to releaseId))
        val arr = JSONArray(body)
        val out = ArrayList<EpisodeItem>(arr.length())
        for (i in 0 until arr.length()) {
            val obj = arr.optJSONObject(i) ?: continue
            val name = obj.optString("name", "Серия ${i + 1}")
            val streams = mutableListOf<VideoStream>()
            obj.optString("hd", "").takeIf { it.startsWith("http") }?.let {
                streams.add(VideoStream(720, "mp4", it))
            }
            obj.optString("std", "").takeIf { it.startsWith("http") }?.let {
                streams.add(VideoStream(480, "mp4", it))
            }
            if (streams.isNotEmpty()) {
                val ord = Regex("\\d+").find(name)?.value ?: (i + 1).toString()
                out.add(EpisodeItem(ordinal = ord, title = name, streams = streams))
            }
        }
        // AnimeVost playlist can arrive unsorted; sort numerically by ordinal
        return out.sortedBy { it.ordinal.toIntOrNull() ?: Int.MAX_VALUE }
    }
}
