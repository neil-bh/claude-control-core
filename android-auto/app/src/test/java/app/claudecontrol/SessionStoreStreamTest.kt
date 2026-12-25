package app.claudecontrol

import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.flow
import kotlinx.coroutines.launch
import kotlinx.coroutines.test.advanceTimeBy
import kotlinx.coroutines.test.advanceUntilIdle
import kotlinx.coroutines.test.runCurrent
import kotlinx.coroutines.test.runTest
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import app.claudecontrol.api.BoardApi
import app.claudecontrol.api.BoardError
import app.claudecontrol.api.BoardSnapshot
import app.claudecontrol.api.SseParser
import app.claudecontrol.car.SessionStore

/** SessionStore on the board's /events stream, with a scripted fake in place of the network. Not a real car or DHU. */
@OptIn(ExperimentalCoroutinesApi::class)
class SessionStoreStreamTest {
    private val full: String = FakeApi::class.java.getResource("/state-demo.json")!!.readText()

    /** One scripted connection: emits [messages] then ends, throws [error], or (hang) stays open until cancelled. */
    class Conn(val messages: List<String> = emptyList(), val error: Exception? = null, val hang: Boolean = false)

    class StreamApi(private val conns: MutableList<Conn>, private val streamless: Boolean = false, val inner: FakeApi = FakeApi()) : BoardApi by inner {
        var opened = 0
        var cancelled = 0
        var stateCalls = 0
        var stateError: Exception? = null
        val usageCalls get() = inner.usageCalls

        override suspend fun state(): BoardSnapshot {
            stateCalls++
            return stateError?.let { throw it } ?: inner.state()
        }

        override fun events(): Flow<String>? {
            if (streamless) return null
            val c = if (conns.isEmpty()) Conn(hang = true) else conns.removeAt(0)
            opened++
            return flow {
                try {
                    c.messages.forEach { emit(it) }
                    c.error?.let { throw it }
                    if (c.hang) CompletableDeferred<Unit>().await()
                } catch (e: CancellationException) {
                    cancelled++
                    throw e
                }
            }
        }
    }

    private fun delta(sessions: List<JSONObject>, order: List<String>, extra: JSONObject.() -> Unit = {}): String =
        JSONObject().put("d", 1).put("now", 99.0).put("sessions", JSONArray(sessions)).put("order", JSONArray(order)).apply(extra).toString()

    private fun ids(): List<String> = JSONObject(full).getJSONArray("sessions").let { a -> (0 until a.length()).map { a.getJSONObject(it).getString("id") } }

    private fun session(id: String): JSONObject = JSONObject(full).getJSONArray("sessions").let { a ->
        (0 until a.length()).map { a.getJSONObject(it) }.first { it.getString("id") == id }
    }

    private fun store(api: BoardApi, onNeed: () -> Unit = {}) =
        SessionStore(api, periodMs = 4_000, onNewNeed = onNeed, backoffMs = { 1_000L * it }, maxStreamFailures = 3, pollingWindowMs = 20_000, clock = { 0L })

    @Test fun fullSnapshotFillsTheView() = runTest {
        val api = StreamApi(mutableListOf(Conn(listOf(full), hang = true)))
        val s = store(api)
        val job = launch { s.pollWhileVisible() }
        runCurrent()
        val v = s.view.value
        assertFalse(v.loading); assertNull(v.error)
        assertEquals(demoSnapshot().sessions.size, v.snapshot!!.sessions.size)
        assertEquals(0, api.stateCalls) // the stream replaced the poll
        job.cancel()
    }

