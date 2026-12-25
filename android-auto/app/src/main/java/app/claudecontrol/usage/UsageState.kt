package app.claudecontrol.usage

import app.claudecontrol.Prefs
import app.claudecontrol.api.BoardApi
import app.claudecontrol.api.BoardError

/** Why there is no fresh reading, worded for the notification and the widgets (short first, then in full). */
enum class Problem(val short: String, val words: String) {
    NOT_LINKED("Not linked", "Not linked to Claude Control: open Claude Control settings and link it"),
    UNREACHABLE("Tailscale off?", "Can't reach Claude Control (Tailscale off?)"),
    NOT_OWNER("Not the owner", "Claude Control refused: sign in to Tailscale as the server's owner"),
    CANT_CONFIRM("Try again", "Claude Control can't confirm this phone right now: try again in a moment"),
    SIGN_IN("Sign in needed", "Sign in to Claude Control on this phone (Settings > Sign-in)"),
    BOARD_TOO_OLD("Update needed", "This Claude Control is too old to report usage: update Claude Control"),
    UNREADABLE("Unreadable", "Claude Control's answer was not readable"),
    ;

    companion object {
        fun of(e: Throwable): Problem = when (e) {
            is BoardError.Unreachable -> UNREACHABLE
            is BoardError.NotOwner -> NOT_OWNER
            is BoardError.CantConfirm -> CANT_CONFIRM
            is BoardError.DeviceRequired, is BoardError.StepUpRequired -> SIGN_IN
            is BoardError.NotFound -> BOARD_TOO_OLD
            is BoardError.Http -> if (e.code == 502) UNREACHABLE else UNREADABLE
            else -> UNREADABLE
        }
        fun named(n: String?): Problem? = entries.firstOrNull { it.name == n }
    }
}

/**
 * What the notification and the widgets show: the last reading the board gave (kept when it cannot be reached,
 * so the numbers stay on screen, greyed), when it was read, and what is wrong now if anything.
 */
data class UsageView(val reading: UsageReading?, val readAtMs: Long, val problem: Problem?, val nowMs: Long) {
    /** Older than this, a reading is shown greyed even when nothing failed (the phone has not refreshed). */
    val old: Boolean get() = readAtMs > 0 && nowMs - readAtMs > OLD_MS

    /** Show the numbers greyed: they are last known, not current. */
    val greyed: Boolean get() = problem != null || old || reading?.stale == true

    /** The board's clock now, as near as the phone can tell (for countdowns). */
    val now: Double get() = nowMs / 1000.0

    fun band(w: UsageWindow?): Band = Band.of(w?.pct, greyed)

    /** "Updated 14:02", or the problem and when the numbers were last read. */
    val status: String get() {
        val last = if (readAtMs > 0) UsageText.at(readAtMs / 1000.0, nowMs - readAtMs > 20 * 3600_000L) else null
        return when {
            problem != null -> problem.words + (last?.let { " · last read $it" } ?: "")
            reading?.stale == true -> "Old reading: no session has drawn a status line lately"
            old -> "Last read $last"
            last != null -> "Updated $last"
            else -> "Reading…"
        }
    }

    companion object {
        const val OLD_MS = 45 * 60_000L

        fun load(prefs: Prefs, nowMs: Long = System.currentTimeMillis()): UsageView {
            val body = prefs.usageBody
            val r = body?.let { runCatching { UsageReading.parse(it) }.getOrNull() }
            val problem = if (!prefs.linked) Problem.NOT_LINKED else Problem.named(prefs.usageProblem)
            return UsageView(r, if (r != null) prefs.usageReadAt else 0L, problem, nowMs)
        }
    }
}

/** One refresh: ask the board, keep the answer (or the problem), say what alerts are due. No Android UI here. */
object UsageFetch {
    data class Outcome(val view: UsageView, val alerts: List<UsageAlerts.Alert>, val needs: NeedsAlerts.Change? = null)

    suspend fun run(prefs: Prefs, api: BoardApi, nowMs: Long = System.currentTimeMillis()): Outcome {
        if (!prefs.linked) {
            prefs.usageProblem = Problem.NOT_LINKED.name
            return Outcome(UsageView.load(prefs, nowMs), emptyList())
        }
        try {
            val body = api.usageJson()
            UsageReading.parse(body) // refuse to keep anything that is not a usage answer
            prefs.usageBody = body
            prefs.usageReadAt = nowMs
            prefs.usageProblem = null
        } catch (e: Exception) {
            prefs.usageProblem = (if (e is BoardError) Problem.of(e) else Problem.UNREADABLE).name
        }
        val view = UsageView.load(prefs, nowMs)
        var alerts = emptyList<UsageAlerts.Alert>()
        val r = view.reading
        if (prefs.usageAlerts && r != null && view.problem == null) {
            val (due, seen) = UsageAlerts.check(r, prefs.usageAlerted, nowMs / 1000.0)
            prefs.usageAlerted = seen
            alerts = due
        }
        // sessions that started waiting on you since the last look (the board's waits are live, not stale)
        var needs: NeedsAlerts.Change? = null
        if (!prefs.needsAlerts) prefs.needsSeen = null
        else if (r != null && view.problem == null) {
            needs = NeedsAlerts.check(r, prefs.needsSeen)
            prefs.needsSeen = needs.seen
        }
        return Outcome(view, alerts, needs)
    }
}
