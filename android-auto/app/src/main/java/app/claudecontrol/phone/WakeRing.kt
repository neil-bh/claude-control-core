package app.claudecontrol.phone

import android.animation.ValueAnimator
import android.content.Context
import android.graphics.Canvas
import android.graphics.Paint
import android.graphics.Path
import android.view.View
import android.view.animation.DecelerateInterpolator
import android.view.animation.LinearInterpolator
import app.claudecontrol.R
import kotlin.math.PI
import kotlin.math.abs
import kotlin.math.sin

/**
 * The countdown after Wake the Server: a ring that fills towards the estimate, with the time left in the middle. Empty while
 * the signal is being sent, amber once the estimate has passed, closed with a tick when the server is back. When the estimate
 * changes, the ring glides to its new place. With animations off it only shows where it is.
 */
class WakeRing(c: Context, dark: Boolean = true) : View(c) {
    private val line = Ui.dp(c, 7).toFloat()
    private val track = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        style = Paint.Style.STROKE; strokeWidth = line; color = if (dark) 0xFF232A3E.toInt() else Ui.colour(c, R.color.cc_stroke)
    }
    private val arc = Paint(track).apply { strokeCap = Paint.Cap.ROUND; strokeJoin = Paint.Join.ROUND }
    private val glow = Paint(Paint.ANTI_ALIAS_FLAG)
    private val words = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        color = if (dark) 0xFFEEF0F6.toInt() else Ui.colour(c, R.color.cc_text)
        textAlign = Paint.Align.CENTER; isFakeBoldText = true; fontFeatureSettings = "tnum"
        textSize = 30f * c.resources.displayMetrics.scaledDensity
    }
    private val tick = Path()
    private var shown = 0f
    private var target = 0f
    private var clock = ""
    private var done = false
    private var pulse: ValueAnimator? = null
    private var glide: ValueAnimator? = null
    private var beat = 0f

    /** Is anything moving? (Tests, and nothing else, ask.) */
    val running: Boolean get() = pulse != null || glide != null
    /** The words in the middle now, for tests. */
    val reading: String get() = if (done) "✓" else clock

    init { importantForAccessibility = IMPORTANT_FOR_ACCESSIBILITY_NO; tint(BLUE) } // the title says it; a ticking clock read aloud is noise

    private fun tint(colour: Int) { arc.color = colour; glow.color = colour }

    /** Sending the signal: an empty ring, breathing. */
    fun sending() { glide?.cancel(); glide = null; shown = 0f; target = 0f; done = false; clock = ""; tint(BLUE); breathe(2400); invalidate() }

    /** Waiting: [part] of the ring is filled, [time] is in the middle. */
    fun show(part: Float, time: String, late: Boolean = false) {
        clock = time
        done = false
        tint(if (late) AMBER else BLUE)
        breathe(if (late) 4000 else 2400)
        moveTo(part)
    }

    /** It answered: the ring closes round a tick. */
    fun finish() { done = true; clock = ""; tint(GREEN); pulse?.cancel(); pulse = null; beat = 0f; moveTo(1f) }

    private fun moveTo(part: Float) {
        if (part == target && (glide != null || shown == part)) { invalidate(); return }
        glide?.cancel(); glide = null
        target = part
        if (!Ui.motionOk(context)) { shown = part; invalidate(); return }
        val jump = abs(part - shown) > 0.08f // the estimate changed (or it is done): ease there; otherwise run on evenly with the clock
        glide = ValueAnimator.ofFloat(shown, part).apply {
            duration = if (jump) 700 else 1000
            interpolator = if (jump) DecelerateInterpolator() else LinearInterpolator()
            addUpdateListener { shown = it.animatedValue as Float; invalidate() }
            start()
        }
    }

    private fun breathe(ms: Long) {
        if (!Ui.motionOk(context) || pulse?.duration == ms) return
        pulse?.cancel()
        pulse = ValueAnimator.ofFloat(0f, 1f).apply {
            duration = ms; repeatCount = ValueAnimator.INFINITE; interpolator = LinearInterpolator()
            addUpdateListener { beat = it.animatedValue as Float; invalidate() }
            start()
        }
    }

    fun stop() { pulse?.cancel(); pulse = null; glide?.cancel(); glide = null; beat = 0f }

    override fun onDetachedFromWindow() { stop(); super.onDetachedFromWindow() }

    override fun onDraw(canvas: Canvas) {
        val x = width / 2f
        val y = height / 2f
        val r = minOf(x, y) - line
        val wave = ((sin(beat * 2 * PI - PI / 2) + 1) / 2).toFloat()
        glow.alpha = (20 + 35 * wave).toInt()
        canvas.drawCircle(x, y, r * (0.72f + 0.12f * wave), glow)
        canvas.drawCircle(x, y, r, track)
        if (shown > 0f) canvas.drawArc(x - r, y - r, x + r, y + r, -90f, 360f * shown, false, arc)
        if (done) {
            tick.rewind(); tick.moveTo(x - r * 0.32f, y + r * 0.02f); tick.lineTo(x - r * 0.08f, y + r * 0.26f); tick.lineTo(x + r * 0.36f, y - r * 0.24f)
            canvas.drawPath(tick, arc)
        } else canvas.drawText(clock, x, y - (words.ascent() + words.descent()) / 2, words)
    }

    private companion object {
        const val BLUE = 0xFF6BA4FF.toInt()
        const val AMBER = 0xFFE5A54B.toInt()
        const val GREEN = 0xFF4CC38A.toInt()
    }
}
