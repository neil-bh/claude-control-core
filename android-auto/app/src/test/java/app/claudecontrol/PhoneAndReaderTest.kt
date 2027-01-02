package app.claudecontrol

import android.os.Looper
import android.widget.Button
import android.widget.EditText
import androidx.test.core.app.ApplicationProvider
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Robolectric
import org.robolectric.RobolectricTestRunner
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config
import app.claudecontrol.api.BoardError
import app.claudecontrol.audio.BoardReplyReader
import app.claudecontrol.phone.SettingsActivity

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34])
class PhoneAndReaderTest {
    private fun idle() = shadowOf(Looper.getMainLooper()).idle()
    private val ctx = ApplicationProvider.getApplicationContext<android.content.Context>()

    private val fake = FakeApi()

    private val releases = FakeReleases()
    private val installed = mutableListOf<java.io.File>()
    private var allowed = true

    @org.junit.Before fun noNetwork() {
        // the screen checks its board when it opens: give it a fake so nothing leaves this machine
        SettingsActivity.apiFor = { fake }
        // and GitHub (0.5.0): a fake too, and an installer that only records
        SettingsActivity.releasesFor = { releases }
        SettingsActivity.canInstall = { allowed }
        SettingsActivity.installApk = { _, f -> installed += f }
        // 1.1.0: UnknownAuto absent unless a test says so; handing it the APK only records
        SettingsActivity.unknownAutoPresent = { unknownAuto }
        SettingsActivity.giveToUnknownAuto = { _, f -> handed += f }
    }
    private var unknownAuto = false
    private val handed = mutableListOf<java.io.File>()

    private fun ghOffer(v: String) = app.claudecontrol.update.AppReleases.Offer(v, null,
        "https://github.com/owner/app-releases/releases/download/cc-companion-v$v/ClaudeControlCompanion-$v.apk", "cd".repeat(32), 1234,
        app.claudecontrol.update.AppReleases.FROM_GITHUB)

    private fun link(uri: String) = android.content.Intent(android.content.Intent.ACTION_VIEW, android.net.Uri.parse(uri))
    private fun text(a: SettingsActivity) = a.window.decorView.findViewsOfType<android.widget.TextView>().joinToString("\n") { it.text.toString() }
    private fun dialog() = org.robolectric.shadows.ShadowAlertDialog.getLatestAlertDialog()
    private fun dialogText() = shadowOf(dialog()).message.toString()

    @Test fun theScreenSaysItIsClaudeControlsSettingsAndWhatItIsLinkedTo() {
        val a = Robolectric.buildActivity(SettingsActivity::class.java).setup().get()
        waitFor { text(a).contains("Up to date") }
        val t = text(a)
        // 1.0.0: the app is Claude Control itself (the board full screen), by One Development; this is its settings
        assertEquals("Claude Control", a.getString(R.string.app_name))
        assertTrue(t, t.contains("Claude Control") && t.contains("One Development"))
        assertTrue(t, !t.contains("Car Companion") && !t.contains("CCCC") && !t.contains("Claude Control Companion"))
        // 1.1.0: the car says Claude Control too (was "CC Companion")
        assertEquals("Claude Control", a.getString(R.string.app_short))
        assertTrue(t, t.contains("Connected to cc.example.com"))
        assertTrue(t, t.contains("Claude Control 0.29.0 at cc.example.com"))
        assertTrue(t, t.contains("reachable, you are its owner"))
        assertTrue(a.window.decorView.findViewsOfType<Button>().any { it.text == "Open Claude Control" })
        val update = a.window.decorView.findViewsOfType<Button>().first { it.text.startsWith("Update") }
        assertEquals(android.view.View.GONE, update.visibility)
    }

    @Test fun openClaudeControlOpensTheBoardAndGetTheUpdateInstallsTheBoardsBuildWhenGitHubIsUnavailable() {
        fake.companionInfo = fake.companionInfo!!.copy(latestVersion = "9.0.0", latestCode = 900, apkSize = 4321)
        val a = Robolectric.buildActivity(SettingsActivity::class.java).setup().get()
        waitFor { text(a).contains("Update available") }
        assertTrue(text(a).contains("9.0.0 is on Claude Control"))
        assertTrue(text(a), text(a).contains("Updates: Update available: 9.0.0 from Claude Control (GitHub could not be reached)"))
        val buttons = a.window.decorView.findViewsOfType<Button>()
        buttons.first { it.text == "Open Claude Control" }.performClick()
        val opened = shadowOf(a).nextStartedActivity
        assertEquals(Prefs.DEFAULT_URL, opened.dataString)
        // 1.0.0: the board opens in this app, not the browser
        assertEquals(app.claudecontrol.phone.BoardActivity::class.java.name, opened.component?.className)
        val update = buttons.first { it.text.startsWith("Update") }
        assertEquals(android.view.View.VISIBLE, update.visibility)
        assertEquals("Update to 9.0.0", update.text.toString())
        update.performClick()
        waitFor { installed.isNotEmpty() }
        val o = releases.downloaded.single()
        assertEquals(Prefs.DEFAULT_URL.trimEnd('/') + "/api/control/companion/apk", o.url)
        assertEquals("ab".repeat(32), o.sha256)
        assertEquals(4321L, o.size)
        assertTrue(text(a), text(a).contains("checked its SHA-256"))
    }