    @Test fun deltaMergesReplaceAddRemoveAndKeepsUnchangedKeys() = runTest {
        val first = ids()
        val renamed = session(first[0]).put("task", "a new task")
        val added = JSONObject(session(first[2]).toString()).put("id", "new/1").put("tmux", "new-one").put("state", "idle")
        // the new one first, the second session gone, the rest as they were; only "now" and "kpi" change at top level
        val order = listOf("new/1") + first.filterIndexed { i, _ -> i != 1 }
        val d = delta(listOf(renamed, added), order) { put("kpi", JSONObject().put("needs", 7).put("working", 3)) }
        val api = StreamApi(mutableListOf(Conn(listOf(full, d), hang = true)))
        val s = store(api)
        val job = launch { s.pollWhileVisible() }
        runCurrent()
        val snap = s.view.value.snapshot!!
        assertEquals(order, snap.sessions.map { it.id })                       // order from the delta
        assertEquals("a new task", snap.sessions.first { it.id == first[0] }.task) // replaced by id
        assertNotNull(snap.find("new-one"))                                     // added
        assertNull(snap.sessions.firstOrNull { it.id == first[1] })             // removed
        assertEquals(demoSnapshot().sessions.first { it.id == first[3] }.task, snap.sessions.first { it.id == first[3] }.task) // untouched kept
        assertEquals(7, snap.needs); assertEquals(3, snap.working)              // changed top-level key replaced
        assertEquals(99.0, snap.now, 0.0)
        job.cancel()
    }

    @Test fun deltaWithOnlyOrderKeepsEverythingElse() = runTest {
        val order = ids().reversed()
        val api = StreamApi(mutableListOf(Conn(listOf(full, delta(emptyList(), order)), hang = true)))
        val s = store(api)
        val job = launch { s.pollWhileVisible() }
        runCurrent()
        val snap = s.view.value.snapshot!!
        assertEquals(order, snap.sessions.map { it.id })
        assertEquals(demoSnapshot().needs, snap.needs)
        job.cancel()
    }

    @Test fun deltaNamingAnUnknownSessionReopensTheStreamForAWholeSnapshot() = runTest {
        val bad = delta(emptyList(), listOf("never/seen"))
        val api = StreamApi(mutableListOf(Conn(listOf(full, bad)), Conn(listOf(full), hang = true)))
        val s = store(api)
        val job = launch { s.pollWhileVisible() }
        runCurrent()
        assertEquals(2, api.opened)
        assertEquals(0, api.stateCalls)
        assertEquals(demoSnapshot().sessions.size, s.view.value.snapshot!!.sessions.size)
        job.cancel()
    }

    @Test fun reconnectsWithBackoffAfterADrop() = runTest {
        val api = StreamApi(mutableListOf(
            Conn(listOf(full), error = BoardError.Unreachable()),
            Conn(listOf(full), hang = true)))
        val s = store(api)
        val job = launch { s.pollWhileVisible() }
        runCurrent()
        assertEquals(1, api.opened)                       // dropped; waiting out the backoff (1 s)
        advanceTimeBy(999); runCurrent(); assertEquals(1, api.opened)
        advanceTimeBy(2); runCurrent(); assertEquals(2, api.opened)
        assertEquals(0, api.stateCalls)
        assertNull(s.view.value.error)
        assertNotNull(s.view.value.snapshot)
        job.cancel()
    }

    @Test fun aDeltaOnAFreshConnectionResyncsInsteadOfShowingAWrongList() = runTest {
        val api = StreamApi(mutableListOf(Conn(listOf(delta(emptyList(), ids()))), Conn(listOf(full), hang = true)))
        val s = store(api)
        val job = launch { s.pollWhileVisible() }
        runCurrent()
        assertEquals(2, api.opened)
        assertEquals(demoSnapshot().sessions.size, s.view.value.snapshot!!.sessions.size)
        job.cancel()
    }

    @Test fun fallsBackToPollingAfterRepeatedFailuresThenRetriesTheStream() = runTest {
        val api = StreamApi(mutableListOf(
            Conn(error = BoardError.Unreachable()), Conn(error = BoardError.Unreachable()), Conn(error = BoardError.Unreachable()),
            Conn(listOf(full), hang = true)))
        val s = store(api)
        val job = launch { s.pollWhileVisible() }
        advanceTimeBy(1_000 + 2_000 + 1)  // two backoffs, the third failure, then polling
        runCurrent()
        assertEquals(3, api.opened)
        assertTrue(api.stateCalls >= 1)
        assertNotNull(s.view.value.snapshot)
        val polls = api.stateCalls
        advanceTimeBy(8_001); runCurrent()
        assertTrue(api.stateCalls > polls)               // still polling every 4 s
        advanceTimeBy(20_000); runCurrent()              // the polling window ends: stream again
        assertEquals(4, api.opened)
        job.cancel()
    }

