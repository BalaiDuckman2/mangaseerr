package fr.balaiduckman.portier

import android.app.Application
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.provider.Settings
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.File
import java.net.URL

/** État d'un port tel qu'affiché. */
data class PortState(
    val port: Port,
    val release: Release?,
    val packageName: String?,
    val installedVersion: String?,
    val installedTag: String?,
    val roms: List<ScannedRom>,
    val progress: Float?,
) {
    val installed get() = installedVersion != null
    val updateAvailable get() = installed && release != null && installedTag != null && installedTag != release.tag
    val matchingRoms get() = roms.filter { r -> r.identity?.matches(port.match) == true }
}

enum class Filter(val label: String) { ALL("Tous"), INSTALLED("Installés"), UPDATES("Mises à jour"), N64("N64"), OTHER("Autres consoles") }

data class UiState(
    val ports: List<PortState> = emptyList(),
    val filter: Filter = Filter.ALL,
    val refreshing: Boolean = false,
    val scanning: Boolean = false,
    val romsFolder: String? = null,
    val lastRefresh: Long = 0,
    val message: String? = null,
    val sha1: Map<Uri, String> = emptyMap(),
)

class PortsViewModel(app: Application) : AndroidViewModel(app) {
    private val prefs = Prefs(app)
    private val scanner = RomScanner(app)
    private val pm get() = getApplication<Application>().packageManager

    private var catalog: List<Port> = emptyList()
    private var releases: Map<String, Release> = emptyMap()
    private var roms: Map<String, List<ScannedRom>> = emptyMap()
    private val progress = java.util.concurrent.ConcurrentHashMap<String, Float>()

    private val _state = MutableStateFlow(UiState())
    val state: StateFlow<UiState> = _state

    init {
        catalog = loadCatalog()
        val (at, cached) = prefs.cachedReleases()
        releases = cached
        _state.update { it.copy(lastRefresh = at, romsFolder = prefs.romsTree?.let(::folderLabel)) }
        rebuild()
        viewModelScope.launch {
            InstallEvents.events.collect { r ->
                progress.remove(r.portId)
                if (r.success) {
                    releases[r.portId]?.let { prefs.setInstalledTag(r.portId, it.tag) }
                    val title = catalog.find { it.id == r.portId }?.title ?: r.portId
                    toast("$title est installé.")
                } else {
                    toast(r.message ?: "Échec de l'installation.")
                }
                rebuild()
            }
        }
        // Rafraîchit automatiquement si le cache a plus de 6 heures.
        if (System.currentTimeMillis() - at > 6 * 3600_000L) refresh()
        rescan()
    }

    // ---- catalogue ---------------------------------------------------------------

    private fun loadCatalog(): List<Port> {
        prefs.catalogCache?.let { cached ->
            if (prefs.catalogUrl.isNotBlank()) runCatching { return Catalog.parse(cached) }
        }
        val json = getApplication<Application>().assets.open(Catalog.ASSET).bufferedReader().use { it.readText() }
        return Catalog.parse(json)
    }

    fun refresh() {
        if (_state.value.refreshing) return
        _state.update { it.copy(refreshing = true) }
        viewModelScope.launch {
            val errors = mutableListOf<String>()
            withContext(Dispatchers.IO) {
                if (prefs.catalogUrl.isNotBlank()) {
                    try {
                        val json = URL(prefs.catalogUrl).readText()
                        catalog = Catalog.parse(json)
                        prefs.catalogCache = json
                    } catch (e: Exception) {
                        errors += "Catalogue distant illisible, catalogue intégré utilisé."
                        catalog = loadCatalog()
                    }
                }
                val fresh = releases.toMutableMap()
                for (port in catalog) {
                    try {
                        val r = Releases.fetch(port.repo, prefs.token, prefs.includePrerelease)
                        if (r != null) fresh[port.id] = r else fresh.remove(port.id)
                    } catch (e: GitHubException) {
                        errors += e.message ?: "Erreur GitHub"
                        if (e.message?.startsWith("Limite") == true) break
                    } catch (e: Exception) {
                        errors += "Réseau indisponible pour ${port.title}."
                    }
                }
                releases = fresh
                prefs.saveReleases(fresh)
            }
            _state.update { it.copy(refreshing = false, lastRefresh = System.currentTimeMillis()) }
            if (errors.isNotEmpty()) toast(errors.distinct().first() + if (errors.size > 1) " (+${errors.size - 1})" else "")
            rebuild()
        }
    }

    // ---- ROMs --------------------------------------------------------------------

    fun setRomsFolder(uri: Uri) {
        val app = getApplication<Application>()
        app.contentResolver.takePersistableUriPermission(uri, Intent.FLAG_GRANT_READ_URI_PERMISSION)
        prefs.romsTree = uri.toString()
        _state.update { it.copy(romsFolder = folderLabel(uri.toString())) }
        rescan()
    }

