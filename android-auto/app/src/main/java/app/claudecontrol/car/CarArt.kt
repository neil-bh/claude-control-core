package app.claudecontrol.car

import android.graphics.Bitmap
import android.graphics.Canvas
import android.util.LruCache
import androidx.car.app.model.CarIcon
import androidx.core.graphics.drawable.IconCompat
import app.claudecontrol.api.BoardSession
import app.claudecontrol.api.SessionState
import app.claudecontrol.art.BotArt
import app.claudecontrol.art.Palette

/**
 * Everything the car draws itself: a robot avatar per session, coloured by state, in a medallion whose ring shows
 * progress while it works. The drawing is art/BotArt (shared with the phone); this turns it into the bitmaps the
 * Car App Library carries, at the sizes the car uses, cached, and in [FRAMES] steps of a slow loop so a screen can
 * move (the host only shows templates: "animation" in a car is the same picture, redrawn a step on, on a timer: see
 * CarMotion). The mock-up tooling renders the very same bitmaps (CarMockupDump).
 *
 * Limits kept on purpose: the library hands bitmaps to the host as-is, and hosts drop or scale very large ones, so
 * nothing here is bigger than [MAX] px a side (and a row/grid avatar is far smaller). Bitmaps are cached ([cache])
 * because a redraw of the same screen asks for the same pictures again, and a loop asks for the same few frames.
 */
internal object CarArt {
    const val ROW = 128
    const val GRID = 192
    const val HERO = 320
    const val MAX = 512

    /** Steps in one loop of a moving picture. Eight is enough for a comet to go round without a visible jump. */
    const val FRAMES = 8

    // state colours: one palette for the avatar, the ring and the accents (the text colours are the host's CarColor)
    val NEEDS = Palette.NEEDS.base
    val WORKING = Palette.WORKING.base
    val IDLE = Palette.IDLE.base
    val AMBER = Palette.AMBER.base

    /** The cache: a row avatar is 64 KB, a hero 400 KB, and a loop is at most [FRAMES] of each. */
    val cache = object : LruCache<String, Bitmap>(24 * 1024 * 1024 / 4) {
        override fun sizeOf(key: String, value: Bitmap) = value.byteCount / 4
    }
    var drawn = 0 // how many bitmaps were really drawn (not served from the cache): tests watch it
        private set

    fun colour(s: SessionState): Int = when (s) {
        SessionState.NEEDS_INPUT -> NEEDS
        SessionState.WORKING -> WORKING
        else -> IDLE
    }

    fun mood(s: SessionState): BotArt.Mood = when (s) {
        SessionState.NEEDS_INPUT -> BotArt.Mood.NEEDS
        SessionState.WORKING -> BotArt.Mood.WORKING
        else -> BotArt.Mood.IDLE
    }

    /** How far through it is, 0..1, from the progress line's "3/5" step; null when it does not say (the ring then circles). */
    fun fraction(s: BoardSession): Float? {
        val m = Regex("^\\s*(\\d+)\\s*/\\s*(\\d+)").find(s.progress?.step.orEmpty()) ?: return null
        val a = m.groupValues[1].toFloat()
        val b = m.groupValues[2].toFloat()
        return if (b > 0f) (a / b).coerceIn(0f, 1f) else null
    }

    private inline fun cached(key: String, make: () -> Bitmap): Bitmap = cache.get(key) ?: make().also { cache.put(key, it); drawn++ }

    private inline fun bitmap(size: Int, draw: (Canvas, Float) -> Unit): Bitmap {
        val px = size.coerceIn(32, MAX)
        val bmp = Bitmap.createBitmap(px, px, Bitmap.Config.ARGB_8888)
        draw(Canvas(bmp), px.toFloat())
        return bmp
    }

    /**
     * Which step of the loop a picture really needs: a still picture is always step 0 (one bitmap, whatever the
     * clock says), and a breathing one is the same on the way out as on the way in (five bitmaps, not eight).
     */
    fun step(mood: BotArt.Mood, frame: Int): Int {
        val f = ((frame % FRAMES) + FRAMES) % FRAMES
        return when (mood) {
            BotArt.Mood.WORKING -> f
            BotArt.Mood.NEEDS, BotArt.Mood.CLEAR -> if (f > FRAMES / 2) FRAMES - f else f
            else -> 0
        }
    }

    /** The avatar for [s]: ring progress rounded to 5% so a slow creep does not redraw it. */
    fun avatar(s: BoardSession, size: Int = ROW, frame: Int = 0, bubble: Boolean = true): Bitmap =
        avatar(s.state, if (s.state == SessionState.WORKING) fraction(s) else null, size, frame, bubble)

    fun avatar(state: SessionState, progress: Float?, size: Int = ROW, frame: Int = 0, bubble: Boolean = true): Bitmap {
        val px = size.coerceIn(32, MAX)
        val mood = mood(state)
        val p = if (mood == BotArt.Mood.WORKING) progress?.let { (it * 20).toInt().coerceIn(0, 20) } else null
        val f = step(mood, frame)
        return cached("a|$mood|$p|$px|$f|$bubble") { bitmap(px) { c, s -> BotArt.draw(c, s, mood, p?.let { it / 20f }, f / FRAMES.toFloat(), bubble) } }
    }

    /** The calm "all clear" picture: the green bot with happy eyes, a tick and two sparkles. */
    fun allClear(size: Int = ROW, frame: Int = 0): Bitmap {
        val f = step(BotArt.Mood.CLEAR, frame)
        return cached("ok|$size|$f") { bitmap(size) { c, s -> BotArt.draw(c, s, BotArt.Mood.CLEAR, null, f / FRAMES.toFloat()) } }
    }

    /** The board cannot be reached: the bot out cold, a dashed ring, an amber badge. Still. */
    fun offline(size: Int = HERO): Bitmap = cached("off|$size") { bitmap(size) { c, s -> BotArt.draw(c, s, BotArt.Mood.OFFLINE) } }

    /** Several sessions in one tile: "3 idle", or "+4 more" with [plus]. Still. */
    fun group(size: Int = GRID, plus: Boolean = false): Bitmap = cached("grp|$size|$plus") { bitmap(size) { c, s -> BotArt.group(c, s, plus) } }

    /** The microphone with ripples going out; [frame] moves them one step. */
    fun listening(size: Int = HERO, frame: Int = 0): Bitmap {
        val f = ((frame % FRAMES) + FRAMES) % FRAMES
        return cached("mic|$size|$f") { bitmap(size) { c, s -> BotArt.mic(c, s, f / FRAMES.toFloat()) } }
    }

    fun icon(b: Bitmap): CarIcon = CarIcon.Builder(IconCompat.createWithBitmap(b)).build()
    fun icon(s: BoardSession, size: Int = ROW, frame: Int = 0, bubble: Boolean = true): CarIcon = icon(avatar(s, size, frame, bubble))
}