    @Test fun aRefusedStreamPollsAtOnce() = runTest {   // 503: the board's 16-viewer cap
        val api = StreamApi(mutableListOf(Conn(error = BoardError.ServiceDown("too many live viewers"))))
        val s = store(api)
        val job = launch { s.pollWhileVisible() }
        runCurrent()
        assertEquals(1, api.opened)
        assertEquals(1, api.stateCalls)
        advanceTimeBy(4_001); runCurrent()
        assertEquals(2, api.stateCalls)
        job.cancel()
    }

    @Test fun aSignInErrorOnTheStreamShowsThroughPolling() = runTest {
        val api = StreamApi(mutableListOf(Conn(error = BoardError.DeviceRequired())))
        api.stateError = BoardError.DeviceRequired()
        val s = store(api)
        val job = launch { s.pollWhileVisible() }
        runCurrent()
        assertEquals(BoardError.DeviceRequired().message, s.view.value.error)
        job.cancel()
    }

    @Test fun anApiWithoutAStreamJustPolls() = runTest {
        val api = StreamApi(mutableListOf(), streamless = true)
        val s = store(api)
        val job = launch { s.pollWhileVisible() }
        runCurrent()
        assertEquals(1, api.stateCalls)
        advanceTimeBy(4_001); runCurrent()
        assertEquals(2, api.stateCalls)
        job.cancel()
    }

    @Test fun stoppingClosesTheStreamAndStopsEverything() = runTest {
        val api = StreamApi(mutableListOf(Conn(listOf(full), hang = true)))
        val s = store(api)
        val job = launch { s.pollWhileVisible() }
        runCurrent()
        job.cancel(); advanceUntilIdle()
        assertEquals(1, api.cancelled)
        assertEquals(1, api.opened)
        advanceTimeBy(120_000); runCurrent()
        assertEquals(1, api.opened); assertEquals(0, api.stateCalls)
    }

    @Test fun aSessionThatStartsNeedingYouRingsTheAlertFromTheStream() = runTest {
        val quiet = JSONObject(full)
        val a = quiet.getJSONArray("sessions")
        for (i in 0 until a.length()) if (a.getJSONObject(i).getString("state") == "needs-input") a.getJSONObject(i).put("state", "idle")
        val order = (0 until a.length()).map { a.getJSONObject(it).getString("id") }
        val needy = JSONObject(a.getJSONObject(0).toString()).put("state", "needs-input").put("wait_what", "Claude has a question: x")
        var rang = 0
        val api = StreamApi(mutableListOf(Conn(listOf(quiet.toString(), delta(listOf(needy), order)), hang = true)))
        val s = store(api) { rang++ }
        val job = launch { s.pollWhileVisible() }
        runCurrent()
        assertEquals(1, rang)
        job.cancel()
    }

    @Test fun permissionCommandsComeFromTheUsageFeedAndAreReusedBriefly() = runTest {
        val api = StreamApi(mutableListOf(Conn(listOf(full, delta(emptyList(), ids())), hang = true)))
        api.inner.usageBody = """{"ok":true,"needs":[{"project":"home-assistant","tmux":"home-assistant","what":"Allow Bash?","command":"git status --short"}]}"""
        val s = store(api)
        val job = launch { s.pollWhileVisible() }
        runCurrent()
        val ha = s.view.value.snapshot!!.find("home-assistant")!!
        assertEquals("git status --short", ha.command)
        assertEquals(1, api.usageCalls)  // the second message within one period reused the first answer
        job.cancel()
    }

    @Test fun sseParserDropsHeartbeatsAndJoinsDataLines() {
        val got = mutableListOf<String>()
        val p = SseParser { got += it }
        listOf("event: hb", "data: 12.5", "", ": comment", "data: {\"a\":1}", "", "data: x", "data: y", "").forEach(p::line)
        assertEquals(listOf("{\"a\":1}", "x\ny"), got)
    }
}
