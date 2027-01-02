package app.claudecontrol

import android.content.Context
import android.content.Intent
import android.graphics.Bitmap
import android.graphics.Canvas
import android.os.Bundle
import android.os.Looper
import android.view.View
import android.view.ViewGroup
import android.webkit.WebView
import android.widget.Button
import android.widget.TextView
import androidx.test.core.app.ApplicationProvider
import app.claudecontrol.api.BoardApi
import app.claudecontrol.api.BoardError
import app.claudecontrol.phone.BoardActivity
import app.claudecontrol.phone.ConnectionView
import app.claudecontrol.phone.SettingsActivity
import app.claudecontrol.phone.WakeActivity
import app.claudecontrol.phone.WakeRing
import app.claudecontrol.phone.WakeWait
import app.claudecontrol.wake.WakeInfo
import app.claudecontrol.wake.WakeStore
import app.claudecontrol.wake.WakeTap
import app.claudecontrol.web.LoadProblem
import app.claudecontrol.web.LoadProblem.Act
import app.claudecontrol.web.LoadProblem.Kind
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Robolectric
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.Shadows.shadowOf
import org.robolectric.android.controller.ActivityController
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode
import org.robolectric.shadows.ShadowToast
import java.io.File
import java.security.cert.CertificateException
import java.util.concurrent.TimeUnit

/**
 * The connection states, Wake the Server and its guards, and the launcher shortcuts. No test sends a wake signal: the sender
 * is a fake. With CCCC_PREVIEW_DIR set, each state is also drawn to a picture there (Robolectric's graphics, not a phone).
 */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34])
@GraphicsMode(GraphicsMode.Mode.NATIVE)
class ConnectionTest {
    private val ctx: Context = ApplicationProvider.getApplicationContext()
    private val api = FakeApi()
    private var sent = 0
    private val boardApi = BoardActivity.apiFor
    private val lan = BoardActivity.wakeLan
    private val relay = BoardActivity.wakeRelay
    private val settingsApi = SettingsActivity.apiFor
    private val releases = SettingsActivity.releasesFor
    private val down get() = BoardError.Unreachable(java.net.SocketTimeoutException("timeout"))

    @Before fun fakes() {
        RuntimeEnvironment.setQualifiers("w411dp-h891dp-notnight-xxhdpi")
        for (f in listOf("claude-control", "claude-control-wake")) ctx.getSharedPreferences(f, Context.MODE_PRIVATE).edit().clear().commit()
        Prefs(ctx).boardUrl = "https://cc.example.com/"
        BoardActivity.apiFor = { api as BoardApi }
        BoardActivity.wakeLan = { _, _ -> sent++; 1 }
        BoardActivity.wakeRelay = { sent++; true }
        SettingsActivity.apiFor = { api }
        SettingsActivity.releasesFor = { FakeReleases() }
        ShadowToast.reset()
        motion(0f) // the fake clock runs on with every animation frame; still pictures keep the seconds exact
        // a phone on Wi-Fi, no VPN
        val cm = ctx.getSystemService(android.net.ConnectivityManager::class.java)
        val caps = org.robolectric.shadows.ShadowNetworkCapabilities.newInstance()
        shadowOf(caps).addCapability(android.net.NetworkCapabilities.NET_CAPABILITY_INTERNET)
        shadowOf(caps).addTransportType(android.net.NetworkCapabilities.TRANSPORT_WIFI)
        shadowOf(cm).setNetworkCapabilities(cm.activeNetwork, caps)
    }

    @After fun real() {
        BoardActivity.apiFor = boardApi; BoardActivity.wakeLan = lan; BoardActivity.wakeRelay = relay
        SettingsActivity.apiFor = settingsApi; SettingsActivity.releasesFor = releases
    }

