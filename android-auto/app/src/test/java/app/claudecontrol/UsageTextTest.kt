package app.claudecontrol

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Test
import app.claudecontrol.usage.Band
import app.claudecontrol.usage.NeedsAlerts
import app.claudecontrol.usage.UsageAlerts
import app.claudecontrol.usage.UsageReading
import app.claudecontrol.usage.UsageText
import app.claudecontrol.usage.UsageWindow

/** The usage answer read and worded: pure, no Android. Times are the server's (Europe/London). */
class UsageTextTest {
    private val body = javaClass.getResource("/usage-demo.json")!!.readText()
    private val u = UsageReading.parse(body)
    private val now = 1794945600.0 // 17 Nov 2026 20:00 GMT

    @Test fun needsCarryTheRealCommand() {
        val u = UsageReading.parse("""{"ok":true,"needs":[{"project":"p","what":"Allow Bash?","id":"a","since":1,"tmux":"p","command":"git status"},{"project":"q","what":"x","tmux":"q","command":null}]}""")
        assertEquals("git status", u.waiting[0].command)
        assertEquals(null, u.waiting[1].command)
        assertEquals("git status", NeedsAlerts.carBody(u.waiting[0]))
        assertEquals("x", NeedsAlerts.carBody(u.waiting[1]))
        assertTrue(NeedsAlerts.carBody(u.waiting[0].copy(command = "z".repeat(150))).length <= 50)
    }

    @Test fun parsesTheBoardsLightShape() {
        assertEquals(59.0, u.fh!!.pct, 0.0)
        assertEquals(1794950820.0, u.fh!!.reset!!, 0.0)
        assertEquals(1794948900.0, u.fh!!.eta!!, 0.0)
        assertNull(u.sd!!.eta)
        assertEquals(68.6, u.sd!!.atReset!!, 0.001)
        assertEquals(2, u.needs)
        assertEquals(3, u.working)
        assertEquals("Sam", u.waiting[0].who)
        assertEquals(212000L, u.busiest!!.ctx)
        assertFalse(u.stale)
    }

    @Test fun titleAndLineAsSpecified() {
        assertEquals("5h 59% · wk 43%", UsageText.title(u))
        assertEquals("resets 21:27 · 2 waiting · limit ≈ 20:55 at this rate", UsageText.line(u))
    }

    @Test fun timesAreLondonTimeAcrossSummerTime() {
        assertEquals("20:00", UsageText.at(now)) // GMT in November
        assertEquals("13:00", UsageText.at(1782907200.0)) // 12:00 UTC on 1 July is 13:00 BST
        assertEquals("Fri 09:00", UsageText.at(1795165200.0, far = true))
    }

    @Test fun durationsAndTokens() {
        assertEquals("0m", UsageText.dur(-5.0))
        assertEquals("59m", UsageText.dur(3599.0))
        assertEquals("1h 27m", UsageText.dur(87 * 60.0))
        assertEquals("2d 13h", UsageText.dur(2 * 86400 + 13 * 3600 + 59.0))
        assertEquals("212k", UsageText.tokens(212000))
        assertEquals("1.2M", UsageText.tokens(1_200_000))
        assertEquals("950", UsageText.tokens(950))
    }

    @Test fun detailLines() {
        assertEquals("5-hour 59% · resets 21:27 (in 1h 27m)", UsageText.windowLine(u.fh, "5-hour", false, now))
        assertEquals("44.7%/h · limit at 20:55 (in 55m)", UsageText.paceLine(u.fh, false, now))
        assertEquals("10.1%/day · about 69% at reset", UsageText.paceLine(u.sd, true, now))
        assertEquals("2 waiting: my-app (Sam), my-game--visual", UsageText.waitingLine(u))
        assertEquals("Fullest context: project-improver 212k of 300k", UsageText.busiestLine(u))
        val d = UsageText.detail(u, now)
        assertTrue(d, d.contains("Weekly 43% · resets Fri 09:00 (in 2d 13h)"))
    }

