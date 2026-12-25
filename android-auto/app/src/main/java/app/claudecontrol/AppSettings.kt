package app.claudecontrol

import org.json.JSONObject

/**
 * the app's settings as the board's one Settings page sees them (window.ClaudeControlAndroid.getSettings / setSetting).
 * A short WHITELIST with a type per key: anything else is refused, a value of the wrong type is refused, nothing is clamped
 * silently. Secrets are not in it, ever: the device token and the keys stay native, [json] has no field that could carry one.
 *
 * Voice, speed and auto-send are mirrors: the web page's own settings (board-voice-name, board-voice-speed, board-voice-send)
 * are the one place they are changed, and the page writes them through here so the car (which runs without the page) reads the
 * same values from [Prefs]. They are not shown a second time by the page.
 */
object AppSettings {
    enum class Type { BOOL, VOICE, SPEED }

    /** key -> type. Order is the order the page shows them in. */
    val KEYS: Map<String, Type> = linkedMapOf(
        "needs_alerts" to Type.BOOL,
        "usage_notify" to Type.BOOL,
        "usage_alerts" to Type.BOOL,
        "usage_fast" to Type.BOOL,
        "agent_haptics" to Type.BOOL,
        "agent_chip" to Type.BOOL,
        "car_motion" to Type.BOOL,
        "voice" to Type.VOICE,
        "speed" to Type.SPEED,
        "auto_send" to Type.BOOL,
    )

    /** Keys whose change affects the usage schedule / notifications (the activity re-applies the schedule after one of them). */
    val USAGE_KEYS = setOf("needs_alerts", "usage_notify", "usage_alerts", "usage_fast")

    sealed class Result {
        object Ok : Result()
        data class Bad(val why: String) : Result()
    }

    /** What the phone knows that is not a stored setting. Read-only. */
    data class Facts(
        val version: String,
        val notificationsAllowed: Boolean,
        val micGranted: Boolean,
        val signedIn: Boolean,
        val deviceName: String?,
        /** the microphone has been asked for at least once (Prefs.micAsked), so "not granted" means denied, not unset. */
        val micAsked: Boolean = false,
    )

    /** granted, denied (asked, not granted) or unset (never asked): the page shows a switch, a switch, or an Allow button. */
    fun micState(f: Facts): String = if (f.micGranted) "granted" else if (f.micAsked) "denied" else "unset"

    /** Every setting and read-only fact, as JSON. No token, no key, no secret. */
    fun json(p: Prefs, f: Facts): String = JSONObject().apply {
        put("platform", "android")
        put("version", f.version)
        put("board_url", p.boardUrl)
        put("board_host", hostOf(p.boardUrl))
        put("linked", p.linked)
        put("signed_in", f.signedIn)
        put("device_name", f.deviceName ?: JSONObject.NULL)
        put("notifications_allowed", f.notificationsAllowed)
        put("mic_granted", f.micGranted)
        put("mic_state", micState(f))
        put("needs_alerts", p.needsAlerts)
        put("usage_notify", p.usageNotify)
        put("usage_alerts", p.usageAlerts)
        put("usage_fast", p.usageFast)
        put("agent_haptics", p.agentHaptics)
        put("agent_chip", p.agentChip)
        put("car_motion", p.carMotion)
        put("voice", p.voice)
        put("speed", p.speed.toDouble())
        put("auto_send", p.autoSend)
        put("voices", org.json.JSONArray(Prefs.VOICES))
        put("keys", org.json.JSONArray(KEYS.keys.toList()))
    }.toString()

    /** Set one whitelisted key from the page's string value. */
    fun set(p: Prefs, key: String, raw: String): Result {
        val type = KEYS[key] ?: return Result.Bad("unknown setting")
        when (type) {
            Type.BOOL -> {
                val v = when (raw) { "true" -> true; "false" -> false; else -> return Result.Bad("$key needs true or false") }
                when (key) {
                    "needs_alerts" -> p.needsAlerts = v
                    "usage_notify" -> p.usageNotify = v
                    "usage_alerts" -> p.usageAlerts = v
                    "usage_fast" -> p.usageFast = v
                    "agent_haptics" -> p.agentHaptics = v
                    "agent_chip" -> p.agentChip = v
                    "car_motion" -> p.carMotion = v
                    "auto_send" -> p.autoSend = v
                    else -> return Result.Bad("unknown setting")
                }
            }
            Type.VOICE -> {
                if (raw !in Prefs.VOICES) return Result.Bad("not a known voice")
                p.voice = raw
            }
            Type.SPEED -> {
                val v = raw.toFloatOrNull()?.takeIf { it.isFinite() } ?: return Result.Bad("speed needs a number")
                if (v < 0.65f || v > 1.65f) return Result.Bad("speed is 0.7 to 1.6")
                p.speed = v
            }
        }
        return Result.Ok
    }

    /**
     * A board address the page proposes. Returns the normalised address, or null when it is refused: it must be https (http is
     * refused: the manifest permits no cleartext and Android's network security config cannot express private ranges such as
     * 192.168.x or 100.64/10, so an http board would never load and its Secure sign-in cookie could not be sent), with a real host, no user info, and nothing after the host but "/".
     */
    fun checkBoardUrl(raw: String): String? {
        val t = raw.trim()
        if (t.isEmpty() || t.length > 200 || t.any { it.isWhitespace() || it.code < 32 }) return null
        val withScheme = if (t.contains("://")) t else "https://$t"
        val u = try { java.net.URI(withScheme) } catch (e: Exception) { return null }
        val scheme = u.scheme?.lowercase() ?: return null
        val host = u.host?.lowercase()?.takeIf { it.isNotBlank() } ?: return null
        if (u.userInfo != null || u.query != null || u.fragment != null) return null
        if (!(u.path.isNullOrEmpty() || u.path == "/")) return null
        if (scheme == "https") { /* any host */ }
        else return null
        val port = if (u.port > 0) ":${u.port}" else ""
        return "$scheme://$host$port/"
    }

    private fun hostOf(url: String): String = try { java.net.URI(url).host ?: url } catch (e: Exception) { url }
}