    private fun motion(scale: Float) = android.provider.Settings.Global.putFloat(ctx.contentResolver, android.provider.Settings.Global.ANIMATOR_DURATION_SCALE, scale)
    private fun knowHowToWake() = WakeStore.open(ctx)!!.save(WakeInfo("02:00:00:00:00:01", "192.0.2.255", null, "server"), "cc.example.com")
    private fun views(v: View): List<View> = listOf(v) + ((v as? ViewGroup)?.let { g -> (0 until g.childCount).flatMap { views(g.getChildAt(it)) } } ?: emptyList())
    private fun status(a: android.app.Activity) = views(a.window.decorView).filterIsInstance<ConnectionView>().single()
    private fun ring(a: android.app.Activity) = views(a.window.decorView).filterIsInstance<WakeRing>().single()
    private fun title(a: android.app.Activity) = status(a).title.text.toString()
    private fun line(a: android.app.Activity) = status(a).line.text.toString()
    private fun shown(b: Button) = if (b.visibility == View.VISIBLE) b.text.toString() else null
    private fun loaded(a: android.app.Activity) = shadowOf(views(a.window.decorView).filterIsInstance<WebView>().single()).lastLoadedUrl

    /** Lets background work finish without moving the clock. */
    private fun settle() = repeat(8) { shadowOf(Looper.getMainLooper()).idle(); Thread.sleep(15) }
    private fun pass(seconds: Int) = repeat(seconds) { shadowOf(Looper.getMainLooper()).idleFor(1, TimeUnit.SECONDS); if (it % 10 == 0) Thread.sleep(5) }
    private fun open(i: Intent = Intent(ctx, BoardActivity::class.java), state: Bundle? = null): ActivityController<BoardActivity> {
        val c = Robolectric.buildActivity(BoardActivity::class.java, i)
        if (state == null) c.setup() else c.setup(state)
        settle()
        return c
    }

    private fun picture(a: android.app.Activity, name: String) {
        val dir = System.getenv("CCCC_PREVIEW_DIR")?.takeIf { it.isNotBlank() }?.let(::File) ?: return
        settle()
        val root = a.window.decorView
        val bmp = Bitmap.createBitmap(root.width, root.height, Bitmap.Config.ARGB_8888)
        root.draw(Canvas(bmp))
        dir.mkdirs()
        File(dir, "$name.png").outputStream().use { bmp.compress(Bitmap.CompressFormat.PNG, 90, it) }
    }

    // ---- what each failure means

    @Test fun everyFailureHasOneStateAndOnlyAnUnansweredServerIsWoken() {
        val h = "my-server.example.ts.net"
        fun of(e: Exception, online: Boolean = true, vpn: Boolean = true) = LoadProblem.of(e, h, online, vpn, false)
        val cases = mapOf(
            of(down) to Kind.NOT_ANSWERING, of(down, online = false) to Kind.OFFLINE, of(down, vpn = false) to Kind.TAILSCALE_OFF,
            of(BoardError.DeviceRequired()) to Kind.SIGN_IN, of(BoardError.NotOwner("no")) to Kind.REFUSED, of(BoardError.ServiceDown("")) to Kind.BOARD_DOWN,
            of(BoardError.Http(502, "")) to Kind.BOARD_DOWN, of(BoardError.Unreachable(java.io.IOException(CertificateException("bad")))) to Kind.INSECURE,
            of(BoardError.CantConfirm()) to Kind.OTHER, LoadProblem.signIn("https://login.example/x") to Kind.TAILSCALE_SIGN_IN)
        for ((p, k) in cases) {
            assertEquals(k, p!!.kind)
            assertEquals(p.title, k == Kind.NOT_ANSWERING, p.offerWake)
            for (app in listOf(true, false)) for (own in listOf(true, false)) p.buttons(app, own).let { (m, q) -> assertTrue(p.title, m == null || m != q); assertEquals(k == Kind.NOT_ANSWERING, m == Act.WAKE || q == Act.WAKE) }
            p.technical?.let { assertFalse(it in p.title || it in p.detail) }
            for (w in listOf(p.title, p.detail)) assertFalse(w, "board" in w)
        }
        assertNull("a fresh code is asked for on the page", of(BoardError.StepUpRequired()))
        assertNull("no filled button for a bad certificate", LoadProblem.insecure(h).main)
    }