    @Test fun missingPartsAreSaidNotInvented() {
        val bare = UsageReading.parse("""{"ok":true,"fh":null,"sd":{"pct":10.4,"reset":null},"sessions":{"needs":0}}""")
        assertNull(bare.fh)
        assertEquals("5h – · wk 10%", UsageText.title(bare))
        assertEquals("no reading yet", UsageText.line(bare))
        assertEquals("Nobody is waiting on you", UsageText.waitingLine(bare))
        assertNull(UsageText.busiestLine(bare))
        assertNull(UsageText.paceLine(bare.sd, true, now))
        val stale = UsageReading.parse(body.replace("\"stale\": false", "\"stale\": true"))
        assertTrue(UsageText.line(stale).endsWith("· old reading"))
    }

    @Test fun refusesWhatIsNotAUsageAnswer() {
        for (bad in listOf("<html>tailscale login</html>", """{"ok":false,"error":"owner only"}""", "")) {
            try {
                UsageReading.parse(bad)
                fail("took: $bad")
            } catch (e: Exception) {
                // expected
            }
        }
    }

    @Test fun bandsAtTheBoardsThresholds() {
        assertEquals(Band.ACCENT, Band.of(69.9))
        assertEquals(Band.WARN, Band.of(70.0))
        assertEquals(Band.WARN, Band.of(89.9))
        assertEquals(Band.NEED, Band.of(90.0))
        assertEquals(Band.IDLE, Band.of(null))
        assertEquals(Band.IDLE, Band.of(95.0, greyed = true))
    }

    private fun at(fh: Double, sd: Double = 10.0, reset: Double = 1794950820.0, stale: Boolean = false) = u.copy(
        fh = UsageWindow(fh, reset, 10.0, null, null), sd = UsageWindow(sd, 1795165200.0, 1.0, null, null), stale = stale)

    @Test fun alertsOncePerWindowAtSeventyThenNinety() {
        var seen = emptySet<String>()
        fun check(r: UsageReading): List<UsageAlerts.Alert> = UsageAlerts.check(r, seen, now).also { seen = it.second }.first
        assertTrue(check(at(65.0)).isEmpty())
        val a = check(at(72.0))
        assertEquals(listOf(70), a.map { it.level })
        assertEquals("5-hour limit at 72%", a[0].title)
        assertTrue(a[0].body(now).startsWith("Resets 21:27 (in 1h 27m)."))
        assertTrue("same window, same level: once", check(at(75.0)).isEmpty())
        assertEquals(listOf(90), check(at(91.0)).map { it.level })
        assertTrue(check(at(99.0)).isEmpty())
        // the next window (a new reset time) alerts again
        assertEquals(listOf(70), check(at(71.0, reset = 1794950820.0 + 5 * 3600)).map { it.level })
    }

    @Test fun aJumpPastBothIsOneAlertAndTheWeeklyIsSeparate() {
        val (a, seen) = UsageAlerts.check(at(93.0, sd = 71.0), emptySet(), now)
        assertEquals(listOf("5-hour" to 90, "Weekly" to 70), a.map { it.name to it.level })
        assertTrue(a[1].body(now).contains("Fri 09:00"))
        assertTrue("70 was covered by the 90 alert", UsageAlerts.check(at(93.0, sd = 71.0), seen, now).first.isEmpty())
    }

    @Test fun noAlertsOnAStaleReadingAndOldWindowsAreForgotten() {
        assertTrue(UsageAlerts.check(at(95.0, stale = true), emptySet(), now).first.isEmpty())
        val old = "fh|70|${Math.round((now - 9 * 86400) / 600)}"
        val keep = "fh|70|${Math.round(1794950820.0 / 600)}"
        val (_, seen) = UsageAlerts.check(at(10.0), setOf(old, keep, "junk"), now)
        assertEquals(setOf(keep), seen)
    }
}
