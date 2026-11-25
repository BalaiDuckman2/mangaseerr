package fr.balaiduckman.portier

import android.content.Context
import org.json.JSONObject

class Prefs(context: Context) {
    private val p = context.getSharedPreferences("portier", Context.MODE_PRIVATE)

    var romsTree: String?
        get() = p.getString("roms_tree", null)
        set(v) = p.edit().putString("roms_tree", v).apply()

    var token: String
        get() = p.getString("github_token", "") ?: ""
        set(v) = p.edit().putString("github_token", v.trim()).apply()

    var includePrerelease: Boolean
        get() = p.getBoolean("include_pre", true)
        set(v) = p.edit().putBoolean("include_pre", v).apply()

    /** URL d'un catalogue JSON distant (facultatif) qui remplace celui intégré à l'app. */
    var catalogUrl: String
        get() = p.getString("catalog_url", "") ?: ""
        set(v) = p.edit().putString("catalog_url", v.trim()).apply()

    var catalogCache: String?
        get() = p.getString("catalog_cache", null)
        set(v) = p.edit().putString("catalog_cache", v).apply()

    fun installedTag(id: String): String? = p.getString("tag_$id", null)
    fun setInstalledTag(id: String, tag: String) = p.edit().putString("tag_$id", tag).apply()

    fun packageOf(id: String): String? = p.getString("pkg_$id", null)
    fun setPackage(id: String, pkg: String) = p.edit().putString("pkg_$id", pkg).apply()

    /** Releases mémorisées pour ne pas épuiser la limite de l'API GitHub. */
    fun cachedReleases(): Pair<Long, Map<String, Release>> {
        val raw = p.getString("releases", null) ?: return 0L to emptyMap()
        return try {
            val o = JSONObject(raw)
            val items = o.getJSONObject("items")
            o.getLong("at") to items.keys().asSequence().associateWith { Release.fromJson(items.getJSONObject(it)) }
        } catch (e: Exception) {
            0L to emptyMap()
        }
    }

    fun saveReleases(map: Map<String, Release>) {
        val items = JSONObject()
        map.forEach { (k, v) -> items.put(k, v.toJson()) }
        p.edit().putString("releases", JSONObject().put("at", System.currentTimeMillis()).put("items", items).toString()).apply()
    }
}