    @Test fun gitHubIsAskedFirstAndItsBuildIsTheOneInstalled() {
        releases.check = app.claudecontrol.update.AppReleases.Check.Found(ghOffer("9.1.0"))
        fake.companionInfo = fake.companionInfo!!.copy(latestVersion = "9.0.0", latestCode = 900, apkSize = 4321)
        val a = Robolectric.buildActivity(SettingsActivity::class.java).setup().get()
        waitFor { text(a).contains("from GitHub") }
        val update = a.window.decorView.findViewsOfType<Button>().first { it.text.startsWith("Update") }
        assertEquals("Update to 9.1.0", update.text.toString())
        update.performClick()
        waitFor { installed.isNotEmpty() }
        assertTrue(releases.downloaded.single().url.startsWith("https://github.com/owner/app-releases/releases/download/"))
    }

    @Test fun aBadAnswerFromGitHubStopsTheUpdateAndTheBoardIsNotUsedQuietly() {
        releases.check = app.claudecontrol.update.AppReleases.Check.Bad("GitHub's latest.json names a download outside the update feed")
        fake.companionInfo = fake.companionInfo!!.copy(latestVersion = "9.0.0", latestCode = 900, apkSize = 4321)
        val a = Robolectric.buildActivity(SettingsActivity::class.java).setup().get()
        waitFor { text(a).contains("Updates from GitHub are stopped") }
        val update = a.window.decorView.findViewsOfType<Button>().first { it.text.startsWith("Update") }
        assertEquals(android.view.View.GONE, update.visibility)
    }

    @Test fun withoutInstallPermissionItAsksFirstAndDownloadsNothing() {
        releases.check = app.claudecontrol.update.AppReleases.Check.Found(ghOffer("9.1.0"))
        allowed = false
        val a = Robolectric.buildActivity(SettingsActivity::class.java).setup().get()
        waitFor { text(a).contains("from GitHub") }
        a.window.decorView.findViewsOfType<Button>().first { it.text.startsWith("Update") }.performClick()
        idle()
        assertTrue(text(a), text(a).contains("allow Claude Control to install apps"))
        assertEquals(android.provider.Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES, shadowOf(a).nextStartedActivity.action)
        assertTrue(releases.downloaded.isEmpty() && installed.isEmpty())
    }

    @Test fun withUnknownAutoTheCheckedUpdateGoesToItNotToTheAppsOwnInstaller() {
        // 1.1.0: Android Auto lists the app only while Play is its recorded installer; UnknownAuto keeps it so
        releases.check = app.claudecontrol.update.AppReleases.Check.Found(ghOffer("9.1.0"))
        unknownAuto = true
        allowed = false // the app's own install permission is not needed on this route
        val a = Robolectric.buildActivity(SettingsActivity::class.java).setup().get()
        waitFor { text(a).contains("from GitHub") }
        assertTrue(text(a), text(a).contains("Installs through UnknownAuto so Android Auto keeps showing it."))
        a.window.decorView.findViewsOfType<Button>().first { it.text.startsWith("Update") }.performClick()
        waitFor { handed.isNotEmpty() }
        assertTrue(installed.isEmpty())
        assertTrue(text(a), text(a).contains("UnknownAuto opens with it"))
    }

    @Test fun withoutUnknownAutoTheAppInstallsItselfAndWarnsAboutAndroidAuto() {
        releases.check = app.claudecontrol.update.AppReleases.Check.Found(ghOffer("9.1.0"))
        val a = Robolectric.buildActivity(SettingsActivity::class.java).setup().get()
        waitFor { text(a).contains("from GitHub") }
        assertTrue(text(a), text(a).contains("Android Auto may stop showing Claude Control"))
        a.window.decorView.findViewsOfType<Button>().first { it.text.startsWith("Update") }.performClick()
        waitFor { installed.isNotEmpty() }
        assertTrue(handed.isEmpty())
    }

