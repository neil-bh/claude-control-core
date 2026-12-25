package app.claudecontrol

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import app.claudecontrol.usage.NeedsAlerts
import app.claudecontrol.usage.UsageReading

/** 1.1.0: "needs you" alerts from the usage refresh, once per wait, as the board's push Watcher gives them. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34])
class NeedsAlertsTest {
    private fun reading(vararg needs: String) = UsageReading.parse(
        """{"ok":true,"now":1700000000,"sessions":{"needs":${needs.size}},"needs":[""" +
            needs.joinToString(",") { it } + "]}")
    private fun w(id: String, since: Long, project: String = "alpha", what: String = "Allow Bash?") =
        """{"project":"$project","who":null,"what":"$what","id":"$id","since":$since}"""

    @Test fun theFirstLookOnlyRemembers() {
        val c = NeedsAlerts.check(reading(w("s1", 100)), null)
        assertTrue(c.new.isEmpty() && c.gone.isEmpty())
        assertEquals(setOf("s1@100"), c.seen)
    }

    @Test fun aNewWaitIsAlertedOnceAndAnAnsweredOneIsTakenBack() {
        val c1 = NeedsAlerts.check(reading(w("s1", 100), w("s2", 200, "beta", "")), setOf("s1@100"))
        assertEquals(listOf("beta"), c1.new.map { it.project })
        assertEquals("beta needs you", NeedsAlerts.title(c1.new[0]))
        assertEquals("Claude is waiting for your answer", NeedsAlerts.body(c1.new[0]))
        val c2 = NeedsAlerts.check(reading(w("s2", 200, "beta", "")), c1.seen)
        assertTrue(c2.new.isEmpty())
        assertEquals(setOf("s1@100"), c2.gone)
        // the same session waiting again later is a new wait
        val c3 = NeedsAlerts.check(reading(w("s2", 900, "beta", "")), c2.seen)
        assertEquals(listOf("s2@900"), c3.new.map { it.key })
    }

    @Test fun anOlderBoardWithoutIdsStillTellsWaitsApart() {
        val r = reading("""{"project":"alpha","who":"w","what":"Allow?"}""")
        assertEquals("alpha|w|Allow?", r.waiting.single().key)
    }

    @Test fun theTapOpensThatProjectOnTheBoard() {
        val r = reading(w("s1", 1, "my project"))
        assertEquals("?p=my%20project", NeedsAlerts.fragment(r.waiting.single()))
    }
}
