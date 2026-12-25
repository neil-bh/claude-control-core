package app.claudecontrol.usage

import org.json.JSONObject
import java.time.Instant
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.util.Locale
import kotlin.math.floor
import kotlin.math.roundToInt

/**
 * Usage limits as the board reports them: GET /api/usage (server/bin/board_usage.py, owner only), the same
 * light shape the Windows tray reads. Everything here is pure so it can be tested on the JVM.
 */
data class UsageWindow(
    val pct: Double,
    /** Epoch seconds when the window resets, or null when the board does not know. */
    val reset: Double?,
    /** % per hour at the current pace, or null when there are too few readings yet. */
    val rateH: Double?,
    /** When 100% is reached at this pace (epoch seconds), or null when it is not reached before the reset. */
    val eta: Double?,
    /** The % expected at the reset when the limit is not reached first. */
    val atReset: Double?,
)

/** One session waiting on you. [key] tells one wait from the next: the board's "<session id>@<since>" ,
 *  else project, who and what together. */
data class Waiting(val project: String, val who: String?, val what: String, val key: String = "$project|${who.orEmpty()}|$what",
    /** The tmux session name (1.1+ boards), what the car link needs; null on an older board. */
    val tmux: String? = null,
    /** The real command or file of the permission dialog (redacted, at most 200 characters), else null. */
    val command: String? = null)

data class Busiest(val project: String, val ctx: Long, val window: Long, val band: String)

data class UsageReading(
    /** The board's clock when it answered (epoch seconds). */
    val now: Double,
    val fh: UsageWindow?,
    val sd: UsageWindow?,
    /** True when no session has drawn a status line for a while, so the % may be out of date. */
    val stale: Boolean,
    val needs: Int,
    val working: Int,
    val waiting: List<Waiting>,
    val busiest: Busiest?,
) {
    companion object {
        /** The board's JSON. Throws on anything that is not a usage answer. */
        fun parse(body: String): UsageReading {
            val o = JSONObject(body)
            require(o.optBoolean("ok", false)) { "not a usage answer" }
            fun win(k: String): UsageWindow? {
                val w = o.optJSONObject(k) ?: return null
                if (w.isNull("pct")) return null
                return UsageWindow(w.getDouble("pct"), w.num("reset"), w.num("rate_h"), w.num("eta"), w.num("at_reset"))
            }
            val s = o.optJSONObject("sessions")
            val n = o.optJSONArray("needs")
            val waiting = (0 until (n?.length() ?: 0)).mapNotNull { i ->
                val x = n!!.optJSONObject(i) ?: return@mapNotNull null
                val p = x.str("project") ?: "?"
                val id = x.str("id")
                val since = x.optLong("since", 0L)
                val tmux = x.str("tmux")
                val cmd = x.str("command")
                if (id != null) Waiting(p, x.str("who"), x.str("what").orEmpty(), "$id@$since", tmux, cmd)
                else Waiting(p, x.str("who"), x.str("what").orEmpty(), tmux = tmux, command = cmd)
            }
            val b = o.optJSONObject("busiest")
            return UsageReading(
                now = o.optDouble("now", System.currentTimeMillis() / 1000.0),
                fh = win("fh"), sd = win("sd"),
                stale = o.optBoolean("stale"),
                needs = s?.optInt("needs", waiting.size) ?: waiting.size,
                working = s?.optInt("working") ?: 0,
                waiting = waiting,
                busiest = b?.let { Busiest(it.str("project") ?: "?", it.optLong("ctx"), it.optLong("window"), it.str("band") ?: "green") },
            )
        }

        private fun JSONObject.num(k: String): Double? = if (isNull(k) || !has(k)) null else optDouble(k).takeUnless { it.isNaN() }
        private fun JSONObject.str(k: String): String? = if (isNull(k)) null else optString(k).ifBlank { null }
    }
}

/** The board's ring colours: blue under 70%, amber from 70%, red from 90%, grey when there is no fresh reading. */
enum class Band { ACCENT, WARN, NEED, IDLE;
    companion object {
        fun of(pct: Double?, greyed: Boolean = false): Band = when {
            pct == null || greyed -> IDLE
            pct >= 90 -> NEED
            pct >= 70 -> WARN
            else -> ACCENT
        }
    }
}

