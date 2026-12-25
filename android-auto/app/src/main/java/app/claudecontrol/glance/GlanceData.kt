package app.claudecontrol.glance

import org.json.JSONArray
import org.json.JSONObject
import app.claudecontrol.Prefs
import app.claudecontrol.api.BoardApi
import app.claudecontrol.api.BoardError
import app.claudecontrol.api.SessionState
import app.claudecontrol.usage.UsageReading
import app.claudecontrol.usage.UsageText
import app.claudecontrol.usage.UsageView
import java.util.Locale

/** One session as the glance widgets show it. Names only: never a task, a message or a command. */
data class GlanceSession(val project: String, val name: String, val tmux: String, val state: SessionState, val since: Double) {
    val title: String get() = name.ifBlank { project.ifBlank { tmux } }
}

/** One thing that happened. [kind] is the board's event kind; the widget words it itself and never shows the event's text. */
data class GlanceEvent(val kind: String, val project: String, val ts: Double)

/** The server's power state as the board reads it from autosleepd (/api/state "power"). */
data class GlancePower(val hold: Boolean, val until: Double?, val verdict: String?, val idleMin: Int?)

/**
 * The small, safe digest of the board's /api/state that the sessions, feed, server and reply widgets draw from. It is kept in
 * the same shape as the board's own answer (so one parser reads both), with every free-text field dropped before keeping it.
 */
data class StateDigest(val sessions: List<GlanceSession>, val events: List<GlanceEvent>, val power: GlancePower?, val now: Double) {
    val working: Int get() = sessions.count { it.state == SessionState.WORKING }
    val waiting: Int get() = sessions.count { it.state == SessionState.NEEDS_INPUT }
    val idle: Int get() = sessions.count { it.state == SessionState.IDLE }

    /** What is kept on the phone: only names, states and times. */
    fun toJson(): String = JSONObject()
        .put("now", now)
        .put("sessions", JSONArray(sessions.map { s ->
            JSONObject().put("project", s.project).put("name", s.name).put("tmux", s.tmux).put("state", s.state.wire).put("since", s.since)
        }))
        .put("events", JSONArray(events.map { e -> JSONObject().put("kind", e.kind).put("project", e.project).put("ts", e.ts) }))
        .also { o -> power?.let { p ->
            o.put("power", JSONObject().put("hold", p.hold).put("until", p.until ?: JSONObject.NULL)
                .put("verdict", p.verdict ?: JSONObject.NULL).put("idle", p.idleMin ?: JSONObject.NULL))
        } }
        .toString()

    companion object {
        /** The newest [MAX_EVENTS] and [MAX_SESSIONS] only; the board's whole answer is far larger than a widget needs. */
        const val MAX_SESSIONS = 12
        const val MAX_EVENTS = 6

        /** Events the feed words; the rest (a helper starting, a message sent, an update arriving) are noise on a glance. */
        val FEED_KINDS = setOf("need", "stop", "ask", "start", "end", "hstop", "result", "compact")

        /** The board's /api/state JSON (or one of our own digests). Throws on anything that is not JSON. */
        fun parse(body: String): StateDigest {
            val o = JSONObject(body)
            val ss = o.optJSONArray("sessions") ?: JSONArray()
            val sessions = (0 until ss.length()).mapNotNull { i -> ss.optJSONObject(i) }.map { s ->
                GlanceSession(s.s("project"), s.s("name"), s.s("tmux").substringBefore(':'), SessionState.of(s.s("state")), s.d("since"))
            }.filter { it.state != SessionState.ENDED }
                .sortedWith(compareBy<GlanceSession> { it.state.order }.thenByDescending { it.since })
                .take(MAX_SESSIONS)
            val es = o.optJSONArray("events") ?: JSONArray()
            val events = (0 until es.length()).mapNotNull { i -> es.optJSONObject(i) }
                .map { GlanceEvent(it.s("kind"), it.s("project"), it.d("ts")) }
                .filter { it.kind in FEED_KINDS && it.ts > 0 && it.project.isNotBlank() }
                .sortedByDescending { it.ts }.take(MAX_EVENTS)
            val p = o.optJSONObject("power")?.let { pw ->
                GlancePower(pw.optBoolean("hold"), pw.n("until"), pw.s("verdict").ifBlank { null }, pw.n("idle")?.toInt())
            }
            return StateDigest(sessions, events, p, o.optDouble("now", 0.0).let { if (it.isNaN()) 0.0 else it })
        }

        private fun JSONObject.s(k: String) = if (isNull(k)) "" else optString(k, "")
        private fun JSONObject.d(k: String) = optDouble(k, 0.0).let { if (it.isNaN()) 0.0 else it }
        private fun JSONObject.n(k: String): Double? = if (isNull(k) || !has(k)) null else optDouble(k).takeUnless { it.isNaN() }
    }
}

