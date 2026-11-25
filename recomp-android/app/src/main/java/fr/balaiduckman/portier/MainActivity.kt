package fr.balaiduckman.portier

import android.content.ActivityNotFoundException
import android.content.Intent
import android.net.Uri
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.BackHandler
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.compose.setContent
import androidx.activity.result.contract.ActivityResultContracts
import androidx.activity.viewModels
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.interaction.collectIsFocusedAsState
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.input.key.Key
import androidx.compose.ui.input.key.KeyEventType
import androidx.compose.ui.input.key.key
import androidx.compose.ui.input.key.onPreviewKeyEvent
import androidx.compose.ui.input.key.type
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import java.text.DateFormat
import java.util.Date

private val Fond = Color(0xFF12131C)
private val Carte = Color(0xFF1E2233)
private val CarteFocus = Color(0xFF283049)
private val Sarcelle = Color(0xFF4FD1C5)
private val Ambre = Color(0xFFF6AD55)
private val Rouge = Color(0xFFFC8181)
private val Texte = Color(0xFFE8EAF2)
private val TexteDoux = Color(0xFF9AA3BC)

private val Couleurs = darkColorScheme(
    primary = Sarcelle,
    onPrimary = Fond,
    secondary = Ambre,
    background = Fond,
    surface = Carte,
    onSurface = Texte,
    onBackground = Texte,
)

class MainActivity : ComponentActivity() {
    private val vm: PortsViewModel by viewModels()

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContent {
            MaterialTheme(colorScheme = Couleurs) {
                Box(Modifier.fillMaxSize().background(Fond).safeDrawingPadding()) {
                    App(vm, ::open)
                }
            }
        }
    }

    override fun onResume() {
        super.onResume()
        vm.onResume()
    }

    private fun open(intent: Intent?) {
        if (intent == null) return
        try {
            startActivity(intent)
        } catch (e: ActivityNotFoundException) {
            // rien à faire : l'appareil n'a pas d'app pour ce lien
        }
    }
}

@Composable
private fun App(vm: PortsViewModel, open: (Intent?) -> Unit) {
    val state by vm.state.collectAsState()
    var selected by rememberSaveable { mutableStateOf<String?>(null) }
    var showSettings by remember { mutableStateOf(false) }
    var askUnknownSources by remember { mutableStateOf(false) }

    val pickFolder = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocumentTree()) { uri ->
        if (uri != null) vm.setRomsFolder(uri)
    }

    val install: (Port) -> Unit = { port ->
        if (vm.canInstall()) vm.install(port) else askUnknownSources = true
    }

    val current = state.ports.find { it.port.id == selected }
    Column(Modifier.fillMaxSize()) {
        if (current == null) {
            Home(
                state = state,
                onOpen = { selected = it.port.id },
                onFilter = vm::setFilter,
                onCycle = vm::cycleFilter,
                onRefresh = vm::refresh,
                onPickFolder = { pickFolder.launch(null) },
                onSettings = { showSettings = true },
            )
        } else {
            BackHandler { selected = null }
            Detail(
                s = current,
                sha1 = state.sha1,
                romsFolder = state.romsFolder,
                onBack = { selected = null },
                onInstall = { install(current.port) },
                onLaunch = { open(vm.launchIntent(current)) },
                onUninstall = { open(vm.uninstallIntent(current)) },
                onGitHub = { open(Intent(Intent.ACTION_VIEW, Uri.parse(current.release?.htmlUrl ?: current.port.githubUrl))) },
                onSha1 = vm::computeSha1,
                onPickFolder = { pickFolder.launch(null) },
            )
        }
    }

    state.message?.let { msg ->
        LaunchedEffect(msg) {
            kotlinx.coroutines.delay(4500)
            vm.consumeMessage()
        }
        Box(Modifier.fillMaxSize().padding(24.dp), contentAlignment = Alignment.BottomCenter) {
            Text(
                msg,
                color = Texte,
                modifier = Modifier.clip(RoundedCornerShape(10.dp)).background(Color(0xFF2D3550)).padding(14.dp, 10.dp),
            )
        }
    }

    if (askUnknownSources) {
        AlertDialog(
            onDismissRequest = { askUnknownSources = false },
            title = { Text("Autoriser l'installation") },
            text = { Text("Pour installer les ports, Android doit autoriser Portier à installer des applications. Active l'option sur l'écran suivant, puis reviens et relance l'installation.") },
            confirmButton = {
                Button(onClick = { askUnknownSources = false; open(vm.unknownSourcesIntent()) }) { Text("Ouvrir les réglages") }
            },
            dismissButton = { TextButton(onClick = { askUnknownSources = false }) { Text("Plus tard") } },
        )
    }

    if (showSettings) SettingsDialog(vm) { showSettings = false }
}

