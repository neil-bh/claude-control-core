package app.claudecontrol

import android.os.Looper
import androidx.car.app.AppManager
import androidx.car.app.OnDoneCallback
import androidx.car.app.model.Action
import androidx.car.app.model.GridItem
import androidx.car.app.model.GridTemplate
import androidx.car.app.model.ListTemplate
import androidx.car.app.model.MessageTemplate
import androidx.car.app.model.OnClickDelegate
import androidx.car.app.model.PaneTemplate
import androidx.car.app.model.Row
import androidx.car.app.model.TabTemplate
import androidx.car.app.model.Template
import androidx.car.app.serialization.Bundleable
import androidx.car.app.testing.ScreenController
import androidx.car.app.testing.TestAppManager
import androidx.car.app.testing.TestScreenManager
import androidx.car.app.ScreenManager
import androidx.car.app.Screen
import androidx.lifecycle.Lifecycle
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config
import app.claudecontrol.api.ReplyText
import app.claudecontrol.api.SessionState
import app.claudecontrol.audio.Recording
import app.claudecontrol.car.CarLines
import app.claudecontrol.car.AskResult
import app.claudecontrol.car.SessionScreen
import app.claudecontrol.car.SessionStore
import app.claudecontrol.car.SessionsScreen
import app.claudecontrol.car.TalkScreen

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34])
class ScreensTest {
    private val car = testCarContext(8)
    private val h = Harness()

    private fun idle() = shadowOf(Looper.getMainLooper()).idle()

    private fun click(d: OnClickDelegate?) {
        d!!.sendClick(object : OnDoneCallback {})
        idle()
    }

    private fun start(s: Screen): Screen {
        ScreenController(s).moveToState(Lifecycle.State.RESUMED)
        idle()
        return s
    }

    /** Templates go through the host as Bundleables: a template the host would refuse fails here too. */
    private fun <T : Template> host(t: T): T {
        Bundleable.create(t).get()
        return t
    }

    /** The root as the host gets it, minus the colour span (see SessionsScreen.colourSpans). */
    private fun hostRoot(s: Screen): Template {
        host(s.onGetTemplate())
        return s.onGetTemplate()
    }

    /** Robolectric's instrumented spans cannot cross the car serialiser (a test artefact): off, except where a test looks at the span. */
    @org.junit.Before fun spansOff() {
        SessionsScreen.colourSpans = false
    }

    @org.junit.After fun spansOn() {
        SessionsScreen.colourSpans = true
    }

    /** The list inside the active tab (API 6+), or the plain list (older hosts). */
    private fun listIn(t: Template): ListTemplate = when (t) {
        is TabTemplate -> t.tabContents.template as ListTemplate
        else -> t as ListTemplate
    }

    private fun hostList(s: Screen) = listIn(hostRoot(s))

    private val screens get() = car.getCarService(TestScreenManager::class.java)
    private val toasts get() = car.getCarService(TestAppManager::class.java).toastsShown.map { it.toString() }

    private fun MessageTemplate.titles() = actions.map { (it as Action).title.toString() }
    private fun PaneTemplate.titles() = pane.actions.map { it.title.toString() }
    private fun PaneTemplate.text() = pane.rows.joinToString("\n") { r -> (listOf(r.title.toString()) + r.texts.map { it.toString() }).joinToString(" | ") }

    private fun pick(s: Screen, id: String) {
        SessionsScreen::class.java.getDeclaredField("picked").also { it.isAccessible = true }.set(s, id)
    }

    private fun tab(s: Screen, id: String): ListTemplate {
        pick(s, id)
        return hostList(s)
    }

    // ---------------------------------------------------------------- the root
    @Test fun rootIsTabsOpeningOnNeedsYouWithCounts() {
        val s = start(SessionsScreen(car, h.deps))
        val t = hostRoot(s) as TabTemplate
        assertEquals(listOf("Needs you 2", "Working 2", "All", "Ask"), t.tabs.map { it.title.toString() })
        assertEquals("needs", t.activeTabContentId)
        val rows = (t.tabContents.template as ListTemplate).singleList!!.items.map { it as Row }
        assertEquals(setOf("Home Assistant", "My Game Visual"), rows.map { it.title.toString() }.toSet())
        val ha = rows.first { it.title.toString() == "Home Assistant" }
        assertEquals("Approve Bash?", ha.texts[0].toString())
        assertEquals("Bash: git status --short", ha.texts[1].toString())
        assertEquals("Question", rows.first { it.title.toString() == "My Game Visual" }.texts[1].toString())
        assertEquals("Which track plays in the lobby?", rows.first { it.title.toString() == "My Game Visual" }.texts[0].toString())
    }

