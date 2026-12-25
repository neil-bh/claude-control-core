package app.claudecontrol.car

import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import org.json.JSONArray
import org.json.JSONObject
import app.claudecontrol.api.BoardApi
import app.claudecontrol.api.BoardError
import app.claudecontrol.api.BoardSnapshot
import app.claudecontrol.api.SessionState
import app.claudecontrol.usage.UsageReading
import app.claudecontrol.usage.Waiting

/**
 * The board's sessions while the car screen is showing (the car Session runs [pollWhileVisible] under
 * repeatOnLifecycle(STARTED); stopping cancels it, which closes the stream). It follows the board's /events push
 * stream and polls GET /api/state only when the stream is not available. A failure keeps the last good snapshot and
 * says why, so a short Tailscale drop does not blank the screen.
 */
class SessionStore(
    private val api: BoardApi,
    private val periodMs: Long = 4_000,
    private val onNewNeed: () -> Unit = {},
    /** How long to wait before stream reconnect attempt n (1-based). */
    private val backoffMs: (Int) -> Long = { minOf(1_000L shl (it - 1).coerceIn(0, 4), 15_000L) },
    /** Failed stream attempts in a row before polling for a while instead. */
    private val maxStreamFailures: Int = 3,
    /** How long polling runs before the stream is tried again. */
    private val pollingWindowMs: Long = 60_000,
    private val clock: () -> Long = System::currentTimeMillis,
) {
    data class View(val snapshot: BoardSnapshot?, val error: String?, val loading: Boolean)

    private val state = MutableStateFlow(View(null, null, true))
    val view: StateFlow<View> = state
    private val lock = Mutex()

    private var needing: Set<String>? = null
    private var cachedNeeds: Map<String?, Waiting>? = null
    private var cachedAt = 0L
    private var merged: JSONObject? = null

    suspend fun refresh() = lock.withLock {
        state.value = try {
            accept(withCommands(api.state()))
        } catch (e: Exception) {
            if (e is CancellationException) throw e
            state.value.copy(error = e.message ?: "Can't reach the server", loading = false)
        }
    }

    /** The car's own feed notices a session that starts needing you and asks for the alert at once. */
    private fun accept(snap: BoardSnapshot): View {
        val now = snap.sessions.filter { it.state == SessionState.NEEDS_INPUT }.map { it.tmux }.toSet()
        val before = needing
        needing = now
        if (before != null && (now - before).isNotEmpty()) try { onNewNeed() } catch (e: Exception) { }
        return View(snap, null, false)
    }

    /** The permission dialog's real command comes from the usage feed (owner only); without it Approve is refused. */
    private suspend fun withCommands(s: BoardSnapshot): BoardSnapshot {
        val perm = s.sessions.filter { it.isPermission }
        if (perm.isEmpty()) return s
        val cached = cachedNeeds
        // a stream message can come every 2 s: reuse the last answer for one poll period, unless a permission session is new to it
        val needs = if (cached != null && clock() - cachedAt < periodMs && perm.all { it.tmux in cached }) cached else try {
            UsageReading.parse(api.usageJson()).waiting.filter { it.tmux != null }.associateBy { it.tmux }
                .also { cachedNeeds = it; cachedAt = clock() }
        } catch (e: Exception) {
            if (e is CancellationException) throw e
            return s
        }
        return s.copy(sessions = s.sessions.map { x -> needs[x.tmux]?.let { x.copy(command = it.command) } ?: x })
    }

    /**
     * Follows the /events stream; reconnects with backoff when it drops; polls /api/state every [periodMs] when the
     * stream is not there (this API has none, the board's 16-viewer cap answers 503, a refused sign-in) or has failed
     * [maxStreamFailures] times in a row, and tries the stream again after [pollingWindowMs].
     */
    suspend fun pollWhileVisible() {
        var fails = 0
        while (true) {
            if (fails >= maxStreamFailures) {
                pollFor(pollingWindowMs)
                fails = 0
                continue
            }
            val stream = api.events()
            if (stream == null) {
                pollFor(Long.MAX_VALUE)
                return
            }
            merged = null // a new connection starts with a whole snapshot
            try {
                var got = false
                stream.collect { msg -> got = true; fails = 0; take(msg) }
                // the board ends a stream after an hour: reopen straight away (one that gave nothing counts as a failure)
                if (!got) { fails++; if (fails < maxStreamFailures) delay(backoffMs(fails)) }
            } catch (e: Exception) {
                if (e is CancellationException) throw e
                if (e is Resync) continue
                if (e is BoardError.Unreachable || e is BoardError.Http || e is java.io.IOException) {
                    fails++
                    if (fails < maxStreamFailures) delay(backoffMs(fails))
                } else {
                    fails = maxStreamFailures // 503 cap, 401, 403, 404, bad answer: polling reports it as it always did
                }
            }
        }
    }

    private suspend fun pollFor(windowMs: Long) {
        var spent = 0L
        while (spent < windowMs) {
            refresh()
            // back off while unreachable, so a dead link is not hammered
            val wait = if (state.value.error == null) periodMs else periodMs * 3
            delay(wait)
            spent += wait
        }
    }

    private class Resync : Exception()

    /** One /events message: a whole snapshot, or a delta ("d":1) to lay over the last one (the board's stream_delta). */
    private suspend fun take(msg: String) = lock.withLock {
        val o = JSONObject(msg)
        if (!o.has("d")) {
            merged = o
        } else {
            val base = merged ?: throw Resync()
            val changed = HashMap<String, JSONObject>()
            o.optJSONArray("sessions")?.let { a -> for (i in 0 until a.length()) a.optJSONObject(i)?.let { changed[it.optString("id")] = it } }
            val old = HashMap<String, JSONObject>()
            base.optJSONArray("sessions")?.let { a -> for (i in 0 until a.length()) a.optJSONObject(i)?.let { old[it.optString("id")] = it } }
            val order = o.optJSONArray("order") ?: JSONArray()
            val list = JSONArray()
            // a session the delta names but this copy never held: reopen the stream for a whole snapshot (as the web page does)
            for (i in 0 until order.length()) list.put(changed[order.optString(i)] ?: old[order.optString(i)] ?: throw Resync())
            for (k in o.keys()) if (k != "sessions" && k != "order" && k != "d" && k != "events_h") base.put(k, o.get(k))
            base.put("sessions", list)
        }
        state.value = accept(withCommands(BoardSnapshot.parse(merged.toString())))
    }

    /** For tests and previews. */
    fun set(v: View) {
        state.value = v
    }
}
