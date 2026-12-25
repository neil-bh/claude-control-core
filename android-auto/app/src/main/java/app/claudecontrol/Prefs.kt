package app.claudecontrol

import android.content.Context
import android.content.SharedPreferences
import androidx.core.content.edit

/** The phone-side settings, shared by the settings screen and the car app. */
class Prefs(private val sp: SharedPreferences) {
    constructor(context: Context) : this(context.applicationContext.getSharedPreferences("claude-control", Context.MODE_PRIVATE))

    var boardUrl: String
        get() = sp.getString(K_URL, null)?.takeIf { it.isNotBlank() } ?: DEFAULT_URL
        set(v) = sp.edit { putString(K_URL, normaliseUrl(v)) }

    var voice: String
        get() = sp.getString(K_VOICE, null)?.takeIf { it in VOICES } ?: VOICES[0]
        set(v) = sp.edit { putString(K_VOICE, if (v in VOICES) v else VOICES[0]) }

    /** 0.7 to 1.6, like the board's own voice menu. */
    var speed: Float
        get() = clampSpeed(sp.getFloat(K_SPEED, 1.0f))
        set(v) = sp.edit { putFloat(K_SPEED, clampSpeed(v)) }

    var autoSend: Boolean
        get() = sp.getBoolean(K_AUTO, false)
        set(v) = sp.edit { putBoolean(K_AUTO, v) }

    /** Reach the server through the Tailscale built into the app (net/Tailnet). Off until switched on. */
    var builtInTailscale: Boolean
        get() = sp.getBoolean("built_in_tailscale", false)
        set(v) = sp.edit { putBoolean("built_in_tailscale", v) }

    /** has the microphone been asked for yet? Android cannot tell "never asked" from "denied", so the app remembers it. */
    var micAsked: Boolean
        get() = sp.getBoolean("mic_asked", false)
        set(v) = sp.edit { putBoolean("mic_asked", v) }

    /** Has a board address been chosen (Save, Link, or a connection test that the board answered as its owner).
     *  Until then [boardUrl] is only the default, and the usage notification and widgets say "not linked". */
    val linked: Boolean get() = sp.getString(K_URL, null)?.isNotBlank() == true

    /** Usage on the phone: a quiet ongoing notification with the 5-hour and weekly %. Off until asked for. */
    var usageNotify: Boolean
        get() = sp.getBoolean(K_U_NOTIFY, false)
        set(v) = sp.edit { putBoolean(K_U_NOTIFY, v) }

    /** Alerts at 70% and 90%, once per limit window. Off until asked for. */
    var usageAlerts: Boolean
        get() = sp.getBoolean(K_U_ALERTS, false)
        set(v) = sp.edit { putBoolean(K_U_ALERTS, v) }

    /** Refresh every minute while the screen is on or the phone is charging, rather than only every 15 minutes. */
    var usageFast: Boolean
        get() = sp.getBoolean(K_U_FAST, false)
        set(v) = sp.edit { putBoolean(K_U_FAST, v) }

    /** The last usage answer the board gave (its JSON), when it was read (ms), and what went wrong since, if anything. */
    var usageBody: String?
        get() = sp.getString(K_U_BODY, null)
        set(v) = sp.edit { putString(K_U_BODY, v) }
    var usageReadAt: Long
        get() = sp.getLong(K_U_AT, 0L)
        set(v) = sp.edit { putLong(K_U_AT, v) }
    var usageProblem: String?
        get() = sp.getString(K_U_PROBLEM, null)
        set(v) = sp.edit { putString(K_U_PROBLEM, v) }

    /** the digest of the board's session list the sessions/feed/server/reply widgets draw from (names, states, times only), and when it was read. */
    var glanceBody: String?
        get() = sp.getString("glance_body", null)
        set(v) = sp.edit { putString("glance_body", v) }
    var glanceReadAt: Long
        get() = sp.getLong("glance_read_at", 0L)
        set(v) = sp.edit { putLong("glance_read_at", v) }

    /** a notification when a session starts waiting on you (the board's Web Push does not reach the app's
     *  WebView), from the same usage refresh. Off until asked for. */
    var needsAlerts: Boolean
        get() = sp.getBoolean(K_N_ALERTS, false)
        set(v) = sp.edit { putBoolean(K_N_ALERTS, v) }

    /** The waits already seen (NeedsAlerts keys); null until the first look, so what already waits is not news. */
    var needsSeen: Set<String>?
        get() = sp.getStringSet(K_N_SEEN, null)?.toSet()
        set(v) = sp.edit { if (v == null) remove(K_N_SEEN) else putStringSet(K_N_SEEN, v.toSet()) }

    /** Alerts already given (UsageAlerts keys), so each is given once per window. */
    var usageAlerted: Set<String>
        get() = sp.getStringSet(K_U_ALERTED, null)?.toSet() ?: emptySet()
        set(v) = sp.edit { putStringSet(K_U_ALERTED, v.toSet()) }

    /** the small "N agents working" chip over the board, and a buzz when agents finish or one needs you. On by default. */
    var agentChip: Boolean
        get() = sp.getBoolean(K_CHIP, true)
        set(v) = sp.edit { putBoolean(K_CHIP, v) }
    var agentHaptics: Boolean
        get() = sp.getBoolean(K_BUZZ, true)
        set(v) = sp.edit { putBoolean(K_BUZZ, v) }

    /** the car's pictures move (a slow loop: the working ring, the "needs you" halo). On by default. */
    var carMotion: Boolean
        get() = sp.getBoolean(K_CAR_MOTION, true)
        set(v) = sp.edit { putBoolean(K_CAR_MOTION, v) }

    /** The board's last background colour (0 = none seen yet), so the next start opens on it, not on a flash of the wrong theme. */
    var lastBg: Int
        get() = sp.getInt(K_BG, 0)
        set(v) = sp.edit { putInt(K_BG, v) }

    companion object {
        const val DEFAULT_URL = "https://cc.example.com/"
        /** The voices board_speech.VOICES accepts; the first is its default. */
        val VOICES = listOf("af_heart", "af_bella", "af_nicole", "am_michael", "am_fenrir", "bf_emma", "bf_isabella", "bm_george", "bm_fable")
        private const val K_URL = "board_url"
        private const val K_VOICE = "voice"
        private const val K_SPEED = "speed"
        private const val K_AUTO = "auto_send"
        private const val K_U_NOTIFY = "usage_notify"
        private const val K_U_ALERTS = "usage_alerts"
        private const val K_U_FAST = "usage_fast"
        private const val K_U_BODY = "usage_body"
        private const val K_U_AT = "usage_read_at"
        private const val K_U_PROBLEM = "usage_problem"
        private const val K_U_ALERTED = "usage_alerted"
        private const val K_N_ALERTS = "needs_alerts"
        private const val K_N_SEEN = "needs_seen"
        private const val K_CHIP = "agent_chip"
        private const val K_BUZZ = "agent_haptics"
        private const val K_BG = "last_bg"
        private const val K_CAR_MOTION = "car_motion"

        fun clampSpeed(v: Float): Float = (Math.round(v.coerceIn(0.7f, 1.6f) * 10f) / 10f)

        /** "box.tail…ts.net" -> "https://box.tail…ts.net/"; keeps an explicit http:// for local testing. */
        fun normaliseUrl(v: String): String {
            val t = v.trim()
            if (t.isEmpty()) return DEFAULT_URL
            val withScheme = if (t.startsWith("http://") || t.startsWith("https://")) t else "https://$t"
            return withScheme.trimEnd('/') + "/"
        }
    }
}
