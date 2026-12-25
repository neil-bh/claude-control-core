package app.claudecontrol.api

import org.json.JSONArray
import org.json.JSONObject

/** One Claude Code session as the board reports it in GET /api/state (see PAGE_KEYS in `board`). */
data class BoardSession(
    val id: String,
    val project: String,
    val name: String,
    /** The tmux session name: what /api/control/prompt and /speak take as `session`. */
    val tmux: String,
    val state: SessionState,
    val since: Double,
    val task: String,
    /** What it is waiting for; only meaningful while [state] is NEEDS_INPUT (the board keeps the old value). */
    val waitWhat: String,
    /** The newest thing Claude said, already shortened by the board (about 120 characters). */
    val sayText: String,
    val sayTs: Double,
    val doing: String,
    /** The `progress` tool's line for this session (null when none or stale): step "3/5", ETA (epoch seconds) and a few words. */
    val progress: Progress? = null,
    /** The newest tool call the board saw, split: the tool ("Bash") and the board's safe label for it (never a command). */
    val doingTool: String = "",
    val doingWhat: String = "",
    /** The real command/file of the permission dialog, from the usage feed (needs[].command); null when unknown. */
    val command: String? = null,
) {
    val title: String get() = name.ifBlank { project.ifBlank { tmux } }
    val isPermission: Boolean get() = state == SessionState.NEEDS_INPUT && Regex("permission", RegexOption.IGNORE_CASE).containsMatchIn(waitWhat)
}

/** One session's progress line as /api/state carries it (`progress`: set, kind, eta, step, text). */
data class Progress(val set: Double, val kind: String, val eta: Double?, val step: String, val text: String)

enum class SessionState(val wire: String, val words: String, val order: Int) {
    NEEDS_INPUT("needs-input", "Needs you", 0),
    WORKING("working", "Working", 1),
    IDLE("idle", "Idle", 2),
    ENDED("ended", "Ended", 3);

    companion object {
        fun of(s: String?): SessionState = entries.firstOrNull { it.wire == s } ?: IDLE
    }
}

data class BoardSnapshot(val sessions: List<BoardSession>, val needs: Int, val working: Int, val now: Double) {
    fun find(tmux: String): BoardSession? = sessions.firstOrNull { it.tmux == tmux }

    /** What the car list shows: sessions with a tmux name (the only ones you can talk to), ended ones dropped,
     *  needs-input first, then working, then idle; within a state the most recently changed first. */
    fun forCar(): List<BoardSession> = sessions
        .filter { it.state != SessionState.ENDED && it.tmux.isNotBlank() }
        .distinctBy { it.tmux }
        .sortedWith(compareBy<BoardSession> { it.state.order }.thenByDescending { it.since })

    companion object {
        fun parse(json: String): BoardSnapshot {
            val o = JSONObject(json)
            val arr = o.optJSONArray("sessions") ?: JSONArray()
            val list = (0 until arr.length()).mapNotNull { i -> arr.optJSONObject(i)?.let(::parseSession) }
            val kpi = o.optJSONObject("kpi")
            return BoardSnapshot(list, kpi?.optInt("needs") ?: 0, kpi?.optInt("working") ?: 0, o.optDouble("now", 0.0))
        }

        private fun parseSession(s: JSONObject): BoardSession {
            val say = s.optJSONObject("say")
            val doing = s.optJSONObject("doing")
            return BoardSession(
                id = s.str("id"),
                project = s.str("project"),
                name = s.str("name"),
                tmux = s.str("tmux").substringBefore(':'),
                state = SessionState.of(s.str("state")),
                since = s.optDouble("since", 0.0).let { if (it.isNaN()) 0.0 else it },
                task = s.str("task"),
                waitWhat = s.str("wait_what"),
                sayText = say?.str("text") ?: "",
                sayTs = say?.optDouble("ts", 0.0)?.let { if (it.isNaN()) 0.0 else it } ?: 0.0,
                progress = s.optJSONObject("progress")?.let { p ->
                    Progress(
                        p.optDouble("set", 0.0).let { if (it.isNaN()) 0.0 else it }, p.str("kind"),
                        if (p.isNull("eta")) null else p.optDouble("eta", Double.NaN).takeIf { !it.isNaN() && it > 0 },
                        p.str("step"), p.str("text"),
                    )
                },
                doingTool = doing?.str("tool") ?: "",
                doingWhat = doing?.str("what") ?: "",
                doing = doing?.let { listOf(it.str("tool"), it.str("what")).filter(String::isNotBlank).joinToString(": ") } ?: "",
            )
        }

        private fun JSONObject.str(k: String): String = if (isNull(k)) "" else optString(k, "")
    }
}

/** POST /api/control/speak -> the reply cut into pieces, each fetched from /api/control/tts/<id>/<n>. */
data class SpeakPlan(val id: String, val parts: Int, val preview: String, val done: Boolean)

/** GET /api/control/whoami */
data class WhoAmI(val allowed: Boolean, val login: String?)

/** POST /api/control/speech */
data class SpeechStatus(val up: Boolean, val ready: Boolean, val voices: List<String>, val error: String?)

/** The latest reply as display text: from the proposed /api/control/car-reply route, or the board's own
 *  short `say` line when that route is not there. */
data class ReplyText(val text: String, val done: Boolean, val full: Boolean)
