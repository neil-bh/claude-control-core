package app.claudecontrol

import android.content.ComponentName
import android.content.Context
import android.content.pm.PackageManager
import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Color
import android.view.LayoutInflater
import android.view.View
import android.widget.FrameLayout
import android.widget.ImageView
import android.widget.RemoteViews
import android.widget.TextView
import androidx.test.core.app.ApplicationProvider
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Assume.assumeTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode
import app.claudecontrol.api.SessionState
import app.claudecontrol.glance.GlanceEvent
import app.claudecontrol.glance.GlanceFetch
import app.claudecontrol.glance.GlanceKind
import app.claudecontrol.glance.GlanceText
import app.claudecontrol.glance.GlanceView
import app.claudecontrol.glance.GlanceWidgets
import app.claudecontrol.glance.StateDigest
import app.claudecontrol.usage.Problem
import app.claudecontrol.usage.UsageReading
import app.claudecontrol.usage.UsageView
import java.io.File

/**
 * 1.10.0: the six glance widgets (needs you, sessions, quick reply, live feed, usage strip, server). Like WidgetPickerTest: the
 * bare layouts carry a sample (previewLayout inflates them with no data), the providers point at real previews and are
 * registered, every state draws (loading, not linked, problem, data), and nothing but names, states and times is kept.
 *
 * Regenerate the previewImage PNGs (the fallback below Android 12) with:
 *   CCCC_WIDGET_PREVIEW_OUT=$PWD/app/src/main/res ./gradlew testDebugUnitTest --tests '*GlanceWidgetsTest.regenerate*'
 */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34])
@GraphicsMode(GraphicsMode.Mode.NATIVE)
class GlanceWidgetsTest {
    private val ctx: Context get() = ApplicationProvider.getApplicationContext()
    private val t0 = 1794945600_000L

    private data class W(val name: String, val kind: GlanceKind, val layout: Int, val wDp: Int, val hDp: Int)

    private val all = listOf(
        W("needs", GlanceKind.NEEDS, R.layout.widget_needs, 160, 160),
        W("sessions", GlanceKind.SESSIONS, R.layout.widget_sessions, 320, 230),
        W("reply", GlanceKind.REPLY, R.layout.widget_reply, 240, 64),
        W("feed", GlanceKind.FEED, R.layout.widget_feed, 320, 120),
        W("strip", GlanceKind.STRIP, R.layout.widget_strip, 320, 64),
        W("server", GlanceKind.SERVER, R.layout.widget_server, 160, 160),
    )

    /** A board answer as the real one is shaped, with the free text a widget must never keep or show. */
    private val state = """{"now":1794945600,"sessions":[
      {"project":"my-app","name":"My App","tmux":"my-app:0","state":"needs-input","since":1794945000,"task":"SECRET-TASK-TEXT","wait_what":"SECRET-WAIT","say":{"text":"SECRET-SAY","ts":1}},
      {"project":"claude-control","name":"","tmux":"claude-control","state":"working","since":1794945500,"task":"SECRET-TASK-2","doing":{"tool":"Bash","what":"SECRET-DOING"}},
      {"project":"my-game--visual","name":"Visual","tmux":"my-game--visual","state":"idle","since":1794940000},
      {"project":"old","name":"Old","tmux":"old","state":"ended","since":1794900000}],
      "events":[{"ts":1794945500,"project":"claude-control","kind":"stop","text":"SECRET-EVENT-TEXT turn finished"},
                {"ts":1794945400,"project":"my-app","kind":"need","text":"SECRET-NEED-TEXT"},
                {"ts":1794945300,"project":"claude-control","kind":"msg","text":"to x: SECRET-MSG"},
                {"ts":1794945200,"project":"claude-control","kind":"ask","text":"SECRET-ASK"}],
      "power":{"hold":true,"until":1794959000,"verdict":"BUSY","why":"keepawake","idle":60}}"""

    private fun fresh(): Prefs {
        ctx.getSharedPreferences("claude-control", Context.MODE_PRIVATE).edit().clear().commit()
        return Prefs(ctx)
    }