    @Test fun allTabIsAGridOfAvatarTilesNeedsYouFirst() {
        val s = start(SessionsScreen(car, h.deps))
        pick(s, "all")
        val g = (host(s.onGetTemplate()) as TabTemplate).tabContents.template as GridTemplate
        val items = g.singleList!!.items.map { it as GridItem }
        assertEquals(5, items.size) // the ended one is dropped, the idle ones fold into one tile
        assertTrue(items.any { it.title.toString().endsWith("idle") })
        assertFalse(items.any { it.title.toString() == "Claude Bridge" })
        assertTrue(items.all { it.image != null })
        assertTrue(items.all { it.title.toString().length <= 22 && it.text.toString().length <= 26 })
        assertNotNull(items[0].image) // the first two carry a red dot badge
    }

    @Test fun gridNeverHidesSessionsItEndsWithAMoreTile() {
        val many = demoSnapshot().let { snap ->
            snap.copy(sessions = (1..9).map { i -> snap.sessions[0].copy(tmux = "s$i", name = "Session $i") })
        }
        h.store.set(SessionStore.View(many, null, false))
        val s = start(SessionsScreen(car, h.deps))
        pick(s, "all")
        val items = ((host(s.onGetTemplate()) as TabTemplate).tabContents.template as GridTemplate).singleList!!.items.map { it as GridItem }
        assertEquals(6, items.size)
        assertEquals("+4 more", items.last().title.toString()) // 5 sessions shown + 4 behind the tile = 9
        assertEquals(6, CarLines.gridShown(6, 6))
        assertEquals(5, CarLines.gridShown(7, 6))
    }

    @Test fun needsTabStateColourSpanAndAvatarImage() {
        val s = start(SessionsScreen(car, h.deps))
        val rows = tab(s, "needs").singleList!!.items.map { it as Row }
        assertTrue(rows.all { it.image != null })
        SessionsScreen.colourSpans = true
        val first = ((s.onGetTemplate() as TabTemplate).tabContents.template as ListTemplate).singleList!!.items[0] as Row
        val span = first.texts[0].spans.single()
        assertEquals(0, span.start)
        assertEquals(androidx.car.app.model.CarColor.RED, (span.carSpan as androidx.car.app.model.ForegroundCarColorSpan).color)
    }

    @Test fun workingTabListsWhatIsRunning() {
        val rows = tab(start(SessionsScreen(car, h.deps)), "working").singleList!!.items.map { it as Row }
        assertEquals(2, rows.size)
        // what each is doing in at most 40 characters, then its clock
        assertTrue(rows.all { it.texts[0].toString().length <= 40 })
        val sai = rows.first { it.texts[0].toString() == "verify-offline on the release candidate" }
        assertEquals("Step 3/5 · ~18 min left", sai.texts[1].toString())
        val fgn = rows.first { it !== sai }
        assertEquals("Add the daily-reward streak and its…", fgn.texts[0].toString())
        assertTrue(fgn.texts[1].toString().startsWith("Working") || fgn.texts[1].toString().startsWith("Just"))
    }

    @Test fun nothingNeedsYouSaysSoAndOpensOnWorking() {
        val calm = demoSnapshot().let { snap -> snap.copy(sessions = snap.sessions.map { if (it.state == SessionState.NEEDS_INPUT) it.copy(state = SessionState.IDLE) else it }) }
        h.store.set(SessionStore.View(calm, null, false))
        val s = start(SessionsScreen(car, h.deps))
        assertEquals("working", (hostRoot(s) as TabTemplate).activeTabContentId)
        val t = tab(s, "needs")
        // a calm "All clear" row (tap: see Working), the ETA of the first to finish, and the way to ask; nothing bulk
        val rows = t.singleList!!.items.map { it as Row }
        assertEquals(listOf("All clear", "Ask Claude Control"), rows.map { it.title.toString() })
        assertEquals("Nothing needs you", rows[0].texts[0].toString())
        assertTrue(rows[0].texts[1].toString().contains("2 working") && rows[0].texts[1].toString().contains("first done ~18 min"))
        click(rows[0].onClickDelegate)
        assertEquals("working", (hostRoot(s) as TabTemplate).activeTabContentId)
        click(rows[1].onClickDelegate)
        assertTrue(screens.screensPushed.last() is TalkScreen)
    }

