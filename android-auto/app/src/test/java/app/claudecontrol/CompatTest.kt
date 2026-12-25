package app.claudecontrol

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import app.claudecontrol.Compat.Verdict

/** Does the app fit its board: each answer must be reachable, and the unhappy ones must not read as fine. */
class CompatTest {
    private fun info(api: Int = 1, min: String = "0.2.0", available: Boolean = true, latest: String? = "0.2.0", code: Int? = 2) =
        CompanionInfo(api, "0.29.0", min, available, latest, code, "ab".repeat(32))

    @Test fun sameBuildIsUpToDate() {
        val f = Compat.judge(info(), "0.2.0", 2)
        assertEquals(Verdict.UP_TO_DATE, f.verdict)
        assertFalse(f.offerUpdate)
    }

    @Test fun aNewerBuildOnTheBoardIsAnUpdate() {
        val f = Compat.judge(info(latest = "0.3.0", code = 3), "0.2.0", 2)
        assertEquals(Verdict.UPDATE_AVAILABLE, f.verdict)
        assertTrue(f.offerUpdate)
        assertTrue(f.words.contains("0.3.0") && f.words.contains("0.2.0"))
    }

    @Test fun anOlderBuildOnTheBoardIsNotAnUpdate() {
        assertEquals(Verdict.UP_TO_DATE, Compat.judge(info(latest = "0.2.0", code = 2), "0.3.0", 3).verdict)
    }

    @Test fun withoutACodeTheVersionNamesDecide() {
        assertEquals(Verdict.UPDATE_AVAILABLE, Compat.judge(info(latest = "0.10.0", code = null), "0.9.0", 9).verdict)
        assertEquals(Verdict.UP_TO_DATE, Compat.judge(info(latest = "0.9.0", code = null), "0.10.0", 10).verdict)
    }

    @Test fun anAppOlderThanTheBoardNeedsSaysSo() {
        val f = Compat.judge(info(min = "0.3.0", latest = "0.3.0", code = 3), "0.2.0", 2)
        assertEquals(Verdict.APP_TOO_OLD, f.verdict)
        assertTrue(f.offerUpdate)
        assertTrue(f.words.contains("too old"))
    }

    @Test fun aBoardWithoutTheRouteIsTooOld() {
        val f = Compat.judge(null, "0.2.0", 2)
        assertEquals(Verdict.BOARD_TOO_OLD, f.verdict)
        assertFalse(f.offerUpdate)
        assertTrue(f.words.contains("Claude Control is too old"))
    }

    @Test fun aBoardSpeakingAnOlderCompanionVersionIsTooOld() {
        assertEquals(Verdict.BOARD_TOO_OLD, Compat.judge(info(api = 0), "0.2.0", 2).verdict)
    }

    @Test fun nothingPublishedIsNotCalledUpToDate() {
        val f = Compat.judge(info(available = false, latest = null, code = null), "0.2.0", 2)
        assertEquals(Verdict.NOTHING_PUBLISHED, f.verdict)
        assertTrue(f.words.contains("cannot say"))
        assertFalse(f.words.contains("Up to date"))
        // a damaged build is not described as "nothing published": the board's own reason is shown
        val bad = Compat.judge(info(available = false, latest = null, code = null).copy(problem = "The published build's file does not match its recorded checksum."), "0.2.0", 2)
        assertEquals(Verdict.NOTHING_PUBLISHED, bad.verdict)
        assertTrue(bad.words.contains("does not match its recorded checksum") && !bad.words.contains("no build published"))
    }

    @Test fun tooOldIsCheckedBeforeNothingPublished() {
        assertEquals(Verdict.APP_TOO_OLD, Compat.judge(info(min = "9.0.0", available = false, latest = null, code = null), "0.2.0", 2).verdict)
    }

    @Test fun versionsCompareAsNumbers() {
        assertTrue(Compat.newer("0.10.0", "0.9.9"))
        assertFalse(Compat.newer("0.9.9", "0.10.0"))
        assertFalse(Compat.newer("1.0", "1.0.0"))
        assertFalse(Compat.newer("0.2.0", "0.2.0-debug"))
        assertTrue(Compat.newer("0.2.1", "0.2.0-debug"))
        assertFalse(Compat.newer("junk", "0.0.1"))
        assertTrue(Compat.newer("0.0.1", ""))
    }
}