    private fun linkedWithData(): Pair<Prefs, UsageView> {
        val p = fresh()
        p.boardUrl = "https://box.example.ts.net/"
        p.usageBody = FakeApi::class.java.getResource("/usage-demo.json")!!.readText()
        p.usageReadAt = t0
        p.glanceBody = StateDigest.parse(state).toJson()
        p.glanceReadAt = t0
        return p to UsageView.load(p, t0 + 60_000)
    }

    private fun draw(rv: RemoteViews, w: W): View {
        val d = ctx.resources.displayMetrics.density
        val v = rv.apply(ctx, FrameLayout(ctx))
        val wp = (w.wDp * d).toInt(); val hp = (w.hDp * d).toInt()
        v.measure(View.MeasureSpec.makeMeasureSpec(wp, View.MeasureSpec.EXACTLY), View.MeasureSpec.makeMeasureSpec(hp, View.MeasureSpec.EXACTLY))
        v.layout(0, 0, wp, hp)
        return v
    }

    private fun inflate(w: W): View {
        val d = ctx.resources.displayMetrics.density
        val v = LayoutInflater.from(ctx).inflate(w.layout, FrameLayout(ctx), false)
        val wp = (w.wDp * d).toInt(); val hp = (w.hDp * d).toInt()
        v.measure(View.MeasureSpec.makeMeasureSpec(wp, View.MeasureSpec.EXACTLY), View.MeasureSpec.makeMeasureSpec(hp, View.MeasureSpec.EXACTLY))
        v.layout(0, 0, wp, hp)
        return v
    }

    private fun textsOf(v: View): List<TextView> {
        val out = mutableListOf<TextView>()
        fun walk(x: View) { if (x is TextView) out += x; if (x is android.view.ViewGroup) for (i in 0 until x.childCount) walk(x.getChildAt(i)) }
        walk(v)
        return out
    }

    private fun visibleTexts(v: View) = textsOf(v).filter { it.visibility == View.VISIBLE && it.text.isNotBlank() }.map { it.text.toString() }

    private fun paints(v: View): Boolean {
        val bmp = Bitmap.createBitmap(v.width, v.height, Bitmap.Config.ARGB_8888)
        v.draw(Canvas(bmp))
        val bg0 = bmp.getPixel(v.width / 2, 2)
        var different = 0
        for (x in 0 until v.width step 4) for (y in 0 until v.height step 4) if (bmp.getPixel(x, y) != bg0) different++
        return different > 50
    }

    // ---- previews --------------------------------------------------------------------------------------------

    @Test fun bareLayoutsCarryASample() {
        for (theme in listOf("notnight", "night")) {
            RuntimeEnvironment.setQualifiers("$theme-xxhdpi")
            for (w in all) {
                val v = inflate(w)
                val ts = textsOf(v)
                assertTrue("${w.name}: no text", ts.isNotEmpty())
                val bg = ctx.getColor(R.color.usage_bg) or 0xFF000000.toInt()
                for (t in ts) {
                    assertTrue("${w.name} ${t.id} has no sample text ($theme)", t.text.isNotBlank() || t.visibility != View.VISIBLE)
                    assertNotEquals("${w.name} text is background-coloured ($theme)", bg, t.currentTextColor or 0xFF000000.toInt())
                }
                assertTrue("${w.name} paints only its background ($theme)", paints(v))
            }
        }
    }

