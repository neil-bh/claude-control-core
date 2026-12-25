package app.claudecontrol

import android.os.Looper
import androidx.car.app.OnDoneCallback
import androidx.car.app.Screen
import androidx.car.app.ScreenManager
import androidx.car.app.model.Action
import androidx.car.app.model.ListTemplate
import androidx.car.app.model.MessageTemplate
import androidx.car.app.model.OnClickDelegate
import androidx.car.app.model.PaneTemplate
import androidx.car.app.model.Row
import androidx.car.app.testing.ScreenController
import androidx.car.app.testing.TestScreenManager
import androidx.lifecycle.Lifecycle
import androidx.test.core.app.ApplicationProvider
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config
import app.claudecontrol.car.AskResult
import app.claudecontrol.car.CarLines
import app.claudecontrol.car.SessionScreen
import app.claudecontrol.car.SessionsScreen
import app.claudecontrol.car.TalkScreen
import app.claudecontrol.car.entryScreen
import app.claudecontrol.update.Installer
import app.claudecontrol.usage.UsageReading

/** Fixes from the independent review of the app (car stack, alert links, installs, double Send, spoken prompts). */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34])
class CarFixesTest {
    private val car = testCarContext(8)
    private val h = Harness()
    private val screens get() = car.getCarService(TestScreenManager::class.java)
    private fun idle() = shadowOf(Looper.getMainLooper()).idle()
    private fun click(d: OnClickDelegate?) { d!!.sendClick(object : OnDoneCallback {}); idle() }
    private fun start(s: Screen): Screen { ScreenController(s).moveToState(Lifecycle.State.RESUMED); idle(); return s }
    private fun depth() = screens.screenStack.size

    @org.junit.Before fun spansOff() { SessionsScreen.colourSpans = false }
    @org.junit.After fun spansOn() { SessionsScreen.colourSpans = true }

    // ---- 1: the alert link needs the tmux name, not the session id
    private fun reading(need: String) = UsageReading.parse("""{"ok":true,"now":1,"sessions":{"needs":1},"needs":[$need]}""")

    @Test fun theBoardsTmuxFieldIsParsedAndTheKeyIsUnchanged() {
        val w = reading("""{"project":"p","who":null,"what":"x","id":"p/abc","since":5,"tmux":"my-game--visual"}""").waiting.single()
        assertEquals("my-game--visual", w.tmux)
        assertEquals("p/abc@5", w.key)
        assertNull(reading("""{"project":"p","what":"x","id":"p/abc","since":5}""").waiting.single().tmux)
    }

    @Test fun onlyAValidTmuxNameGetsACarLink() {
        assertEquals("my-app", CarLines.validTmux("my-app"))
        assertNull(CarLines.validTmux(null))
        assertNull(CarLines.validTmux("p/abc")) // a session id, as the old code sent
        assertNull(CarLines.validTmux(""))
    }

    // ---- 2: Back from a notification-opened session goes to the list
    @Test fun aDeepLinkPushesTheListAndReturnsTheSession() {
        val sm = car.getCarService(ScreenManager::class.java)
        val top = entryScreen(car, h.deps, "my-app", sm)
        assertTrue(top is SessionScreen)
        assertTrue(screens.screensPushed.single() is SessionsScreen)
        assertTrue(entryScreen(car, h.deps, null, sm) is SessionsScreen)
    }

    // ---- 3: the session pins the package only when asked to
    @Test fun otherAppsInstallWithoutPinningOurPackage() {
        val own = Installer.params("app.claudecontrol")
        val other = Installer.params(null)
        val f = android.content.pm.PackageInstaller.SessionParams::class.java.getField("appPackageName")
        assertEquals("app.claudecontrol", f.get(own))
        assertNull(f.get(other))
    }

    // ---- 4: a double tap on Send posts the token once
    private val card = AskResult.Confirm("Send to homelab", "Confirm.", "homelab", "the owner asks (via Claude Control): hi", false, "tok1")

    private fun asking(): TalkScreen {
        h.prefs.autoSend = true
        try { return start(TalkScreen(car, h.deps, null, "Claude Control")) as TalkScreen } finally { h.prefs.autoSend = false }
    }

    @Test fun doubleTappingSendConfirmsOnce() {
        h.ask.answer = card
        val s = asking()
        val send = (s.onGetTemplate() as PaneTemplate).pane.actions[0].onClickDelegate
        send!!.sendClick(object : OnDoneCallback {})
        send.sendClick(object : OnDoneCallback {}) // before the first answer lands
        idle()
        assertEquals(listOf("tok1"), h.ask.confirmed)
    }

    // ---- 5: Ask never goes deeper than list -> one Ask screen
    private fun inAsk(): TalkScreen { screens.push(SessionsScreen(car, h.deps)); return asking() }

    @Test fun askAnswerThenAskAgainStaysTwoDeep() {
        h.ask.answer = AskResult.Answer("Fine.", "Fine.")
        val s = inAsk()
        assertEquals(2, depth())
        click((s.onGetTemplate() as MessageTemplate).actions[0].onClickDelegate) // Ask again
        assertEquals(2, depth())
        assertEquals(2, screens.screensPushed.size)
    }

    @Test fun askClarifyThenPickStaysTwoDeep() {
        h.ask.answer = AskResult.Clarify("Which?", "Which?", listOf(AskResult.Option("a", "a"), AskResult.Option("b", "b")))
        val s = inAsk()
        assertEquals(2, depth())
        h.ask.answer = AskResult.Answer("ok", "ok")
        click(((s.onGetTemplate() as ListTemplate).singleList!!.items[0] as Row).onClickDelegate)
        assertEquals(2, depth())
        assertEquals(2, screens.screensPushed.size)
    }

    @Test fun askConfirmThenSendNeverGoesDeeper() {
        h.ask.answer = card
        val s = inAsk()
        assertEquals(2, depth())
        click((s.onGetTemplate() as PaneTemplate).pane.actions[0].onClickDelegate)
        assertTrue(depth() <= 2)
        assertEquals(2, screens.screensPushed.size)
    }

    // ---- 6: the car speaks its own confirm prompt
    @Test fun theCarSpeaksItsOwnConfirmPrompt() {
        h.ask.answer = card
        asking()
        assertEquals(listOf("Send to homelab? Use the Send button."), h.reader.said)
        h.reader.said.clear()
        h.ask.answer = card.copy(strong = true)
        asking()
        assertEquals(listOf("Do this on your phone."), h.reader.said)
    }
}