    @Test fun theIntentForUnknownAutoIsAReadOnlyContentUriToItsInstallActivity() {
        val dir = java.io.File(ctx.cacheDir, "updates").apply { mkdirs() }
        val apk = java.io.File(dir, "update.apk").apply { writeBytes(byteArrayOf(1, 2, 3)) }
        val i = app.claudecontrol.update.UpdateRoute.unknownAutoIntent(ctx, apk)
        assertEquals(android.content.Intent.ACTION_VIEW, i.action)
        assertEquals("com.mag.unknownauto", i.component?.packageName)
        assertEquals("com.mag.unknownauto.InstallActivity", i.component?.className)
        assertEquals("application/vnd.android.package-archive", i.type)
        assertEquals("content", i.data?.scheme)
        assertEquals(ctx.packageName + ".updates", i.data?.authority)
        assertTrue(i.flags and android.content.Intent.FLAG_GRANT_READ_URI_PERMISSION != 0)
        assertTrue(i.flags and android.content.Intent.FLAG_GRANT_WRITE_URI_PERMISSION == 0)
    }

    @Test fun aDownloadThatFailsItsCheckIsSaidAndNotInstalled() {
        releases.check = app.claudecontrol.update.AppReleases.Check.Found(ghOffer("9.1.0"))
        releases.downloadError = app.claudecontrol.update.UpdateError("The download does not match the SHA-256 GitHub gave, so it was not installed.")
        val a = Robolectric.buildActivity(SettingsActivity::class.java).setup().get()
        waitFor { text(a).contains("from GitHub") }
        a.window.decorView.findViewsOfType<Button>().first { it.text.startsWith("Update") }.performClick()
        waitFor { text(a).contains("does not match") }
        assertTrue(installed.isEmpty())
    }

    @Test fun anOldBoardAndAnUnreachableOneAreSaidHonestly() {
        fake.companionInfo = null
        val a = Robolectric.buildActivity(SettingsActivity::class.java).setup().get()
        waitFor { text(a).contains("too old") }
        assertTrue(text(a).contains("This Claude Control is too old"))
        fake.whoamiError = BoardError.Unreachable()
        val b = Robolectric.buildActivity(SettingsActivity::class.java).setup().get()
        waitFor { text(b).contains("not reachable") }
        assertTrue(text(b), text(b).contains("Can't reach the server"))
        assertTrue(text(b), !text(b).contains("Up to date"))
    }

    @Test fun aSetupLinkShowsTheAddressAndChangesNothingUntilLinkIsTapped() {
        val a = Robolectric.buildActivity(SettingsActivity::class.java, link("cccc://setup?board=https%3A%2F%2Fother-server.example.ts.net")).setup().get()
        idle()
        assertTrue(dialog().isShowing)
        assertTrue(dialogText(), dialogText().contains("https://other-server.example.ts.net/"))
        assertTrue(dialogText(), dialogText().contains("It replaces " + Prefs.DEFAULT_URL))
        assertEquals("nothing is saved by the link itself", Prefs.DEFAULT_URL, Prefs(ctx).boardUrl)
        dialog().getButton(android.app.AlertDialog.BUTTON_POSITIVE).performClick()
        waitFor { text(a).contains("Up to date") }
        assertEquals("https://other-server.example.ts.net/", Prefs(ctx).boardUrl)
        assertEquals("https://other-server.example.ts.net/", a.window.decorView.findViewsOfType<EditText>().single().text.toString())
        assertTrue(text(a).contains("at other-server.example.ts.net"))
    }

    @Test fun cancellingASetupLinkKeepsTheOldBoard() {
        val a = Robolectric.buildActivity(SettingsActivity::class.java, link("cccc://setup?board=https://evil.example.com")).setup().get()
        idle()
        assertTrue(dialogText().contains("https://evil.example.com/"))
        assertTrue("a board off Tailscale is flagged", dialogText().contains("not a Tailscale address"))
        dialog().getButton(android.app.AlertDialog.BUTTON_NEGATIVE).performClick()
        idle()
        assertEquals(Prefs.DEFAULT_URL, Prefs(ctx).boardUrl)
        assertTrue(text(a).contains("Not linked. Still using " + Prefs.DEFAULT_URL))
    }

    @Test fun aBadSetupLinkIsRefusedWithoutAsking() {
        org.robolectric.shadows.ShadowAlertDialog.reset()
        val a = Robolectric.buildActivity(SettingsActivity::class.java, link("cccc://setup?board=http://evil.example.com/x")).setup().get()
        idle()
        assertNull(dialog())
        assertEquals(Prefs.DEFAULT_URL, Prefs(ctx).boardUrl)
        assertTrue(text(a), text(a).contains("Nothing was changed."))
    }

