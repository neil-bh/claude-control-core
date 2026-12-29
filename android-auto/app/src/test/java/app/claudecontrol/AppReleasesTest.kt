package app.claudecontrol

import kotlinx.coroutines.runBlocking
import okhttp3.OkHttpClient
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import okio.Buffer
import org.json.JSONObject
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import app.claudecontrol.update.Family
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import app.claudecontrol.update.AppReleases
import app.claudecontrol.update.AppReleases.Check
import app.claudecontrol.update.UpdateError
import app.claudecontrol.update.Updater

/** Updates from app-releases (0.5.0), against a local stand-in for GitHub: nothing here reaches GitHub. */
class AppReleasesTest {
    @get:Rule val tmp = TemporaryFolder()
    private lateinit var server: MockWebServer
    private val apk = ByteArray(5000) { (it * 7).toByte() }.also { it[0] = 'P'.code.toByte(); it[1] = 'K'.code.toByte() }

    private val savedFeed = AppReleases.feed
    @Before fun up() { server = MockWebServer(); server.start(); AppReleases.feed = "https://github.com/owner/app-releases/raw/main/apps" }
    @After fun down() { server.shutdown(); AppReleases.feed = savedFeed }

    @Test fun withNoFeedConfiguredTheGitHubCheckIsSkippedAndSaysSo() = runBlocking {
        AppReleases.feed = ""
        assertFalse(AppReleases.enabled)
        val r = Updater(OkHttpClient()).check()
        assertTrue(r is Check.Unavailable && r.why == AppReleases.NO_FEED)
        assertEquals(0, server.requestCount)
        val p = AppReleases.pick(r, null, "https://box.example.ts.net/", "1.0.0", 1)
        assertNull(p.offer)
        assertTrue(p.words, p.words.startsWith("No update feed is configured for this build"))
        assertTrue(Family.latest(Family.APPS.first { it.self }) { error("must not fetch") }.why == AppReleases.NO_FEED)
    }

    @Test fun aFeedUrlGivesTheLatestJsonAndDownloadAddresses() {
        AppReleases.feed = "https://github.com/o/r/raw/main/apps/"
        assertEquals("https://github.com/o/r/raw/main/apps/claude-control/latest.json", AppReleases.latestUrlFor("claude-control"))
        AppReleases.feed = "https://github.com/o/r/releases/latest/download/latest.json"
        assertEquals(AppReleases.feed, AppReleases.latestUrlFor("claude-control"))
        assertEquals("https://github.com/o/r/releases/download/", AppReleases.DOWNLOADS)
        AppReleases.feed = "https://raw.githubusercontent.com/o/r/main/apps"
        assertEquals("https://github.com/o/r/releases/download/", AppReleases.DOWNLOADS)
        assertEquals("https://raw.githubusercontent.com/o/r/main/apps/cc-companion/latest.json", AppReleases.LATEST_URL)
    }

    private fun downloads() = server.url("/releases/download/").toString()
    private fun updater() = Updater(OkHttpClient(), server.url("/apps/cc-companion/latest.json").toString(), downloads())

    private fun latest(v: String = "0.6.0", mod: (JSONObject) -> Unit = {}): String {
        val tag = "cc-companion-v$v"
        val asset = "ClaudeControlCompanion-$v.apk"
        return JSONObject().put("app", "cc-companion").put("version", v).put("tag", tag).put("asset", asset)
            .put("url", downloads() + "$tag/$asset").put("sha256", AppReleases.sha256(apk)).put("size", apk.size)
            .put("date", "2026-11-18").put("notes_title", "Updates from GitHub").also(mod).toString()
    }

    @Test fun findsChecksAndDownloadsTheRelease() = runBlocking {
        server.enqueue(MockResponse().setBody(latest()))
        val c = updater().check()
        assertTrue(c.toString(), c is Check.Found)
        val o = (c as Check.Found).offer
        assertEquals("0.6.0", o.version)
        assertEquals(AppReleases.FROM_GITHUB, o.from)
        assertEquals("Updates from GitHub", o.title)
        // GitHub redirects the asset to its storage: followed, then checked
        server.enqueue(MockResponse().setResponseCode(302).setHeader("Location", server.url("/storage/blob")))
        server.enqueue(MockResponse().setBody(Buffer().write(apk)))
        val f = updater().download(o, tmp.newFolder("u"))
        assertTrue(f.readBytes().contentEquals(apk))
    }