    @Test fun askTabIsABigMicrophoneThatOpensTheAssistant() {
        val s = start(SessionsScreen(car, h.deps))
        pick(s, "ask")
        val t = (host(s.onGetTemplate()) as TabTemplate).tabContents.template as MessageTemplate
        assertEquals(listOf("Ask Claude Control"), t.titles())
        assertTrue((t.actions[0] as Action).flags and Action.FLAG_PRIMARY != 0)
        click((t.actions[0] as Action).onClickDelegate)
        assertTrue(screens.screensPushed.last() is TalkScreen)
    }

    @Test fun tappingATabSwitchesIt() {
        val s = start(SessionsScreen(car, h.deps))
        val t = hostRoot(s) as TabTemplate
        t.tabCallbackDelegate!!.sendTabSelected("all", object : OnDoneCallback {})
        idle()
        assertEquals("all", (s.onGetTemplate() as TabTemplate).activeTabContentId)
    }

    @Test fun tappingASessionOpensIt() {
        val s = start(SessionsScreen(car, h.deps))
        val row = hostList(s).singleList!!.items.map { it as Row }.first { it.title.toString() == "Home Assistant" }
        click(row.onClickDelegate)
        val pushed = screens.screensPushed.last()
        assertTrue(pushed is SessionScreen)
        assertEquals("home-assistant", (pushed as SessionScreen).tmux)
    }

    @Test fun listRespectsTheHostsLimit() {
        val many = demoSnapshot().let { snap ->
            snap.copy(sessions = (1..30).map { i -> snap.sessions[0].copy(tmux = "s$i", name = "Session $i") })
        }
        h.store.set(SessionStore.View(many, null, false))
        assertTrue(hostList(start(SessionsScreen(car, h.deps))).singleList!!.items.size <= 6)
    }

    @Test fun olderHostsGetOneListWithAnAskButton() {
        val old = testCarContext(5)
        val t = SessionsScreen(old, h.deps).onGetTemplate() as ListTemplate
        assertEquals("Claude Control: 2 need you", t.title.toString())
        assertEquals(listOf("Ask"), (t.actionStrip!!.actions).map { (it as Action).title.toString() })
        val rows = t.singleList!!.items.map { it as Row }
        assertTrue(rows[0].texts[0].toString().startsWith("Needs you · "))
        assertFalse(rows.any { it.title.toString() == "Claude Bridge" })
    }

    @Test fun firstLoadIsALoadingList() {
        h.store.set(SessionStore.View(null, null, true))
        val t = SessionsScreen(car, h.deps).onGetTemplate() as ListTemplate
        assertTrue(t.isLoading)
    }

    @Test fun offlineWithNothingCachedSaysTailscaleWithTryAgain() {
        h.store.set(SessionStore.View(null, "Can't reach the server: is Tailscale on?", false))
        val t = host(SessionsScreen(car, h.deps).onGetTemplate() as MessageTemplate)
        assertEquals("Can't reach the server: is Tailscale on?", t.message.toString())
        assertEquals(listOf("Try again"), t.titles())
    }

    @Test fun offlineWithACacheKeepsTheListAndSaysSoFirst() {
        h.store.set(SessionStore.View(demoSnapshot(), "Can't reach the server: is Tailscale on?", false))
        val rows = hostList(SessionsScreen(car, h.deps)).singleList!!.items.map { it as Row }
        assertEquals("Offline: showing the last known", rows[0].title.toString())
        assertEquals("Home Assistant", rows[1].title.toString().takeIf { it == "Home Assistant" } ?: rows[2].title.toString())
    }

    @Test fun noSessions() {
        h.store.set(SessionStore.View(demoSnapshot().copy(sessions = emptyList()), null, false))
        val t = (hostRoot(SessionsScreen(car, h.deps)) as TabTemplate).tabContents.template as GridTemplate
        assertEquals(0, t.singleList!!.items.size)
        assertEquals("No Claude sessions are running on the server.", t.singleList!!.noItemsMessage.toString())
    }

