package app.claudecontrol.wake

import org.json.JSONObject

/**
 * How long the server takes to answer after Wake the Server. It cannot say whether it is asleep or switched off, so that is
 * a guess from how long ago this phone last reached it; each real wake then corrects the time for its kind. The Windows app
 * keeps the same rules (windows/internal/wake/estimate.go). Pure; times in seconds.
 */
data class WakeEstimate(val sleep: Int, val off: Int, val offAfter: Int) {
    /** What to show [elapsed] seconds after the signal went. [clock] is null when it is overdue, and then [over] is how far past
     *  the estimate it is; [part] stays under 1. */
    data class Progress(val off: Boolean, val left: Int, val part: Float, val overdue: Boolean, val over: Int = 0) {
        val clock: String? get() = if (overdue) null else time(left)
        val overClock: String? get() = if (overdue) "+" + time(over) else null
        private fun time(s: Int) = "%d:%02d".format(java.util.Locale.ROOT, s / 60, s % 60)
    }

    /** The moments of a wake a person can tell apart; the words change only when this does. */
    enum class Moment { ASLEEP, OFF, LONGER, OVERDUE }

    fun moment(guessOff: Boolean, p: Progress): Moment = when {
        p.overdue -> Moment.OVERDUE
        guessOff -> Moment.OFF
        p.off -> Moment.LONGER
        else -> Moment.ASLEEP
    }

    /** Probably switched off: not reached for [offAfter]. Never reached (0), or a clock that went back, counts as asleep. */
    fun probablyOff(lastSeen: Long, now: Long): Boolean = lastSeen > 0 && now - lastSeen >= offAfter

    /** A wake guessed as sleep that outlasts its estimate becomes a start from off. */
    fun at(guessOff: Boolean, elapsed: Int): Progress {
        val t = elapsed.coerceAtLeast(0)
        val nowOff = guessOff || (t >= sleep && off > sleep)
        val total = if (nowOff) off else sleep
        return Progress(nowOff, (total - t).coerceAtLeast(0), (t.toFloat() / total).coerceAtMost(0.97f), t >= total, (t - total).coerceAtLeast(0))
    }

    /** Which kind a finished wake was, from what was guessed and how long it took. A start from off may be far quicker than
     *  the time expected, so a guess of off stands unless it was about as quick as waking from sleep. */
    fun wasOff(guessedOff: Boolean, took: Int): Boolean = if (guessedOff) 2 * took > 3 * sleep else 2 * took >= sleep + off

    val giveUp: Int get() = maxOf(2 * off, 180)

    companion object {
        /** "about 30 seconds", "about 1½ minutes": an estimate, so it is rounded and always says "about". */
        fun about(seconds: Int): String {
            if (seconds < 53) return "about ${maxOf(5, (seconds + 2) / 5 * 5)} seconds"
            val halves = (seconds + 15) / 30
            return when {
                halves <= 2 -> "about a minute"
                halves % 2 == 1 -> "about ${halves / 2}½ minutes"
                else -> "about ${halves / 2} minutes"
            }
        }

        const val SLEEP = 30
        const val OFF = 120
        const val OFF_AFTER = 150 * 60
        val SANE = 5..600

        /** A real wake seen from here first, then what the server's settings say, then the defaults. 0 = not known. */
        fun of(measuredSleep: Int, measuredOff: Int, toldSleep: Int, toldOff: Int, offAfter: Int): WakeEstimate {
            fun pick(measured: Int, told: Int, def: Int) = measured.takeIf { it in SANE } ?: told.takeIf { it in SANE } ?: def
            val s = pick(measuredSleep, toldSleep, SLEEP)
            return WakeEstimate(s, maxOf(pick(measuredOff, toldOff, OFF), s), offAfter.takeIf { it > 0 } ?: OFF_AFTER)
        }

        /** The times in the server's wake answer, as (sleep, off, offAfter); 0 for any not set. */
        fun told(json: String?): Triple<Int, Int, Int> = try {
            val o = JSONObject(json.orEmpty())
            Triple(o.optInt("wake_seconds"), o.optInt("wake_off_seconds"), o.optInt("wake_off_after"))
        } catch (e: Exception) { Triple(0, 0, 0) }
    }
}
