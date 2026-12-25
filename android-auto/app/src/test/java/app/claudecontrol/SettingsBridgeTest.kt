package app.claudecontrol

import android.content.Context
import android.view.View
import android.view.ViewGroup
import android.webkit.WebView
import androidx.test.core.app.ApplicationProvider
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Robolectric
import org.robolectric.RobolectricTestRunner
import org.robolectric.Shadows.shadowOf
import app.claudecontrol.phone.BoardActivity

/**
 * 1.6.0: the page bridge's settings calls on the real BoardActivity (Robolectric's WebView keeps the registered interface object):
 * reading works for the board, a change without the main-frame key is refused (what a sandboxed iframe would send), with the key it
 * goes through validation, and the calls that sign out or move the board only ASK (a native dialog), never act by themselves.
 */
@RunWith(RobolectricTestRunner::class)
class SettingsBridgeTest {
    private lateinit var ctx: Context
    private lateinit var activity: BoardActivity
    private lateinit var bridge: Any
    private lateinit var key: String

    @Before fun open() {
        ctx = ApplicationProvider.getApplicationContext()
        ctx.getSharedPreferences("claude-control", Context.MODE_PRIVATE).edit().clear().commit()
        activity = Robolectric.buildActivity(BoardActivity::class.java).setup().get()
        val web = all(activity.window.decorView).filterIsInstance<WebView>().first()
        bridge = shadowOf(web).getJavascriptInterface(BoardActivity.BRIDGE)
        val f = BoardActivity::class.java.getDeclaredField("settingsKey"); f.isAccessible = true
        key = f.get(activity) as String
    }

    private fun all(v: View): List<View> = listOf(v) + if (v is ViewGroup) (0 until v.childCount).flatMap { all(v.getChildAt(it)) } else emptyList()
    private fun call(name: String, vararg a: String): String {
        val m = bridge.javaClass.declaredMethods.first { it.name == name && it.parameterCount == a.size }
        m.isAccessible = true
        return m.invoke(bridge, *a) as String
    }

    @Test fun readingSettingsAndSavingFilesNeedTheMainFrameKey() {
        assertEquals("{}", call("getSettings", ""))
        assertEquals("{}", call("getSettings", "guess"))
        val m = bridge.javaClass.declaredMethods.first { it.name == "saveDownload" && it.parameterCount == 4 }
        m.isAccessible = true
        m.invoke(bridge, "data:text/plain;base64,aGk=", "x.txt", "text/plain", "guess")
        org.robolectric.shadows.ShadowLooper.idleMainLooper()
        assertTrue(org.robolectric.shadows.ShadowToast.getTextOfLatestToast() == null)
    }

    @Test fun fingerprintCallsFailClosedWithoutTheKey() {
        val web = all(activity.window.decorView).filterIsInstance<WebView>().first()
        val bio = shadowOf(web).getJavascriptInterface(BoardActivity.BIO_BRIDGE)
        for (m in listOf("confirm", "enrol", "remove")) {
            val f = bio.javaClass.declaredMethods.first { it.name == m && it.parameterCount == 2 }
            f.isAccessible = true
            f.invoke(bio, "b1", "guess")
            f.invoke(bio, "b1", "")
        }
        org.robolectric.shadows.ShadowLooper.idleMainLooper()
        // no dialog and no prompt was raised
        assertTrue(org.robolectric.shadows.ShadowDialog.getLatestDialog() == null)
    }

    @Test fun theBoardCanReadEverySettingAndTheKeyIsNotInIt() {
        val j = JSONObject(call("getSettings", key))
        for (k in AppSettings.KEYS.keys) assertTrue(k, j.has(k))
        assertFalse(j.toString().contains(key))
    }

    @Test fun aChangeWithoutTheMainFrameKeyIsRefused() {
        assertEquals("refused", call("setSetting", "car_motion", "false", ""))
        assertEquals("refused", call("setSetting", "car_motion", "false", "guess"))
        assertTrue(Prefs(ctx).carMotion)
        assertEquals("refused", call("signOut", "nope"))
        assertEquals("refused", call("setBoardUrl", "https://x.example.com/", "nope"))
        assertEquals("refused", call("requestPermission", "mic", "nope"))
        assertEquals("refused", call("refreshUsage", "nope"))
    }

    @Test fun withTheKeyAChangeIsValidatedThenApplied() {
        assertEquals("ok", call("setSetting", "car_motion", "false", key))
        assertFalse(Prefs(ctx).carMotion)
        assertEquals("not a known voice", call("setSetting", "voice", "evil", key))
        assertEquals("unknown setting", call("setSetting", "board_url", "https://evil.example.com/", key))
        assertEquals(Prefs.DEFAULT_URL, Prefs(ctx).boardUrl)
    }

    @Test fun movingTheBoardOnlyAsksAndABadAddressIsRefusedAtOnce() {
        assertTrue(call("setBoardUrl", "http://evil.example.com", key).startsWith("That is not a board address"))
        assertEquals("asked", call("setBoardUrl", "https://other.example.ts.net", key))
        // nothing changed until the person taps the native dialog
        assertEquals(Prefs.DEFAULT_URL, Prefs(ctx).boardUrl)
        org.robolectric.shadows.ShadowAlertDialog.getLatestAlertDialog()?.let { assertTrue(it.isShowing) }
    }
}