/** What the sessions, feed, server and reply widgets draw from: the kept digest, when it was read and what is wrong now. */
data class GlanceView(val digest: StateDigest?, val readAtMs: Long, val usage: UsageView) {
    /** The board's problem (shared with the usage refresh: it is the same trip), or null. */
    val problem get() = usage.problem
    val nowMs get() = usage.nowMs
    val old: Boolean get() = readAtMs > 0 && nowMs - readAtMs > UsageView.OLD_MS
    val greyed: Boolean get() = problem != null || old

    /** "Updated 14:02", the problem's short words, "Reading…" while nothing has arrived yet. */
    val status: String get() = when {
        problem != null -> problem!!.short + (if (readAtMs > 0) " · last read " + UsageText.at(readAtMs / 1000.0) else "")
        digest == null -> "Reading…"
        old -> "Last read " + UsageText.at(readAtMs / 1000.0)
        else -> "Updated " + UsageText.at(readAtMs / 1000.0)
    }

    companion object {
        fun load(prefs: Prefs, usage: UsageView): GlanceView {
            val d = prefs.glanceBody?.let { runCatching { StateDigest.parse(it) }.getOrNull() }
            return GlanceView(d, if (d != null) prefs.glanceReadAt else 0L, usage)
        }
    }
}

/** One fetch of the digest, in the same background run as the usage reading, and only when a widget that needs it is placed. */
object GlanceFetch {
    suspend fun run(prefs: Prefs, api: BoardApi, nowMs: Long) {
        if (!prefs.linked) return
        try {
            val body = api.stateJson() ?: return // an API without the call (a test fake): keep what there is
            prefs.glanceBody = StateDigest.parse(body).toJson()
            prefs.glanceReadAt = nowMs
        } catch (e: Exception) {
            // keep the last digest (greyed by its age); the usage refresh already records the board's problem
            if (e !is BoardError && e !is org.json.JSONException) throw e
        }
    }
}

/** Plain words for the glance widgets: pure, so they are tested on the JVM. */
object GlanceText {
    fun stateWords(s: SessionState): String = when (s) {
        SessionState.NEEDS_INPUT -> "Needs you"
        SessionState.WORKING -> "Working"
        SessionState.IDLE -> "Idle"
        SessionState.ENDED -> "Ended"
    }

    /** The feed's line: the project and what happened, from the event's kind only (the board's text can quote a request). */
    fun event(e: GlanceEvent): String = e.project + " · " + when (e.kind) {
        "need" -> "needs you"
        "stop" -> "finished a turn"
        "ask" -> "got a new request"
        "start" -> "session started"
        "end" -> "session ended"
        "hstop" -> "helper finished"
        "result" -> "helper returned"
        "compact" -> "tidied its memory"
        else -> e.kind
    }

    /** "5 sessions: 1 waiting · 2 working" for the Sessions header. */
    fun counts(d: StateDigest): String = when {
        d.sessions.isEmpty() -> "none running"
        else -> listOfNotNull(
            d.waiting.takeIf { it > 0 }?.let { "$it waiting" },
            d.working.takeIf { it > 0 }?.let { "$it working" },
            d.idle.takeIf { it > 0 }?.let { "$it idle" },
        ).joinToString(" · ")
    }

    /** The server's power line: a hold wins, then what autosleepd says about idling. */
    fun power(p: GlancePower?, nowSec: Double): String = when {
        p == null -> "Power: no reading"
        p.hold && p.until != null && p.until > nowSec -> "Held awake until " + UsageText.at(p.until)
        p.hold -> "Held awake"
        p.verdict.equals("BUSY", ignoreCase = true) -> "Awake and busy"
        p.idleMin != null -> "Idle for ${p.idleMin} min"
        else -> "Awake"
    }

    /** Is the server in the state the owner would want to notice: it will sleep or power off soon (idle, no hold). */
    fun powerQuiet(p: GlancePower?): Boolean = p != null && !p.hold && !p.verdict.equals("BUSY", ignoreCase = true)

    /** "resets 21:27", with how long to go: "in 1h 12m". */
    fun countdown(resetSec: Double?, nowSec: Double): String = resetSec?.let { "resets in " + UsageText.dur(it - nowSec) } ?: "no reset known"

    /** Who a quick reply goes to: the first session waiting on you, else the busiest working one, else the first listed. */
    fun replyTarget(r: UsageReading?, d: StateDigest?): Target? {
        r?.waiting?.firstOrNull()?.let { w ->
            val name = d?.sessions?.firstOrNull { it.project == w.project }?.title ?: w.project
            return Target(w.project, name, true)
        }
        val s = d?.sessions?.firstOrNull { it.state == SessionState.WORKING } ?: d?.sessions?.firstOrNull() ?: return null
        return Target(s.project, s.title, false)
    }

    data class Target(val project: String, val name: String, val waiting: Boolean)

    /** The board's own project page, as the "needs you" notification opens it. */
    fun fragment(project: String): String = "?p=" + java.net.URLEncoder.encode(project, "UTF-8").replace("+", "%20")

    fun who(w: app.claudecontrol.usage.Waiting): String = if (w.who != null && w.who != w.project) w.who else w.project

    fun lower(s: String) = s.lowercase(Locale.ROOT)
}
