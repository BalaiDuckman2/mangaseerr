package fr.balaiduckman.portier

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File

class RomHeaderTest {

    private fun n64Header(name: String, code: String, rev: Int): ByteArray {
        val h = ByteArray(0x1000)
        byteArrayOf(0x80.toByte(), 0x37, 0x12, 0x40).copyInto(h, 0)
        name.padEnd(20).toByteArray(Charsets.US_ASCII).copyInto(h, 0x20)
        code.toByteArray(Charsets.US_ASCII).copyInto(h, 0x3B)
        h[0x3F] = rev.toByte()
        return h
    }

    private fun byteswap(b: ByteArray) = ByteArray(b.size).also { o ->
        for (i in b.indices step 2) { o[i] = b[i + 1]; o[i + 1] = b[i] }
    }

    private fun wordswap(b: ByteArray) = ByteArray(b.size).also { o ->
        for (i in b.indices step 4) { o[i] = b[i + 3]; o[i + 1] = b[i + 2]; o[i + 2] = b[i + 1]; o[i + 3] = b[i] }
    }

    @Test
    fun n64_tous_les_formats_donnent_la_meme_identite() {
        val z64 = n64Header("SUPER MARIO 64", "NSME", 0)
        for ((bytes, file, fmt) in listOf(
            Triple(z64, "sm64.z64", "z64"),
            Triple(byteswap(z64), "sm64.v64", "v64"),
            Triple(wordswap(z64), "sm64.n64", "n64"),
        )) {
            val id = RomHeader.identify(file, bytes, 8L shl 20)
            assertNotNull(file, id)
            assertEquals("SUPER MARIO 64", id!!.name)
            assertEquals("NSME", id.code)
            assertTrue(id.detail, id.detail.contains("USA") && id.detail.contains(".$fmt"))
            assertTrue(id.matches(listOf("NSM")))
            assertFalse(id.matches(listOf("NZS")))
        }
    }

    @Test
    fun n64_revision_et_region() {
        val id = RomHeader.identify("pd.z64", n64Header("Perfect Dark", "NPDP", 1), 32L shl 20)!!
        assertTrue(id.detail.contains("Europe"))
        assertTrue(id.detail.contains("1.1"))
    }

    @Test
    fun snes_lorom_avec_entete_copieur() {
        val size = 0x100000L + 512
        val h = ByteArray(RomHeader.HEAD_SIZE)
        val at = 512 + 0x7FC0
        "Super Metroid".padEnd(21).toByteArray(Charsets.US_ASCII).copyInto(h, at)
        h[at + 0x19] = 1
        // complément 0x1234, somme de contrôle 0xEDCB
        h[at + 0x1C] = 0x34; h[at + 0x1D] = 0x12
        h[at + 0x1E] = 0xCB.toByte(); h[at + 0x1F] = 0xED.toByte()
        val id = RomHeader.identify("sm.smc", h, size)!!
        assertEquals("Super Metroid", id.name)
        assertTrue(id.detail.contains("USA"))
        assertTrue(id.detail.contains("copieur"))
        assertTrue(id.matches(listOf("METROID")))
    }

    @Test
    fun gba_et_gb() {
        val gba = ByteArray(0x200)
        "GBAZELDA MC".toByteArray(Charsets.US_ASCII).copyInto(gba, 0xA0)
        "BZME".toByteArray(Charsets.US_ASCII).copyInto(gba, 0xAC)
        val idGba = RomHeader.identify("tmc.gba", gba, 16L shl 20)!!
        assertTrue(idGba.matches(listOf("BZME")))

        val gb = ByteArray(0x200)
        "POKEMON RED".toByteArray(Charsets.US_ASCII).copyInto(gb, 0x134)
        gb[0x14A] = 1
        val idGb = RomHeader.identify("red.gb", gb, 1L shl 20)!!
        assertTrue(idGb.matches(listOf("POKEMON RED", "POKEMON BLUE")))
    }

    @Test
    fun fichier_inconnu() {
        assertNull(RomHeader.identify("disc.bin", ByteArray(0x200), 600L shl 20))
    }
}

class ReleasesTest {

    @Test
    fun choisit_l_apk_arm64() {
        assertEquals(
            "BattleShip-android.apk",
            Releases.pickApk(listOf("BattleShip-android-armeabi-v7a.apk", "BattleShip-android.apk", "source.zip")),
        )
        assertEquals("game-arm64-v8a.apk", Releases.pickApk(listOf("game-x86_64.apk", "game-arm64-v8a.apk")))
        assertEquals(
            "LodRecomp-v0.2.28-android-arm64-x86_64.apk",
            Releases.pickApk(listOf("LodRecomp-v0.2.28-android-arm64-x86_64.apk", "LodRecomp-win.zip")),
        )
        assertNull(Releases.pickApk(listOf("game-win64.zip", "checksums.txt")))
    }

    @Test
    fun ignore_brouillons_et_releases_sans_apk() {
        val json = """
        [
          {"draft": true, "prerelease": false, "tag_name": "v3", "assets": [{"name": "a.apk", "browser_download_url": "u3", "size": 1}]},
          {"draft": false, "prerelease": true, "tag_name": "v2-beta", "assets": [{"name": "a.apk", "browser_download_url": "u2", "size": 2}]},
          {"draft": false, "prerelease": false, "tag_name": "v1.5", "assets": [{"name": "a-win.zip", "browser_download_url": "x", "size": 3}]},
          {"draft": false, "prerelease": false, "tag_name": "v1", "name": "Version 1", "assets": [{"name": "a.apk", "browser_download_url": "u1", "size": 4}]}
        ]
        """.trimIndent()
        val withPre = Releases.parse(json, includePrerelease = true)!!
        assertEquals("v2-beta", withPre.tag)
        assertTrue(withPre.prerelease)
        val stable = Releases.parse(json, includePrerelease = false)!!
        assertEquals("v1", stable.tag)
        assertEquals("Version 1", stable.name)
        assertEquals("u1", stable.apkUrl)
        assertEquals(stable, Release.fromJson(stable.toJson()))
    }
}

class CatalogTest {
    @Test
    fun le_catalogue_integre_est_valide() {
        val file = listOf("src/main/assets/catalog.json", "app/src/main/assets/catalog.json").map(::File).first { it.exists() }
        val ports = Catalog.parse(file.readText())
        assertTrue(ports.size >= 20)
        assertEquals(ports.size, ports.map { it.id }.toSet().size)
        ports.forEach { p ->
            assertTrue(p.id, p.repo.matches(Regex("[\\w.-]+/[\\w.-]+")))
            assertTrue(p.id, p.status == "verified" || p.status == "experimental")
            assertTrue(p.id, p.rom.isNotBlank() && p.setup.isNotBlank())
        }
    }
}
