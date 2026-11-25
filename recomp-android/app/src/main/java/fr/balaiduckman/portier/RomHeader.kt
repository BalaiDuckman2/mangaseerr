package fr.balaiduckman.portier

/** Ce qu'on sait d'une ROM après lecture de son en-tête. */
data class RomIdentity(
    val name: String,
    val code: String,
    /** Détails lisibles : région, révision, format. */
    val detail: String,
) {
    private val key get() = "$name $code".uppercase()
    fun matches(fragments: List<String>) = fragments.any { key.contains(it.uppercase()) }
}

/**
 * Lecture des en-têtes de cartouches, sans dépendance Android pour être testable.
 * [head] contient au moins les premiers 0x10200 octets du fichier (ou tout le fichier s'il est plus petit).
 */
object RomHeader {
    const val HEAD_SIZE = 0x10200

    val EXTENSIONS = setOf("z64", "n64", "v64", "sfc", "smc", "gb", "gbc", "gba", "bin", "cue", "iso", "chd")

    fun identify(fileName: String, head: ByteArray, size: Long): RomIdentity? {
        val ext = fileName.substringAfterLast('.', "").lowercase()
        n64(head)?.let { return it }
        return when (ext) {
            "sfc", "smc" -> snes(head, size)
            "gb", "gbc" -> gameBoy(head)
            "gba" -> gba(head)
            else -> null
        }
    }

    // ---- Nintendo 64 -------------------------------------------------------------

    /** Remet les 0x40 premiers octets dans l'ordre .z64 (gros-boutiste), selon le format détecté. */
    fun n64Normalize(head: ByteArray): Pair<ByteArray, String>? {
        if (head.size < 0x40) return null
        val b0 = head[0].toInt() and 0xFF
        val b1 = head[1].toInt() and 0xFF
        val b2 = head[2].toInt() and 0xFF
        val b3 = head[3].toInt() and 0xFF
        val out = ByteArray(0x40)
        return when {
            b0 == 0x80 && b1 == 0x37 && b2 == 0x12 && b3 == 0x40 -> {
                head.copyInto(out, 0, 0, 0x40); out to "z64"
            }
            b0 == 0x37 && b1 == 0x80 && b2 == 0x40 && b3 == 0x12 -> {
                for (i in 0 until 0x40 step 2) { out[i] = head[i + 1]; out[i + 1] = head[i] }
                out to "v64"
            }
            b0 == 0x40 && b1 == 0x12 && b2 == 0x37 && b3 == 0x80 -> {
                for (i in 0 until 0x40 step 4) {
                    out[i] = head[i + 3]; out[i + 1] = head[i + 2]; out[i + 2] = head[i + 1]; out[i + 3] = head[i]
                }
                out to "n64"
            }
            else -> null
        }
    }

    private fun n64(head: ByteArray): RomIdentity? {
        val (h, format) = n64Normalize(head) ?: return null
        val name = ascii(h, 0x20, 20)
        val code = ascii(h, 0x3B, 4)
        val region = if (code.length == 4) region(code[3]) else "?"
        val rev = h[0x3F].toInt() and 0xFF
        return RomIdentity(name, code, "N64 · $region · rév. 1.$rev · format .$format")
    }

    fun region(c: Char): String = when (c) {
        'E' -> "USA"
        'J' -> "Japon"
        'P', 'X', 'Y' -> "Europe"
        'F' -> "France"
        'D' -> "Allemagne"
        'S' -> "Espagne"
        'I' -> "Italie"
        'U' -> "Australie"
        'A' -> "Asie"
        else -> "région $c"
    }

    // ---- Super Nintendo ----------------------------------------------------------

    private fun snes(head: ByteArray, size: Long): RomIdentity? {
        val copier = if (size % 1024 == 512L) 512 else 0
        for ((base, map) in listOf(0x7FC0 to "LoROM", 0xFFC0 to "HiROM")) {
            val at = copier + base
            if (head.size < at + 0x20) continue
            val checksum = u16(head, at + 0x1E)
            val complement = u16(head, at + 0x1C)
            if (checksum xor complement != 0xFFFF) continue
            val title = ascii(head, at, 21)
            if (title.isEmpty()) continue
            val country = head[at + 0x19].toInt() and 0xFF
            val region = when (country) { 0 -> "Japon"; 1 -> "USA"; 2 -> "Europe"; else -> "pays $country" }
            val rev = head[at + 0x1B].toInt() and 0xFF
            val header = if (copier > 0) " · en-tête copieur" else ""
            return RomIdentity(title, "", "SNES · $region · rév. 1.$rev · $map$header")
        }
        return null
    }

    // ---- Game Boy / Game Boy Advance ---------------------------------------------

    private fun gameBoy(head: ByteArray): RomIdentity? {
        if (head.size < 0x150) return null
        val title = ascii(head, 0x134, 16)
        if (title.isEmpty()) return null
        val color = (head[0x143].toInt() and 0xFF) == 0x80 || (head[0x143].toInt() and 0xFF) == 0xC0
        val region = if (head[0x14A].toInt() == 0) "Japon" else "hors Japon"
        return RomIdentity(title, "", "${if (color) "Game Boy Color" else "Game Boy"} · $region")
    }

    private fun gba(head: ByteArray): RomIdentity? {
        if (head.size < 0xC0) return null
        val title = ascii(head, 0xA0, 12)
        val code = ascii(head, 0xAC, 4)
        if (title.isEmpty() && code.isEmpty()) return null
        val region = if (code.length == 4) region(code[3]) else "?"
        return RomIdentity(title, code, "GBA · $region")
    }

    // ---- utilitaires --------------------------------------------------------------

    private fun u16(b: ByteArray, at: Int) = (b[at].toInt() and 0xFF) or ((b[at + 1].toInt() and 0xFF) shl 8)

    private fun ascii(b: ByteArray, at: Int, len: Int): String {
        val sb = StringBuilder()
        for (i in at until minOf(at + len, b.size)) {
            val c = b[i].toInt() and 0xFF
            if (c == 0) break
            sb.append(if (c in 0x20..0x7E) c.toChar() else ' ')
        }
        return sb.toString().trim()
    }
}