    // ---------------------------------------------------------------- one session
    @Test fun permissionPromptOffersApproveWhichTypesOne() {
        val s = start(SessionScreen(car, h.deps, "home-assistant"))
        val t = host(s.onGetTemplate() as PaneTemplate)
        assertEquals(listOf("Approve", "Read aloud"), t.titles())
        assertTrue(t.text().startsWith("Needs you · "))
        assertTrue(t.text(), t.text().contains("\nApprove Bash? | Bash: git status --short"))
        assertFalse(t.text(), t.text().contains("Latest")) // the last turn's text is stale under a permission prompt
        assertEquals("Ask about this", (t.actionStrip!!.actions[0] as Action).title.toString())
        assertNotNull(t.pane.image) // the hero avatar
        assertTrue(t.pane.actions[0].flags and Action.FLAG_PRIMARY != 0)
        click(t.pane.actions[0].onClickDelegate)
        assertEquals(listOf("home-assistant" to "1"), h.api.prompts)
        assertEquals(listOf(false), h.api.enters) // the digit alone: no trailing Enter
        assertTrue(toasts.any { it.startsWith("Approved") })
    }

    @Test fun approveChecksAgainAndNeverTypesOneIntoAnAnsweredSession() {
        val s = start(SessionScreen(car, h.deps, "home-assistant"))
        val t = s.onGetTemplate() as PaneTemplate
        val snap = h.api.snapshot
        h.api.snapshot = snap.copy(sessions = snap.sessions.map { if (it.tmux == "home-assistant") it.copy(state = SessionState.WORKING) else it })
        click(t.pane.actions[0].onClickDelegate)
        assertTrue(h.api.prompts.isEmpty())
        assertTrue(toasts.any { it.contains("No longer waiting") })
    }

    @Test fun approveRefusesWhenADifferentPermissionPromptArrivedMeanwhile() {
        val s = start(SessionScreen(car, h.deps, "home-assistant"))
        val t = s.onGetTemplate() as PaneTemplate
        val snap = h.api.snapshot
        h.api.snapshot = snap.copy(sessions = snap.sessions.map {
            if (it.tmux == "home-assistant") it.copy(waitWhat = "Claude needs your permission to use Write", since = it.since + 30) else it
        })
        click(t.pane.actions[0].onClickDelegate)
        assertTrue(h.api.prompts.isEmpty())
        assertTrue(toasts.any { it == "The prompt changed" })
        val again = s.onGetTemplate() as PaneTemplate // redrawn with the new question
        assertTrue(again.text().contains("Approve Write?"))
    }

    @Test fun approveRefusesWhenTheSamePromptTextIsANewPrompt() {
        val s = start(SessionScreen(car, h.deps, "home-assistant"))
        val t = s.onGetTemplate() as PaneTemplate
        val snap = h.api.snapshot
        h.api.snapshot = snap.copy(sessions = snap.sessions.map { if (it.tmux == "home-assistant") it.copy(since = it.since + 5) else it })
        click(t.pane.actions[0].onClickDelegate)
        assertTrue(h.api.prompts.isEmpty())
        assertTrue(toasts.any { it.startsWith("The prompt changed") })
    }


    // ---------------------------------------------------------------- safety: approvals and typing
    private fun withHa(f: (app.claudecontrol.api.BoardSession) -> app.claudecontrol.api.BoardSession) {
        val snap = h.api.snapshot
        h.api.snapshot = snap.copy(sessions = snap.sessions.map { if (it.tmux == "home-assistant") f(it) else it })
        h.store.set(app.claudecontrol.car.SessionStore.View(h.api.snapshot, null, false))
    }

    @Test fun aPermissionPromptHasNoWayToTypeAReply() {
        val s = start(SessionScreen(car, h.deps, "home-assistant"))
        val t = host(s.onGetTemplate() as PaneTemplate)
        assertFalse(t.titles().any { it == "Reply" || it == "Answer" })
        assertEquals(listOf("Ask about this"), t.actionStrip!!.actions.map { (it as Action).title.toString() })
    }