/** Board colours (server/bin/board's --accent/--warn/--need/--idle), light and dark. */
object BoardColours {
    fun of(band: Band, dark: Boolean): Int = when (band) {
        Band.ACCENT -> if (dark) 0xFF6BA4FF.toInt() else 0xFF2A78D6.toInt()
        Band.WARN -> if (dark) 0xFFF2B441.toInt() else 0xFFB97700.toInt()
        Band.NEED -> if (dark) 0xFFFF6471.toInt() else 0xFFD03B3B.toInt()
        Band.IDLE -> if (dark) 0xFF737C94.toInt() else 0xFF8A91A3.toInt()
    }
}

/** Words for the notification and the widgets, in the server's time zone (Europe/London), as the board and tray show them. */
object UsageText {
    val ZONE: ZoneId = ZoneId.of("Europe/London")
    private val HM = DateTimeFormatter.ofPattern("HH:mm", Locale.UK)
    private val DHM = DateTimeFormatter.ofPattern("EEE HH:mm", Locale.UK)

    fun pct(p: Double?): String = if (p == null) "–" else "${p.roundToInt()}%"

    fun at(epoch: Double, far: Boolean = false): String =
        Instant.ofEpochSecond(floor(epoch).toLong()).atZone(ZONE).format(if (far) DHM else HM)

    fun dur(seconds: Double): String {
        val s = floor(seconds.coerceAtLeast(0.0)).toLong()
        return when {
            s < 3600 -> "${s / 60}m"
            s < 86400 -> "%dh %02dm".format(Locale.ROOT, s / 3600, (s % 3600) / 60)
            else -> "${s / 86400}d ${(s % 86400) / 3600}h"
        }
    }

    fun tokens(n: Long): String = when {
        n >= 1_000_000 -> "%.1fM".format(Locale.ROOT, n / 1_000_000.0)
        n >= 1000 -> "${(n / 1000.0).roundToInt()}k"
        else -> n.toString()
    }

    /** "5h 59% · wk 43%": the notification's title. */
    fun title(u: UsageReading): String = "5h ${pct(u.fh?.pct)} · wk ${pct(u.sd?.pct)}"

    /** "resets 21:27 · 2 waiting · limit ≈ 20:55 at this rate": the notification's one line. */
    fun line(u: UsageReading): String {
        val parts = mutableListOf<String>()
        u.fh?.reset?.let { parts += "resets ${at(it)}" }
        if (u.needs > 0) parts += "${u.needs} waiting"
        u.fh?.eta?.let { parts += "limit ≈ ${at(it)} at this rate" }
        if (u.stale) parts += "old reading"
        return parts.joinToString(" · ").ifEmpty { "no reading yet" }
    }

    /** "5-hour 59% · resets 21:27 (in 1h 12m)". */
    fun windowLine(w: UsageWindow?, name: String, far: Boolean, now: Double): String {
        if (w == null) return "$name: no reading"
        var t = "$name ${pct(w.pct)}"
        w.reset?.let { t += " · resets ${at(it, far)} (in ${dur(it - now)})" }
        return t
    }

    /** "6.1%/h · limit at 20:55 (in 40m)", or "about 62% at reset", or null when there is no pace yet. */
    fun paceLine(w: UsageWindow?, far: Boolean, now: Double): String? {
        val r = w?.rateH ?: return null
        val rate = if (far) "%.1f%%/day".format(Locale.ROOT, r * 24) else "%.1f%%/h".format(Locale.ROOT, r)
        w.eta?.let { return "$rate · limit at ${at(it, far)} (in ${dur(it - now)})" }
        w.atReset?.let { return "$rate · about ${it.roundToInt()}% at reset" }
        return rate
    }

    /** "2 waiting: my-app (Sam), my-game" or "Nobody is waiting on you". */
    fun waitingLine(u: UsageReading, max: Int = 3): String {
        if (u.needs <= 0) return "Nobody is waiting on you"
        val names = u.waiting.take(max).joinToString(", ") { w -> if (w.who != null && w.who != w.project) "${w.project} (${w.who})" else w.project }
        return "${u.needs} waiting" + if (names.isNotEmpty()) ": $names" else ""
    }

