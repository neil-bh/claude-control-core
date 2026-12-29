package app.claudecontrol

import android.graphics.Color
import android.os.Looper
import android.provider.Settings
import android.view.View
import android.widget.FrameLayout
import android.widget.TextView
import androidx.car.app.Screen
import androidx.car.app.model.PaneTemplate
import androidx.car.app.model.TabTemplate
import androidx.car.app.model.Template
import androidx.car.app.serialization.Bundleable
import androidx.car.app.testing.ScreenController
import androidx.core.content.ContextCompat
import androidx.lifecycle.Lifecycle
import androidx.test.core.app.ApplicationProvider
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Robolectric
import org.robolectric.RobolectricTestRunner
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode
import app.claudecontrol.api.SessionState
import app.claudecontrol.art.BotArt
import app.claudecontrol.art.Palette
import app.claudecontrol.car.CarArt
import app.claudecontrol.car.CarMotion
import app.claudecontrol.car.SessionScreen
import app.claudecontrol.car.SessionsScreen
import app.claudecontrol.phone.AgentChip
import app.claudecontrol.phone.BotView
import app.claudecontrol.phone.SettingsActivity
import app.claudecontrol.phone.SweepBar
import app.claudecontrol.phone.Ui
import java.util.concurrent.TimeUnit

/**
 * 1.3.0's motion and style kit. In the car: the clock that steps a picture (CarMotion) runs only while a screen is
 * started and something on it moves, stops when told, and a step never changes a word (so the host sees a refresh,
 * not a new step). On the phone: the bot view and the sweeping bar run only while they are on screen, and stand
 * still when animations are off. None of this says how a real head unit paces the redraws: that needs a car.
 */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34])
@GraphicsMode(GraphicsMode.Mode.NATIVE)
class MotionTest {
    private val ctx = ApplicationProvider.getApplicationContext<android.content.Context>()
    private val car = testCarContext(8)
    private val h = Harness()

    @After fun restore() {
        Settings.Global.putFloat(ctx.contentResolver, Settings.Global.ANIMATOR_DURATION_SCALE, 1f)
        SessionsScreen.colourSpans = true
    }

    private fun idle() = shadowOf(Looper.getMainLooper()).idle()
    private fun pass(ms: Long) = shadowOf(Looper.getMainLooper()).idleFor(ms, TimeUnit.MILLISECONDS)
    private fun motionOf(s: Screen): CarMotion = s.javaClass.getDeclaredField("motion").also { it.isAccessible = true }.get(s) as CarMotion
    private fun <T : Template> host(t: T): T { Bundleable.create(t).get(); return t }
    private fun tmux(state: SessionState) = demoSnapshot().forCar().first { it.state == state }.tmux
    private fun words(p: PaneTemplate) = listOf(p.title.toString()) + p.pane.rows.flatMap { r -> listOf(r.title.toString()) + r.texts.map { it.toString() } } + p.pane.actions.map { it.title.toString() }

    // ------------------------------------------------------------------------------------------------- the car's clock

    @Test fun aWorkingSessionsPictureStepsWhileItsScreenIsUpAndStopsWhenItIsNot() {
        val s = SessionScreen(car, h.deps, tmux(SessionState.WORKING))
        val c = ScreenController(s)
        val m = motionOf(s)
        c.moveToState(Lifecycle.State.CREATED); idle()
        pass(CarMotion.HERO_MS * 3)
        assertEquals("not started: nothing moves", 0, m.ticks)
        c.moveToState(Lifecycle.State.RESUMED); idle()
        pass(CarMotion.HERO_MS * 3 + 50)
        assertEquals(3, m.ticks)
        assertEquals(3, m.frame)
        c.moveToState(Lifecycle.State.CREATED); idle() // covered by another screen, or the car unplugged
        pass(CarMotion.HERO_MS * 5)
        assertEquals("stopped with the screen", 3, m.ticks)
        c.moveToState(Lifecycle.State.RESUMED); idle()
        pass(CarMotion.HERO_MS + 50)
        assertEquals("and picks up again", 4, m.ticks)
    }