    fun rescan() {
        val tree = prefs.romsTree ?: return
        _state.update { it.copy(scanning = true) }
        viewModelScope.launch {
            roms = withContext(Dispatchers.IO) {
                runCatching { scanner.scan(Uri.parse(tree), catalog.map { it.console }.toSet()) }.getOrDefault(emptyMap())
            }
            _state.update { it.copy(scanning = false) }
            rebuild()
        }
    }

    fun computeSha1(rom: ScannedRom) {
        if (_state.value.sha1.containsKey(rom.uri)) return
        viewModelScope.launch {
            val h = withContext(Dispatchers.IO) { scanner.sha1(rom.uri) } ?: "illisible"
            _state.update { it.copy(sha1 = it.sha1 + (rom.uri to h)) }
        }
    }

    private fun folderLabel(tree: String): String {
        val doc = Uri.parse(tree).lastPathSegment ?: tree
        // « 4A21-0000:Roms » -> « SD 4A21-0000 / Roms », « primary:Roms » -> « Mémoire interne / Roms »
        val (vol, path) = doc.split(':', limit = 2).let { it[0] to it.getOrElse(1) { "" } }
        val volume = if (vol == "primary") "Mémoire interne" else "Carte SD $vol"
        return "$volume / $path"
    }

    // ---- installation ------------------------------------------------------------

    fun canInstall(): Boolean = pm.canRequestPackageInstalls()

    fun unknownSourcesIntent(): Intent =
        Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES, Uri.parse("package:${getApplication<Application>().packageName}"))

    fun install(port: Port) {
        val release = releases[port.id] ?: run { toast("Aucun APK trouvé pour ${port.title}. Actualise le catalogue."); return }
        if (progress.containsKey(port.id)) return
        progress[port.id] = 0f
        rebuild()
        viewModelScope.launch {
            val app = getApplication<Application>()
            val apk = File(app.cacheDir, "apks/${port.id}.apk")
            try {
                withContext(Dispatchers.IO) {
                    Installer.download(release.apkUrl, apk) { p ->
                        progress[port.id] = p
                        rebuild()
                    }
                }
                progress[port.id] = 1f
                rebuild()
                val pkg = Installer.packageNameOf(app, apk)
                if (pkg == null) {
                    progress.remove(port.id)
                    toast("Le fichier téléchargé n'est pas un APK valide.")
                    rebuild()
                    return@launch
                }
                prefs.setPackage(port.id, pkg)
                withContext(Dispatchers.IO) { Installer.install(app, apk, port.id) }
            } catch (e: Exception) {
                progress.remove(port.id)
                toast(e.message ?: "Échec du téléchargement.")
                rebuild()
            }
        }
    }

    fun launchIntent(state: PortState): Intent? = state.packageName?.let { pm.getLaunchIntentForPackage(it) }

    fun uninstallIntent(state: PortState): Intent? =
        state.packageName?.let { Intent(Intent.ACTION_DELETE, Uri.parse("package:$it")) }

    /** À appeler au retour dans l'app (après une désinstallation par exemple). */
    fun onResume() = rebuild()

    // ---- divers ------------------------------------------------------------------

    fun setFilter(f: Filter) = _state.update { it.copy(filter = f) }

    fun cycleFilter(step: Int) {
        val all = Filter.entries
        val i = (all.indexOf(_state.value.filter) + step + all.size) % all.size
        setFilter(all[i])
    }

    fun consumeMessage() = _state.update { it.copy(message = null) }

    private fun toast(msg: String) = _state.update { it.copy(message = msg) }

    val settings get() = prefs

    fun saveSettings(token: String, includePre: Boolean, catalogUrl: String) {
        val changed = includePre != prefs.includePrerelease || catalogUrl.trim() != prefs.catalogUrl
        prefs.token = token
        prefs.includePrerelease = includePre
        prefs.catalogUrl = catalogUrl
        if (catalogUrl.isBlank()) {
            prefs.catalogCache = null
            catalog = loadCatalog()
        }
        if (changed) refresh() else rebuild()
    }

    private fun installedVersion(pkg: String?): String? {
        if (pkg == null) return null
        return try {
            val info = if (Build.VERSION.SDK_INT >= 33) pm.getPackageInfo(pkg, PackageManager.PackageInfoFlags.of(0))
            else @Suppress("DEPRECATION") pm.getPackageInfo(pkg, 0)
            info.versionName ?: "?"
        } catch (e: PackageManager.NameNotFoundException) {
            null
        }
    }

    private fun rebuild() {
        val list = catalog.map { port ->
            val pkg = prefs.packageOf(port.id) ?: port.packageName
            val version = installedVersion(pkg)
            PortState(
                port = port,
                release = releases[port.id],
                packageName = pkg,
                installedVersion = version,
                installedTag = if (version != null) prefs.installedTag(port.id) else null,
                roms = roms[port.console].orEmpty(),
                progress = progress[port.id],
            )
        }
        _state.update { it.copy(ports = list) }
    }
}