    // ---- the wake guards

    @Test fun aTapIsGoodOnceAndNotForLong() {
        val k = WakeTap.make(1000)
        assertFalse(WakeTap.take("guess", 1001)); assertFalse(WakeTap.take(null, 1001))
        assertTrue(WakeTap.take(k, 1002)); assertFalse(WakeTap.take(k, 1003))
        assertFalse(WakeTap.take(WakeTap.make(1000), 1000 + WakeTap.GOOD_FOR_MS + 1))
    }

    @Test fun onlyAFreshTapWakes() {
        knowHowToWake(); api.stateError = down
        // another app, with no key and with a made-up one; then an old Intent coming back, and a screen being rebuilt
        open(Intent(BoardActivity.ACTION_WAKE, null, ctx, BoardActivity::class.java)); pass(3)
        open(Intent(BoardActivity.ACTION_WAKE, null, ctx, BoardActivity::class.java).putExtra(BoardActivity.EXTRA_TAP, "x")); pass(3)
        open(BoardActivity.wakeIntent(ctx), Bundle()); pass(3)
        assertEquals(0, sent)
        val tap = BoardActivity.wakeIntent(ctx)
        val c = open(tap); pass(1); settle()
        assertEquals(1, sent)
        c.newIntent(tap); pass(3); settle() // the same Intent again
        open(tap); pass(3)
        assertEquals(1, sent)
    }

    @Test fun theShortcutsOwnScreenIsPrivateAndPassesOnOnlyAFreshTap() {
        val info = ctx.packageManager.getActivityInfo(android.content.ComponentName(ctx, WakeActivity::class.java), 0)
        assertFalse(info.exported)
        fun next(flags: Int, state: Bundle?): Intent {
            val c = Robolectric.buildActivity(WakeActivity::class.java, Intent(ctx, WakeActivity::class.java).addFlags(flags)).create(state)
            assertTrue(c.get().isFinishing)
            return shadowOf(c.get()).nextStartedActivity
        }
        next(0, null).let { assertEquals(BoardActivity.ACTION_WAKE, it.action); assertTrue(WakeTap.take(it.getStringExtra(BoardActivity.EXTRA_TAP), android.os.SystemClock.elapsedRealtime())) }
        assertNull(next(Intent.FLAG_ACTIVITY_LAUNCHED_FROM_HISTORY, null).action)
        assertNull(next(0, Bundle()).action)
    }

    @Test fun anAwakeServerIsOpenedNotWoken() {
        knowHowToWake()
        val a = open(BoardActivity.wakeIntent(ctx)).get(); settle()
        assertEquals(0, sent)
        assertEquals("cc.example.com is already awake", ShadowToast.getTextOfLatestToast())
        assertEquals("https://cc.example.com/", loaded(a))
        // awake, but Claude Control is not running there: that is said, and nothing is woken
        api.stateError = BoardError.ServiceDown("")
        val b = open(BoardActivity.wakeIntent(ctx)).get(); pass(2); settle()
        assertEquals(0, sent)
        assertEquals("Claude Control isn't running on cc.example.com", title(b))
    }

    // ---- the wake itself

    private fun waking(): BoardActivity { knowHowToWake(); api.stateError = down; return open(BoardActivity.wakeIntent(ctx)).get().also { settle() } }