// ---- Accueil -------------------------------------------------------------------------

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun Home(
    state: UiState,
    onOpen: (PortState) -> Unit,
    onFilter: (Filter) -> Unit,
    onCycle: (Int) -> Unit,
    onRefresh: () -> Unit,
    onPickFolder: () -> Unit,
    onSettings: () -> Unit,
) {
    val firstCard = remember { FocusRequester() }
    val visible = state.ports.filter {
        when (state.filter) {
            Filter.ALL -> true
            Filter.INSTALLED -> it.installed
            Filter.UPDATES -> it.updateAvailable
            Filter.N64 -> it.port.console == "n64"
            Filter.OTHER -> it.port.console != "n64"
        }
    }
    Column(
        Modifier.fillMaxSize().padding(horizontal = 20.dp).onPreviewKeyEvent { e ->
            if (e.type != KeyEventType.KeyDown) return@onPreviewKeyEvent false
            when (e.key) {
                Key.ButtonL1 -> { onCycle(-1); true }
                Key.ButtonR1 -> { onCycle(1); true }
                Key.ButtonY -> { onRefresh(); true }
                else -> false
            }
        },
    ) {
        Row(Modifier.fillMaxWidth().padding(top = 16.dp, bottom = 8.dp), verticalAlignment = Alignment.CenterVertically) {
            Column(Modifier.weight(1f)) {
                Text("Portier", fontSize = 28.sp, fontWeight = FontWeight.Bold, color = Texte)
                val sub = buildString {
                    append("${state.ports.count { it.installed }} installés sur ${state.ports.size} ports")
                    val updates = state.ports.count { it.updateAvailable }
                    if (updates > 0) append(" · $updates mise${if (updates > 1) "s" else ""} à jour")
                    if (state.lastRefresh > 0) append(" · vérifié ${DateFormat.getTimeInstance(DateFormat.SHORT).format(Date(state.lastRefresh))}")
                }
                Text(sub, color = TexteDoux, fontSize = 14.sp)
            }
            PadButton(if (state.refreshing) "Vérification…" else "Actualiser (Y)", onClick = onRefresh)
            Spacer(Modifier.width(8.dp))
            PadButton(if (state.romsFolder == null) "Choisir le dossier ROMs" else "Dossier ROMs", onClick = onPickFolder)
            Spacer(Modifier.width(8.dp))
            PadButton("Réglages", onClick = onSettings)
        }
        if (state.romsFolder == null) {
            Text(
                "Choisis ton dossier de ROMs (par exemple la carte SD › Roms) pour que Portier vérifie que tu as la bonne ROM pour chaque port.",
                color = Ambre, fontSize = 14.sp, modifier = Modifier.padding(bottom = 8.dp),
            )
        } else {
            Text(
                "ROMs : ${state.romsFolder}${if (state.scanning) " · analyse…" else ""}",
                color = TexteDoux, fontSize = 13.sp, modifier = Modifier.padding(bottom = 8.dp),
            )
        }
        FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.padding(bottom = 10.dp)) {
            Filter.entries.forEach { f ->
                Chip(f.label, selected = f == state.filter) { onFilter(f) }
            }
            Text("L1 / R1", color = TexteDoux, fontSize = 12.sp, modifier = Modifier.align(Alignment.CenterVertically))
        }
        if (state.refreshing) LinearProgressIndicator(Modifier.fillMaxWidth().padding(bottom = 8.dp), color = Sarcelle)
        if (visible.isEmpty()) {
            Text("Aucun port dans ce filtre.", color = TexteDoux, modifier = Modifier.padding(24.dp))
        }
        LazyVerticalGrid(
            columns = GridCells.Adaptive(300.dp),
            horizontalArrangement = Arrangement.spacedBy(12.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
            contentPadding = PaddingValues(bottom = 24.dp),
            modifier = Modifier.fillMaxSize(),
        ) {
            items(visible, key = { it.port.id }) { s ->
                val mod = if (s == visible.first()) Modifier.focusRequester(firstCard) else Modifier
                PortCard(s, mod) { onOpen(s) }
            }
        }
    }
    LaunchedEffect(visible.isNotEmpty()) {
        if (visible.isNotEmpty()) runCatching { firstCard.requestFocus() }
    }
}