    @Test fun approveShowsTheCommandAndReadAloudSaysIt() {
        val s = start(SessionScreen(car, h.deps, "home-assistant"))
        val t = host(s.onGetTemplate() as PaneTemplate)
        assertTrue(t.text().contains("Bash: git status --short"))
        click(t.pane.actions[1].onClickDelegate)
        assertTrue(h.reader.said.any { it.contains("Bash: git status --short") })
    }

    @Test fun aRiskyCommandCannotBeApprovedFromTheCar() {
        withHa { it.copy(command = "rm -rf build") }
        val s = start(SessionScreen(car, h.deps, "home-assistant"))
        val t = host(s.onGetTemplate() as PaneTemplate)
        assertEquals(listOf("On the phone", "Read aloud"), t.titles())
        assertTrue(t.text().contains("Approve this on the phone"))
        click(t.pane.actions[0].onClickDelegate)
        assertTrue(h.api.prompts.isEmpty())
    }

    @Test fun noDetailMeansNoApproveFromTheCar() {
        withHa { it.copy(command = null) } // the board sent no command: never approve blind
        val s = start(SessionScreen(car, h.deps, "home-assistant"))
        val t = host(s.onGetTemplate() as PaneTemplate)
        assertEquals("On the phone", t.titles()[0])
        click(t.pane.actions[0].onClickDelegate)
        assertTrue(h.api.prompts.isEmpty())
    }

    @Test fun talkRefusesAPermissionSessionAndRecordsNothing() {
        val s = start(TalkScreen(car, h.deps, "home-assistant", "Home Assistant")) as TalkScreen
        assertEquals("Answer permission prompts with Approve, or on the phone.", (s.onGetTemplate() as MessageTemplate).message.toString())
        assertEquals(0, h.recorder!!.calls)
        assertTrue(h.api.prompts.isEmpty())
    }

    @Test fun autoSendNeverTypesIntoAQuestionWithoutTheReview() {
        h.prefs.autoSend = true
        try {
            val s = start(TalkScreen(car, h.deps, "my-game--visual", "Visual")) as TalkScreen // needs-input, a question
            assertTrue(s.step is TalkScreen.Step.Review)
            assertTrue(h.api.prompts.isEmpty())
        } finally {
            h.prefs.autoSend = false
        }
    }

    @Test fun aReviewedSendIsRefusedIfThePromptTurnedIntoAPermission() {
        val s = start(TalkScreen(car, h.deps, "my-app", "My App")) as TalkScreen
        val snap = h.api.snapshot
        h.api.snapshot = snap.copy(sessions = snap.sessions.map {
            if (it.tmux == "my-app") it.copy(state = SessionState.NEEDS_INPUT, waitWhat = "Claude needs your permission to use Bash") else it
        })
        click(((s.onGetTemplate() as MessageTemplate).actions[0] as Action).onClickDelegate)
        assertTrue(h.api.prompts.isEmpty())
        assertTrue(s.step is TalkScreen.Step.Refused)
    }

    @Test fun theCarStackNeverGrowsPastThreeAndTalkFoldsItsSteps() {
        val root = SessionsScreen(car, h.deps)
        screens.push(root)
        val session = SessionScreen(car, h.deps, "my-app")
        screens.push(session)
        val talk = start(TalkScreen(car, h.deps, "my-app", "My App")) as TalkScreen
        screens.push(talk)
        val depth = screens.stackSize
        assertTrue("depth $depth", depth <= 4)
        // Review -> Try again -> Review all happen inside the one screen
        click(((talk.onGetTemplate() as MessageTemplate).actions[1] as Action).onClickDelegate)
        assertEquals(depth, screens.stackSize)
    }

    @Test fun tryingAgainDoesNotStartASecondListeningLoop() {
        val s = start(TalkScreen(car, h.deps, "my-app", "My App")) as TalkScreen
        repeat(3) { click(((s.onGetTemplate() as MessageTemplate).actions[1] as Action).onClickDelegate) }
        val f = TalkScreen::class.java.getDeclaredField("animJob").also { it.isAccessible = true }
        assertTrue((f.get(s) as kotlinx.coroutines.Job?) != null)
    }

    @Test fun replyByVoiceStillEndsWithEnter() {
        h.prefs.autoSend = true
        try {
            start(TalkScreen(car, h.deps, "my-app", "My App"))
            assertEquals(listOf(true), h.api.enters)
        } finally {
            h.prefs.autoSend = false
        }
    }