    @Test fun theCountdownGoesFromAsleepToOffToOverdueToGivenUp() {
        val a = waking()
        assertEquals("Waking cc.example.com", title(a))
        assertEquals("Back in about 30 seconds.", line(a))
        assertEquals("Stop waiting", shown(status(a).quiet)); assertNull(shown(status(a).main)); assertNull(shown(status(a).details))
        pass(6); picture(a, "wake-1-asleep")
        assertTrue(ring(a).reading, ring(a).reading.startsWith("0:2"))
        pass(30); picture(a, "wake-2-longer")
        assertEquals("Starting cc.example.com", title(a))
        assertTrue(line(a), line(a).startsWith("Not back yet, so it was probably switched off. About "))
        val est = WakeStore.open(ctx)!!.estimate()
        pass(est.off - 25); picture(a, "wake-3-overdue")
        assertEquals("Taking longer than usual", title(a))
        assertTrue(ring(a).reading, ring(a).reading.startsWith("+0:"))
        assertEquals("Try now", shown(status(a).main)); assertEquals("Stop waiting", shown(status(a).quiet))
        pass(est.giveUp - est.off); picture(a, "wake-4-gave-up")
        assertEquals("cc.example.com didn't answer", title(a))
        assertEquals("Wake the Server again", shown(status(a).main)); assertEquals("Connection details", shown(status(a).details))
        assertEquals(1, sent)
    }

    @Test fun aServerLastSeenLongAgoLooksSwitchedOff() {
        knowHowToWake()
        WakeStore.open(ctx)!!.sawServer("cc.example.com", System.currentTimeMillis() / 1000 - 30 * 86400)
        api.stateError = down
        val a = open(BoardActivity.wakeIntent(ctx)).get(); settle()
        assertEquals("Starting cc.example.com", title(a))
        assertTrue(line(a), line(a).startsWith("It looks switched off, so this takes about "))
        pass(5); picture(a, "wake-5-switched-off")
    }

    @Test fun whenItIsBackItSaysSoThenOpensAndRemembersHowLongItTook() {
        val a = waking()
        pass(9)
        val before = loaded(a)
        api.stateError = null
        var n = 0
        while (title(a) != "cc.example.com is back" && n++ < 40) shadowOf(Looper.getMainLooper()).idleFor(100, TimeUnit.MILLISECONDS)
        assertEquals("cc.example.com is back", title(a)); assertEquals("\u2713", ring(a).reading)
        assertNotEquals("https://cc.example.com/", before)
        shadowOf(Looper.getMainLooper()).idleFor(600, TimeUnit.MILLISECONDS); picture(a, "wake-6-back")
        pass(2); settle()
        assertEquals("https://cc.example.com/", loaded(a))
        assertTrue(WakeStore.open(ctx)!!.estimate().sleep in 8..14)
    }

    @Test fun theRingMovesOnlyWhenAnimationsAreOn() {
        val still = WakeRing(ctx)
        still.sending(); still.show(0.3f, "0:20"); still.show(0.1f, "1:30"); still.finish()
        assertFalse(still.running)
        motion(1f)
        val r = WakeRing(ctx)
        r.show(0.3f, "0:20"); assertTrue(r.running); assertEquals("0:20", r.reading)
        r.stop(); assertFalse(r.running)
    }

    @Test fun stopWaitingReallyStops() {
        val a = waking()
        pass(3)
        status(a).quiet.performClick()
        assertEquals("cc.example.com isn't answering", title(a))
        assertEquals("Wake the Server", shown(status(a).main))
        pass(40)
        assertEquals("cc.example.com isn't answering", title(a)); assertEquals(1, sent)
        status(a).main.performClick(); settle()
        assertEquals(2, sent)
    }

    @Test fun stoppingBeforeTheRelayIsAskedKeepsItUnasked() {
        WakeStore.open(ctx)!!.save(WakeInfo("02:00:00:00:00:01", "192.0.2.255", null, "server"), "cc.example.com")
        var relayed = 0
        val a = open().get()
        val gate = java.util.concurrent.CountDownLatch(1)
        val w = WakeWait(a, ConnectionView(a, true), { "cc.example.com" }, { LoadProblem.notAnswering("cc.example.com") }, { gate.await(5, TimeUnit.SECONDS); 1 }, { relayed++; true }, {}, {}, {}, {}, {})
        w.start(WakeStore.open(ctx)!!, WakeInfo("02:00:00:00:00:01", "192.0.2.255", "https://relay.example/x", "server"))
        settle(); w.cancel(); gate.countDown(); settle()
        assertEquals(0, relayed); assertFalse(w.active)
    }

