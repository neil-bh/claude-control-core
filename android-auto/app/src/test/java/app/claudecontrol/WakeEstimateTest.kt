package app.claudecontrol

import app.claudecontrol.wake.WakeEstimate
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class WakeEstimateTest {
    private val e = WakeEstimate(sleep = 20, off = 100, offAfter = 3600)

    @Test fun aMeasuredWakeBeatsTheSettingAndTheDefault() {
        assertEquals(WakeEstimate(22, 90, 3600), WakeEstimate.of(22, 0, 40, 90, 3600))
        assertEquals(WakeEstimate(WakeEstimate.SLEEP, WakeEstimate.OFF, WakeEstimate.OFF_AFTER), WakeEstimate.of(0, 9999, -1, 0, 0))
        assertEquals("off is never shorter than sleep", 180, WakeEstimate.of(180, 0, 0, 0, 0).off)
    }

    @Test fun aLongSilenceMeansProbablyOff() {
        assertFalse(e.probablyOff(0, 1_800_000_000))
        assertFalse(e.probablyOff(1_800_000_000, 1_800_003_599))
        assertTrue(e.probablyOff(1_800_000_000, 1_800_003_600))
        assertFalse("clock went back", e.probablyOff(1_800_000_000, 1_700_000_000))
    }

    @Test fun theCountdownMovesToTheLongerTimeThenRunsOver() {
        assertEquals("0:15", e.at(false, 5).clock)
        e.at(false, 20).let { assertTrue(it.off); assertEquals("1:20", it.clock) }
        e.at(true, 200).let { assertTrue(it.overdue); assertNull(it.clock); assertTrue(it.part < 1f) }
        assertEquals(200, e.giveUp)
        assertFalse(e.wasOff(false, 59)); assertTrue(e.wasOff(false, 60)) // (sleep + off) / 2
        assertFalse(e.wasOff(true, 30)); assertTrue(e.wasOff(true, 31)) // 1.5 x sleep
    }

    @Test fun theServersTimesAreOptional() {
        assertEquals(Triple(30, 0, 0), WakeEstimate.told("""{"ok":true,"wake_seconds":30}"""))
        assertEquals(Triple(0, 0, 0), WakeEstimate.told("not json"))
    }

    @Test fun eachMomentHasItsOwnWordsAndTimesAreRounded() {
        fun m(off: Boolean, t: Int) = e.moment(off, e.at(off, t))
        assertEquals(listOf(WakeEstimate.Moment.ASLEEP, WakeEstimate.Moment.LONGER, WakeEstimate.Moment.OVERDUE), listOf(5, 20, 100).map { m(false, it) })
        assertEquals(listOf(WakeEstimate.Moment.OFF, WakeEstimate.Moment.OFF, WakeEstimate.Moment.OVERDUE), listOf(5, 20, 120).map { m(true, it) })
        assertEquals("+0:20", e.at(true, 120).overClock); assertNull(e.at(true, 5).overClock)
        assertEquals(listOf("about 5 seconds", "about 30 seconds", "about a minute", "about 1½ minutes", "about 2 minutes"), listOf(1, 29, 60, 80, 120).map { WakeEstimate.about(it) })
    }

    @Test fun quickStartsFromOffCorrectTheTimeForOffAndLeaveSleepAlone() {
        var sleep = 0; var off = 0
        repeat(5) {
            val now = WakeEstimate.of(sleep, off, 0, 0, 0)
            if (now.wasOff(true, 70)) off = 70 else sleep = 70
        }
        assertEquals(WakeEstimate(WakeEstimate.SLEEP, 70, WakeEstimate.OFF_AFTER), WakeEstimate.of(sleep, off, 0, 0, 0))
        assertEquals("not learned as a sleep", 0, sleep)
    }
}
