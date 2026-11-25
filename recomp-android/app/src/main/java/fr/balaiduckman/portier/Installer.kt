package fr.balaiduckman.portier

import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.pm.PackageInstaller
import android.os.Build
import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.SharedFlow
import java.io.File
import java.net.HttpURLConnection
import java.net.URL

data class InstallResult(val portId: String, val success: Boolean, val message: String?)

object InstallEvents {
    private val _events = MutableSharedFlow<InstallResult>(extraBufferCapacity = 8)
    val events: SharedFlow<InstallResult> = _events
    fun emit(r: InstallResult) { _events.tryEmit(r) }
}

object Installer {
    const val EXTRA_PORT = "fr.balaiduckman.portier.PORT"

    /** Téléchargement bloquant avec progression (0..1, ou -1 si la taille est inconnue). */
    fun download(url: String, dest: File, onProgress: (Float) -> Unit) {
        dest.parentFile?.mkdirs()
        val tmp = File(dest.path + ".part")
        var current = url
        var conn: HttpURLConnection
        var redirects = 0
        while (true) {
            conn = URL(current).openConnection() as HttpURLConnection
            conn.instanceFollowRedirects = false
            conn.setRequestProperty("User-Agent", "Portier-Android")
            conn.setRequestProperty("Accept", "application/octet-stream")
            conn.connectTimeout = 20_000
            conn.readTimeout = 60_000
            val code = conn.responseCode
            if (code in 300..399 && redirects < 5) {
                current = conn.getHeaderField("Location") ?: break
                conn.disconnect()
                redirects++
                continue
            }
            if (code != 200) {
                conn.disconnect()
                throw GitHubException("Téléchargement impossible (code $code).")
            }
            break
        }
        try {
            val total = conn.contentLengthLong
            conn.inputStream.use { input ->
                tmp.outputStream().use { out ->
                    val buf = ByteArray(1 shl 16)
                    var done = 0L
                    var last = 0L
                    while (true) {
                        val r = input.read(buf)
                        if (r < 0) break
                        out.write(buf, 0, r)
                        done += r
                        if (done - last > 512 * 1024) {
                            last = done
                            onProgress(if (total > 0) done.toFloat() / total else -1f)
                        }
                    }
                }
            }
            if (total > 0 && tmp.length() != total) throw GitHubException("Téléchargement incomplet, réessaie.")
            if (!tmp.renameTo(dest)) throw GitHubException("Impossible d'enregistrer l'APK.")
        } finally {
            conn.disconnect()
            tmp.delete()
        }
    }

    /** Nom de paquet contenu dans un APK téléchargé. */
    fun packageNameOf(context: Context, apk: File): String? =
        context.packageManager.getPackageArchiveInfo(apk.path, 0)?.packageName

    /** Confie l'APK à l'installeur système. Le résultat arrive dans [InstallReceiver]. */
    fun install(context: Context, apk: File, portId: String) {
        val installer = context.packageManager.packageInstaller
        val params = PackageInstaller.SessionParams(PackageInstaller.SessionParams.MODE_FULL_INSTALL)
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
            // Les mises à jour d'un port déjà installé par Portier passent sans confirmation.
            params.setRequireUserAction(PackageInstaller.SessionParams.USER_ACTION_NOT_REQUIRED)
        }
        val sessionId = installer.createSession(params)
        installer.openSession(sessionId).use { session ->
            apk.inputStream().use { input ->
                session.openWrite("base.apk", 0, apk.length()).use { out ->
                    input.copyTo(out, 1 shl 16)
                    session.fsync(out)
                }
            }
            val intent = Intent(context, InstallReceiver::class.java).putExtra(EXTRA_PORT, portId)
            val flags = PendingIntent.FLAG_UPDATE_CURRENT or
                (if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) PendingIntent.FLAG_MUTABLE else 0)
            val pending = PendingIntent.getBroadcast(context, sessionId, intent, flags)
            session.commit(pending.intentSender)
        }
    }
}

class InstallReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        val portId = intent.getStringExtra(Installer.EXTRA_PORT) ?: return
        when (val status = intent.getIntExtra(PackageInstaller.EXTRA_STATUS, PackageInstaller.STATUS_FAILURE)) {
            PackageInstaller.STATUS_PENDING_USER_ACTION -> {
                @Suppress("DEPRECATION")
                val confirm = intent.getParcelableExtra<Intent>(Intent.EXTRA_INTENT) ?: return
                confirm.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                context.startActivity(confirm)
            }
            PackageInstaller.STATUS_SUCCESS -> InstallEvents.emit(InstallResult(portId, true, null))
            else -> {
                val msg = intent.getStringExtra(PackageInstaller.EXTRA_STATUS_MESSAGE)
                val text = when (status) {
                    PackageInstaller.STATUS_FAILURE_ABORTED -> "Installation annulée."
                    PackageInstaller.STATUS_FAILURE_CONFLICT ->
                        "Conflit avec la version déjà installée (signature différente). Désinstalle-la d'abord."
                    PackageInstaller.STATUS_FAILURE_INCOMPATIBLE -> "APK incompatible avec cet appareil."
                    PackageInstaller.STATUS_FAILURE_STORAGE -> "Pas assez d'espace de stockage."
                    else -> "Échec de l'installation" + (msg?.let { " : $it" } ?: ".")
                }
                InstallEvents.emit(InstallResult(portId, false, text))
            }
        }
    }
}