    @Test fun providersPointAtRealPreviewsAndAreRegistered() {
        for (w in all) {
            val id = ctx.resources.getIdentifier("widget_${w.name}", "xml", ctx.packageName)
            assertNotEquals("no provider xml for ${w.name}", 0, id)
            val p = ctx.resources.getXml(id)
            while (p.next() != org.xmlpull.v1.XmlPullParser.END_DOCUMENT) if (p.eventType == org.xmlpull.v1.XmlPullParser.START_TAG) break
            val ns = "http://schemas.android.com/apk/res/android"
            fun res(n: String) = p.getAttributeResourceValue(ns, n, 0)
            assertEquals(R.layout.widget_usage_loading, res("initialLayout"))
            assertEquals(w.layout, res("previewLayout"))
            assertNotEquals("${w.name}: previewImage missing", 0, res("previewImage"))
            assertNotNull(ctx.getDrawable(res("previewImage")))
            assertNotEquals("${w.name}: description missing", 0, res("description"))
            assertTrue(ctx.getString(res("description")).isNotBlank())
            assertTrue("${w.name}: targetCellWidth", p.getAttributeIntValue(ns, "targetCellWidth", 0) >= 1)
            assertTrue("${w.name}: targetCellHeight", p.getAttributeIntValue(ns, "targetCellHeight", 0) >= 1)
            assertTrue("${w.name}: minWidth", p.getAttributeValue(ns, "minWidth").isNotBlank())
            assertTrue("${w.name}: resizeMode", p.getAttributeValue(ns, "resizeMode") != null)
            // and the receiver is in the manifest, with a label
            val info = ctx.packageManager.getReceiverInfo(ComponentName(ctx, w.kind.provider), PackageManager.GET_META_DATA)
            assertEquals(id, info.metaData.getInt("android.appwidget.provider"))
            assertFalse(info.exported)
            assertTrue(ctx.getString(info.labelRes).isNotBlank())
        }
    }

    // ---- states ----------------------------------------------------------------------------------------------

    @Test fun everyWidgetDrawsItsData() {
        val (p, v) = linkedWithData()
        val g = GlanceView.load(p, v)
        for (w in all) {
            val view = draw(GlanceWidgets.build(ctx, p, w.kind, v, g), w)
            val shown = visibleTexts(view)
            assertTrue("${w.name}: nothing drawn", shown.isNotEmpty())
            assertTrue("${w.name} paints only its background", paints(view))
        }
        val needs = visibleTexts(draw(GlanceWidgets.build(ctx, p, GlanceKind.NEEDS, v, g), all[0]))
        assertTrue(needs.toString(), needs.containsAll(listOf("2", "my-app", "my-game--visual")))
        val sessions = visibleTexts(draw(GlanceWidgets.build(ctx, p, GlanceKind.SESSIONS, v, g), all[1]))
        // needs-you first, then working, then idle; the ended one is gone
        assertEquals(listOf("My App", "Needs you", "claude-control", "Working", "Visual", "Idle"), sessions.filter { it != "Sessions" && !it.contains("waiting") }.take(6))
        assertFalse(sessions.any { it == "Old" })
        val feed = visibleTexts(draw(GlanceWidgets.build(ctx, p, GlanceKind.FEED, v, g), all[3]))
        assertTrue(feed.toString(), feed.contains("claude-control · finished a turn") && feed.contains("my-app · needs you"))
        val server = visibleTexts(draw(GlanceWidgets.build(ctx, p, GlanceKind.SERVER, v, g), all[5]))
        assertTrue(server.toString(), server.any { it.startsWith("Held awake until") } && server.contains("Claude Control reachable"))
        val reply = visibleTexts(draw(GlanceWidgets.build(ctx, p, GlanceKind.REPLY, v, g), all[2]))
        assertTrue(reply.toString(), reply.contains("my-app") || reply.contains("My App"))
        val strip = visibleTexts(draw(GlanceWidgets.build(ctx, p, GlanceKind.STRIP, v, g), all[4]))
        assertTrue(strip.toString(), strip.any { it.startsWith("5-hour · ") } && strip.any { it.startsWith("resets in ") })
    }

    @Test fun neverSignedInShowsNotLinkedNotBlank() {
        val p = fresh()
        val v = UsageView.load(p, t0)
        val g = GlanceView.load(p, v)
        assertEquals(Problem.NOT_LINKED, v.problem)
        for (w in all) {
            val shown = visibleTexts(draw(GlanceWidgets.build(ctx, p, w.kind, v, g), w))
            assertTrue("${w.name}: ${shown}", shown.any { it.contains("Not linked") })
        }
    }

