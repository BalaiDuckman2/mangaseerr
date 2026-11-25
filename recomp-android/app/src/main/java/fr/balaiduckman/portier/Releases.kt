package fr.balaiduckman.portier

import org.json.JSONArray
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL

data class Release(
    val tag: String,
    val name: String,
    val publishedAt: String,
    val prerelease: Boolean,
    val apkName: String,
    val apkUrl: String,
    val apkSize: Long,
    val htmlUrl: String,
    val notes: String,
) {
    fun toJson(): JSONObject = JSONObject()
        .put("tag", tag).put("name", name).put("publishedAt", publishedAt).put("prerelease", prerelease)
        .put("apkName", apkName).put("apkUrl", apkUrl).put("apkSize", apkSize)
        .put("htmlUrl", htmlUrl).put("notes", notes)

    companion object {
        fun fromJson(o: JSONObject) = Release(
            o.getString("tag"), o.optString("name"), o.optString("publishedAt"), o.optBoolean("prerelease"),
            o.getString("apkName"), o.getString("apkUrl"), o.optLong("apkSize"), o.optString("htmlUrl"),
            o.optString("notes"),
        )
    }
}

class GitHubException(message: String) : Exception(message)

object Releases {

    /**
     * Note un nom d'APK pour un appareil arm64 (le Thor). Renvoie null si ce n'est pas un APK.
     * Un nom qui cite à la fois arm64 et x86_64 est un APK multi-architecture : il convient.
     */
    fun score(name: String): Int? {
        val n = name.lowercase()
        if (!n.endsWith(".apk")) return null
        var s = 0
        val arm64 = n.contains("arm64") || n.contains("aarch64") || n.contains("v8a")
        if (arm64) s += 4
        if (!arm64 && (n.contains("x86") || n.contains("amd64"))) s -= 6
        if (n.contains("armeabi") || n.contains("v7a") || n.contains("armv7")) s -= 3
        if (n.contains("universal")) s += 1
        if (n.contains("debug")) s -= 1
        return s
    }

    fun pickApk(names: List<String>): String? =
        names.mapNotNull { n -> score(n)?.let { n to it } }.maxByOrNull { it.second }?.first

    /** Analyse la réponse de /repos/{repo}/releases et renvoie la release la plus récente qui a un APK. */
    fun parse(json: String, includePrerelease: Boolean): Release? {
        val arr = JSONArray(json)
        for (i in 0 until arr.length()) {
            val r = arr.getJSONObject(i)
            if (r.optBoolean("draft")) continue
            val pre = r.optBoolean("prerelease")
            if (pre && !includePrerelease) continue
            val assets = r.optJSONArray("assets") ?: continue
            val byName = (0 until assets.length()).associate { j ->
                val a = assets.getJSONObject(j)
                a.getString("name") to a
            }
            val apk = pickApk(byName.keys.toList()) ?: continue
            val a = byName.getValue(apk)
            return Release(
                tag = r.getString("tag_name"),
                name = r.optString("name").ifBlank { r.getString("tag_name") },
                publishedAt = r.optString("published_at"),
                prerelease = pre,
                apkName = apk,
                apkUrl = a.getString("browser_download_url"),
                apkSize = a.optLong("size"),
                htmlUrl = r.optString("html_url"),
                notes = r.optString("body").take(4000),
            )
        }
        return null
    }

    /** Appel réseau bloquant : à lancer hors du thread principal. */
    fun fetch(repo: String, token: String?, includePrerelease: Boolean): Release? {
        val conn = URL("https://api.github.com/repos/$repo/releases?per_page=15").openConnection() as HttpURLConnection
        conn.setRequestProperty("Accept", "application/vnd.github+json")
        conn.setRequestProperty("User-Agent", "Portier-Android")
        if (!token.isNullOrBlank()) conn.setRequestProperty("Authorization", "Bearer ${token.trim()}")
        conn.connectTimeout = 15_000
        conn.readTimeout = 20_000
        try {
            when (val code = conn.responseCode) {
                200 -> return parse(conn.inputStream.bufferedReader().readText(), includePrerelease)
                403, 429 -> throw GitHubException(
                    "Limite de l'API GitHub atteinte (60 requêtes/heure sans jeton). Ajoute un jeton dans les réglages ou réessaie plus tard."
                )
                404 -> throw GitHubException("Dépôt $repo introuvable sur GitHub.")
                else -> throw GitHubException("GitHub a répondu $code pour $repo.")
            }
        } finally {
            conn.disconnect()
        }
    }
}
