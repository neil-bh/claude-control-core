package app.claudecontrol.phone

import android.content.Context
import android.os.Build
import android.view.Gravity
import android.view.HapticFeedbackConstants
import android.view.View
import android.widget.LinearLayout
import android.widget.TextView
import app.claudecontrol.R
import app.claudecontrol.art.BotArt

/** What the chip says and when the phone buzzes, as plain functions so they are tested without a screen. */
object AgentStatus {
    enum class Buzz { NONE, FINISHED, NEEDS_YOU }

    /** "3 agents working", "1 agent working · 2 need you", "2 need you"; null when there is nothing to say. */
    fun words(working: Int, needs: Int): String? {
        val w = if (working > 0) "$working ${if (working == 1) "agent" else "agents"} working" else null
        val n = if (needs > 0) "$needs ${if (needs == 1) "needs" else "need"} you" else null
        return listOfNotNull(w, n).joinToString(" · ").ifEmpty { null }
    }

    /** [prev] is the last (working, needs) seen, null on the first look (nothing is news then). A session newly
     *  waiting on you buzzes harder than agents simply finishing (working fell to none). */
    fun buzz(prev: Pair<Int, Int>?, working: Int, needs: Int): Buzz = when {
        prev == null -> Buzz.NONE
        needs > prev.second -> Buzz.NEEDS_YOU
        prev.first > 0 && working == 0 -> Buzz.FINISHED
        else -> Buzz.NONE
    }
}

/**
 * A small pill over the board: the bot (three dots before), its ring turning while agents work and red when
 * one needs you, and the count in words, which counts up or down when it changes. It only animates while it is
 * showing (nothing runs when idle) and holds still when the user has animations off. It is a view over the page,
 * not part of it, and ignores touches.
 */
class AgentChip(context: Context) : LinearLayout(context) {
    private val bot = BotView(context)
    private val label = TextView(context)

    init {
        orientation = HORIZONTAL
        gravity = Gravity.CENTER_VERTICAL
        val p = Ui.dp(context, 12)
        setPadding(Ui.dp(context, 6), Ui.dp(context, 5), p, Ui.dp(context, 5))
        background = Ui.rounded(context, 0xEE141927.toInt(), 20, 0x33FFFFFF)
        elevation = Ui.dp(context, 4).toFloat()
        isClickable = false
        isFocusable = false
        importantForAccessibility = IMPORTANT_FOR_ACCESSIBILITY_YES
        accessibilityLiveRegion = ACCESSIBILITY_LIVE_REGION_POLITE
        val d = Ui.dp(context, 26)
        addView(bot, LayoutParams(d, d).apply { marginEnd = Ui.dp(context, 4) })
        label.textSize = 13f
        label.setTextColor(0xFFEEF0F6.toInt())
        label.setPadding(Ui.dp(context, 4), 0, 0, 0)
        addView(label)
        visibility = GONE
    }

    var text: String? = null
        private set
    var working = false
        private set

    /** The bot's mood now (tests read it): working while agents work, else "needs you". */
    val mood: BotArt.Mood get() = bot.mood

    /** Show [words] (null hides). [busy]: agents are working, so the dots breathe. */
    fun show(words: String?, busy: Boolean) {
        val previous = text
        text = words
        working = busy
        contentDescription = words
        if (words == null) {
            stop()
            if (visibility == VISIBLE) {
                if (Ui.motionOk(context)) animate().alpha(0f).setDuration(180).withEndAction { visibility = GONE }.start() else visibility = GONE
            }
            return
        }
        val before = previous
        val changed = before != null && before != words
        bot.mood = if (busy) BotArt.Mood.WORKING else BotArt.Mood.NEEDS
        // one count that changed, in the same words ("3 agents working" to "5 agents working"), runs to its new value
        val was = before?.let { NUMBER.findAll(it).map { m -> m.value.toInt() }.toList() }.orEmpty()
        val now = NUMBER.findAll(words).map { it.value.toInt() }.toList()
        if (changed && visibility == VISIBLE && was.size == 1 && now.size == 1 && NUMBER.replace(before!!, "#") == NUMBER.replace(words, "#")) {
            Ui.countUp(label, was[0], now[0]) { n -> NUMBER.replace(words, n.toString()) }
        } else Ui.countUp(label, 0, 0) { words }
        if (changed && visibility == VISIBLE) Ui.pop(this)
        if (visibility != VISIBLE) {
            alpha = 0f
            visibility = VISIBLE
            if (Ui.motionOk(context)) animate().alpha(1f).setDuration(220).start() else alpha = 1f
        } else { animate().cancel(); alpha = 1f }
    }

    // the bot runs its own loop and stops itself whenever it cannot be seen, this chip being hidden included
    // (BotView.onVisibilityAggregated); here only a count still running is ended
    private fun stop() { Ui.countUp(label, 0, 0) { label.text } }

    private companion object { val NUMBER = Regex("[0-9]+") }

    /** The buzz for [b]: a firm one when something needs you, a light confirm when agents finish. */
    fun buzz(b: AgentStatus.Buzz) {
        val code = when (b) {
            AgentStatus.Buzz.NONE -> return
            AgentStatus.Buzz.NEEDS_YOU -> if (Build.VERSION.SDK_INT >= 30) HapticFeedbackConstants.REJECT else HapticFeedbackConstants.LONG_PRESS
            AgentStatus.Buzz.FINISHED -> if (Build.VERSION.SDK_INT >= 30) HapticFeedbackConstants.CONFIRM else HapticFeedbackConstants.VIRTUAL_KEY
        }
        performHapticFeedback(code)
    }
}
