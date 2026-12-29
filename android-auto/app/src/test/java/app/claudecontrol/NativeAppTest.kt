package app.claudecontrol

import android.content.Intent
import android.net.Uri
import android.os.Looper
import android.webkit.WebView
import androidx.test.core.app.ApplicationProvider
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Robolectric
import org.robolectric.RobolectricTestRunner
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config
import app.claudecontrol.phone.BoardActivity
import app.claudecontrol.web.BoardOrigin
import app.claudecontrol.web.LinkRouter
import app.claudecontrol.web.LinkRouter.Route
import app.claudecontrol.web.LoadProblem
import app.claudecontrol.web.WebPermissions
import app.claudecontrol.web.WebPermissions.Decision

/** 1.0.0: Claude Control as a native app, the board full screen in a WebView, held to the board's origin. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34])
class NativeAppTest {
    private val board = BoardOrigin.of("https://my-server.example.ts.net/")!!

    // 1.2.0: the agents chip asks the board; a fake, so nothing leaves the machine
    @org.junit.Before fun noNetwork() { BoardActivity.apiFor = { FakeApi() } }

    // ---- the origin allowlist

    @Test fun theBoardsOriginIsSchemeHostAndPort() {
        assertEquals("https://my-server.example.ts.net", board.text)
        assertTrue(board.owns("https://my-server.example.ts.net/"))
        assertTrue(board.owns("https://MY-SERVER.example.ts.net/files/i/abc?x=1#y"))
        assertTrue(board.owns("https://my-server.example.ts.net:443/api/state"))
        assertEquals(BoardOrigin("http", "127.0.0.1", 8787), BoardOrigin.of("http://127.0.0.1:8787/"))
    }

    @Test fun nothingElseIsTheBoard() {
        for (u in listOf(
            "http://my-server.example.ts.net/",          // the same host without TLS
            "https://my-server.example.ts.net:8443/",    // another port
            "https://evil.tail1.ts.net/",
            "https://my-server.example.ts.net.evil.com/", // a look-alike suffix
            "https://evil.com/?u=https://my-server.example.ts.net/",
            "https://user@my-server.example.ts.net/",     // user info is never the board
            "javascript:alert(1)", "file:///sdcard/x", "/relative", "", "not a url at all",
        )) assertFalse(u, board.owns(u))
        assertFalse(board.owns(null))
        assertNull(BoardOrigin.of("cccc://setup?board=x"))
    }

    // ---- link routing

    @Test fun theBoardLoadsInTheAppAndEverythingElseOpensOutside() {
        assertEquals(Route.InApp, LinkRouter.route("https://my-server.example.ts.net/#usage", board))
        assertEquals(Route.InApp, LinkRouter.route("https://my-server.example.ts.net/files/", board))
        assertEquals(Route.InApp, LinkRouter.route("about:blank", board))
        assertEquals(Route.Outside("https://github.com/owner"), LinkRouter.route("https://github.com/owner", board))
        assertEquals(Route.Outside("http://my-server.example.ts.net/"), LinkRouter.route("http://my-server.example.ts.net/", board))
        assertEquals(Route.Outside("mailto:a@b.c"), LinkRouter.route("mailto:a@b.c", board))
        assertEquals(Route.Outside("tel:123"), LinkRouter.route("tel:123", board))
        // with no board linked, nothing is "in the app"
        assertEquals(Route.Outside("https://my-server.example.ts.net/"), LinkRouter.route("https://my-server.example.ts.net/", null))
    }

    @Test fun setupAndIntentLinksAreHandedOnAndDangerousSchemesRefused() {
        val setup = "cccc://setup?board=https%3A%2F%2Fmy-server.example.ts.net"
        assertEquals(Route.Setup(setup), LinkRouter.route(setup, board))
        assertTrue(LinkRouter.route("intent://x#Intent;scheme=foo;end", board) is Route.AndroidIntent)
        for (u in listOf("javascript:alert(1)", "JavaScript:alert(1)", "file:///data/data/x", "content://x/y", "data:text/html,hi", "blob:https://x/1", "", "  "))
            assertTrue(u, LinkRouter.route(u, board) is Route.Refused)
        assertTrue(LinkRouter.route(null, board) is Route.Refused)
    }

    // ---- the microphone

    @Test fun onlyTheBoardGetsTheMicrophoneAndOnlyTheMicrophone() {
        val audio = listOf(WebPermissions.AUDIO)
        assertEquals(Decision.Grant(audio), WebPermissions.decide("https://my-server.example.ts.net/", audio, board, appHasMic = true))
        // the app has no RECORD_AUDIO yet: Android is asked first
        assertEquals(Decision.AskAndroidFirst(audio), WebPermissions.decide("https://my-server.example.ts.net/", audio, board, appHasMic = false))
        // audio and camera together: audio only
        val both = listOf(WebPermissions.AUDIO, "android.webkit.resource.VIDEO_CAPTURE")
        assertEquals(Decision.Grant(audio), WebPermissions.decide("https://my-server.example.ts.net/", both, board, appHasMic = true))
        // the camera alone, protected media, MIDI: never
        for (r in listOf("android.webkit.resource.VIDEO_CAPTURE", "android.webkit.resource.PROTECTED_MEDIA_ID", "android.webkit.resource.MIDI_SYSEX"))
            assertTrue(r, WebPermissions.decide("https://my-server.example.ts.net/", listOf(r), board, true) is Decision.Deny)
        // another origin (an iframe, a page that got in): never, even with the app's permission
        for (o in listOf("https://evil.com/", "http://my-server.example.ts.net/", "https://my-server.example.ts.net:8443/", null))
            assertTrue("$o", WebPermissions.decide(o, audio, board, true) is Decision.Deny)
        assertTrue(WebPermissions.decide("https://my-server.example.ts.net/", audio, null, true) is Decision.Deny)
    }

    // ---- why the board did not load

    @Test fun loadProblemsSayWhatToDo() {
        val h = "my-server.example.ts.net"
        assertEquals(LoadProblem.Kind.OFFLINE, LoadProblem.network(LoadProblem.ERROR_HOST_LOOKUP, null, h, online = false, vpn = false).kind)
        val ts = LoadProblem.network(LoadProblem.ERROR_HOST_LOOKUP, null, h, online = true, vpn = false)
        assertEquals(LoadProblem.Kind.TAILSCALE, ts.kind)
        assertTrue(ts.title, ts.title.contains("Tailscale"))
        assertTrue(ts.detail.contains("not connected"))
        assertTrue(ts.offerTailscale)
        // Tailscale up but the server does not answer (asleep)
        val asleep = LoadProblem.network(LoadProblem.ERROR_TIMEOUT, null, h, online = true, vpn = true)
        assertEquals(LoadProblem.Kind.TAILSCALE, asleep.kind)
        assertTrue(asleep.detail.contains("wake signal"))
        assertEquals(LoadProblem.Kind.INSECURE, LoadProblem.network(LoadProblem.ERROR_FAILED_SSL_HANDSHAKE, null, h, true, true).kind)
        assertEquals(LoadProblem.Kind.OTHER, LoadProblem.network(-1, "net::ERR_FAILED", h, true, true).kind)
        assertEquals(LoadProblem.Kind.BOARD_DOWN, LoadProblem.http(502, h)?.kind)
        assertFalse(LoadProblem.http(502, h)!!.offerTailscale)
        assertNotNull(LoadProblem.http(403, h))
        assertNull(LoadProblem.http(404, h))
        assertNull(LoadProblem.http(200, h))
    }

    // ---- names, colours

    @Test fun downloadNamesAndPageColours() {
        assertEquals("report.pdf", BoardActivity.safeName("../../report.pdf"))
        assertEquals("x.txt", BoardActivity.safeName("a\\b/x.txt"))
        assertEquals("download", BoardActivity.safeName("..."))
        assertEquals(android.graphics.Color.rgb(11, 14, 23), BoardActivity.parseCssColour("\"rgb(11, 14, 23)\""))
        assertNull(BoardActivity.parseCssColour("\"rgba(0, 0, 0, 0)\""))
        assertNull(BoardActivity.parseCssColour("null"))
    }

    // ---- the activity itself

    private fun idle() = shadowOf(Looper.getMainLooper()).idle()
    private fun webOf(a: BoardActivity): WebView {
        fun find(v: android.view.View): WebView? = v as? WebView ?: (v as? android.view.ViewGroup)?.let { g -> (0 until g.childCount).firstNotNullOfOrNull { find(g.getChildAt(it)) } }
        return find(a.window.decorView)!!
    }

    @Test fun theLauncherOpensTheLinkedBoardFullScreenWithWhatTheBoardNeeds() {
        val a = Robolectric.buildActivity(BoardActivity::class.java).setup().get()
        idle()
        val w = webOf(a)
        assertEquals(Prefs.DEFAULT_URL, shadowOf(w).lastLoadedUrl)
        assertTrue(w.settings.javaScriptEnabled)
        assertTrue(w.settings.domStorageEnabled)
        assertFalse(w.settings.mediaPlaybackRequiresUserGesture)
        assertFalse(w.settings.allowFileAccess)
        // the version is the build's own (1.1.0: the board reads it as boardHost.kind "android")
        assertTrue(w.settings.userAgentString, Regex(" ClaudeControlAndroid/[0-9]+\\.[0-9]+\\.[0-9]+$").containsMatchIn(w.settings.userAgentString))
    }

    @Test fun aNotificationsBoardAddressOpensInTheAppButAnotherSitesDoesNot() {
        val ctx = ApplicationProvider.getApplicationContext<android.content.Context>()
        val usage = Intent(Intent.ACTION_VIEW, Uri.parse(Prefs.DEFAULT_URL + "#usage"), ctx, BoardActivity::class.java)
        val a = Robolectric.buildActivity(BoardActivity::class.java, usage).setup().get()
        idle()
        assertEquals(Prefs.DEFAULT_URL + "#usage", shadowOf(webOf(a)).lastLoadedUrl)
        val other = Intent(Intent.ACTION_VIEW, Uri.parse("https://evil.com/"), ctx, BoardActivity::class.java)
        val b = Robolectric.buildActivity(BoardActivity::class.java, other).setup().get()
        idle()
        assertEquals(Prefs.DEFAULT_URL, shadowOf(webOf(b)).lastLoadedUrl)
    }

    @Test fun theUsageNotificationOpensTheBoardInThisApp() {
        val ctx = ApplicationProvider.getApplicationContext<android.content.Context>()
        val prefs = Prefs(ctx)
        prefs.boardUrl = Prefs.DEFAULT_URL
        val pi = app.claudecontrol.usage.UsageNotifier.open(ctx, prefs, "#usage", 3)
        val i = shadowOf(pi).savedIntent
        assertEquals(BoardActivity::class.java.name, i.component?.className)
        assertEquals(Prefs.DEFAULT_URL + "#usage", i.dataString)
    }
}