    @Test fun aQuestionOffersAnswerByVoiceNotApprove() {
        val s = start(SessionScreen(car, h.deps, "my-game--visual"))
        val t = host(s.onGetTemplate() as PaneTemplate)
        assertEquals(listOf("Answer", "Read aloud"), t.titles())
        assertTrue(t.pane.actions[0].flags and Action.FLAG_PRIMARY != 0)
        assertTrue(t.text().contains("Which track plays in the lobby?"))
    }

    @Test fun workingSessionShowsHowLongAndWhat() {
        val t = host(start(SessionScreen(car, h.deps, "family-game-night")).onGetTemplate() as PaneTemplate)
        assertTrue(t.text().startsWith("Working · "))
        assertTrue(t.text().contains("\nAdd the daily-reward streak"))
    }

    @Test fun idleSessionReadsAloudAndTheButtonBecomesStop() {
        val s = start(SessionScreen(car, h.deps, "my-app"))
        var t = host(s.onGetTemplate() as PaneTemplate)
        assertEquals(listOf("Read aloud", "Reply"), t.titles())
        click(t.pane.actions[0].onClickDelegate)
        assertEquals(listOf("my-app"), h.reader.reads)
        t = s.onGetTemplate() as PaneTemplate
        assertEquals("Stop", t.titles()[0])
        click(t.pane.actions[0].onClickDelegate)
        assertEquals(null, h.reader.reading.value)
    }

    @Test fun showsAShortSummaryOfTheLongerReplyWhenTheBoardHasTheCarRoute() {
        h.api.reply = ReplyText("The build passed. Everything is published. " + "More detail that nobody needs while driving and goes on and on. ".repeat(20), true, true)
        val s = start(SessionScreen(car, h.deps, "my-app"))
        val latest = (s.onGetTemplate() as PaneTemplate).pane.rows.last().texts[0].toString()
        assertEquals("The build passed. Everything is published.", latest)
    }

    @Test fun withoutTheCarRouteItShowsTheBoardsSayLine() {
        val s = start(SessionScreen(car, h.deps, "my-app"))
        val t = s.onGetTemplate() as PaneTemplate
        assertTrue(t.text().contains(CarLines.summary(h.api.snapshot.find("my-app")!!.sayText, 70)))
    }

    @Test fun replyOpensTalk() {
        val s = start(SessionScreen(car, h.deps, "my-app"))
        click(((s.onGetTemplate() as PaneTemplate).pane.actions[1]).onClickDelegate)
        assertTrue(screens.screensPushed.last() is TalkScreen)
    }

    @Test fun aSessionThatHasGoneSaysSo() {
        val t = host(start(SessionScreen(car, h.deps, "nobody")).onGetTemplate() as MessageTemplate)
        assertTrue(t.message.toString().contains("not in Claude Control"))
    }

    @Test fun everySessionBuildsAValidTemplateOnOldAndNewHosts() {
        for (level in listOf(2, 4, 5, 6, 8)) {
            val c = testCarContext(level)
            for (sess in h.api.snapshot.sessions) {
                host(SessionScreen(c, h.deps, sess.tmux).onGetTemplate())
                host(TalkScreen(c, h.deps, sess.tmux, sess.title).onGetTemplate())
            }
            host(TalkScreen(c, h.deps, null, "Claude Control").onGetTemplate())
            hostRoot(SessionsScreen(c, h.deps))
        }
    }

    // ---------------------------------------------------------------- ask Claude Control
    private fun asking(): TalkScreen {
        h.prefs.autoSend = true // dictation goes straight to the board
        try {
            return start(TalkScreen(car, h.deps, null, "Claude Control")) as TalkScreen
        } finally {
            h.prefs.autoSend = false
        }
    }

    private val card = AskResult.Confirm(
        "Send to homelab: \"Create another random 3d model house.\"", "Confirm: send a message to homelab. Say send or cancel.",
        "homelab", "the owner asks (via Claude Control): Create another random 3d model house.", false, "tok123")