    @Test fun aStepChangesThePictureAndNeverAWord() {
        SessionsScreen.colourSpans = false
        val s = SessionScreen(car, h.deps, tmux(SessionState.WORKING))
        ScreenController(s).moveToState(Lifecycle.State.RESUMED); idle()
        val first = host(s.onGetTemplate()) as PaneTemplate
        val steps = mutableSetOf(motionOf(s).frame)
        repeat(CarArt.FRAMES) {
            pass(CarMotion.HERO_MS)
            val t = host(s.onGetTemplate()) as PaneTemplate // each step is a template the host would take
            assertEquals("the same words on every step", words(first), words(t))
            assertNotNull(t.pane.image)
            steps += motionOf(s).frame
        }
        assertEquals("every step of the loop was shown", CarArt.FRAMES, steps.size)
        // and the steps are different pictures (a CarIcon does not compare its pixels, so look at the bitmaps)
        fun px(f: Int) = CarArt.avatar(SessionState.WORKING, null, CarArt.HERO, f).let { b -> IntArray(b.width * b.height).also { b.getPixels(it, 0, b.width, 0, 0, b.width, b.height) }.contentHashCode() }
        assertTrue((0 until CarArt.FRAMES).map { px(it) }.toSet().size >= CarArt.FRAMES - 1)
    }

    @Test fun aSleepingBotAndAnAskTabNeverTick() {
        val s = SessionScreen(car, h.deps, tmux(SessionState.IDLE))
        ScreenController(s).moveToState(Lifecycle.State.RESUMED); idle()
        pass(CarMotion.HERO_MS * 6)
        assertEquals(0, motionOf(s).ticks)
        val root = SessionsScreen(car, h.deps)
        ScreenController(root).moveToState(Lifecycle.State.RESUMED); idle()
        SessionsScreen::class.java.getDeclaredField("picked").also { it.isAccessible = true }.set(root, "ask")
        pass(CarMotion.LIST_MS * 4)
        assertEquals("the Ask tab has no bots", 0, motionOf(root).ticks)
    }

    @Test fun theListsStepMoreSlowlyThanAHeroAndKeepTheirTitles() {
        SessionsScreen.colourSpans = false
        val root = SessionsScreen(car, h.deps)
        ScreenController(root).moveToState(Lifecycle.State.RESUMED); idle()
        SessionsScreen::class.java.getDeclaredField("picked").also { it.isAccessible = true }.set(root, "all")
        fun titles() = ((host(root.onGetTemplate()) as TabTemplate).tabContents.template as androidx.car.app.model.GridTemplate)
            .singleList!!.items.map { (it as androidx.car.app.model.GridItem).let { g -> "${g.title}|${g.text}" } }
        val before = titles()
        pass(CarMotion.HERO_MS + 50)
        assertEquals("not yet: lists step every ${CarMotion.LIST_MS} ms", 0, motionOf(root).ticks)
        pass(CarMotion.LIST_MS)
        assertEquals(1, motionOf(root).ticks)
        assertEquals(before, titles())
        assertTrue(CarMotion.LIST_MS >= 2000 && CarMotion.HERO_MS >= 1000) // seconds per step, never a flicker
    }

    @Test fun theSwitchAndThePhonesOwnSettingTurnItOff() {
        val s = SessionScreen(car, h.deps, tmux(SessionState.WORKING))
        ScreenController(s).moveToState(Lifecycle.State.RESUMED); idle()
        h.prefs.carMotion = false
        pass(CarMotion.HERO_MS * 4)
        assertEquals("Settings: Moving pictures in the car, off", 0, motionOf(s).ticks)
        h.prefs.carMotion = true
        Settings.Global.putFloat(ctx.contentResolver, Settings.Global.ANIMATOR_DURATION_SCALE, 0f)
        pass(CarMotion.HERO_MS * 4)
        assertEquals("the phone's Remove animations", 0, motionOf(s).ticks)
        Settings.Global.putFloat(ctx.contentResolver, Settings.Global.ANIMATOR_DURATION_SCALE, 1f)
        pass(CarMotion.HERO_MS + 50)
        assertTrue(motionOf(s).ticks >= 1)
    }