    fun busiestLine(u: UsageReading): String? =
        u.busiest?.let { "Fullest context: ${it.project} ${tokens(it.ctx)} of ${tokens(it.window)}" }

    /** The expanded notification. */
    fun detail(u: UsageReading, now: Double): String = listOfNotNull(
        windowLine(u.fh, "5-hour", false, now), paceLine(u.fh, false, now)?.let { "   $it" },
        windowLine(u.sd, "Weekly", true, now), paceLine(u.sd, true, now)?.let { "   $it" },
        waitingLine(u), busiestLine(u),
        if (u.stale) "The reading is old: no session has drawn a status line lately." else null,
    ).joinToString("\n")
}

/**
 * Alerts at 70% and 90%, once per limit window, as the tray does them (server/tray/ClaudeControlTray.ps1
 * Check-Alerts): a window is told apart by its reset time (to 10 minutes), and reaching 90% first also counts
 * as the 70% alert, so a jump straight past both gives one alert, not two.
 */
object UsageAlerts {
    val LEVELS = listOf(90, 70)

    data class Alert(val key: String, val name: String, val level: Int, val pct: Double, val reset: Double, val eta: Double?, val far: Boolean) {
        val title: String get() = "$name limit at ${pct.roundToInt()}%"
        fun body(now: Double): String = "Resets ${UsageText.at(reset, far)} (in ${UsageText.dur(reset - now)})." +
            (eta?.let { " At this rate the limit is reached at ${UsageText.at(it, far)}." } ?: "")
    }

    private fun key(id: String, level: Int, reset: Double) = "$id|$level|${Math.round(reset / 600)}"

    /** What to alert now, and the remembered set afterwards (old windows dropped). Nothing for a stale reading. */
    fun check(u: UsageReading, seen: Set<String>, now: Double): Pair<List<Alert>, Set<String>> {
        val out = mutableListOf<Alert>()
        val keep = seen.filter { k -> k.substringAfterLast('|').toLongOrNull()?.let { it * 600 > now - 8 * 86400 } ?: false }.toMutableSet()
        if (u.stale) return out to keep
        for ((id, name, w, far) in listOf(Quad("fh", "5-hour", u.fh, false), Quad("sd", "Weekly", u.sd, true))) {
            val reset = w?.reset ?: continue
            for (level in LEVELS) {
                if (w.pct < level) continue
                val k = key(id, level, reset)
                if (k !in keep) {
                    out += Alert(k, name, level, w.pct, reset, w.eta, far)
                    LEVELS.filter { it <= level }.forEach { keep += key(id, it, reset) }
                }
                break
            }
        }
        return out to keep
    }

    private data class Quad(val id: String, val name: String, val w: UsageWindow?, val far: Boolean)
}

/**
 * "needs you" alerts, natively. The board's Web Push (board_push.Watcher) cannot reach the app's WebView, so
 * the usage refresh, which already carries who is waiting (/api/usage "needs"), alerts each wait it has not seen
 * before, the way the Watcher does: the first look only remembers (what already waits is not news), and an answered
 * wait drops out of the set so its alert is taken back.
 */
object NeedsAlerts {
    /** What is new since [seen], what was answered since (its alert is taken back), and the set to keep. */
    data class Change(val new: List<Waiting>, val gone: Set<String>, val seen: Set<String>)

    fun check(u: UsageReading, seen: Set<String>?): Change {
        val now = u.waiting.associateBy { it.key }
        if (seen == null) return Change(emptyList(), emptySet(), now.keys)
        return Change(now.values.filter { it.key !in seen }, seen - now.keys, now.keys)
    }

    fun title(w: Waiting): String = "${w.project} needs you"
    fun body(w: Waiting): String = w.what.ifBlank { "Claude is waiting for your answer" }
    /** The car alert's line: the real command (short) when the board sent it, else [body]. */
    fun carBody(w: Waiting): String = w.command?.takeIf { it.isNotBlank() }?.let { app.claudecontrol.car.clip(it, 50) } ?: body(w)
    /** The board opens on that project, as the push notification's tap does ("/?p=<project>"). */
    fun fragment(w: Waiting): String = "?p=" + java.net.URLEncoder.encode(w.project, "UTF-8").replace("+", "%20")
}
