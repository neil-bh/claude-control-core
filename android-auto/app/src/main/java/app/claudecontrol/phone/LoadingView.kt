package app.claudecontrol.phone

import android.animation.ObjectAnimator
import android.animation.PropertyValuesHolder
import android.content.Context
import android.view.Gravity
import android.view.View
import android.widget.LinearLayout
import android.widget.TextView
import app.claudecontrol.R
import app.claudecontrol.art.BotArt

/**
 * What shows while the board loads, instead of a blank screen: the bot at work (the app's icon
 * breathing before), its ring turning, and a line saying what it is waiting for. After a few seconds the line says
 * the likely reason (the server may be asleep). It moves only while this is showing; with animations off it stands still.
 */
class LoadingView(context: Context) : LinearLayout(context) {
    private val icon = BotView(context).apply { mood = BotArt.Mood.WORKING; loopMs = 3200 }
    private val line = TextView(context)
    private var pulse: ObjectAnimator? = null
    private val slow = Runnable { if (visibility == VISIBLE) { say(context.getString(R.string.loading_slow)); onSlow?.invoke() } }

    /** Called once when it has been taking a while. */
    var onSlow: (() -> Unit)? = null

    init {
        orientation = VERTICAL
        gravity = Gravity.CENTER
        setBackgroundColor(Ui.colour(context, R.color.board_bg))
        isClickable = true
        addView(icon, LayoutParams(Ui.dp(context, 112), Ui.dp(context, 112)))
        line.textSize = 14f
        line.gravity = Gravity.CENTER
        line.setTextColor(0xFF9AA3B8.toInt())
        line.setPadding(Ui.dp(context, 32), Ui.dp(context, 16), Ui.dp(context, 32), 0)
        addView(line)
        importantForAccessibility = IMPORTANT_FOR_ACCESSIBILITY_YES
        accessibilityLiveRegion = ACCESSIBILITY_LIVE_REGION_POLITE
        visibility = GONE
    }

    private fun say(words: String) { line.text = words; contentDescription = words }

    /** [words]: what it is doing, when that is not simply connecting to [name]. */
    fun begin(name: String, words: String = context.getString(R.string.loading_connecting, name)) {
        say(words)
        removeCallbacks(slow)
        postDelayed(slow, 7000)
        animate().cancel()
        alpha = 1f
        visibility = VISIBLE
        if (isAttachedToWindow) start()
    }

    /** The page has drawn something: fade out. */
    fun end() {
        removeCallbacks(slow)
        if (visibility != VISIBLE) return
        stop()
        if (Ui.motionOk(context)) animate().alpha(0f).setDuration(220).withEndAction { visibility = GONE }.start() else visibility = GONE
    }

    private fun start() {
        if (pulse != null || !Ui.motionOk(context)) return
        pulse = ObjectAnimator.ofPropertyValuesHolder(icon,
            PropertyValuesHolder.ofFloat(View.SCALE_X, 0.96f, 1f), PropertyValuesHolder.ofFloat(View.SCALE_Y, 0.96f, 1f)).apply {
            duration = 1600
            repeatCount = ObjectAnimator.INFINITE
            repeatMode = ObjectAnimator.REVERSE
            start()
        }
    }

    private fun stop() { pulse?.cancel(); pulse = null; icon.scaleX = 1f; icon.scaleY = 1f; icon.alpha = 1f }

    override fun onAttachedToWindow() { super.onAttachedToWindow(); if (visibility == VISIBLE) start() }
    override fun onDetachedFromWindow() { removeCallbacks(slow); stop(); super.onDetachedFromWindow() }
}
