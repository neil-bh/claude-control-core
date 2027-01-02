package app.claudecontrol

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import app.claudecontrol.phone.BackPolicy
import app.claudecontrol.phone.BackPolicy.Action
import app.claudecontrol.phone.BackPolicy.Decision

/** The Back gesture: close what is on top, then go to the page before, and only at the Overview ask twice before leaving. */
class BackPolicyTest {
    private val home = "https://my-server.example.ts.net/"
    private val files = home + "files/"
    private val secrets = home + "secrets/"
    private val project = "$home?p=my-app"

    private fun back(urls: List<String>, index: Int = urls.lastIndex, documentAt: Int = index, covered: Boolean = false, warned: Long = 0, now: Long = 10_000) =
        BackPolicy.decide(urls, index, documentAt, home, covered, warned, now)

    @Test fun somethingOpenOverThePageClosesFirst() {
        assertEquals(Decision(Action.GO_BACK, -1), back(listOf(home, home), documentAt = 0))
        assertEquals(Decision(Action.GO_BACK, -1), back(listOf(home, home), documentAt = 0, warned = 9_500)) // even right after a hint
        assertEquals(Decision(Action.GO_BACK, -1), back(listOf(home, files, files, files), documentAt = 1))
    }

    @Test fun aPageGoesBackToTheOneBeforeIt() {
        assertEquals(Decision(Action.GO_BACK, -1), back(listOf(home, files)))
        assertEquals(Decision(Action.GO_BACK, -1), back(listOf(home, project, files)))
    }

    @Test fun theOverviewIsTheLastStopHoweverItWasReached() {
        assertEquals(Decision(Action.WARN), back(listOf(home, files, home)))
        assertEquals(Decision(Action.WARN), back(listOf(home, files, home, secrets, "$home?sky=lanes#usage")))
        assertEquals(Decision(Action.EXIT), back(listOf(home, files, home), warned = 9_000))
    }

    @Test fun goingRoundInCirclesIsNotReplayed() {
        assertEquals(Decision(Action.GO_BACK, -3), back(listOf(home, files, secrets, files)))
        assertEquals(Decision(Action.GO_BACK, -1), back(listOf(home, files, home, files)))
    }

    @Test fun theOverviewIsNotSkippedForAnEarlierVisit() {
        assertEquals(Decision(Action.GO_BACK, -1), back(listOf(files, home, files))) // started from a shared link
        assertEquals(Decision(Action.GO_BACK, -3), back(listOf(files, home, files, secrets, files)))
    }

    @Test fun aFullHistoryStillClosesWhatIsOpen() {
        val full = List(BackPolicy.MAX_ENTRIES) { if (it % 2 == 0) files else secrets }
        assertEquals(Decision(Action.GO_BACK, -1), back(full)) // loaded at the limit: an overlay's entry leaves the index where it was
        assertEquals(Decision(Action.GO_BACK, -1), back(full.dropLast(1) + home))
    }

    @Test fun entriesLeftByAMenuThatIsGoneAreSkipped() {
        // the menu was open when Files was tapped: the Overview's own entry and the menu's are both behind it
        assertEquals(Decision(Action.GO_BACK, -1), back(listOf(home, home, files)))
        assertEquals(Decision(Action.WARN), back(listOf(home, home, files), index = 1)) // reached by that Back: nothing is open there
        assertEquals(Decision(Action.GO_BACK, -2), back(listOf(home, files, "$files#x"))) // reloaded with a sheet open
    }

    @Test fun aPageOpenedFromALinkLeavesTheApp() {
        assertEquals(Decision(Action.WARN), back(listOf(files)))
    }

    @Test fun aNativeScreenOverThePageIsLeftNotWalkedUnder() {
        assertEquals(Decision(Action.WARN), back(listOf(home, files), covered = true))
        assertEquals(Decision(Action.EXIT), back(listOf(home, files), covered = true, warned = 9_000))
    }

    @Test fun noHistoryAtAllOffersToLeave() {
        assertEquals(Decision(Action.WARN), back(emptyList(), index = -1, documentAt = 0))
    }

    @Test fun theSecondBackCountsOnlyWhileTheHintShows() {
        assertEquals(Action.EXIT, back(listOf(home), warned = 10_000, now = 10_000 + BackPolicy.EXIT_WINDOW_MS).action)
        assertEquals(Action.WARN, back(listOf(home), warned = 10_000, now = 10_001 + BackPolicy.EXIT_WINDOW_MS).action)
        assertEquals(Action.WARN, back(listOf(home), warned = 10_000, now = 9_000).action) // a clock that went backwards
    }

    @Test fun homeIsTheBoardsAddressInAnyViewButNotOneProject() {
        assertTrue(BackPolicy.isHome("$home?sky=lanes", home))
        assertTrue(BackPolicy.isHome("https://my-server.example.ts.net", home))
        assertFalse(BackPolicy.isHome(project, home))
        assertFalse(BackPolicy.isHome(files, home))
        assertFalse(BackPolicy.isHome("https://my-server.example.ts.net:8443/", home))
        assertFalse(BackPolicy.isHome("about:blank", home))
    }
}