@Composable
private fun PortCard(s: PortState, modifier: Modifier, onClick: () -> Unit) {
    val source = remember { MutableInteractionSource() }
    val focused by source.collectIsFocusedAsState()
    Column(
        modifier
            .clip(RoundedCornerShape(14.dp))
            .background(if (focused) CarteFocus else Carte)
            .border(BorderStroke(2.dp, if (focused) Sarcelle else Color.Transparent), RoundedCornerShape(14.dp))
            .clickable(interactionSource = source, indication = null, onClick = onClick)
            .padding(14.dp),
    ) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text(s.port.title, fontWeight = FontWeight.SemiBold, fontSize = 18.sp, color = Texte,
                maxLines = 1, overflow = TextOverflow.Ellipsis, modifier = Modifier.weight(1f))
            Badge(Catalog.consoleLabel(s.port.console).replace("Nintendo ", "N").replace("Super Nintendo", "SNES"), TexteDoux)
        }
        Text(s.port.game, color = TexteDoux, fontSize = 14.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)
        Spacer(Modifier.height(10.dp))
        Row(verticalAlignment = Alignment.CenterVertically) {
            val (label, color) = installLabel(s)
            Dot(color)
            Text(label, color = color, fontSize = 13.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)
        }
        Row(verticalAlignment = Alignment.CenterVertically) {
            val (label, color) = romLabel(s)
            Dot(color)
            Text(label, color = color, fontSize = 13.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)
        }
        s.progress?.let { ProgressBar(it) }
    }
}

private fun installLabel(s: PortState): Pair<String, Color> = when {
    s.progress != null -> (if (s.progress >= 1f) "Installation…" else "Téléchargement…") to Sarcelle
    s.updateAvailable -> "Mise à jour : ${s.release!!.tag}" to Ambre
    s.installed -> "Installé · ${s.installedTag ?: s.installedVersion}" to Sarcelle
    s.release != null -> "Disponible · ${s.release.tag}${if (s.release.prerelease) " (pré-version)" else ""}" to Texte
    else -> "Pas encore vérifié sur GitHub" to TexteDoux
}

private fun romLabel(s: PortState): Pair<String, Color> = when {
    s.port.match.isEmpty() && s.roms.isNotEmpty() -> "${s.roms.size} fichier(s) dans le dossier ${s.port.console}" to TexteDoux
    s.port.match.isEmpty() -> "Données du jeu à fournir toi-même" to TexteDoux
    s.matchingRoms.isNotEmpty() -> "ROM trouvée : ${s.matchingRoms.first().fileName}" to Sarcelle
    else -> "ROM non trouvée" to Rouge
}

// ---- Fiche d'un port -----------------------------------------------------------------