    @Test fun itEasesToHalfSpeedWhenNothingNewHappensForAWhile() {
        val s = SessionScreen(car, h.deps, tmux(SessionState.WORKING))
        ScreenController(s).moveToState(Lifecycle.State.RESUMED); idle()
        val m = motionOf(s)
        pass(CarMotion.HERO_MS * CarMotion.EASE_AFTER + 50)
        assertEquals(CarMotion.EASE_AFTER, m.ticks)
        pass(CarMotion.HERO_MS * 10)
        assertEquals("ten more beats, five steps", CarMotion.EASE_AFTER + 5, m.ticks)
        m.touched()
        pass(CarMotion.HERO_MS * 4)
        assertEquals("something changed: full speed again", CarMotion.EASE_AFTER + 9, m.ticks)
    }

    // ---------------------------------------------------------------------------------------------------- the pictures

    @Test fun aLoopIsAFewCachedPicturesNotANewOneEachTime() {
        for (f in 0 until CarArt.FRAMES * 3) CarArt.avatar(SessionState.WORKING, null, CarArt.HERO, f)
        val drawn = CarArt.drawn
        for (f in 0 until CarArt.FRAMES * 3) CarArt.avatar(SessionState.WORKING, null, CarArt.HERO, f)
        assertEquals("a second time round draws nothing", drawn, CarArt.drawn)
        // still moods are one picture whatever the step; "needs you" breathes over a few
        assertEquals(setOf(0), (0..20).map { CarArt.step(BotArt.Mood.IDLE, it) }.toSet())
        assertEquals(setOf(0), (0..20).map { CarArt.step(BotArt.Mood.OFFLINE, it) }.toSet())
        assertTrue((0..20).map { CarArt.step(BotArt.Mood.NEEDS, it) }.toSet().size in 2..CarArt.FRAMES)
        assertEquals(CarArt.FRAMES, (0..20).map { CarArt.step(BotArt.Mood.WORKING, it) }.toSet().size)
        assertTrue(BotArt.moves(BotArt.Mood.WORKING) && BotArt.moves(BotArt.Mood.NEEDS) && !BotArt.moves(BotArt.Mood.IDLE) && !BotArt.moves(BotArt.Mood.OFFLINE))
    }

    @Test fun theNewPicturesAreDrawnAndWithinTheLibrarySize() {
        for (b in listOf(CarArt.offline(CarArt.HERO), CarArt.group(CarArt.GRID), CarArt.group(CarArt.GRID, plus = true), CarArt.allClear(CarArt.ROW, 3), CarArt.listening(CarArt.HERO, 5))) {
            assertTrue(b.width <= CarArt.MAX && b.height <= CarArt.MAX)
            val px = IntArray(b.width * b.height).also { b.getPixels(it, 0, b.width, 0, 0, b.width, b.height) }
            assertTrue("not blank", px.count { (it ushr 24) != 0 } > px.size / 10)
        }
    }

    @Test fun theCarsAccentReadsUnderWhiteAndUnderBlackText() {
        // the host picks the text colour on a primary button; whichever it picks must reach 4.5:1
        assertTrue(Palette.contrast(Palette.CAR_PRIMARY, Color.WHITE) >= 4.5)
        assertTrue(Palette.contrast(Palette.CAR_PRIMARY, Color.BLACK) >= 4.5)
        assertEquals("the resource is the same colour", Palette.CAR_PRIMARY, ContextCompat.getColor(ctx, R.color.cc_car_primary))
        assertEquals(21.0, Palette.contrast(Color.WHITE, Color.BLACK), 0.01)
    }