    @Test fun loadingShowsReadingAndAProblemKeepsTheOldNumbersGrey() {
        val p = fresh()
        p.boardUrl = "https://box.example.ts.net/"
        val v = UsageView.load(p, t0)
        val g = GlanceView.load(p, v)
        assertNull(v.problem)
        for (w in all) assertTrue("${w.name} loading", visibleTexts(draw(GlanceWidgets.build(ctx, p, w.kind, v, g), w)).any { it.contains("Reading") })
        // then the board cannot be reached: the last digest stays, greyed, with the reason
        val (p2, _) = linkedWithData()
        p2.usageProblem = Problem.UNREACHABLE.name
        val v2 = UsageView.load(p2, t0 + 60_000)
        val g2 = GlanceView.load(p2, v2)
        assertTrue(g2.greyed)
        for (w in all) assertTrue("${w.name} problem", visibleTexts(draw(GlanceWidgets.build(ctx, p2, w.kind, v2, g2), w)).any { it.contains("Tailscale off?") })
        assertTrue(visibleTexts(draw(GlanceWidgets.build(ctx, p2, GlanceKind.SESSIONS, v2, g2), all[1])).contains("My App"))
    }

    @Test fun nobodyWaitingSaysSo() {
        val (p, _) = linkedWithData()
        p.usageBody = FakeApi::class.java.getResource("/usage-demo.json")!!.readText()
            .replace(Regex("\"needs\": \\[.*?\\}\\],"), "\"needs\": [],").replace("\"needs\": 2", "\"needs\": 0")
        val v = UsageView.load(p, t0 + 60_000)
        val shown = visibleTexts(draw(GlanceWidgets.build(ctx, p, GlanceKind.NEEDS, v, GlanceView.load(p, v)), all[0]))
        assertTrue(shown.toString(), shown.contains("Nobody is waiting on you"))
    }

    // ---- taps ------------------------------------------------------------------------------------------------

    @Test fun rowsAndButtonsHaveTapTargets() {
        val (p, v) = linkedWithData()
        val g = GlanceView.load(p, v)
        for (w in all) {
            val rv = GlanceWidgets.build(ctx, p, w.kind, v, g)
            val view = rv.apply(ctx, FrameLayout(ctx))
            assertTrue("${w.name}: root not clickable", view.findViewById<View>(R.id.root).hasOnClickListeners())
        }
        val reply = GlanceWidgets.build(ctx, p, GlanceKind.REPLY, v, g).apply(ctx, FrameLayout(ctx))
        assertTrue(reply.findViewById<View>(R.id.reply_open).hasOnClickListeners())
        assertTrue(reply.findViewById<View>(R.id.reply_go).hasOnClickListeners())
        val sessions = GlanceWidgets.build(ctx, p, GlanceKind.SESSIONS, v, g).apply(ctx, FrameLayout(ctx))
        assertTrue(sessions.findViewById<View>(R.id.sess_row_1).hasOnClickListeners())
        assertEquals(View.GONE, sessions.findViewById<View>(R.id.sess_row_4).visibility) // only three sessions
    }

    // ---- what is kept ----------------------------------------------------------------------------------------

    @Test fun theDigestKeepsNoFreeText() {
        val d = StateDigest.parse(state)
        val kept = d.toJson()
        assertFalse(kept, kept.contains("SECRET"))
        assertEquals(3, d.sessions.size) // ended dropped
        assertEquals(listOf(SessionState.NEEDS_INPUT, SessionState.WORKING, SessionState.IDLE), d.sessions.map { it.state })
        assertEquals(listOf("stop", "need", "ask"), d.events.map { it.kind }) // "msg" is not feed material
        // a re-read of our own digest gives the same thing
        assertEquals(d.sessions, StateDigest.parse(kept).sessions)
        assertEquals(d.events, StateDigest.parse(kept).events)
        assertEquals(d.power, StateDigest.parse(kept).power)
        // and no widget draws any of it
        val (p, v) = linkedWithData()
        for (w in all) {
            val shown = visibleTexts(draw(GlanceWidgets.build(ctx, p, w.kind, v, GlanceView.load(p, v)), w))
            assertFalse("${w.name}: $shown", shown.any { it.contains("SECRET") })
        }
    }

