package fr.balaiduckman.portier

import android.content.Context
import android.net.Uri
import androidx.documentfile.provider.DocumentFile
import java.security.MessageDigest

data class ScannedRom(
    val uri: Uri,
    val fileName: String,
    /** Chemin lisible, ex. « Roms/n64/Super Mario 64.z64 ». */
    val path: String,
    val size: Long,
    val identity: RomIdentity?,
)

/** Parcourt le dossier des ROMs choisi par l'utilisateur (accès SAF, lecture seule). */
class RomScanner(private val context: Context) {

    /** Renvoie les ROMs trouvées pour chaque console demandée. */
    fun scan(treeUri: Uri, consoles: Set<String>): Map<String, List<ScannedRom>> {
        val root = DocumentFile.fromTreeUri(context, treeUri) ?: return emptyMap()
        val rootName = root.name ?: "Roms"
        val subdirs = root.listFiles().filter { it.isDirectory }
        val result = mutableMapOf<String, List<ScannedRom>>()
        for (console in consoles) {
            val wanted = Catalog.folders(console)
            val dirs = subdirs.filter { d -> wanted.any { it.equals(d.name, ignoreCase = true) } }
            result[console] = dirs.flatMap { dir ->
                dir.listFiles()
                    .filter { it.isFile && (it.name ?: "").substringAfterLast('.', "").lowercase() in RomHeader.EXTENSIONS }
                    .map { f -> read(f, "$rootName/${dir.name}/${f.name}") }
            }.sortedBy { it.fileName.lowercase() }
        }
        return result
    }

    private fun read(file: DocumentFile, path: String): ScannedRom {
        val name = file.name ?: "?"
        val identity = try {
            context.contentResolver.openInputStream(file.uri)?.use { input ->
                val buf = ByteArray(RomHeader.HEAD_SIZE)
                var n = 0
                while (n < buf.size) {
                    val r = input.read(buf, n, buf.size - n)
                    if (r < 0) break
                    n += r
                }
                RomHeader.identify(name, buf.copyOf(n), file.length())
            }
        } catch (e: Exception) {
            null
        }
        return ScannedRom(file.uri, name, path, file.length(), identity)
    }

    fun sha1(uri: Uri): String? = try {
        val md = MessageDigest.getInstance("SHA-1")
        context.contentResolver.openInputStream(uri)?.use { input ->
            val buf = ByteArray(1 shl 16)
            while (true) {
                val r = input.read(buf)
                if (r < 0) break
                md.update(buf, 0, r)
            }
        }
        md.digest().joinToString("") { "%02x".format(it) }
    } catch (e: Exception) {
        null
    }
}
