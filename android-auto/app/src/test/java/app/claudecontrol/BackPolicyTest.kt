package app.claudecontrol

import org.junit.Assert.assertEquals
import org.junit.Test
import app.claudecontrol.phone.BackPolicy
import app.claudecontrol.phone.BackPolicy.Action

/** The Back gesture: close what is on top, then go to the previous page, and only at the root ask twice before leaving. */
class BackPolicyTest {
    @Test fun withSomethingToGoBackToItAlwaysGoesBack() {
        assertEquals(Action.GO_BACK, BackPolicy.decide(true, 0, 10_000))
        assertEquals(Action.GO_BACK, BackPolicy.decide(true, 9_500, 10_000)) // even right after a hint
    }

    @Test fun atTheRootTheFirstBackOnlyWarns() {
        assertEquals(Action.WARN, BackPolicy.decide(false, 0, 10_000))
    }

    @Test fun aSecondBackInsideTheWindowExits() {
        assertEquals(Action.EXIT, BackPolicy.decide(false, 10_000, 10_500))
        assertEquals(Action.EXIT, BackPolicy.decide(false, 10_000, 10_000 + BackPolicy.EXIT_WINDOW_MS))
    }

    @Test fun aBackAfterTheWindowWarnsAgain() {
        assertEquals(Action.WARN, BackPolicy.decide(false, 10_000, 10_000 + BackPolicy.EXIT_WINDOW_MS + 1))
    }

    @Test fun aClockThatWentBackwardsNeverExits() {
        assertEquals(Action.WARN, BackPolicy.decide(false, 10_000, 9_000))
    }
}
