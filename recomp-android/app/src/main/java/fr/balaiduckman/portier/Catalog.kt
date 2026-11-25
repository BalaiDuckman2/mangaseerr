package fr.balaiduckman.portier

import org.json.JSONObject

/** Un port natif publié sous forme d'APK dans les releases GitHub d'un dépôt. */
data class Port(
    val id: String,
    val title: String,
    val game: String,
    val console: String,
    val repo: String,
    val status: String,
    /** Fragments cherchés dans l'identité lue dans l'en-tête de la ROM (nom interne + code). */
    val match: List<String>,
    val rom: String,
    val setup: String,
    /** Nom de paquet Android, s'il est connu d'avance (sinon lu dans l'APK téléchargé). */
    val packageName: String?,
) {
    val verified get() = status == "verified"
    val githubUrl get() = "https://github.com/$repo"
}

object Catalog {
    const val ASSET = "catalog.json"

    fun parse(json: String): List<Port> {
        val ports = JSONObject(json).getJSONArray("ports")
        return (0 until ports.length()).map { i ->
            val o = ports.getJSONObject(i)
            val match = o.optJSONArray("match")
            Port(
                id = o.getString("id"),
                title = o.getString("title"),
                game = o.getString("game"),
                console = o.getString("console"),
                repo = o.getString("repo"),
                status = o.optString("status", "experimental"),
                match = if (match == null) emptyList() else (0 until match.length()).map { match.getString(it) },
                rom = o.optString("rom"),
                setup = o.optString("setup"),
                packageName = o.optString("package").ifBlank { null },
            )
        }
    }

    /** Noms de dossiers acceptés sous la racine des ROMs (comparés sans tenir compte de la casse). */
    fun folders(console: String): List<String> = when (console) {
        "n64" -> listOf("n64")
        "snes" -> listOf("snes", "sfc")
        "gba" -> listOf("gba")
        "gb" -> listOf("gb", "gbc")
        "gbc" -> listOf("gbc", "gb")
        "ps1" -> listOf("ps1", "psx")
        else -> emptyList()
    }

    fun consoleLabel(console: String): String = when (console) {
        "n64" -> "Nintendo 64"
        "snes" -> "Super Nintendo"
        "gba" -> "Game Boy Advance"
        "gb" -> "Game Boy"
        "gbc" -> "Game Boy Color"
        "ps1" -> "PlayStation"
        "xbla" -> "Xbox Live Arcade"
        else -> console.uppercase()
    }
}
