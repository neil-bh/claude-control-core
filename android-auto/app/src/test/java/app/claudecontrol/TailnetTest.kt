package app.claudecontrol

import androidx.test.core.app.ApplicationProvider
import okhttp3.Request
import okhttp3.Response
import okhttp3.Protocol
import okhttp3.Route
import okhttp3.Address
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import app.claudecontrol.net.TailNode
import app.claudecontrol.net.Tailnet
import app.claudecontrol.net.TailnetLine
import app.claudecontrol.web.LoadProblem
import java.net.InetSocketAddress
import java.net.Proxy
import java.net.URI
import java.time.ZoneId

@RunWith(RobolectricTestRunner::class)
class TailnetTest {
    private class FakeNode : TailNode {
        var started: String? = null
        var stops = 0
        override fun start(stateDir: String, name: String, allowed: String) { started = "$name $allowed" }
        override fun stop() { stops++ }
        override fun proxyPort() = 4567
        override fun proxyPassword() = "pw"
        override fun status() = """{"state":"Running","account":"a@b.c","expiry":"2027-06-01T10:00:00Z"}"""
        override fun login() {}
        override fun logout() {}
    }

    private val fake = FakeNode()
    private val ctx get() = ApplicationProvider.getApplicationContext<android.content.Context>()
    private lateinit var real: TailNode

    @Before fun setUp() {
        real = Tailnet.node
        Tailnet.node = fake
        Tailnet.init(ctx)
        Prefs(ctx).boardUrl = "https://server.example/"
    }

    @After fun tearDown() {
        Prefs(ctx).builtInTailscale = false
        Tailnet.stop()
        Tailnet.node = real
    }

    private fun via(url: String) = Tailnet.proxySelector.select(URI(url)).first()

    @Test fun offByDefaultAndNothingStarts() {
        assertFalse(Prefs(ctx).builtInTailscale)
        assertEquals(Proxy.Type.DIRECT, via("https://server.example/api/state").type())
        assertFalse(Tailnet.ensureStarted())
        assertNull(fake.started)
    }

    @Test fun onlyTheBoardHostGoesThroughTheNode() {
        Prefs(ctx).builtInTailscale = true
        val p = via("https://server.example/api/state")
        assertEquals(Proxy.Type.HTTP, p.type())
        assertEquals(4567, (p.address() as InetSocketAddress).port)
        assertEquals("claude-control-phone server.example:443", fake.started)
        assertEquals(Proxy.Type.DIRECT, via("https://github.com/x").type())
        assertEquals(Proxy.Type.DIRECT, via("http://server.example/").type())
        Tailnet.stop() // still wanted: stays up
        assertEquals(0, fake.stops)
        Prefs(ctx).builtInTailscale = false
        Tailnet.stop()
        assertEquals(1, fake.stops)
        assertNull(Tailnet.proxyAddress())
    }

    @Test fun anIdleNodeStopsUnlessAScreenHoldsIt() {
        Tailnet.clearHolds()
        var t = 1_000_000L
        Tailnet.now = { t }
        Prefs(ctx).builtInTailscale = true
        via("https://server.example/api/state") // a background refresh starts it
        assertFalse(Tailnet.stopIfIdle())     // just used
        t += Tailnet.IDLE_MS - 1
        assertFalse(Tailnet.stopIfIdle())
        Tailnet.hold(true)                    // the board comes on screen
        t += Tailnet.IDLE_MS * 10
        assertFalse(Tailnet.stopIfIdle())
        Tailnet.hold(false)                   // and goes away: the wait starts again
        t += Tailnet.IDLE_MS - 1
        assertFalse(Tailnet.stopIfIdle())
        t += 1
        assertTrue(Tailnet.stopIfIdle())
        assertEquals(1, fake.stops)
        assertNull(Tailnet.proxyAddress())
        assertEquals(Proxy.Type.HTTP, via("https://server.example/api/state").type()) // the next request starts it again
        Tailnet.now = { android.os.SystemClock.elapsedRealtime() }
    }

    private fun challenge(proxyPort: Int, header: String?): Request? {
        val req = Request.Builder().url("https://server.example/").apply { header?.let { header("Proxy-Authorization", it) } }.build()
        val client = okhttp3.OkHttpClient()
        val address = Address("server.example", 443, client.dns, client.socketFactory, client.sslSocketFactory, client.hostnameVerifier, null, client.proxyAuthenticator, null, client.protocols, client.connectionSpecs, client.proxySelector)
        val route = Route(address, Proxy(Proxy.Type.HTTP, InetSocketAddress("127.0.0.1", proxyPort)), InetSocketAddress("127.0.0.1", proxyPort))
        val res = Response.Builder().request(req).protocol(Protocol.HTTP_1_1).code(407).message("auth").build()
        return Tailnet.proxyAuthenticator.authenticate(route, res)
    }

    @Test fun thePasswordGoesToOurProxyOnly() {
        Prefs(ctx).builtInTailscale = true
        Tailnet.ensureStarted()
        assertNotNull(challenge(4567, null)?.header("Proxy-Authorization"))
        assertNull(challenge(8080, null))
        assertNull(challenge(4567, "Basic wrong")) // no loop on a refusal
    }

    @Test fun statusWordsAndSignInAddress() {
        val zone = ZoneId.of("Europe/London")
        assertEquals("Connected as a@b.c. Sign-in lasts until 1 Jun 2027.", TailnetLine.of(Tailnet.parse(fake.status()), zone))
        assertTrue(Tailnet.parse("""{"state":"NeedsLogin","authURL":"https://login.tailscale.com/a/x"}""").needsSignIn)
        assertFalse(Tailnet.parse("""{"state":"NeedsLogin","authURL":"intent://evil"}""").needsSignIn)
    }

    @Test fun errorPageOffersTheRightThing() {
        val off = LoadProblem.network(LoadProblem.ERROR_TIMEOUT, null, "server.example", online = true, vpn = false)
        assertEquals(LoadProblem.Act.WAKE to LoadProblem.Act.OPEN_TAILSCALE, off.buttons(tailscaleApp = true, canBuiltIn = true))
        assertEquals(LoadProblem.Act.WAKE to LoadProblem.Act.USE_BUILT_IN, off.buttons(tailscaleApp = false, canBuiltIn = true))
        assertEquals(LoadProblem.Act.WAKE to LoadProblem.Act.TRY, off.buttons(tailscaleApp = false, canBuiltIn = false))
        val on = LoadProblem.network(LoadProblem.ERROR_CONNECT, null, "server.example", online = true, vpn = false, builtIn = true)
        assertEquals(LoadProblem.Act.WAKE to LoadProblem.Act.TRY, on.buttons(tailscaleApp = true, canBuiltIn = false))
        assertEquals("https://login.tailscale.com/a/x", LoadProblem.signIn("https://login.tailscale.com/a/x").signInUrl)
    }
}