    @Test fun theTabAndPhoneIconsLoad() {
        for (id in listOf(R.drawable.ic_tab_needs, R.drawable.ic_tab_working, R.drawable.ic_tab_all, R.drawable.ic_tab_ask, R.drawable.ic_back, R.drawable.ic_settings)) {
            val d = ContextCompat.getDrawable(ctx, id)
            assertNotNull(d)
            assertTrue(d!!.intrinsicWidth > 0)
        }
    }

    // ------------------------------------------------------------------------------------------------------- the phone

    private fun onScreen(v: View): android.app.Activity {
        val a = Robolectric.buildActivity(android.app.Activity::class.java).setup().get()
        a.setContentView(FrameLayout(a).apply { addView(v, FrameLayout.LayoutParams(200, 200)) })
        idle()
        return a
    }

    @Test fun theBotOnThePhoneMovesOnlyWhileItIsShownAndHasSomethingToDo() {
        val bot = BotView(ctx)
        bot.mood = BotArt.Mood.WORKING
        assertFalse("not on a screen yet", bot.running)
        onScreen(bot)
        assertTrue(bot.running)
        bot.mood = BotArt.Mood.IDLE
        assertFalse("asleep: still", bot.running)
        bot.mood = BotArt.Mood.NEEDS
        assertTrue(bot.running)
        bot.visibility = View.GONE
        assertFalse("hidden: stopped", bot.running)
        bot.visibility = View.VISIBLE
        assertTrue(bot.running)
        (bot.parent as FrameLayout).removeView(bot)
        assertFalse("taken off the screen: stopped", bot.running)
    }

    @Test fun withAnimationsOffNothingOnThePhoneMoves() {
        Settings.Global.putFloat(ctx.contentResolver, Settings.Global.ANIMATOR_DURATION_SCALE, 0f)
        val bot = BotView(ctx).apply { mood = BotArt.Mood.WORKING }
        onScreen(bot)
        assertFalse(bot.running)
        val bar = SweepBar(ctx)
        onScreen(bar)
        assertFalse(bar.sweeping)
        val tv = TextView(ctx)
        Ui.countUp(tv, 1, 9) { "$it agents" }
        assertEquals("the number is simply set", "9 agents", tv.text.toString())
    }

    @Test fun theBarSweepsOnlyWhileItShowsAndStillCarriesItsProgress() {
        val bar = SweepBar(ctx).apply { max = 100; progress = 40 }
        assertFalse(bar.sweeping)
        onScreen(bar)
        assertTrue(bar.sweeping)
        assertEquals(40, bar.progress)
        bar.visibility = View.GONE
        assertFalse(bar.sweeping)
    }

    @Test fun aCountRunsToItsNewValue() {
        val tv = TextView(ctx)
        Ui.countUp(tv, 2, 5) { "$it agents working" }
        assertEquals("starts where it was", "2 agents working", tv.text.toString())
        pass(1500)
        assertEquals("5 agents working", tv.text.toString())
    }

    private fun kids(v: View): List<View> = listOf(v) + if (v is android.view.ViewGroup) (0 until v.childCount).flatMap { kids(v.getChildAt(it)) } else emptyList()

    @Test fun theChipsBotFollowsTheAgentsAndStopsWhenTheChipHides() {
        val chip = AgentChip(ctx)
        onScreen(chip)
        val label = kids(chip).filterIsInstance<TextView>().single()
        val bot = kids(chip).filterIsInstance<BotView>().single()
        assertFalse("a hidden chip: nothing runs", bot.running)
        chip.show("2 agents working", true)
        pass(300)
        assertEquals(BotArt.Mood.WORKING, chip.mood)
        assertTrue(bot.running)
        assertEquals("2 agents working", label.text.toString())
        chip.show("3 agents working", true)
        pass(1500)
        assertEquals("what is on the screen, after the count has run", "3 agents working", label.text.toString())
        chip.show("1 needs you", false)
        assertEquals(BotArt.Mood.NEEDS, chip.mood)
        assertEquals("1 needs you", label.text.toString())
        assertEquals("1 needs you", chip.contentDescription)
        assertTrue(bot.running)
        chip.show(null, false)
        pass(500)
        assertEquals(View.GONE, chip.visibility)
        assertFalse("the chip is hidden: its bot has stopped", bot.running)
    }