    @Test fun eventWordsComeFromTheKindOnly() {
        assertEquals("p · finished a turn", GlanceText.event(GlanceEvent("stop", "p", 1.0)))
        assertEquals("p · needs you", GlanceText.event(GlanceEvent("need", "p", 1.0)))
        assertEquals("p · got a new request", GlanceText.event(GlanceEvent("ask", "p", 1.0)))
    }

    @Test fun replyGoesToWhoWaitsElseTheBusiest() {
        val d = StateDigest.parse(state)
        val r = UsageReading.parse(FakeApi::class.java.getResource("/usage-demo.json")!!.readText())
        assertEquals(GlanceText.Target("my-app", "My App", true), GlanceText.replyTarget(r, d))
        val none = r.copy(waiting = emptyList(), needs = 0)
        assertEquals(GlanceText.Target("claude-control", "claude-control", false), GlanceText.replyTarget(none, d))
        assertNull(GlanceText.replyTarget(none, null))
        assertEquals("?p=my-game--visual", GlanceText.fragment("my-game--visual"))
    }

    @Test fun powerWords() {
        val now = 1794945600.0
        assertEquals("Awake and busy", GlanceText.power(StateDigest.parse(state).power!!.copy(hold = false), now))
        assertEquals("Idle for 12 min", GlanceText.power(app.claudecontrol.glance.GlancePower(false, null, "IDLE", 12), now))
        assertEquals("Power: no reading", GlanceText.power(null, now))
        assertTrue(GlanceText.powerQuiet(app.claudecontrol.glance.GlancePower(false, null, "IDLE", 12)))
    }

    @Test fun fetchKeepsOnlyTheDigestAndSurvivesAFailure() = runBlocking {
        val p = fresh()
        p.boardUrl = "https://box.example.ts.net/"
        val api = object : BoardApiDelegate(FakeApi()) { override suspend fun stateJson(): String? = state }
        GlanceFetch.run(p, api, t0)
        assertFalse(p.glanceBody!!.contains("SECRET"))
        assertEquals(t0, p.glanceReadAt)
        val before = p.glanceBody
        val down = object : BoardApiDelegate(FakeApi()) { override suspend fun stateJson(): String? = throw app.claudecontrol.api.BoardError.Unreachable() }
        GlanceFetch.run(p, down, t0 + 5)
        assertEquals(before, p.glanceBody)
        assertEquals(t0, p.glanceReadAt)
        val junk = object : BoardApiDelegate(FakeApi()) { override suspend fun stateJson(): String? = "<html>captive portal" }
        GlanceFetch.run(p, junk, t0 + 6)
        assertEquals(before, p.glanceBody)
    }

    // ---- preview images --------------------------------------------------------------------------------------

    @Test fun regenerate() {
        val out = System.getenv("CCCC_WIDGET_PREVIEW_OUT")?.takeIf { it.isNotBlank() }
        assumeTrue("set CCCC_WIDGET_PREVIEW_OUT to the res/ folder", out != null)
        for ((theme, folder) in listOf("notnight" to "drawable-nodpi", "night" to "drawable-night-nodpi")) {
            RuntimeEnvironment.setQualifiers("$theme-xxhdpi")
            for (w in all) {
                val v = inflate(w)
                val bmp = Bitmap.createBitmap(v.width, v.height, Bitmap.Config.ARGB_8888)
                bmp.eraseColor(Color.TRANSPARENT)
                v.draw(Canvas(bmp))
                File(out, folder).mkdirs()
                File(out, "$folder/widget_preview_${w.name}.png").outputStream().use { bmp.compress(Bitmap.CompressFormat.PNG, 100, it) }
            }
        }
    }
}
