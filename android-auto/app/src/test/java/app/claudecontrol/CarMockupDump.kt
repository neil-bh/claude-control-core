package app.claudecontrol

import android.os.Looper
import androidx.car.app.Screen
import androidx.car.app.model.Action
import androidx.car.app.model.ActionStrip
import androidx.car.app.model.CarIcon
import androidx.car.app.model.GridItem
import androidx.car.app.model.GridTemplate
import androidx.car.app.model.ListTemplate
import androidx.car.app.model.MessageTemplate
import androidx.car.app.model.PaneTemplate
import androidx.car.app.model.Row
import androidx.car.app.model.TabTemplate
import androidx.car.app.model.Template
import androidx.car.app.testing.ScreenController
import androidx.lifecycle.Lifecycle
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config
import app.claudecontrol.api.SessionState
import app.claudecontrol.car.AskResult
import app.claudecontrol.car.SessionScreen
import app.claudecontrol.car.SessionStore
import app.claudecontrol.car.SessionsScreen
import app.claudecontrol.car.TalkScreen
import java.io.File

/**
 * Writes what the car screens say (the real templates, from the real screen classes) to
 * build/car-mockups/<label>.json. docs/reviews/android-auto/render.py turns those into the mock-up PNGs.
 * Not an assertion test: it only fails if a screen cannot be built.
 */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34])
@org.robolectric.annotation.GraphicsMode(org.robolectric.annotation.GraphicsMode.Mode.NATIVE)
class CarMockupDump {
    private val car = testCarContext(8)
    private val out = File("build/car-mockups").also { it.mkdirs() }

    private fun start(s: Screen): Screen {
        ScreenController(s).moveToState(Lifecycle.State.RESUMED)
        shadowOf(Looper.getMainLooper()).idle()
        return s
    }

    private fun action(a: Action) = JSONObject()
        .put("title", a.title?.toString() ?: "").put("primary", a.flags and Action.FLAG_PRIMARY != 0)
        .put("standard", a.isStandard).put("bg", a.backgroundColor?.type ?: 0)

    /** The bitmap the template really carries (drawn by CarArt), saved as a PNG the mock-up embeds; "" for a resource icon. */
    private fun img(i: CarIcon?): String {
        val ic = i?.icon ?: return ""
        val bmp = try { ic.bitmap } catch (e: Throwable) { null } ?: return ""
        val name = "img/" + (bmp.width.toString() + "x" + bmp.height + "-" + java.util.Arrays.hashCode(IntArray(bmp.width * bmp.height).also { bmp.getPixels(it, 0, bmp.width, 0, 0, bmp.width, bmp.height) }).toUInt().toString(16)) + ".png"
        File(out, name).also { it.parentFile!!.mkdirs() }.outputStream().use { bmp.compress(android.graphics.Bitmap.CompressFormat.PNG, 100, it) }
        return name
    }

    private fun row(r: Row) = JSONObject().put("title", r.title.toString()).put("texts", JSONArray(r.texts.map { it.toString() })).put("img", img(r.image))

    private fun dump(t: Template): JSONObject = when (t) {
        is ListTemplate -> JSONObject().put("kind", "list").put("title", t.title?.toString() ?: "")
            .put("loading", t.isLoading)
            .put("rows", JSONArray(t.singleList?.items?.map { row(it as Row) } ?: emptyList<JSONObject>()))
            .put("empty", t.singleList?.noItemsMessage?.toString() ?: "")
        is GridTemplate -> JSONObject().put("kind", "grid").put("empty", t.singleList?.noItemsMessage?.toString() ?: "")
            .put("items", JSONArray(t.singleList?.items?.map { val g = it as GridItem
                JSONObject().put("title", g.title.toString()).put("text", g.text?.toString() ?: "").put("img", img(g.image)).put("badge", g.badge != null) } ?: emptyList<JSONObject>()))
        is MessageTemplate -> JSONObject().put("kind", "message").put("img", img(t.icon)).put("title", t.title?.toString() ?: "")
            .put("message", t.message.toString()).put("loading", t.isLoading)
            .put("actions", JSONArray(t.actions.map { action(it as Action) }))
            .put("strip", JSONArray((t.actionStrip as ActionStrip?)?.actions?.map { action(it as Action) } ?: emptyList<JSONObject>()))
        is PaneTemplate -> JSONObject().put("kind", "pane").put("img", img(t.pane.image)).put("title", t.title?.toString() ?: "")
            .put("rows", JSONArray(t.pane.rows.map { row(it) }))
            .put("actions", JSONArray(t.pane.actions.map { action(it) }))
            .put("strip", JSONArray(t.actionStrip?.actions?.map { action(it as Action) } ?: emptyList<JSONObject>()))
        is TabTemplate -> JSONObject().put("kind", "tabs")
            .put("tabs", JSONArray(t.tabs.map { JSONObject().put("title", it.title.toString()).put("id", it.contentId) }))
            .put("active", t.activeTabContentId ?: "")
            .put("content", dump(t.tabContents.template))
        else -> JSONObject().put("kind", "other").put("class", t.javaClass.simpleName)
    }