    @Test fun aTamperedOrOversizedDownloadIsRefusedAndDeleted() = runBlocking {
        server.enqueue(MockResponse().setBody(latest()))
        val o = (updater().check() as Check.Found).offer
        val bad = apk.copyOf().also { it[100] = (it[100] + 1).toByte() }
        server.enqueue(MockResponse().setBody(Buffer().write(bad)))
        val dir = tmp.newFolder("u")
        try { updater().download(o, dir); fail("a tampered download was accepted") } catch (e: UpdateError) {
            assertTrue(e.message!!, e.message!!.contains("does not match the SHA-256 GitHub gave"))
        }
        assertFalse(java.io.File(dir, "update.apk").exists())
        server.enqueue(MockResponse().setBody(Buffer().write(apk + ByteArray(10))))
        try { updater().download(o, dir); fail("an oversized download was accepted") } catch (e: UpdateError) {
            assertTrue(e.message!!, e.message!!.contains("larger than it said"))
        }
        try { updater().download(o.copy(url = "https://example.com/x.apk"), dir); fail("a URL outside the update feed was fetched") } catch (e: UpdateError) {
            assertTrue(e.message!!.contains("not from the update feed"))
        }
    }

    @Test fun nothingPublishedOrUnreachableMeansAskTheBoard() = runBlocking {
        server.enqueue(MockResponse().setResponseCode(404))
        assertTrue(updater().check() is Check.Unavailable)
        server.enqueue(MockResponse().setResponseCode(503))
        assertTrue(updater().check() is Check.Unavailable)
        val dead = Updater(OkHttpClient(), "http://127.0.0.1:1/latest.json", downloads())
        assertEquals(Check.Unavailable("GitHub could not be reached"), dead.check())
    }

    @Test fun aWrongAnswerIsBadNotUnavailable() = runBlocking {
        for (mod in listOf<(JSONObject) -> Unit>(
            { it.put("app", "some-other-app") },
            { it.put("url", "https://evil.example/ClaudeControlCompanion-0.6.0.apk") },
            { it.put("sha256", "nope") },
            { it.put("version", "0.6.0-beta") },
            { it.put("size", 0) },
            { it.put("asset", "x.exe"); it.put("url", downloads() + it.getString("tag") + "/x.exe") },
        )) {
            server.enqueue(MockResponse().setBody(latest(mod = mod)))
            val c = updater().check()
            assertTrue(c.toString(), c is Check.Bad)
        }
        server.enqueue(MockResponse().setBody("not json"))
        assertTrue(updater().check() is Check.Bad)
    }

    @Test fun pickPrefersGitHubAndFallsBackOnlyWhenUnavailable() {
        val gh = AppReleases.Offer("0.6.0", null, AppReleases.DOWNLOADS + "t/a.apk", "cd".repeat(32), 10, AppReleases.FROM_GITHUB)
        val board = CompanionInfo(1, "0.58.0", "0.2.0", true, "0.7.0", 7, "ab".repeat(32), apkSize = 99)
        val base = "https://server.example.ts.net/"
        val a = AppReleases.pick(Check.Found(gh), board, base, "0.5.0", 5)
        assertEquals(gh, a.offer)
        val up = AppReleases.pick(Check.Found(gh.copy(version = "0.5.0")), board, base, "0.5.0", 5)
        assertNull("GitHub said up to date: the board is not asked", up.offer)
        val fb = AppReleases.pick(Check.Unavailable("GitHub could not be reached"), board, base, "0.5.0", 5)
        assertEquals("https://server.example.ts.net/api/control/companion/apk", fb.offer!!.url)
        assertEquals(AppReleases.FROM_BOARD, fb.offer!!.from)
        assertEquals(99L, fb.offer!!.size)
        assertNull("a bad GitHub answer never falls back", AppReleases.pick(Check.Bad("x"), board, base, "0.5.0", 5).offer)
        assertNull("a board build without its size cannot be checked, so it is not offered",
            AppReleases.pick(Check.Unavailable("x"), board.copy(apkSize = null), base, "0.5.0", 5).offer)
        assertTrue(AppReleases.pick(Check.Unavailable("GitHub could not be reached"), null, base, "0.5.0", 5).words.contains("no build to offer"))
    }
}
