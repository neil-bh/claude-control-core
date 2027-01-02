package app.claudecontrol

import android.Manifest
import android.app.Application
import android.app.NotificationManager
import android.content.Context
import android.os.Looper
import android.view.View
import android.widget.FrameLayout
import android.widget.Switch
import android.widget.TextView
import androidx.test.core.app.ApplicationProvider
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Robolectric
import org.robolectric.RobolectricTestRunner
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config
import app.claudecontrol.api.BoardError
import app.claudecontrol.phone.SettingsActivity
import app.claudecontrol.usage.Problem
import app.claudecontrol.usage.UsageFetch
import app.claudecontrol.usage.UsageNotifier
import app.claudecontrol.usage.UsageRefresh
import app.claudecontrol.usage.UsageSchedule
import app.claudecontrol.usage.UsageView
import app.claudecontrol.usage.UsageWidgets

/** Usage on the phone: what is kept and shown when the board answers, when it cannot, and the notification and widgets. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34])
class UsagePhoneTest {
    private val ctx = ApplicationProvider.getApplicationContext<Context>()
    private val fake = FakeApi()
    private lateinit var prefs: Prefs
    private val t0 = 1794945600_000L // 17 Nov 2026 20:00 GMT

    @Before fun up() {
        ctx.getSharedPreferences("claude-control", Context.MODE_PRIVATE).edit().clear().commit()
        prefs = Prefs(ctx)
        SettingsActivity.apiFor = { fake }
        SettingsActivity.releasesFor = { FakeReleases() } // never GitHub
        UsageRefresh.apiFor = { fake }
    }

    private fun link() { prefs.boardUrl = "https://box.example.ts.net/" }
    private fun fetch(at: Long = t0) = runBlocking { UsageFetch.run(prefs, fake, at) }

    @Test fun notLinkedSaysSoAndDoesNotAsk() {
        val o = fetch()
        assertEquals(Problem.NOT_LINKED, o.view.problem)
        assertEquals(0, fake.usageCalls)
        assertTrue(o.view.status.startsWith("Not linked"))
    }

    @Test fun aGoodAnswerIsKeptAndShownCurrent() {
        link()
        val v = fetch().view
        assertNull(v.problem)
        assertFalse(v.greyed)
        assertEquals(59.0, v.reading!!.fh!!.pct, 0.0)
        assertEquals("Updated 20:00", v.status)
        assertEquals(v.reading, UsageView.load(prefs, t0).reading)
    }

    @Test fun unreachableKeepsTheLastNumbersGreyed() {
        link()
        fetch()
        fake.usageError = BoardError.Unreachable()
        val v = fetch(t0 + 10 * 60_000L).view
        assertEquals(Problem.UNREACHABLE, v.problem)
        assertEquals(59.0, v.reading!!.fh!!.pct, 0.0)
        assertTrue(v.greyed)
        assertEquals("Can't reach Claude Control (Tailscale off?) · last read 20:00", v.status)
        // and it comes back
        fake.usageError = null
        assertNull(fetch(t0 + 20 * 60_000L).view.problem)
    }

    @Test fun eachFailureIsWordedForWhatItIs() {
        link()
        fake.usageError = BoardError.NotFound("")
        assertEquals(Problem.BOARD_TOO_OLD, fetch().view.problem)
        fake.usageError = BoardError.NotOwner("")
        assertEquals(Problem.NOT_OWNER, fetch().view.problem)
        fake.usageError = BoardError.Http(502, "")
        assertEquals(Problem.UNREACHABLE, fetch().view.problem)
        fake.usageError = null
        fake.usageBody = "<html>a captive portal</html>"
        val v = fetch().view
        assertEquals(Problem.UNREADABLE, v.problem)
        assertNull("nothing unreadable is kept", v.reading)
    }

    @Test fun anOldReadingIsGreyedEvenWithoutAFailure() {
        link()
        fetch()
        val v = UsageView.load(prefs, t0 + 50 * 60_000L)
        assertTrue(v.greyed)
        assertEquals("Last read 20:00", v.status)
    }

    @Test fun alertsOnlyWhenAskedForAndOnce() {
        link()
        fake.usageBody = fake.usageBody.replace("\"pct\": 59.0", "\"pct\": 91.0")
        assertTrue(fetch().alerts.isEmpty())
        prefs.usageAlerts = true
        assertEquals(listOf(90), fetch().alerts.map { it.level })
        assertTrue(fetch().alerts.isEmpty())
        fake.usageError = BoardError.Unreachable()
        assertTrue("no alerts from last-known numbers", fetch().alerts.isEmpty())
    }

    @Test fun scheduleWantedOnlyWhenSomethingIsOn() {
        assertFalse(UsageSchedule.wanted(prefs, 0))
        assertTrue(UsageSchedule.wanted(prefs, 1))
        prefs.usageAlerts = true
        assertTrue(UsageSchedule.wanted(prefs, 0))
    }

    private fun grantNotifications() = shadowOf(ctx as Application).grantPermissions(Manifest.permission.POST_NOTIFICATIONS)
    private fun nm() = ctx.getSystemService(NotificationManager::class.java)

    @Test fun theNotificationIsOptInQuietAndOngoing() = runBlocking {
        link()
        grantNotifications()
        UsageRefresh.run(ctx, t0)
        assertTrue("off by default", shadowOf(nm()).allNotifications.isEmpty())
        prefs.usageNotify = true
        UsageRefresh.run(ctx, t0)
        val n = shadowOf(nm()).allNotifications.single()
        assertEquals("5h 59% · wk 43%", n.extras.getString("android.title"))
        assertEquals("resets 21:27 · 2 waiting · limit ≈ 20:55 at this rate", n.extras.getCharSequence("android.text").toString())
        assertTrue(n.flags and android.app.Notification.FLAG_ONGOING_EVENT != 0)
        assertEquals(UsageNotifier.CHANNEL, n.channelId)
        assertEquals(NotificationManager.IMPORTANCE_LOW, nm().getNotificationChannel(UsageNotifier.CHANNEL).importance)
        assertEquals("Open usage", n.actions.single().title)
        val open = shadowOf(n.actions.single().actionIntent).savedIntent
        assertEquals("https://box.example.ts.net/#usage", open.dataString)
        assertEquals("https://box.example.ts.net/", shadowOf(n.contentIntent).savedIntent.dataString)
        // unreachable: the last numbers stay, marked, and the line says what is wrong
        fake.usageError = BoardError.Unreachable()
        UsageRefresh.run(ctx, t0 + 60_000L)
        val m = shadowOf(nm()).allNotifications.single()
        assertEquals("5h 59% · wk 43% (last known)", m.extras.getString("android.title"))
        assertTrue(m.extras.getCharSequence("android.text").toString().startsWith("Can't reach Claude Control"))
        // switched off: gone
        prefs.usageNotify = false
        UsageRefresh.redraw(ctx)
        assertTrue(shadowOf(nm()).allNotifications.isEmpty())
    }

    @Test fun noNotificationWithoutThePermission() = runBlocking {
        link()
        prefs.usageNotify = true
        shadowOf(ctx as Application).denyPermissions(Manifest.permission.POST_NOTIFICATIONS)
        UsageRefresh.run(ctx, t0)
        assertTrue(shadowOf(nm()).allNotifications.isEmpty())
    }

    @Test fun anAlertIsALoudSeparateNotification() = runBlocking {
        link()
        grantNotifications()
        prefs.usageAlerts = true
        fake.usageBody = fake.usageBody.replace("\"pct\": 59.0", "\"pct\": 72.0")
        UsageRefresh.run(ctx, t0)
        val a = shadowOf(nm()).allNotifications.single()
        assertEquals(UsageNotifier.CHANNEL_ALERTS, a.channelId)
        assertEquals("5-hour limit at 72%", a.extras.getString("android.title"))
        assertEquals(NotificationManager.IMPORTANCE_HIGH, nm().getNotificationChannel(UsageNotifier.CHANNEL_ALERTS).importance)
    }

    @Test fun aSessionThatStartsWaitingGetsOneNeedsYouAlertAndItIsTakenBackOnceAnswered() = runBlocking {
        // 1.1.0: the board's Web Push cannot reach the app's WebView; the usage refresh alerts instead
        link()
        grantNotifications()
        UsageRefresh.run(ctx, t0)
        assertTrue("off by default", shadowOf(nm()).allNotifications.isEmpty())
        prefs.needsAlerts = true
        assertTrue(UsageSchedule.wanted(prefs, 0))
        UsageRefresh.run(ctx, t0)
        assertTrue("what already waits is not news", shadowOf(nm()).allNotifications.isEmpty())
        val one = """{"project": "my-app", "who": "Sam", "what": "Allow Bash?"}"""
        val two = """{"project": "new-one", "who": null, "what": "Pick a name?"}"""
        assertTrue(fake.usageBody.contains(one))
        fake.usageBody = fake.usageBody.replace(one, "$one, $two")
        UsageRefresh.run(ctx, t0 + 60_000L)
        val n = shadowOf(nm()).allNotifications.single()
        assertEquals(UsageNotifier.CHANNEL_NEEDS, n.channelId)
        assertEquals("new-one needs you", n.extras.getString("android.title"))
        assertEquals("Pick a name?", n.extras.getCharSequence("android.text").toString())
        assertEquals("https://box.example.ts.net/?p=new-one", shadowOf(n.contentIntent).savedIntent.dataString)
        assertEquals(NotificationManager.IMPORTANCE_HIGH, nm().getNotificationChannel(UsageNotifier.CHANNEL_NEEDS).importance)
        UsageRefresh.run(ctx, t0 + 120_000L)
        assertEquals("once per wait", 1, shadowOf(nm()).allNotifications.size)
        fake.usageBody = fake.usageBody.replace(", $two", "")
        UsageRefresh.run(ctx, t0 + 180_000L)
        assertTrue("answered: taken back", shadowOf(nm()).allNotifications.isEmpty())
    }

    private fun texts(v: View): List<String> = if (v is TextView) listOf(v.text.toString())
        else if (v is android.view.ViewGroup) (0 until v.childCount).flatMap { texts(v.getChildAt(it)) } else emptyList()

    private fun views(v: View): List<View> = listOf(v) +
        if (v is android.view.ViewGroup) (0 until v.childCount).flatMap { views(v.getChildAt(it)) } else emptyList()

    private fun render(rv: android.widget.RemoteViews): View = rv.apply(ctx, FrameLayout(ctx))

    @Test fun widgetsShowTheNumbersAndThenWhatIsWrong() {
        link()
        fetch()
        var v = UsageView.load(prefs, t0)
        val small = texts(render(UsageWidgets.small(ctx, prefs, v)))
        assertEquals(listOf("59", "wk 43%", "resets 21:27"), small)
        val medium = texts(render(UsageWidgets.medium(ctx, prefs, v)))
        assertTrue(medium.toString(), medium.containsAll(listOf("59", "5-hour", "resets 21:27", "limit ≈ 20:55", "43", "Weekly", "resets Fri 09:00",
            "≈ 69% at reset", "2 waiting: my-app (Sam), my-game--visual", "Fullest context: project-improver 212k of 300k", "Updated 20:00")))
        fake.usageError = BoardError.Unreachable()
        fetch(t0 + 60_000L)
        v = UsageView.load(prefs, t0 + 60_000L)
        assertEquals(listOf("59", "wk 43%", "Tailscale off?"), texts(render(UsageWidgets.small(ctx, prefs, v))))
        assertTrue(texts(render(UsageWidgets.medium(ctx, prefs, v))).contains("Can't reach Claude Control (Tailscale off?) · last read 20:00"))
    }

    @Test fun anUnlinkedWidgetSaysSo() {
        val v = UsageView.load(prefs, t0)
        assertEquals(listOf("–", "wk –", "Not linked"), texts(render(UsageWidgets.small(ctx, prefs, v))))
    }

    @Test fun theThinPhoneScreenHasNoUsageSwitchesAndEverythingIsOffUntilTheBoardSettingsTurnsItOn() {
        val a = Robolectric.buildActivity(SettingsActivity::class.java).setup().get()
        shadowOf(Looper.getMainLooper()).idle()
        val all = texts(a.window.decorView)
        for (s in listOf("Connection", "Server", "How this phone reaches it", "Sign-in", "Help with a problem")) assertTrue("section $s", s in all)
        // 1.6.0: the usage / alert / voice / car switches moved to the board's Settings page (AppSettings, through the bridge)
        assertEquals(listOf("Built-in Tailscale"), views(a.window.decorView).filterIsInstance<Switch>().map { it.text.toString() }) // the connection switch only
        assertFalse(prefs.usageNotify); assertFalse(prefs.usageAlerts); assertFalse(prefs.usageFast)
    }

    @Test fun aConnectionTestTheBoardAnswersAsOwnerLinksTheDefault() {
        assertFalse(prefs.linked)
        Robolectric.buildActivity(SettingsActivity::class.java).setup()
        shadowOf(Looper.getMainLooper()).idle()
        assertTrue(prefs.linked)
    }
}
