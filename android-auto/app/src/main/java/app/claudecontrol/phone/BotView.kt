package app.claudecontrol.phone

import android.animation.ValueAnimator
import android.content.Context
import android.graphics.Canvas
import android.graphics.LinearGradient
import android.graphics.Matrix
import android.graphics.Paint
import android.graphics.RectF
import android.graphics.Shader
import android.view.View
import android.view.animation.LinearInterpolator
import android.widget.ProgressBar
import app.claudecontrol.R
import app.claudecontrol.art.BotArt

/**
 * The bot on the phone: the same drawing as the car's (art/BotArt), but here it moves smoothly, because a
 * view can. One slow loop ([loopMs]). It runs only while the view can actually be seen: attached, itself and every
 * parent visible, and its window showing (so not under a hidden loading screen, not in a hidden chip, not while the
 * app is in the background), and only for a mood that moves (working, needs you, all clear). Not at all when the
 * user has animations off.
 */
class BotView(context: Context) : View(context) {
    var mood: BotArt.Mood = BotArt.Mood.IDLE
        set(v) { if (field != v) { field = v; sync(); invalidate() } }

    /** 0..1 on the ring while working; null draws the comet. */
    var progress: Float? = null
        set(v) { if (field != v) { field = v; invalidate() } }

    var loopMs = 4800L
    private var t = 0f
    private var anim: ValueAnimator? = null
    private var seen = false // the last word from onVisibilityAggregated: this view, its parents and its window all show

    /** Is the loop running now? (Tests, and nothing else, ask.) */
    val running: Boolean get() = anim != null

    init { importantForAccessibility = IMPORTANT_FOR_ACCESSIBILITY_NO } // decorative: the words beside it say the state

    override fun onDraw(c: Canvas) {
        val s = Math.min(width, height).toFloat()
        if (s <= 0f) return
        c.save()
        c.translate((width - s) / 2f, (height - s) / 2f)
        BotArt.draw(c, s, mood, progress, t)
        c.restore()
    }

    private fun sync() {
        val want = isAttachedToWindow && seen && BotArt.moves(mood) && Ui.motionOk(context)
        if (want && anim == null) {
            anim = ValueAnimator.ofFloat(0f, 1f).apply {
                duration = loopMs
                repeatCount = ValueAnimator.INFINITE
                interpolator = LinearInterpolator()
                addUpdateListener { t = it.animatedValue as Float; invalidate() }
                start()
            }
        } else if (!want && anim != null) {
            anim?.cancel()
            anim = null
            t = 0f
        }
    }

    override fun onAttachedToWindow() { super.onAttachedToWindow(); seen = isShown; sync() }
    override fun onDetachedFromWindow() { seen = false; sync(); super.onDetachedFromWindow() }
    override fun onVisibilityAggregated(isVisible: Boolean) { super.onVisibilityAggregated(isVisible); seen = isVisible; sync() }
    override fun onWindowVisibilityChanged(visibility: Int) { super.onWindowVisibilityChanged(visibility); seen = visibility == VISIBLE && isShown; sync() }
}

/**
 * A download bar in the app's style: a rounded track, a coral fill, and a soft sheen that sweeps along the
 * fill while it is showing, so a slow download still looks alive. Still a ProgressBar (progress, max, accessibility).
 * Like the bot it moves only while it can be seen, and a frame allocates nothing (the two gradients are built when
 * the bar's size changes; the sheen is one gradient slid along by a matrix).
 */
class SweepBar(context: Context) : ProgressBar(context, null, android.R.attr.progressBarStyleHorizontal) {
    private val track = Paint(Paint.ANTI_ALIAS_FLAG).apply { color = Ui.colour(context, R.color.cc_stroke) }
    private val fill = Paint(Paint.ANTI_ALIAS_FLAG)
    private val sheen = Paint(Paint.ANTI_ALIAS_FLAG)
    private val box = RectF()
    private val slide = Matrix()
    private var sheenShader: Shader? = null
    private var band = 0f
    private var at = 0f
    private var anim: ValueAnimator? = null
    private var seen = false
    private val deep = Ui.colour(context, R.color.cc_accent_deep)
    private val light = Ui.colour(context, R.color.cc_accent_light)

    val sweeping: Boolean get() = anim != null

    override fun onSizeChanged(w: Int, h: Int, oldw: Int, oldh: Int) {
        super.onSizeChanged(w, h, oldw, oldh)
        if (w <= 0 || h <= 0) return
        // the fill runs deep to light across the whole bar (the done part shows the start of it)
        fill.shader = LinearGradient(0f, 0f, w.toFloat(), 0f, deep, light, Shader.TileMode.CLAMP)
        band = Math.max(h * 4f, w * 0.25f)
        sheenShader = LinearGradient(-band, 0f, 0f, 0f, intArrayOf(0x00FFFFFF, 0x66FFFFFF, 0x00FFFFFF), null, Shader.TileMode.CLAMP)
        sheen.shader = sheenShader
    }

    override fun onDraw(c: Canvas) {
        val h = height.toFloat()
        val w = width.toFloat()
        if (w <= 0f || h <= 0f) return
        box.set(0f, 0f, w, h)
        c.drawRoundRect(box, h / 2, h / 2, track)
        val done = w * (if (max > 0) progress.toFloat() / max else 0f)
        if (done <= 0f) return
        box.set(0f, 0f, Math.max(done, h), h)
        c.drawRoundRect(box, h / 2, h / 2, fill)
        val sh = sheenShader
        if (anim != null && sh != null) {
            slide.setTranslate(box.right * at, 0f)
            sh.setLocalMatrix(slide)
            c.drawRoundRect(box, h / 2, h / 2, sheen)
        }
    }

    private fun sync() {
        val want = isAttachedToWindow && seen && Ui.motionOk(context)
        if (want && anim == null) {
            anim = ValueAnimator.ofFloat(0f, 1.3f).apply {
                duration = 1400
                repeatCount = ValueAnimator.INFINITE
                interpolator = LinearInterpolator()
                addUpdateListener { at = it.animatedValue as Float; invalidate() }
                start()
            }
        } else if (!want && anim != null) { anim?.cancel(); anim = null }
    }

    override fun onAttachedToWindow() { super.onAttachedToWindow(); seen = isShown; sync() }
    override fun onDetachedFromWindow() { seen = false; sync(); super.onDetachedFromWindow() }
    override fun onVisibilityAggregated(isVisible: Boolean) { super.onVisibilityAggregated(isVisible); seen = isVisible; sync() }
    override fun onWindowVisibilityChanged(visibility: Int) { super.onWindowVisibilityChanged(visibility); seen = visibility == VISIBLE && isShown; sync() }
}