    private fun save(label: String, s: Screen) {
        SessionsScreen.colourSpans = false
        try {
            File(out, "$label.json").writeText(dump(s.onGetTemplate()).toString(1))
        } finally {
            SessionsScreen.colourSpans = true
        }
    }

    private fun pick(s: Screen, id: String) {
        SessionsScreen::class.java.getDeclaredField("picked").also { it.isAccessible = true }.set(s, id)
    }

    @Test fun dumpScreens() {
        val h = Harness()
        val root = start(SessionsScreen(car, h.deps))
        save("sessions-needs", root)
        for (t in listOf("working", "all", "ask")) { pick(root, t); save("sessions-$t", root) }
        save("session-permission", start(SessionScreen(car, h.deps, "home-assistant")))
        save("session-question", start(SessionScreen(car, h.deps, "my-game--visual")))
        save("session-working", start(SessionScreen(car, h.deps, "family-game-night")))
        save("session-idle", start(SessionScreen(car, h.deps, "my-app")))
        // offline, with and without a cache
        h.store.set(SessionStore.View(demoSnapshot(), "Can't reach the server: is Tailscale on?", false))
        save("offline-cached", SessionsScreen(car, h.deps))
        h.store.set(SessionStore.View(null, "Can't reach the server: is Tailscale on?", false))
        save("offline", SessionsScreen(car, h.deps))
        // calm: nothing needs you
        val calm = demoSnapshot().let { snap -> snap.copy(sessions = snap.sessions.map { if (it.state == SessionState.NEEDS_INPUT) it.copy(state = SessionState.IDLE) else it }) }
        val h3 = Harness().also { it.store.set(SessionStore.View(calm, null, false)) }
        val r3 = start(SessionsScreen(car, h3.deps)); pick(r3, "needs"); save("sessions-calm-needs", r3)
        // talking and asking
        val h2 = Harness().also { it.recorder!!.hold = true }
        save("talk-listening", start(TalkScreen(car, h2.deps, "my-app", "My App")))
        fun asked(r: AskResult, label: String) {
            val hx = Harness().also { it.ask.answer = r }
            hx.prefs.autoSend = true
            try { save(label, start(TalkScreen(car, hx.deps, null, "Claude Control"))) } finally { hx.prefs.autoSend = false }
        }
        save("ask-review", start(TalkScreen(car, Harness().deps, null, "Claude Control")))
        asked(AskResult.Answer("remote-browser has no ETA recorded; it has been working 12 min on the capture fix.", "No ETA for remote-browser, 12 minutes in."), "ask-answer")
        asked(AskResult.Confirm("Send to homelab: \"Create another random 3d model house.\"", "Confirm: send a message to homelab. Say send or cancel.", "homelab",
            "the owner asks (via Claude Control): Create another random 3d model house.", false, "tok"), "ask-confirm")
        asked(AskResult.Confirm("Send to my-game--integrator as a question", "Confirm.", "my-game--integrator",
            "the owner asks (via Claude Control): this is a question, not an order: would it be safe to force push?", true, "tok"), "ask-risky")
        asked(AskResult.Clarify("Which project?", "Which project?", listOf(AskResult.Option("my-game \u203a visual", "my-game--visual"),
            AskResult.Option("my-game \u203a director", "my-game--director"), AskResult.Option("my-game \u203a integrator", "my-game--integrator"))), "ask-clarify")
        // sent: a toast over the list after Send (the toast text and spoken line are the real ones)
        run {
            val hx = Harness().also { it.ask.answer = AskResult.Confirm("Send to homelab", "Confirm.", "homelab", "the owner asks (via Claude Control): Create another random 3d model house.", false, "tok") }
            hx.prefs.autoSend = true
            val s = try { start(TalkScreen(car, hx.deps, null, "Claude Control")) } finally { hx.prefs.autoSend = false }
            (s.onGetTemplate() as PaneTemplate).pane.actions[0].onClickDelegate!!.sendClick(object : androidx.car.app.OnDoneCallback {})
            shadowOf(Looper.getMainLooper()).idle()
            val toast = car.getCarService(androidx.car.app.testing.TestAppManager::class.java).toastsShown.last().toString()
            File(out, "ask-sent.json").writeText(JSONObject().put("kind", "toast").put("toast", toast).put("spoken", hx.reader.said.last()).toString(1))
        }
        asked(AskResult.NotThere, "ask-missing")
        asked(AskResult.Failed("Can't reach the server: is Tailscale on?"), "ask-offline")
        // an older Android Auto (API 5): one list with an Ask button
        save("sessions-old-host", SessionsScreen(testCarContext(5), Harness().deps))
    }
}
