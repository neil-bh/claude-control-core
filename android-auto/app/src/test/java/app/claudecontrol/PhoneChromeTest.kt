package app.claudecontrol

import android.os.Looper
import android.view.MotionEvent
import android.view.View
import android.widget.Button
import android.widget.TextView
import androidx.test.core.app.ApplicationProvider
import kotlinx.coroutines.runBlocking
import okhttp3.OkHttpClient
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import org.json.JSONObject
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
import app.claudecontrol.phone.AgentChip
import app.claudecontrol.phone.AgentStatus
import app.claudecontrol.phone.AppsActivity
import app.claudecontrol.phone.BoardActivity
import app.claudecontrol.phone.PullRefresh
import app.claudecontrol.update.AppReleases
import app.claudecontrol.update.Family
import app.claudecontrol.update.FamilyFeed
import app.claudecontrol.update.Updater

/** 1.2.0: the phone's chrome (agents chip, pull to reload, loading) and the Apps screen. Nothing here reaches GitHub or a board. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34])
class PhoneChromeTest {
    private val ctx = ApplicationProvider.getApplicationContext<android.content.Context>()
    private fun idle() = shadowOf(Looper.getMainLooper()).idle()

    private class FakeFeed(val latest: Map<String, Family.Latest>, val notes: List<Family.Entry> = emptyList()) : FamilyFeed {
        override suspend fun all(apps: List<Family.App>) = latest
        override suspend fun notes(a: Family.App) = notes
    }

    private fun offer(v: String, ext: String = "apk") = AppReleases.Offer(v, null, "https://github.com/owner/app-releases/releases/download/x-v$v/X-$v.$ext", "ab".repeat(32), 10, AppReleases.FROM_GITHUB)

    private val savedFeed = AppReleases.feed
    @org.junit.After fun restoreFeed() { AppReleases.feed = savedFeed }

    @Before fun fakes() {
        AppReleases.feed = "https://github.com/owner/app-releases/raw/main/apps" // a feed is set for these tests; the default is none
        BoardActivity.apiFor = { FakeApi() }
        AppsActivity.platform = Family.Platform.ANDROID
        AppsActivity.installed = { c, a -> if (a.self) "1.1.0" else null }
        SettingsActivity_releases()
    }
    private fun SettingsActivity_releases() { app.claudecontrol.phone.SettingsActivity.releasesFor = { FakeReleases() } }

    // ---- the agents chip

    @Test fun theChipSaysWhatIsHappeningInWords() {
        assertNull(AgentStatus.words(0, 0))
        assertEquals("1 agent working", AgentStatus.words(1, 0))
        assertEquals("3 agents working · 2 need you", AgentStatus.words(3, 2))
        assertEquals("1 needs you", AgentStatus.words(0, 1))
    }

    @Test fun theBuzzIsForWhatIsNewNotForWhatWasAlreadyThere() {
        assertEquals(AgentStatus.Buzz.NONE, AgentStatus.buzz(null, 3, 2))
        assertEquals(AgentStatus.Buzz.NONE, AgentStatus.buzz(3 to 0, 3, 0))
        assertEquals(AgentStatus.Buzz.NEEDS_YOU, AgentStatus.buzz(3 to 0, 2, 1))
        assertEquals(AgentStatus.Buzz.FINISHED, AgentStatus.buzz(2 to 0, 0, 0))
        assertEquals(AgentStatus.Buzz.NONE, AgentStatus.buzz(0 to 0, 0, 0))
    }

    @Test fun theChipShowsAndHidesAndOnlyBreathesWhileAgentsWork() {
        val chip = AgentChip(ctx)
        assertEquals(View.GONE, chip.visibility)
        chip.show("2 agents working", true)
        assertEquals(View.VISIBLE, chip.visibility)
        assertEquals("2 agents working", chip.contentDescription)
        assertTrue(chip.working)
        chip.show("1 needs you", false)
        assertFalse(chip.working)
        chip.show(null, false)
        idle()
        assertNull(chip.text)
    }

    @Test fun theBoardScreenDrawsNoChipOverThePageBecauseTheBoardsHeaderSaysIt() {
        // 1.4.2: the board's own header carries the count; a second pill over the page covered the bottom tabs
        val a = Robolectric.buildActivity(BoardActivity::class.java).setup().get()
        val until = System.currentTimeMillis() + 1500
        fun chip() = allViews(a.window.decorView).filterIsInstance<AgentChip>().single()
        while (System.currentTimeMillis() < until) { idle(); Thread.sleep(10); assertNull("chip: ${chip().text}", chip().text) }
    }

    // ---- pull to reload

    private fun touch(action: Int, x: Float, y: Float) = MotionEvent.obtain(0, 0, action, x, y, 0)

    @Test fun aPullFromTheTopStripPastTheTriggerReloadsAndAnythingElseDoesNot() {
        val p = PullRefresh(200, 300)
        var fired = 0
        var shown = 0f
        fun run(startY: Float, endY: Float) {
            p.onTouch(touch(MotionEvent.ACTION_DOWN, 100f, startY), 0, { shown = it }) { fired++ }
            p.onTouch(touch(MotionEvent.ACTION_MOVE, 100f, (startY + endY) / 2), 0, { shown = it }) { fired++ }
            p.onTouch(touch(MotionEvent.ACTION_MOVE, 100f, endY), 0, { shown = it }) { fired++ }
            p.onTouch(touch(MotionEvent.ACTION_UP, 100f, endY), 0, { shown = it }) { fired++ }
        }
        run(50f, 400f)
        assertEquals(1, fired)
        assertEquals(0f, shown, 0f)
        run(50f, 250f)      // not far enough
        assertEquals(1, fired)
        run(600f, 1100f)    // started in the page, not the strip: its own scrolling
        assertEquals(1, fired)
    }

    @Test fun aPullDoesNothingWhenThePageIsScrolledDown() {
        var top = false
        val p = PullRefresh(200, 300) { top }
        var fired = 0
        fun run() {
            p.onTouch(touch(MotionEvent.ACTION_DOWN, 100f, 50f), 0, { }) { fired++ }
            p.onTouch(touch(MotionEvent.ACTION_MOVE, 100f, 250f), 0, { }) { fired++ }
            p.onTouch(touch(MotionEvent.ACTION_MOVE, 100f, 400f), 0, { }) { fired++ }
            p.onTouch(touch(MotionEvent.ACTION_UP, 100f, 400f), 0, { }) { fired++ }
        }
        run()
        assertEquals(0, fired) // mid-page: never reloads
        top = true
        run()
        assertEquals(1, fired)
    }

    // ---- the Apps screen: what runs on Android, what is N/A

    @Test fun theTableMarksWindowsAppsNotApplicableOnAndroidAndTheReverse() {
        val names = Family.ordered(Family.Platform.ANDROID).map { it.name }
        assertEquals("Claude Control", names.first())
        for (a in Family.APPS) {
            val onAndroid = Family.state(a, Family.Platform.ANDROID, true, "9.0.0", null)
            if (a.key in listOf("windows")) assertEquals(a.name, Family.State.NOT_HERE, onAndroid)
            else assertEquals(a.name, Family.State.INSTALL, onAndroid)
        }
        assertEquals(Family.State.NOT_HERE, Family.state(Family.APPS.first { it.key == "claude_control" }, Family.Platform.WINDOWS, true, "9.0.0", null))
        val me = Family.APPS.first { it.self }
        assertEquals(Family.State.UPDATE, Family.state(me, Family.Platform.ANDROID, true, "1.2.0", "1.1.0"))
        assertEquals(Family.State.UP_TO_DATE, Family.state(me, Family.Platform.ANDROID, true, "0.5.0", "1.1.0")) // GitHub still lists the old 0.5.0
        assertEquals(Family.State.UP_TO_DATE, Family.state(me, Family.Platform.ANDROID, true, "1.10.0", "1.10.0"))
        assertEquals(Family.State.UPDATE, Family.state(me, Family.Platform.ANDROID, true, "1.10.0", "1.9.0"))
        assertEquals(Family.State.NOT_PUBLISHED, Family.state(me, Family.Platform.ANDROID, true, null, "1.1.0"))
    }

    @Test fun theAndroidAppIsFoundUnderWhicheverIdItIsPublishedUnder() {
        val me = Family.APPS.first { it.self }
        fun latestJson(id: String, v: String) = JSONObject().put("app", id).put("version", v).put("tag", "$id-v$v").put("asset", "ClaudeControl-$v.apk")
            .put("url", "https://github.com/owner/app-releases/releases/download/$id-v$v/ClaudeControl-$v.apk").put("sha256", "ab".repeat(32)).put("size", 100).toString()
        // only the old id is published, at 0.5.0
        var l = Family.latest(me) { u -> if (u.contains("/cc-companion/")) latestJson("cc-companion", "0.5.0") else null }
        assertEquals("0.5.0", l.offer?.version)
        // renamed and newer: the new id wins; the stale old one does not
        l = Family.latest(me) { u -> when { u.contains("/claude-control-android/") -> latestJson("claude-control-android", "1.2.0"); u.contains("/cc-companion/") -> latestJson("cc-companion", "0.5.0"); else -> null } }
        assertEquals("1.2.0", l.offer?.version)
        // nothing published, and a latest.json for another app is refused in words
        assertNull(Family.latest(me) { null }.offer)
        val wrong = Family.latest(me) { u -> if (u.contains("/claude-control-android/")) latestJson("some-other-app", "9.0.0") else null }
        assertNull(wrong.offer)
        assertTrue(wrong.why, wrong.why!!.contains("another app"))
        // a Windows app's exe is accepted for it, and an APK is not
        val tunnel = Family.APPS.first { it.key == "windows" }
        val exe = JSONObject(latestJson("claude-control-windows", "1.8.0")).put("asset", "ClaudeControl-1.8.0.exe")
            .put("url", "https://github.com/owner/app-releases/releases/download/claude-control-windows-v1.8.0/ClaudeControl-1.8.0.exe").toString()
        assertEquals("1.8.0", Family.latest(tunnel) { exe }.offer?.version)
        assertNull(Family.latest(tunnel) { latestJson("claude-control-windows", "1.8.0") }.offer)
    }

    @Test fun theUpdaterAsksEveryIdAndTakesTheHighestVersion() = runBlocking {
        val server = MockWebServer()
        server.start()
        try {
            val downloads = server.url("/releases/download/").toString()
            fun body(v: String) = JSONObject().put("app", "cc-companion").put("version", v).put("tag", "cc-companion-v$v").put("asset", "A-$v.apk")
                .put("url", downloads + "cc-companion-v$v/A-$v.apk").put("sha256", "cd".repeat(32)).put("size", 10).toString()
            server.enqueue(MockResponse().setResponseCode(404))
            server.enqueue(MockResponse().setBody(body("0.5.0")))
            val u = Updater(OkHttpClient(), server.url("/a/claude-control-android/latest.json").toString(), downloads, alsoTry = listOf(server.url("/a/cc-companion/latest.json").toString()))
            val c = u.check()
            assertTrue(c.toString(), c is AppReleases.Check.Found)
            assertEquals("0.5.0", (c as AppReleases.Check.Found).offer.version)
        } finally { server.shutdown() }
    }

    private fun texts(a: android.app.Activity) = allViews(a.window.decorView).filterIsInstance<TextView>().joinToString("\n") { it.text.toString() }
    private fun waitFor(cond: () -> Boolean) {
        val until = System.currentTimeMillis() + 5000
        while (!cond() && System.currentTimeMillis() < until) { idle(); Thread.sleep(10) }
        idle()
    }

    @Test fun theAppsScreenOffersWhatRunsHereAndSaysNAForWhatDoesNot() {
        AppsActivity.feedFor = { FakeFeed(mapOf(
            "claude_control" to Family.Latest(offer("1.2.0"), null)),
            listOf(Family.Entry("1.2.0", "2026-11-19", "Tidier", listOf("one", "two")))) }
        val a = Robolectric.buildActivity(AppsActivity::class.java).setup().get()
        waitFor { texts(a).contains("Update to 1.2.0") }
        val t = texts(a)
        assertTrue(t, t.contains("Current version: 1.1.0") && t.contains("Latest version: 1.2.0"))
        assertFalse(t, t.contains("Family Game Night"))
        for (n in listOf("Claude Control for Windows")) assertTrue(t, t.contains(n))
        assertEquals(1, Regex("Not for this device").findAll(t).count())
        assertFalse(t, t.contains("CC Companion"))
        // What's new reads the app's changelog
        val buttons = allViews(a.window.decorView).filterIsInstance<Button>()
        buttons.first { it.text == "Details" }.performClick()
        waitFor { texts(a).contains("Tidier") }
        assertTrue(texts(a), texts(a).contains("• one"))
    }

    @Test fun whenCurrentTheAppsCardHasNoUpdateButtonJustTheLatestVersionLine() {
        AppsActivity.feedFor = { FakeFeed(mapOf("claude_control" to Family.Latest(offer("1.1.0"), null)), emptyList()) }
        val a = Robolectric.buildActivity(AppsActivity::class.java).setup().get()
        waitFor { texts(a).contains("You are on the latest version") }
        val buttons = allViews(a.window.decorView).filterIsInstance<Button>()
        assertTrue(buttons.none { it.text.startsWith("Update") && it.visibility == View.VISIBLE })
        // latest and current only, nothing about other devices; the granular facts wait behind Details
        val t = texts(a)
        assertTrue(t, t.contains("Latest version: 1.1.0") && t.contains("Current version: 1.1.0"))
        assertFalse(t, t.contains("SHA-256"))
        buttons.first { it.text == "Details" }.performClick()
        waitFor { texts(a).contains("SHA-256") }
        assertTrue(texts(a), texts(a).contains("Source:"))
        // the app's own card carries the settings icon
        allViews(a.window.decorView).first { it.contentDescription == "Settings" }.performClick()
        assertEquals(app.claudecontrol.phone.SettingsActivity::class.java.name, shadowOf(a).nextStartedActivity.component?.className)
    }

    @Test fun settingsIsOneScreenWithSectionsAndNoOldWebAppRemoval() {
        app.claudecontrol.phone.SettingsActivity.apiFor = { FakeApi() }
        val a = Robolectric.buildActivity(app.claudecontrol.phone.SettingsActivity::class.java).setup().get()
        idle()
        val t = texts(a)
        for (s in listOf("Connection", "Server", "How this phone reaches it", "Sign-in", "Help with a problem")) assertTrue(s, t.uppercase().contains(s.uppercase()))
        for (s in listOf("Voice and car", "Display")) assertFalse("$s moved to the board's Settings page", t.uppercase().contains(s.uppercase()))
        assertFalse(t, t.contains("old web app"))
        // no paragraph of sub-text: every label and hint is short
        for (x in allViews(a.window.decorView).filterIsInstance<TextView>()) if (x.visibility == View.VISIBLE && x.text.isNotEmpty() && x.isEnabled && x !is android.widget.EditText && x.text.length > 140 && !x.isTextSelectable) org.junit.Assert.fail("long text: ${x.text}")
    }

    @Test fun appsCardsAreAccessibleAndSurviveLargeFonts() {
        org.robolectric.RuntimeEnvironment.setFontScale(1.3f)
        try {
            AppsActivity.feedFor = { FakeFeed(mapOf("claude_control" to Family.Latest(offer("1.2.0"), null)), emptyList()) }
            val a = Robolectric.buildActivity(AppsActivity::class.java).setup().get()
            waitFor { texts(a).contains("Update to 1.2.0") }
            val dp = a.resources.displayMetrics.density
            val all = allViews(a.window.decorView)
            // the text really scaled, and every pressable thing is at least 48dp (the back arrow, update, What's new)
            assertEquals(1.3f, a.resources.configuration.fontScale, 0.01f)
            // laid out at 360dp wide with large text, nothing is wider than the screen (it wraps, it does not run off)
            val root = a.window.decorView
            root.measure(View.MeasureSpec.makeMeasureSpec((360 * dp).toInt(), View.MeasureSpec.EXACTLY), View.MeasureSpec.makeMeasureSpec((800 * dp).toInt(), View.MeasureSpec.AT_MOST))
            for (t in all.filterIsInstance<TextView>()) assertTrue("${t.text}: ${t.measuredWidth}", t.measuredWidth <= (360 * dp).toInt())
            for (b in all.filterIsInstance<Button>()) assertTrue("${b.text}: ${b.minimumHeight}", b.minimumHeight >= 48 * dp - 1)
            val back = all.first { it.contentDescription == a.getString(app.claudecontrol.R.string.back) }
            assertTrue(back.layoutParams.width >= 48 * dp - 1 && back.layoutParams.height >= 48 * dp - 1)
            // N/A cards say so to a screen reader; the decorative icon tile is hidden from it
            assertEquals(1, all.count { (it.contentDescription ?: "").toString().endsWith("not available on Android") })
            assertTrue(all.filterIsInstance<TextView>().any { it.text == "C" && it.importantForAccessibility == View.IMPORTANT_FOR_ACCESSIBILITY_NO })
            // What's new expands, announces its state and collapses again
            val notes = all.filterIsInstance<Button>().first { it.text == "Details" }
            notes.performClick(); idle()
            assertEquals("Hide details", notes.text.toString())
            notes.performClick(); idle()
            assertEquals("Details", notes.text.toString())
        } finally { org.robolectric.RuntimeEnvironment.setFontScale(1f) }
    }

    @Test fun appsShowSkeletonsUntilAppReleasesAnswers() {
        val gate = kotlinx.coroutines.CompletableDeferred<Unit>()
        AppsActivity.feedFor = { object : FamilyFeed {
            override suspend fun all(apps: List<Family.App>): Map<String, Family.Latest> { gate.await(); return mapOf("claude_control" to Family.Latest(offer("1.2.0"), null)) }
            override suspend fun notes(a: Family.App) = emptyList<Family.Entry>()
        } }
        val a = Robolectric.buildActivity(AppsActivity::class.java).setup().get()
        idle()
        val bars = allViews(a.window.decorView).filter { it.contentDescription == "Checking…" }
        assertEquals(1, bars.size); assertEquals(View.VISIBLE, bars[0].visibility)
        gate.complete(Unit)
        waitFor { texts(a).contains("Update to 1.2.0") }
        assertEquals(View.GONE, bars[0].visibility)
    }

    @Test fun theAppsScreenSaysSoWhenAppReleasesCannotBeReached() {
        AppsActivity.feedFor = { object : FamilyFeed {
            override suspend fun all(apps: List<Family.App>): Map<String, Family.Latest> = throw java.io.IOException("down")
            override suspend fun notes(a: Family.App) = emptyList<Family.Entry>()
        } }
        val a = Robolectric.buildActivity(AppsActivity::class.java).setup().get()
        waitFor { texts(a).contains("Could not reach the update feed") }
        assertTrue(texts(a), texts(a).contains("Could not reach the update feed"))
    }

    @Test fun settingsLeadsToTheAppsScreen() {
        app.claudecontrol.phone.SettingsActivity.apiFor = { FakeApi() }
        val a = Robolectric.buildActivity(app.claudecontrol.phone.SettingsActivity::class.java).setup().get()
        idle()
        allViews(a.window.decorView).filterIsInstance<Button>().first { it.text == "Apps and updates" }.performClick()
        assertEquals(AppsActivity::class.java.name, shadowOf(a).nextStartedActivity.component?.className)
        // the thin screen: it leads to the board's Settings; nothing says CC Companion
        val t = texts(a)
        assertTrue(t, t.contains("All settings") && !t.contains("CC Companion"))
    }

    @Test fun firstRunShowsTheThreeStepsAndTheChannelsAreGrouped() {
        app.claudecontrol.phone.SettingsActivity.apiFor = { FakeApi() }
        val a = Robolectric.buildActivity(app.claudecontrol.phone.SettingsActivity::class.java).setup().get()
        waitFor { texts(a).contains("Get started") }
        val t = texts(a)
        assertTrue(t, t.contains("○ Allow notifications") && t.contains("○ Alert me when a session needs you") && t.contains("Turn on alerts"))
        app.claudecontrol.usage.UsageNotifier.channels(ctx)
        val nm = ctx.getSystemService(android.app.NotificationManager::class.java)
        assertEquals("sessions", nm.getNotificationChannel("needs-you").group)
        assertEquals("usage-group", nm.getNotificationChannel("usage").group)
    }

    private fun allViews(v: View): List<View> = listOf(v) + if (v is android.view.ViewGroup) (0 until v.childCount).flatMap { allViews(v.getChildAt(it)) } else emptyList()
}