    @Test fun anotherServersDetailsAreNeverUsed() {
        knowHowToWake(); api.stateError = down
        WakeStore.open(ctx)!!.run { assertTrue(isFor("cc.example.com")); assertFalse(isFor("other.example.com")) }
        Prefs(ctx).boardUrl = "https://other.example.com/"
        val a = open(BoardActivity.wakeIntent(ctx)).get(); settle()
        assertEquals(0, sent)
        assertEquals("Connect once at home first, so this phone learns how to wake other.example.com.", line(a))
        picture(a, "wake-7-not-learned")
    }

    @Test fun aSignalThatCouldNotBeSentIsSaid() {
        BoardActivity.wakeLan = { _, _ -> sent++; 0 }
        val a = waking(); pass(1)
        assertEquals("Couldn't send the wake signal", title(a))
        picture(a, "wake-8-not-sent")
    }

    // ---- without a wake

    @Test fun aServerThatComesBackByItselfOpensAndIsNotWoken() {
        api.stateError = down
        val a = open().get()
        val client = shadowOf(views(a.window.decorView).filterIsInstance<WebView>().single()).webViewClient
        pass(8); settle() // the page is still loading after seven seconds: the app asks for itself
        assertEquals("cc.example.com isn't answering", title(a))
        assertTrue(line(a), Regex("Trying again in \\d+ s\\.").containsMatchIn(line(a)))
        assertTrue(client != null)
        picture(a, "state-not-answering")
        api.stateError = null
        pass(17); settle()
        assertEquals(0, sent)
        assertEquals(View.GONE, (status(a).parent as View).visibility)
    }

    @Test fun eachStateOfThePageHasItsPicture() {
        val h = "my-server.example.ts.net"
        val a = open().get()
        val show = BoardActivity::class.java.getDeclaredMethod("showProblem", LoadProblem.Problem::class.java).apply { isAccessible = true }
        for ((n, p) in listOf(
            "offline" to LoadProblem.network(0, null, h, online = false, vpn = false), "tailscale-off" to LoadProblem.network(-8, null, h, online = true, vpn = false),
            "tailscale-sign-in" to LoadProblem.signIn("https://login.example/x"), "sign-in" to LoadProblem.signInNeeded(), "not-running" to LoadProblem.http(502, h)!!,
            "not-secure" to LoadProblem.insecure(h), "refused" to LoadProblem.http(403, h)!!)) {
            show.invoke(a, p)
            assertEquals(p.title, title(a)); assertEquals("Connection details", shown(status(a).details))
            picture(a, "state-$n")
        }
    }

    // ---- what counts as the server having answered

    private fun client(a: BoardActivity) = shadowOf(views(a.window.decorView).filterIsInstance<WebView>().single()).webViewClient
    private fun web(a: BoardActivity) = views(a.window.decorView).filterIsInstance<WebView>().single()
    private fun field(a: BoardActivity, n: String): Any? = BoardActivity::class.java.getDeclaredField(n).apply { isAccessible = true }.get(a)
    private fun loading(a: BoardActivity) = views(a.window.decorView).filterIsInstance<app.claudecontrol.phone.LoadingView>().single().visibility == View.VISIBLE
    private fun seen() = WakeStore.open(ctx)!!.seen
    private val home = "https://cc.example.com/"

    /** A page that really came, in WebView's order. */
    private fun arrive(a: BoardActivity, url: String = home) { client(a).onPageStarted(web(a), url, null); client(a).doUpdateVisitedHistory(web(a), url, false); client(a).onPageFinished(web(a), url); settle() }

    @Test fun aNewAddressFetchesItsOwnWakeDetailsHoweverItWasChanged() {
        val asked = mutableListOf<String>()
        BoardActivity.apiFor = { base -> object : BoardApi by api { override suspend fun wakeJson(): String? { asked += base(); return null } } }
        val a = open().get()
        arrive(a); arrive(a)
        assertEquals(listOf(home), asked)
        BoardActivity::class.java.getDeclaredMethod("confirmBoardUrl", String::class.java).apply { isAccessible = true }.invoke(a, "https://other.example.com/")
        org.robolectric.shadows.ShadowAlertDialog.getLatestAlertDialog().getButton(android.app.AlertDialog.BUTTON_POSITIVE).performClick()
        settle(); arrive(a, "https://other.example.com/")
        assertEquals(listOf(home, "https://other.example.com/"), asked)
    }