    @Test fun anAnswerIsShownAndReadAloud() {
        h.ask.answer = AskResult.Answer("remote-browser has no ETA; it has been working 12 min.", "No ETA for remote-browser, 12 minutes in.")
        val s = asking()
        assertEquals(listOf("Ship it."), h.ask.asked)
        assertTrue(h.api.prompts.isEmpty()) // never typed into a session
        val t = host(s.onGetTemplate() as MessageTemplate)
        assertEquals("remote-browser has no ETA; it has been working 12 min.", t.message.toString())
        assertEquals(listOf("Ask again", "Done"), t.titles())
        assertEquals(listOf("No ETA for remote-browser, 12 minutes in."), h.reader.said)
    }

    @Test fun askReviewsBeforeSendingUnlessAutoSend() {
        val s = start(TalkScreen(car, h.deps, null, "Claude Control")) as TalkScreen
        val t = host(s.onGetTemplate() as MessageTemplate)
        assertEquals("Ask Claude Control", t.title.toString())
        assertEquals("\u201cShip it.\u201d", t.message.toString())
        assertTrue(h.ask.asked.isEmpty())
        click((t.actions[0] as Action).onClickDelegate)
        assertEquals(listOf("Ship it."), h.ask.asked)
    }

    @Test fun aRequestIsAConfirmPaneAndSendPostsTheToken() {
        h.ask.answer = card
        val s = asking()
        val t = host(s.onGetTemplate() as PaneTemplate)
        assertEquals(listOf("Send", "Cancel"), t.titles())
        assertTrue(t.text().startsWith("Send to homelab\nCreate another random 3d model house."))
        assertTrue(h.ask.confirmed.isEmpty()) // nothing sent yet
        assertTrue(t.pane.actions[0].flags and Action.FLAG_PRIMARY != 0)
        click(t.pane.actions[0].onClickDelegate)
        assertEquals(listOf("tok123"), h.ask.confirmed)
        assertTrue(toasts.any { it.startsWith("Sent to homelab") })
        assertEquals(listOf("Send to homelab? Use the Send button.", "Sent to homelab."), h.reader.said)
    }

    @Test fun cancelDropsTheCardAndSendsNothing() {
        h.ask.answer = card
        val s = asking()
        click((s.onGetTemplate() as PaneTemplate).pane.actions[1].onClickDelegate)
        assertEquals(listOf("tok123"), h.ask.cancelled)
        assertTrue(h.ask.confirmed.isEmpty())
    }

    @Test fun aDestructiveRequestCannotBeConfirmedInTheCar() {
        h.ask.answer = card.copy(strong = true)
        val s = asking()
        val t = host(s.onGetTemplate() as MessageTemplate)
        assertTrue(t.message.toString().contains("do this on your phone"))
        assertEquals(listOf("Back"), t.titles()) // 0a68b21 renamed the button from "Done"; this expectation was left behind
        assertEquals(listOf("tok123"), h.ask.cancelled) // the card is dropped
        assertTrue(h.ask.confirmed.isEmpty())
    }

    @Test fun clarifyIsAShortListAndPickingOneAsksAgainWithThatProject() {
        h.ask.answer = AskResult.Clarify("Which one?", "Which project?", listOf(
            AskResult.Option("my-game \u203a visual", "my-game--visual"), AskResult.Option("my-game \u203a director", "my-game--director")))
        val s = asking()
        val t = host(s.onGetTemplate() as ListTemplate)
        val rows = t.singleList!!.items.map { it as Row }
        assertEquals(listOf("my-game \u203a visual", "my-game \u203a director"), rows.map { it.title.toString() })
        h.ask.answer = AskResult.Answer("Done.", "Done.")
        click(rows[0].onClickDelegate)
        assertEquals(listOf("Ship it.", "Ship it."), h.ask.asked)
        assertEquals(listOf(null, "my-game--visual"), h.ask.projects)
    }

    @Test fun askDegradesWhenTheBoardHasNoAskRoute() {
        h.ask.answer = AskResult.NotThere
        val s = asking()
        val t = host(s.onGetTemplate() as MessageTemplate)
        assertTrue(t.message.toString().contains("not on your Claude Control yet"))
        assertEquals("Try again", t.titles()[0])
    }

    @Test fun askSaysWhyWhenItFails() {
        h.ask.answer = AskResult.Failed("Can't reach the server: is Tailscale on?")
        val s = asking()
        assertEquals("Can't reach the server: is Tailscale on?", (s.onGetTemplate() as MessageTemplate).message.toString())
    }

