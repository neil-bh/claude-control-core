package app.claudecontrol

import android.os.Looper
import androidx.car.app.Screen
import androidx.car.app.model.GridTemplate
import androidx.car.app.model.MessageTemplate
import androidx.car.app.model.PaneTemplate
import androidx.car.app.model.Template
import androidx.car.app.model.TabTemplate
import androidx.car.app.serialization.Bundleable
import androidx.car.app.testing.ScreenController
import androidx.lifecycle.Lifecycle
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertSame
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode
import app.claudecontrol.api.Progress
import app.claudecontrol.api.SessionState
import app.claudecontrol.car.CarArt
import app.claudecontrol.car.CarLines
import app.claudecontrol.car.SessionScreen
import app.claudecontrol.car.SessionsScreen
import app.claudecontrol.car.TalkScreen

/** The car's own drawing (CarArt) and the screens that carry it: sizes, cache, ring, and what the host would accept. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34])
@GraphicsMode(GraphicsMode.Mode.NATIVE)
class CarArtTest {
    private val car = testCarContext(8)
    private val h = Harness()

    private fun start(s: Screen): Screen {
        ScreenController(s).moveToState(Lifecycle.State.RESUMED)
        shadowOf(Looper.getMainLooper()).idle()
        return s
    }

    private fun <T : Template> host(t: T): T { Bundleable.create(t).get(); return t }

    private fun pixels(b: android.graphics.Bitmap) = IntArray(b.width * b.height).also { b.getPixels(it, 0, b.width, 0, 0, b.width, b.height) }

    @Test fun bitmapsStayWithinTheLibrarySizeAndAreActuallyDrawn() {
        val all = listOf(
            CarArt.avatar(SessionState.NEEDS_INPUT, null, CarArt.ROW), CarArt.avatar(SessionState.WORKING, 0.4f, CarArt.GRID),
            CarArt.avatar(SessionState.IDLE, null, CarArt.HERO), CarArt.allClear(), CarArt.listening(CarArt.HERO, 0), CarArt.listening(CarArt.HERO, 1),
            CarArt.avatar(SessionState.WORKING, null, 5000), // an absurd request is clamped
        )
        for (b in all) {
            assertTrue("${b.width}px", b.width <= CarArt.MAX && b.height <= CarArt.MAX)
            assertTrue("a few hundred KB at most", b.byteCount <= 1024 * 1024)
            assertTrue("not blank", pixels(b).any { (it ushr 24) != 0 })
        }
    }

    @Test fun stateChangesThePictureAndRingTracksProgress() {
        val needs = pixels(CarArt.avatar(SessionState.NEEDS_INPUT, null))
        val work = pixels(CarArt.avatar(SessionState.WORKING, null))
        val idle = pixels(CarArt.avatar(SessionState.IDLE, null))
        assertFalse(needs.contentEquals(work)); assertFalse(work.contentEquals(idle))
        val a = pixels(CarArt.avatar(SessionState.WORKING, 0.25f)); val b = pixels(CarArt.avatar(SessionState.WORKING, 0.75f))
        assertFalse(a.contentEquals(b))
        // the two pulse frames differ (needs you), and so do the two listening frames
        assertFalse(needs.contentEquals(pixels(CarArt.avatar(SessionState.NEEDS_INPUT, null, CarArt.ROW, 1))))
        assertFalse(pixels(CarArt.listening(CarArt.HERO, 0)).contentEquals(pixels(CarArt.listening(CarArt.HERO, 1))))
    }

    @Test fun theCacheServesTheSameBitmapAndRoundsProgressToFivePercent() {
        val a = CarArt.avatar(SessionState.WORKING, 0.60f, 100)
        val before = drawnCount()
        assertSame(a, CarArt.avatar(SessionState.WORKING, 0.61f, 100))
        assertEquals(before, drawnCount())
        assertNotEquals(a, CarArt.avatar(SessionState.WORKING, 0.80f, 100))
    }

    private fun drawnCount(): Int = CarArt.drawn

    @Test fun fractionComesFromTheStepAndIsNullWhenUnknown() {
        val s = demoSnapshot().sessions.first { it.state == SessionState.WORKING }
        assertEquals(0.6f, CarArt.fraction(s.copy(progress = Progress(1.0, "x", null, "3/5", "t")))!!, 0.001f)
        assertNull(CarArt.fraction(s.copy(progress = Progress(1.0, "x", null, "", "t"))))
        assertNull(CarArt.fraction(s.copy(progress = null)))
        assertEquals(1f, CarArt.fraction(s.copy(progress = Progress(1.0, "x", null, "9/5", "t")))!!, 0.001f)
    }

    @Test fun gridHeroAndTalkScreensSurviveTheHostSerialiserWithTheirBitmaps() {
        SessionsScreen.colourSpans = false
        try {
            val root = start(SessionsScreen(car, h.deps))
            SessionsScreen::class.java.getDeclaredField("picked").also { it.isAccessible = true }.set(root, "all")
            val g = (host(root.onGetTemplate()) as TabTemplate).tabContents.template as GridTemplate
            assertTrue(g.singleList!!.items.isNotEmpty())
            for (t in listOf("home-assistant", "my-game--visual", "family-game-night", "my-app")) {
                val p = host(start(SessionScreen(car, h.deps, t)).onGetTemplate()) as PaneTemplate
                assertNotNull(t, p.pane.image)
                assertTrue("at most two actions plus a short strip", p.pane.actions.size <= 2 && p.actionStrip!!.actions.size <= 2)
                // heroes keep to two short text lines after the state row: the need/doing line and "Latest" (<= 120 chars)
                assertTrue(p.pane.rows.size <= 3)
                assertTrue(p.pane.rows.flatMap { r -> r.texts }.all { it.toString().length <= 125 })
            }
            val talk = host(start(TalkScreen(car, Harness().also { it.recorder!!.hold = true }.deps, null, "Claude Control")).onGetTemplate()) as MessageTemplate
            assertNotNull(talk.icon)
        } finally {
            SessionsScreen.colourSpans = true
        }
    }

    @Test fun gridNeverExceedsTheHostLimitAndTilesAreShort() {
        val many = demoSnapshot().let { s -> s.copy(sessions = (1..30).map { i -> s.sessions[i % s.sessions.size].copy(tmux = "t$i", id = "id$i", name = "A very long session name number $i that must be clipped") }) }
        val hh = Harness().also { it.store.set(app.claudecontrol.car.SessionStore.View(many, null, false)) }
        val root = start(SessionsScreen(car, hh.deps))
        SessionsScreen::class.java.getDeclaredField("picked").also { it.isAccessible = true }.set(root, "all")
        SessionsScreen.colourSpans = false
        try {
            val g = (host(root.onGetTemplate()) as TabTemplate).tabContents.template as GridTemplate
            val items = g.singleList!!.items.map { it as androidx.car.app.model.GridItem }
            assertTrue(items.size in 1..24)
            assertTrue(items.all { it.title.toString().length <= 22 && it.text.toString().length <= 26 })
        } finally {
            SessionsScreen.colourSpans = true
        }
    }

    @Test fun tileLinesAreShortAndCountsAreCalm() {
        val snap = demoSnapshot()
        for (s in snap.forCar()) assertTrue(CarLines.tileLine(s, snap.now).length <= 26)
        assertEquals("Nothing running", CarLines.counts(emptyList()))
        assertTrue(CarLines.counts(snap.forCar()).contains("working"))
    }
}