    @Test fun anAppLeftOpenKnowsTheServerIsStillThere() {
        knowHowToWake()
        val long = System.currentTimeMillis() / 1000 - 86400
        fun forget() = ctx.getSharedPreferences("claude-control-wake", Context.MODE_PRIVATE).edit().putLong("seen", long).commit()
        arrive(open().get()); forget() // the page is up, so only the poll asks from here on
        pass(20); settle()
        assertTrue("the status poll", seen() > long + 86000)
        forget(); connection()
        assertTrue("the connection test", seen() > long + 86000)
        WakeStore.open(ctx)!!.run {
            sawServer("cc.example.com", 5_000_000_000); sawServer("cc.example.com", 5_000_000_059)
            assertEquals("once a minute is enough", 5_000_000_000, seen)
            sawServer("cc.example.com", 5_000_000_060); assertEquals(5_000_000_060, seen)
            sawServer("other.example.com", 6_000_000_000); assertEquals("another server", 5_000_000_060, seen)
        }
    }

    @Test fun aStoppedLoadIsNotAnAnswer() {
        knowHowToWake(); api.stateError = down
        val a = open(Intent(BoardActivity.ACTION_FILES, null, ctx, BoardActivity::class.java)).get()
        client(a).onPageFinished(web(a), home + "files/"); settle() // WebView's word for a load that was stopped
        assertEquals(0, seen()); assertTrue(loading(a)); assertEquals(home + "files/", field(a, "wanted"))
        client(a).doUpdateVisitedHistory(web(a), home + "files/", false); client(a).onPageFinished(web(a), home + "files/")
        assertTrue(seen() > 0); assertFalse(loading(a)); assertNull(field(a, "wanted"))
    }

    @Test fun theShortcutsCheckIsNotEndedByTheLoadItStopped() {
        knowHowToWake()
        val gate = kotlinx.coroutines.CompletableDeferred<Unit>()
        BoardActivity.apiFor = { object : BoardApi by api { override suspend fun state(): app.claudecontrol.api.BoardSnapshot { gate.await(); throw down } } }
        val c = open(); val a = c.get()
        c.newIntent(BoardActivity.wakeIntent(ctx)); settle()
        client(a).onPageFinished(web(a), home)
        assertTrue("still checking", loading(a)); assertEquals(0, seen())
        gate.complete(Unit); settle()
        assertEquals(1, sent); assertEquals("Waking cc.example.com", title(a))
    }

    @Test fun aMoveWithinThePageAndAFileBothEndTheLoadingScreen() {
        val a = open(Intent(BoardActivity.ACTION_USAGE, null, ctx, BoardActivity::class.java)).get()
        assertTrue(loading(a))
        client(a).doUpdateVisitedHistory(web(a), "$home#usage", false); client(a).onPageFinished(web(a), "$home#usage") // no onPageCommitVisible
        assertFalse(loading(a)); assertNull(field(a, "wanted"))
        val b = open(Intent(BoardActivity.ACTION_FILES, null, ctx, BoardActivity::class.java)).get()
        assertTrue(loading(b))
        shadowOf(web(b)).downloadListener.onDownloadStart("blob:x", "", "", "", 0)
        assertFalse(loading(b)); assertNull(field(b, "wanted"))
    }

    // ---- what a wake teaches

    private fun learned() = ctx.getSharedPreferences("claude-control-wake", Context.MODE_PRIVATE).run { getInt("took_sleep", 0) to getInt("took_off", 0) }
    private fun back(a: BoardActivity) { api.stateError = null; pass(4); settle(); assertEquals(View.GONE, (status(a).parent as View).visibility) }