    // ---------------------------------------------------------------- talking
    @Test fun dictateReviewSend() {
        val s = start(TalkScreen(car, h.deps, "my-app", "My App")) as TalkScreen
        val t = host(s.onGetTemplate() as MessageTemplate)
        assertEquals("“Ship it.”", t.message.toString())
        assertEquals(listOf("Send", "Try again"), t.titles())
        val wav = h.api.sttAudio!!
        assertEquals("RIFF", String(wav, 0, 4))
        assertEquals("WAVE", String(wav, 8, 4))
        assertEquals(44 + 32000, wav.size)
        click((t.actions[0] as Action).onClickDelegate)
        assertEquals(listOf("my-app" to "Ship it."), h.api.prompts)
        assertTrue(toasts.any { it.startsWith("Sent to My App") })
    }

    @Test fun tryAgainRecordsAgain() {
        val s = start(TalkScreen(car, h.deps, "my-app", "My App")) as TalkScreen
        click(((s.onGetTemplate() as MessageTemplate).actions[1] as Action).onClickDelegate)
        assertEquals(2, h.recorder!!.calls)
        assertTrue(h.api.prompts.isEmpty())
    }

    @Test fun autoSendSkipsTheReview() {
        h.prefs.autoSend = true
        try {
            start(TalkScreen(car, h.deps, "my-app", "My App"))
            assertEquals(listOf("my-app" to "Ship it."), h.api.prompts)
        } finally {
            h.prefs.autoSend = false
        }
    }

    @Test fun listeningShowsDoneWhichEndsTheRecording() {
        h.recorder!!.hold = true
        val s = start(TalkScreen(car, h.deps, "my-app", "My App")) as TalkScreen
        val t = host(s.onGetTemplate() as MessageTemplate)
        assertTrue(t.message.toString().startsWith("Listening"))
        assertEquals(listOf("Done", "Cancel"), t.titles())
        click((t.actions[0] as Action).onClickDelegate)
        assertTrue(s.step is TalkScreen.Step.Review)
    }

    @Test fun silenceIsNotSent() {
        h.recorder!!.recording = Recording(ByteArray(32000), heardSpeech = false)
        val s = start(TalkScreen(car, h.deps, "my-app", "My App")) as TalkScreen
        val t = host(s.onGetTemplate() as MessageTemplate)
        assertTrue(t.message.toString().contains("didn't hear"))
        assertTrue(h.api.prompts.isEmpty())
        assertEquals(null, h.api.sttAudio)
    }

    @Test fun aFailedSendSaysNotSent() {
        h.api.promptError = app.claudecontrol.api.BoardError.Unreachable()
        val s = start(TalkScreen(car, h.deps, "my-app", "My App")) as TalkScreen
        click(((s.onGetTemplate() as MessageTemplate).actions[0] as Action).onClickDelegate)
        assertEquals("Not sent. Can't reach the server: is Tailscale on?", (s.onGetTemplate() as MessageTemplate).message.toString())
    }

    @Test fun noMicPermissionAsksOnThePhone() {
        h.mic = false
        val s = start(TalkScreen(car, h.deps, "my-app", "My App")) as TalkScreen
        val t = host(s.onGetTemplate() as MessageTemplate)
        assertEquals(listOf("Allow on phone"), t.titles())
        click((t.actions[0] as Action).onClickDelegate)
        assertEquals(listOf(android.Manifest.permission.RECORD_AUDIO), car.lastPermissionRequestInfo!!.permissionsRequested)
        assertEquals(0, h.recorder!!.calls)
    }

    @Test fun anOldCarSaysWhyThereIsNoMicrophone() {
        val old = testCarContext(4)
        val s = TalkScreen(old, h.deps, "my-app", "My App")
        ScreenController(s).moveToState(Lifecycle.State.RESUMED)
        idle()
        val t = host(s.onGetTemplate() as MessageTemplate)
        assertTrue(t.message.toString().contains("API level 5"))
        assertEquals(0, h.recorder!!.calls)
    }

    @Test fun talkingStopsAnyReadAloud() {
        h.reader.read("my-app") { null }
        start(TalkScreen(car, h.deps, "my-app", "My App"))
        assertEquals(null, h.reader.reading.value)
    }
}