@Composable
private fun Detail(
    s: PortState,
    sha1: Map<Uri, String>,
    romsFolder: String?,
    onBack: () -> Unit,
    onInstall: () -> Unit,
    onLaunch: () -> Unit,
    onUninstall: () -> Unit,
    onGitHub: () -> Unit,
    onSha1: (ScannedRom) -> Unit,
    onPickFolder: () -> Unit,
) {
    val main = remember { FocusRequester() }
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(20.dp)) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            PadButton("‹ Retour (B)", onClick = onBack)
            Spacer(Modifier.width(16.dp))
            Column(Modifier.weight(1f)) {
                Text(s.port.title, fontSize = 26.sp, fontWeight = FontWeight.Bold, color = Texte)
                Text("${s.port.game} · ${Catalog.consoleLabel(s.port.console)}", color = TexteDoux)
            }
            Badge(if (s.port.verified) "Vérifié" else "Expérimental", if (s.port.verified) Sarcelle else Ambre)
        }
        Spacer(Modifier.height(16.dp))

        Row(horizontalArrangement = Arrangement.spacedBy(10.dp), verticalAlignment = Alignment.CenterVertically) {
            val busy = s.progress != null
            when {
                busy -> PadButton("En cours…", primary = true, modifier = Modifier.focusRequester(main)) {}
                s.installed -> {
                    PadButton("Lancer", primary = true, modifier = Modifier.focusRequester(main), onClick = onLaunch)
                    if (s.updateAvailable) PadButton("Mettre à jour (${s.release!!.tag})", onClick = onInstall)
                    else if (s.release != null) PadButton("Réinstaller", onClick = onInstall)
                    PadButton("Désinstaller", onClick = onUninstall)
                }
                s.release != null -> PadButton("Installer ${s.release.tag}", primary = true, modifier = Modifier.focusRequester(main), onClick = onInstall)
                else -> PadButton("Actualise le catalogue d'abord", modifier = Modifier.focusRequester(main)) {}
            }
            PadButton("Page GitHub", onClick = onGitHub)
        }
        s.progress?.let { ProgressBar(it) }
        LaunchedEffect(s.port.id) { runCatching { main.requestFocus() } }

        Section("Version")
        val r = s.release
        if (r == null) {
            Info("Aucune release avec un APK trouvée pour l'instant dans ${s.port.repo}.")
        } else {
            Info("Dernière : ${r.name} (${r.tag})${if (r.prerelease) " · pré-version" else ""} · ${r.publishedAt.take(10)}")
            Info("Fichier : ${r.apkName}${if (r.apkSize > 0) " · ${r.apkSize / 1_048_576} Mo" else ""}")
        }
        if (s.installed) Info("Installée sur l'appareil : ${s.installedVersion}${s.installedTag?.let { " (release $it)" } ?: " (installée hors de Portier)"}")

        Section("Ta ROM")
        Info(s.port.rom)
        Info(s.port.setup)
        when {
            romsFolder == null -> PadButton("Choisir le dossier ROMs", onClick = onPickFolder)
            s.roms.isEmpty() && Catalog.folders(s.port.console).isNotEmpty() ->
                Info("Rien trouvé dans le dossier « ${Catalog.folders(s.port.console).first()} » de $romsFolder.", Rouge)
            s.roms.isEmpty() -> Info("Pas de dossier ROMs pour cette plateforme : garde les données du jeu à portée de main pour le premier lancement.")
            else -> {
                val list = if (s.matchingRoms.isNotEmpty()) s.matchingRoms else s.roms
                if (s.matchingRoms.isEmpty() && s.port.match.isNotEmpty()) {
                    Info("Aucune ROM reconnue pour ce jeu. Fichiers présents dans le dossier :", Ambre)
                } else if (s.matchingRoms.isNotEmpty()) {
                    Info("Au premier lancement, choisis ce fichier dans le sélecteur du port :", Sarcelle)
                }
                list.take(12).forEach { rom -> RomRow(rom, sha1[rom.uri], onSha1) }
            }
        }

        if (r != null && r.notes.isNotBlank()) {
            Section("Notes de version")
            SelectionContainer {
                Text(r.notes.take(1500), color = TexteDoux, fontSize = 13.sp)
            }
        }
        Spacer(Modifier.height(16.dp))
        Text(
            "Portier ne fournit aucune ROM ni donnée de jeu : utilise les copies de tes propres jeux.",
            color = TexteDoux, fontSize = 12.sp,
        )
    }
}

@Composable
private fun RomRow(rom: ScannedRom, sha1: String?, onSha1: (ScannedRom) -> Unit) {
    val source = remember { MutableInteractionSource() }
    val focused by source.collectIsFocusedAsState()
    Column(
        Modifier.fillMaxWidth().padding(vertical = 4.dp)
            .clip(RoundedCornerShape(10.dp))
            .background(if (focused) CarteFocus else Carte)
            .border(BorderStroke(2.dp, if (focused) Sarcelle else Color.Transparent), RoundedCornerShape(10.dp))
            .clickable(interactionSource = source, indication = null) { onSha1(rom) }
            .padding(12.dp),
    ) {
        Text(rom.path, color = Texte, fontSize = 15.sp)
        val id = rom.identity
        Text(
            if (id == null) "${rom.size / 1_048_576} Mo · en-tête non reconnu"
            else "« ${id.name} » ${id.code} · ${id.detail} · ${rom.size / 1_048_576} Mo",
            color = TexteDoux, fontSize = 13.sp,
        )
        Text(
            sha1?.let { "SHA-1 : $it" } ?: "Appuie pour calculer le SHA-1 (à comparer avec le README du port)",
            color = if (sha1 != null) Texte else TexteDoux, fontSize = 12.sp, fontFamily = FontFamily.Monospace,
        )
    }
}