    @Test fun anOrdinaryWakeIsLearned() { val a = waking(); pass(10); back(a); assertTrue(learned().toString(), learned().first in 9..15) }

    @Test fun timeThePhoneSleptIsNotLearned() {
        val a = waking(); pass(5)
        org.robolectric.shadows.ShadowSystemClock.advanceBy(java.time.Duration.ofSeconds(60))
        back(a)
        assertEquals(0 to 0, learned())
    }

    @Test fun timeThePhoneSleptIsNotLearnedEvenIfALookFailsFirst() {
        val a = waking(); pass(5)
        org.robolectric.shadows.ShadowSystemClock.advanceBy(java.time.Duration.ofSeconds(60))
        pass(4) // looks go on failing for a moment after it wakes
        back(a)
        assertEquals(0 to 0, learned())
    }

    @Test fun nothingIsLearnedWhenThePhoneWasOffline() {
        val a = waking(); pass(5)
        val cm = ctx.getSystemService(android.net.ConnectivityManager::class.java)
        val was = cm.getNetworkCapabilities(cm.activeNetwork)
        shadowOf(cm).setNetworkCapabilities(cm.activeNetwork, org.robolectric.shadows.ShadowNetworkCapabilities.newInstance()); pass(3)
        shadowOf(cm).setNetworkCapabilities(cm.activeNetwork, was); pass(3)
        back(a)
        assertEquals(0 to 0, learned())
    }

    @Test fun nothingIsLearnedFromAServerThatWasAlreadyUp() {
        knowHowToWake()
        // not answering when asked, but 502 by the first look after the signal
        var n = 0
        BoardActivity.apiFor = { object : BoardApi by api { override suspend fun state(): app.claudecontrol.api.BoardSnapshot { n++; if (n == 1) throw down; if (n < 6) throw BoardError.Http(502, ""); return api.state() } } }
        ctx.getSharedPreferences("claude-control", Context.MODE_PRIVATE).edit().putBoolean("agent_haptics", false).commit()
        val a = open(BoardActivity.wakeIntent(ctx)).get(); pass(14); settle()
        assertEquals(1, sent); assertEquals(View.GONE, (status(a).parent as View).visibility)
        assertEquals(0 to 0, learned())
    }

    // ---- states that used to be dead ends

    @Test fun aFreshInstallAsksForTheServerInsteadOfWakingTheExampleAddress() {
        ctx.getSharedPreferences("claude-control", Context.MODE_PRIVATE).edit().clear().commit()
        api.stateError = down
        val a = open().get(); pass(8); settle()
        assertEquals("Not connected to a server yet", title(a))
        assertEquals("Set the server address", shown(status(a).main)); assertNull(shown(status(a).quiet)); assertNull(shown(status(a).details))
        picture(a, "state-no-server")
        status(a).main.performClick()
        assertEquals(SettingsActivity::class.java.name, shadowOf(a).nextStartedActivity.component?.className)
        val b = open(BoardActivity.wakeIntent(ctx)).get(); settle() // the shortcut, just as early
        assertEquals("Not connected to a server yet", title(b)); assertEquals(0, sent)
        // an app built with its server's address needs nothing set: once it has answered, it can be asleep
        WakeStore.open(ctx)!!.sawServer("cc.example.com")
        val c = open().get(); pass(8); settle()
        assertEquals("cc.example.com isn't answering", title(c))
    }

    @Test fun aHalfStartedServerIsAskedAgainUntilItIsReady() {
        api.stateError = down
        val a = open().get(); pass(8); settle()
        assertEquals("cc.example.com isn't answering", title(a))
        api.stateError = BoardError.Http(502, ""); pass(17); settle()
        assertEquals("Claude Control isn't running on cc.example.com", title(a))
        assertEquals("Try now", shown(status(a).main)); assertNull(shown(status(a).quiet))
        pass(34); settle() // and again, and again
        assertEquals("Claude Control isn't running on cc.example.com", title(a))
        assertTrue(line(a), "Trying again in" in line(a))
        picture(a, "state-starting")
        api.stateError = null; pass(17); settle()
        assertEquals(View.GONE, (status(a).parent as View).visibility); assertEquals(0, sent)
    }

