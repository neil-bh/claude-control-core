package app.claudecontrol.phone

import android.content.Context
import android.graphics.Canvas
import android.graphics.Paint
import android.graphics.RectF
import android.view.MotionEvent
import android.view.View

/**
 * Pull down from the top edge to reload. The board is a web app with its own scrolling panels, so the usual
 * "page is at the top" test would fight them; instead the pull must START in the strip just under the status bar
 * (where the board's header sits), which nothing scrolls. It only watches touches, never takes them.
 * and only while the page itself is scrolled to the very top ([atTop], the WebView's scrollY == 0), so a drag in the
 * strip of a scrolled-down page cannot reload it and lose a half-typed prompt.
 */
class PullRefresh(private val stripPx: Int, private val triggerPx: Int, private val atTop: () -> Boolean = { true }) {
    private var startY = -1f
    private var startX = 0f
    private var active = false

    /** 0..1 how far along the pull is (for the indicator); [onFire] runs when it is released past the trigger. */
    fun onTouch(e: MotionEvent, top: Int, progress: (Float) -> Unit, onFire: () -> Unit) {
        when (e.actionMasked) {
            MotionEvent.ACTION_DOWN -> {
                active = false
                startY = if (e.y >= top && e.y <= top + stripPx && atTop()) e.y else -1f
                startX = e.x
            }
            MotionEvent.ACTION_MOVE -> if (startY >= 0f && e.pointerCount == 1) {
                val dy = e.y - startY
                val dx = Math.abs(e.x - startX)
                if (!active && !atTop()) { reset(progress); return }
                if (!active && dy > stripPx / 3 && dy > dx * 1.5f) active = true
                if (active) progress((dy / triggerPx).coerceIn(0f, 1f))
            }
            MotionEvent.ACTION_UP -> {
                if (active && startY >= 0f && e.y - startY >= triggerPx) onFire()
                reset(progress)
            }
            MotionEvent.ACTION_CANCEL, MotionEvent.ACTION_POINTER_DOWN -> reset(progress)
        }
    }

    private fun reset(progress: (Float) -> Unit) { if (active) progress(0f); active = false; startY = -1f }
}

/** The small coral ring that grows as the pull gets further. */
class PullIndicator(context: Context) : View(context) {
    private val paint = Paint(Paint.ANTI_ALIAS_FLAG).apply { style = Paint.Style.STROKE; strokeWidth = Ui.dp(context, 3).toFloat(); strokeCap = Paint.Cap.ROUND; color = 0xFFEC8A63.toInt() }
    private val bg = Paint(Paint.ANTI_ALIAS_FLAG).apply { color = 0xEE141927.toInt() }
    private val rect = RectF()
    private var p = 0f

    init { importantForAccessibility = IMPORTANT_FOR_ACCESSIBILITY_NO; visibility = GONE }

    fun set(progress: Float, restY: Float) {
        p = progress
        if (progress <= 0f) { visibility = GONE; return }
        visibility = VISIBLE
        translationY = restY + progress * Ui.dp(context, 56)
        alpha = progress
        scaleX = 0.6f + 0.4f * progress
        scaleY = scaleX
        invalidate()
    }

    override fun onDraw(c: Canvas) {
        val r = Math.min(width, height) / 2f
        c.drawCircle(width / 2f, height / 2f, r, bg)
        val pad = Ui.dp(context, 9).toFloat()
        rect.set(pad, pad, width - pad, height - pad)
        c.drawArc(rect, -90f, 360f * p, false, paint)
    }
}