    @Test fun aLinkArrivingWhileTheScreenIsOpenIsAskedAboutToo() {
        org.robolectric.shadows.ShadowAlertDialog.reset()
        val c = Robolectric.buildActivity(SettingsActivity::class.java).setup()
        idle()
        assertNull(dialog())
        c.newIntent(link("cccc://setup?board=https://second.example.ts.net"))
        idle()
        assertTrue(dialogText().contains("https://second.example.ts.net/"))
        assertEquals(Prefs.DEFAULT_URL, Prefs(ctx).boardUrl)
    }

    @Test fun aLinkToTheBoardAlreadyLinkedDoesNotAsk() {
        org.robolectric.shadows.ShadowAlertDialog.reset()
        val a = Robolectric.buildActivity(SettingsActivity::class.java, link("cccc://setup?board=" + Prefs.DEFAULT_URL.trimEnd('/'))).setup().get()
        waitFor { text(a).contains("Up to date") }
        assertNull(dialog())
        assertEquals(Prefs.DEFAULT_URL, Prefs(ctx).boardUrl)
    }

    private fun waitFor(cond: () -> Boolean) {
        val until = System.currentTimeMillis() + 5000
        while (!cond() && System.currentTimeMillis() < until) { idle(); Thread.sleep(10) }
        idle()
    }

    @Test fun settingsScreenSavesANormalisedAddress() {
        val a = Robolectric.buildActivity(SettingsActivity::class.java).setup().get()
        val root = a.window.decorView
        val url = root.findViewsOfType<EditText>().single()
        assertEquals(Prefs.DEFAULT_URL, url.text.toString())
        url.setText("my-server.example.ts.net")
        root.findViewsOfType<Button>().first { it.text == "Save" }.performClick()
        assertEquals("https://my-server.example.ts.net/", Prefs(ctx).boardUrl)
    }

    @Test fun voiceNamesReadNaturally() {
        assertEquals("Emma (British, female)", SettingsActivity.voiceName("bf_emma"))
        assertEquals("Heart (American, female)", SettingsActivity.voiceName("af_heart"))
    }

    @Test fun readerReportsABoardErrorAndStops() {
        val told = mutableListOf<String>()
        val api = object : BoardApiDelegate(FakeApi()) {
            override suspend fun speak(session: String) = throw BoardError.NotFound("no reply yet in this session")
        }
        val r = BoardReplyReader(ctx, api, Prefs(ctx), CoroutineScope(SupervisorJob() + Dispatchers.Main)) { told += it }
        r.read("zz") { "x" }
        assertEquals("zz", r.reading.value)
        waitFor { r.reading.value == null }
        assertNull(r.reading.value)
        assertEquals(listOf("no reply yet in this session"), told)
    }

    @Test fun readerFallsBackWhenTheServersVoiceIsDown() {
        val told = mutableListOf<String>()
        // FakeApi.tts answers 503; with no text to fall back on, it says so instead of reading nothing
        val r = BoardReplyReader(ctx, FakeApi(), Prefs(ctx), CoroutineScope(SupervisorJob() + Dispatchers.Main)) { told += it }
        r.read("zz") { null }
        waitFor { r.reading.value == null }
        assertEquals(listOf("The server's voice is off, using the phone's voice", "Nothing to read aloud"), told)
    }

    @Test fun stopEndsAReading() {
        val r = BoardReplyReader(ctx, object : BoardApiDelegate(FakeApi()) {
            override suspend fun speak(session: String): app.claudecontrol.api.SpeakPlan {
                kotlinx.coroutines.delay(60_000); throw IllegalStateException()
            }
        }, Prefs(ctx), CoroutineScope(SupervisorJob() + Dispatchers.Main)) { }
        r.read("zz") { null }
        assertEquals("zz", r.reading.value)
        r.stop()
        assertNull(r.reading.value)
    }
}

private fun allViews(v: android.view.View): List<android.view.View> =
    listOf(v) + if (v is android.view.ViewGroup) (0 until v.childCount).flatMap { allViews(v.getChildAt(it)) } else emptyList()

private inline fun <reified T : android.view.View> android.view.View.findViewsOfType(): List<T> = allViews(this).filterIsInstance<T>()

open class BoardApiDelegate(private val d: app.claudecontrol.api.BoardApi) : app.claudecontrol.api.BoardApi by d