    @Test fun signingOutShowsAtTheTopToo() {
        val store = app.claudecontrol.auth.DeviceAuth.store()
        val a = connection()
        api.whoamiError = BoardError.DeviceRequired(); api.stateError = BoardError.DeviceRequired()
        views(a.window.decorView).filterIsInstance<Button>().first { it.text == "Sign out of this phone" }.performClick(); settle()
        assertEquals("Sign in to use Claude Control", title(a)); assertTrue(store?.signedIn != true)
    }

    // ---- the Connection screen

    private fun connection(): SettingsActivity = Robolectric.buildActivity(SettingsActivity::class.java).setup().get().also { settle() }

    @Test fun theConnectionScreenShowsTheSameStates() {
        val a = connection()
        assertEquals("Connected to cc.example.com", title(a)); assertEquals("Open Claude Control", shown(status(a).main))
        picture(a, "connection-connected")
        api.whoamiError = BoardError.DeviceRequired(); api.stateError = BoardError.DeviceRequired()
        assertEquals("Sign in to use Claude Control", title(connection()))
        api.whoamiError = down; api.stateError = down
        val b = connection()
        assertEquals("cc.example.com isn't answering", title(b)); picture(b, "connection-not-answering")
        assertEquals(0, sent)
        // Wake the Server there hands over to the one countdown
        status(b).main.performClick()
        assertEquals(BoardActivity.ACTION_WAKE, shadowOf(b).nextStartedActivity.action)
        assertTrue(b.isFinishing)
        RuntimeEnvironment.setQualifiers("+night"); picture(connection(), "connection-dark")
    }

    @Test fun anAddressNeverReachedAsksForTheAddressNotAWake() {
        ctx.getSharedPreferences("claude-control", Context.MODE_PRIVATE).edit().clear().commit()
        api.whoamiError = down
        val a = connection()
        assertEquals("Not connected to a server yet", title(a)); assertEquals("Try now", shown(status(a).main))
        assertTrue(views(a.window.decorView).filterIsInstance<android.widget.EditText>().single().isShown)
        picture(a, "connection-first-run")
    }

    @Test fun nothingWasLostFromTheConnectionScreen() {
        val all = views(connection().window.decorView).filterIsInstance<TextView>().map { it.text.toString() }
        for (s in listOf("Change address", "Save", "Built-in Tailscale", "Sign in to Tailscale", "Sign out of Tailscale", "Open links in this app", "Sign in this phone", "Sign out of this phone", "Test the connection", "Copy details", "Apps and updates", "All settings")) assertTrue(s, s in all)
        assertTrue(all.any { "Open source:" in it })
    }

    // ---- the launcher's long-press menu

    @Test fun fourShortcutsEachWithItsOwnIcon() {
        val s = BoardActivity.shortcuts(ctx)
        assertEquals(listOf("Wake the Server", "Files", "Usage", "Connection"), s.sortedBy { it.rank }.map { it.shortLabel.toString() })
        assertEquals(4, s.map { it.toShortcutInfo().let { i -> shadowIcon(i) } }.toSet().size)
        assertEquals(WakeActivity::class.java.name, s[0].intent.component?.className)
        assertNull("the shortcut itself carries no key", s[0].intent.extras)
        assertEquals("https://cc.example.com/files/", loaded(open(s[1].intent).get()))
        assertEquals("https://cc.example.com/#usage", loaded(open(s[2].intent).get()))
        assertEquals(SettingsActivity::class.java.name, s[3].intent.component?.className)
    }

    private fun shadowIcon(i: android.content.pm.ShortcutInfo): Int =
        (android.content.pm.ShortcutInfo::class.java.getDeclaredMethod("getIcon").apply { isAccessible = true }.invoke(i) as android.graphics.drawable.Icon).resId
}
