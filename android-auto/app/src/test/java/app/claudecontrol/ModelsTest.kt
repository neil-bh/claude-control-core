package app.claudecontrol

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import app.claudecontrol.api.BoardSnapshot
import app.claudecontrol.api.SessionState

/** Parsing the board's real /api/state shape (captured from a throwaway board's ?demo=1 page). */
class ModelsTest {
    private val snap = BoardSnapshot.parse(javaClass.getResource("/state-demo.json")!!.readText())

    @Test fun parsesEverySession() {
        assertEquals(7, snap.sessions.size)
        assertEquals(2, snap.needs)
        val ha = snap.find("home-assistant")!!
        assertEquals(SessionState.NEEDS_INPUT, ha.state)
        assertEquals("Home Assistant", ha.title)
        assertTrue(ha.isPermission)
        assertTrue(ha.sayText.isNotBlank())
    }

    @Test fun carListPutsNeedsInputFirstAndDropsEnded() {
        val car = snap.forCar()
        assertEquals(listOf(SessionState.NEEDS_INPUT, SessionState.NEEDS_INPUT), car.take(2).map { it.state })
        assertFalse(car.any { it.state == SessionState.ENDED })
        assertEquals(car.map { it.state.order }.sorted(), car.map { it.state.order })
        assertEquals(6, car.size)
    }

    @Test fun aQuestionIsNotAPermission() {
        val q = snap.find("my-game--visual")!!
        assertEquals(SessionState.NEEDS_INPUT, q.state)
        assertFalse(q.isPermission)
    }

    @Test fun staleWaitTextDoesNotMakeAnIdleSessionAPermission() {
        val idle = snap.sessions.first { it.state == SessionState.IDLE && it.waitWhat.isNotBlank() }
        assertFalse(idle.isPermission)
    }

    @Test fun nullsAndOddValuesDoNotCrash() {
        val s = BoardSnapshot.parse("""{"sessions":[{"tmux":"a:1.%2","state":"weird","say":null,"doing":null,"name":null,"since":null}],"kpi":{}}""")
        val a = s.sessions.single()
        assertEquals("a", a.tmux)
        assertEquals(SessionState.IDLE, a.state)
        assertEquals("a", a.title)
        assertEquals("", a.sayText)
        assertEquals(0, BoardSnapshot.parse("{}").sessions.size)
    }

    @Test fun urlsAreNormalised() {
        assertEquals("https://my-server.example.ts.net/", Prefs.normaliseUrl(" my-server.example.ts.net "))
        assertEquals("http://127.0.0.1:8080/", Prefs.normaliseUrl("http://127.0.0.1:8080///"))
        assertEquals(Prefs.DEFAULT_URL, Prefs.normaliseUrl(""))
        assertEquals(0.7f, Prefs.clampSpeed(0.1f))
        assertEquals(1.6f, Prefs.clampSpeed(9f))
        assertEquals(1.2f, Prefs.clampSpeed(1.23f))
    }
}