// ---- Réglages ------------------------------------------------------------------------

@Composable
private fun SettingsDialog(vm: PortsViewModel, onClose: () -> Unit) {
    val p = vm.settings
    var token by remember { mutableStateOf(p.token) }
    var pre by remember { mutableStateOf(p.includePrerelease) }
    var url by remember { mutableStateOf(p.catalogUrl) }
    AlertDialog(
        onDismissRequest = onClose,
        title = { Text("Réglages") },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Text("Proposer les pré-versions", modifier = Modifier.weight(1f))
                    Switch(checked = pre, onCheckedChange = { pre = it })
                }
                OutlinedTextField(
                    value = token, onValueChange = { token = it }, singleLine = true,
                    label = { Text("Jeton GitHub (facultatif)") },
                    supportingText = { Text("Sans jeton, GitHub limite à 60 vérifications par heure. Un jeton sans aucune permission suffit.") },
                )
                OutlinedTextField(
                    value = url, onValueChange = { url = it }, singleLine = true,
                    label = { Text("Catalogue distant (facultatif)") },
                    supportingText = { Text("URL d'un catalog.json qui remplace la liste intégrée.") },
                )
            }
        },
        confirmButton = { Button(onClick = { vm.saveSettings(token, pre, url); onClose() }) { Text("Enregistrer") } },
        dismissButton = { TextButton(onClick = onClose) { Text("Annuler") } },
    )
}

// ---- Petits composants ---------------------------------------------------------------

@Composable
private fun PadButton(text: String, modifier: Modifier = Modifier, primary: Boolean = false, onClick: () -> Unit) {
    val source = remember { MutableInteractionSource() }
    val focused by source.collectIsFocusedAsState()
    val border = BorderStroke(2.dp, if (focused) Texte else if (primary) Sarcelle else Color(0xFF3A4260))
    if (primary) {
        Button(onClick = onClick, modifier = modifier, interactionSource = source, border = border,
            colors = ButtonDefaults.buttonColors(containerColor = Sarcelle, contentColor = Fond)) { Text(text, fontWeight = FontWeight.SemiBold) }
    } else {
        OutlinedButton(onClick = onClick, modifier = modifier, interactionSource = source, border = border,
            colors = ButtonDefaults.outlinedButtonColors(containerColor = if (focused) CarteFocus else Color.Transparent, contentColor = Texte)) { Text(text) }
    }
}

@Composable
private fun Chip(text: String, selected: Boolean, onClick: () -> Unit) {
    val source = remember { MutableInteractionSource() }
    val focused by source.collectIsFocusedAsState()
    Text(
        text,
        color = if (selected) Fond else Texte,
        fontSize = 14.sp,
        modifier = Modifier
            .clip(RoundedCornerShape(50))
            .background(if (selected) Sarcelle else Carte)
            .border(BorderStroke(2.dp, if (focused) Texte else Color.Transparent), RoundedCornerShape(50))
            .clickable(interactionSource = source, indication = null, onClick = onClick)
            .padding(horizontal = 14.dp, vertical = 6.dp),
    )
}

@Composable
private fun Badge(text: String, color: Color) {
    Text(
        text, color = color, fontSize = 12.sp,
        modifier = Modifier.border(BorderStroke(1.dp, color), RoundedCornerShape(6.dp)).padding(horizontal = 6.dp, vertical = 2.dp),
    )
}

@Composable
private fun Dot(color: Color) {
    Box(Modifier.padding(end = 6.dp).size(8.dp).clip(RoundedCornerShape(50)).background(color))
}

@Composable
private fun ProgressBar(p: Float) {
    if (p < 0f) LinearProgressIndicator(Modifier.fillMaxWidth().padding(top = 8.dp), color = Sarcelle)
    else LinearProgressIndicator(progress = { p }, modifier = Modifier.fillMaxWidth().padding(top = 8.dp), color = Sarcelle)
}

@Composable
private fun Section(title: String) {
    Text(title, color = Texte, fontWeight = FontWeight.SemiBold, fontSize = 18.sp, modifier = Modifier.padding(top = 20.dp, bottom = 6.dp))
}

@Composable
private fun Info(text: String, color: Color = TexteDoux) {
    Text(text, color = color, fontSize = 14.sp, modifier = Modifier.padding(vertical = 2.dp))
}
