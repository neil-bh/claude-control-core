package app.claudecontrol

import android.content.Context
import androidx.test.core.app.ApplicationProvider
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner

/** 1.6.0: the whitelist the board's Settings page writes through (AppSettings), its validation and what it never reveals. */
@RunWith(RobolectricTestRunner::class)
class AppSettingsTest {
    private lateinit var prefs: Prefs
    private val facts = AppSettings.Facts("1.6.0", notificationsAllowed = false, micGranted = true, signedIn = true, deviceName = "Pixel")

    @Before fun fresh() {
        val ctx = ApplicationProvider.getApplicationContext<Context>()
        ctx.getSharedPreferences("claude-control", Context.MODE_PRIVATE).edit().clear().commit()
        prefs = Prefs(ctx)
    }

    private fun bad(r: AppSettings.Result) = r is AppSettings.Result.Bad

    @Test fun everyNativeSettingIsReadable() {
        val j = JSONObject(AppSettings.json(prefs, facts))
        for (k in AppSettings.KEYS.keys) assertTrue("missing $k", j.has(k))
        assertEquals("android", j.getString("platform"))
        assertEquals("1.6.0", j.getString("version"))
        assertTrue(j.getBoolean("agent_chip")); assertTrue(j.getBoolean("car_motion")); assertFalse(j.getBoolean("needs_alerts"))
        assertEquals("Pixel", j.getString("device_name"))
        assertFalse(j.getBoolean("notifications_allowed")); assertTrue(j.getBoolean("mic_granted"))
        assertEquals(Prefs.VOICES.size, j.getJSONArray("voices").length())
    }

    @Test fun micStateSeparatesUnsetFromDenied() {
        fun st(granted: Boolean, asked: Boolean) = JSONObject(AppSettings.json(prefs, AppSettings.Facts("1", false, granted, true, null, asked))).getString("mic_state")
        assertEquals("granted", st(true, false)); assertEquals("granted", st(true, true))
        assertEquals("unset", st(false, false)); assertEquals("denied", st(false, true))
        assertFalse(prefs.micAsked); prefs.micAsked = true; assertTrue(prefs.micAsked)
    }

    @Test fun noSecretIsEverInTheJson() {
        val s = AppSettings.json(prefs, facts).lowercase()
        for (w in listOf("token", "secret", "key_", "password", "cookie")) assertFalse("json mentions $w", s.contains("\"$w") || s.contains("_$w\""))
        // the only fields are the whitelist and the read-only facts
        val names = JSONObject(s).keys().asSequence().toSet()
        val allowed = AppSettings.KEYS.keys + setOf("platform", "version", "board_url", "board_host", "linked", "signed_in", "device_name",
            "notifications_allowed", "mic_granted", "mic_state", "voices", "keys")
        assertEquals(emptySet<String>(), names - allowed)
    }

    @Test fun booleansTakeOnlyTrueOrFalse() {
        assertEquals(AppSettings.Result.Ok, AppSettings.set(prefs, "usage_notify", "true"))
        assertTrue(prefs.usageNotify)
        assertEquals(AppSettings.Result.Ok, AppSettings.set(prefs, "usage_notify", "false"))
        assertFalse(prefs.usageNotify)
        for (v in listOf("1", "yes", "", "TRUE", "null", "{}")) assertTrue("accepted $v", bad(AppSettings.set(prefs, "usage_alerts", v)))
        assertFalse(prefs.usageAlerts)
    }

    @Test fun eachBooleanKeyWritesItsOwnPref() {
        val get = mapOf<String, () -> Boolean>("needs_alerts" to { prefs.needsAlerts }, "usage_notify" to { prefs.usageNotify }, "usage_alerts" to { prefs.usageAlerts },
            "usage_fast" to { prefs.usageFast }, "agent_haptics" to { prefs.agentHaptics }, "agent_chip" to { prefs.agentChip }, "car_motion" to { prefs.carMotion }, "auto_send" to { prefs.autoSend })
        for ((k, read) in get) {
            val start = read()
            assertEquals(AppSettings.Result.Ok, AppSettings.set(prefs, k, (!start).toString()))
            assertEquals("$k flipped", !start, read())
        }
    }

    @Test fun voiceMustBeAKnownVoiceAndSpeedAnInRangeNumber() {
        assertEquals(AppSettings.Result.Ok, AppSettings.set(prefs, "voice", "bf_emma"))
        assertEquals("bf_emma", prefs.voice)
        assertTrue(bad(AppSettings.set(prefs, "voice", "evil_voice")))
        assertEquals("bf_emma", prefs.voice)
        assertEquals(AppSettings.Result.Ok, AppSettings.set(prefs, "speed", "1.3"))
        assertEquals(1.3f, prefs.speed, 0.001f)
        for (v in listOf("fast", "", "NaN", "Infinity", "0.2", "3", "-1")) assertTrue("accepted $v", bad(AppSettings.set(prefs, "speed", v)))
        assertEquals(1.3f, prefs.speed, 0.001f)
    }

    @Test fun unknownAndSecretLookingKeysAreRefused() {
        for (k in listOf("board_url", "device_token", "device_token_sealed", "last_bg", "usage_body", "needs_seen", "", "../x", "voice ")) {
            assertTrue("accepted $k", bad(AppSettings.set(prefs, k, "true")))
        }
        // the address never changes through setSetting
        assertEquals(Prefs.DEFAULT_URL, prefs.boardUrl)
    }

    @Test fun boardAddressesAreValidated() {
        assertEquals("https://my-server.example.ts.net/", AppSettings.checkBoardUrl("my-server.example.ts.net"))
        assertEquals("https://my-server.example.ts.net/", AppSettings.checkBoardUrl(" https://My-server.example.ts.net "))
        assertNull(AppSettings.checkBoardUrl("http://192.168.1.5:8787")) // 1.7.0: no cleartext at all
        assertNull(AppSettings.checkBoardUrl("http://10.0.2.2:8788/"))
        for (bad in listOf("", "http://evil.example.com", "ftp://x.example.com", "javascript:alert(1)", "https://user:pw@x.example.com/", "https://x.example.com/path",
            "https://x.example.com/?a=1", "https://x.example.com/#f", "https://", "https:// x.example.com", "file:///etc/passwd", "https://" + "a".repeat(300)))
            assertNull("accepted <$bad>", AppSettings.checkBoardUrl(bad))
    }
}