    @Test fun theLoadingScreensBotStopsWhenThePageHasLoaded() {
        val loading = app.claudecontrol.phone.LoadingView(ctx)
        onScreen(loading)
        val bot = kids(loading).filterIsInstance<BotView>().single()
        assertFalse(bot.running)
        loading.begin("server.example")
        pass(100)
        assertTrue(bot.running)
        loading.end()
        pass(600)
        assertEquals(View.GONE, loading.visibility)
        assertFalse("hidden for the rest of the board's life: nothing runs", bot.running)
    }

    @Test fun aHiddenParentOrAStoppedWindowStopsTheBotAndTheBar() {
        val bot = BotView(ctx).apply { mood = BotArt.Mood.WORKING }
        val bar = SweepBar(ctx)
        val box = FrameLayout(ctx).apply { addView(bot, FrameLayout.LayoutParams(100, 100)); addView(bar, FrameLayout.LayoutParams(100, 10)) }
        val c = Robolectric.buildActivity(android.app.Activity::class.java).setup()
        c.get().setContentView(box)
        idle()
        assertTrue(bot.running && bar.sweeping)
        box.visibility = View.INVISIBLE
        assertFalse("the parent is hidden", bot.running || bar.sweeping)
        box.visibility = View.VISIBLE
        assertTrue(bot.running && bar.sweeping)
        // what the system sends a window when its app goes to the background (Robolectric's stop() does not send it)
        c.get().window.decorView.dispatchWindowVisibilityChanged(View.GONE)
        assertFalse("the window is not showing", bot.running || bar.sweeping)
        c.get().window.decorView.dispatchWindowVisibilityChanged(View.VISIBLE)
        assertTrue(bot.running && bar.sweeping)
    }

    @Test fun onlyWhatTheShowingTabDrawsMakesItTick() {
        // two sessions need you, the rest sleep: the Working tab shows no moving picture, the Needs you tab does
        val demo = demoSnapshot()
        val needs = demo.sessions.first { it.state == SessionState.NEEDS_INPUT }
        val idleOne = demo.sessions.first { it.state == SessionState.IDLE }
        val snap = demo.copy(sessions = listOf(needs, idleOne, idleOne.copy(tmux = "z2", id = "z2")))
        val hh = Harness().also { it.store.set(app.claudecontrol.car.SessionStore.View(snap, null, false)) }
        val root = SessionsScreen(car, hh.deps)
        ScreenController(root).moveToState(Lifecycle.State.RESUMED); idle()
        val picked = SessionsScreen::class.java.getDeclaredField("picked").also { it.isAccessible = true }
        picked.set(root, "working")
        pass(CarMotion.LIST_MS * 3)
        assertEquals("the Working tab is empty: still", 0, motionOf(root).ticks)
        picked.set(root, "needs")
        pass(CarMotion.LIST_MS + 50)
        assertTrue(motionOf(root).ticks >= 1)
    }

    @Test fun theCarMotionSettingIsOnUntilTheBoardsSettingsPageTurnsItOff() {
        assertTrue("on by default", h.prefs.carMotion)
        // 1.6.0: it is changed on the board's Settings page, through AppSettings (the bridge's whitelist)
        assertEquals(app.claudecontrol.AppSettings.Result.Ok, app.claudecontrol.AppSettings.set(Prefs(ctx), "car_motion", "false"))
        assertFalse(Prefs(ctx).carMotion)
        assertTrue(org.json.JSONObject(app.claudecontrol.AppSettings.json(Prefs(ctx), app.claudecontrol.AppSettings.Facts("1", true, true, false, null))).has("car_motion"))
    }
}
