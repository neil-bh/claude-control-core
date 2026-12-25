package app.claudecontrol.phone

import android.content.Context
import android.content.res.ColorStateList
import android.graphics.Color
import android.graphics.drawable.GradientDrawable
import android.graphics.drawable.RippleDrawable
import android.provider.Settings
import android.view.View
import android.widget.Button
import android.widget.LinearLayout
import android.widget.TextView
import androidx.core.content.ContextCompat
import androidx.core.view.ViewCompat
import androidx.core.view.WindowInsetsCompat
import app.claudecontrol.R

/**
 * The phone screens' shared look: cards on a quiet background, one accent, motion only where it means something
 *. It is a small style kit: colours are the cc_* tokens (res/values/colors.xml, night variant
 * beside it), shapes and spacing are cc_* dimens, type is the CcText.* scale (res/values/styles.xml), and every
 * touchable thing has a ripple and a slight press. Screens build their views through here, so the look changes
 * in one place.
 */
object Ui {
    fun dp(c: Context, v: Int) = (v * c.resources.displayMetrics.density).toInt()
    fun colour(c: Context, id: Int) = ContextCompat.getColor(c, id)

    /** Animations are off when the user turned them off (Settings › Accessibility › Remove animations): then nothing moves. */
    fun motionOk(c: Context): Boolean = try {
        Settings.Global.getFloat(c.contentResolver, Settings.Global.ANIMATOR_DURATION_SCALE, 1f) > 0f
    } catch (e: Exception) { true }

    /** True when the phone is in night (dark) mode. */
    fun isNight(c: Context): Boolean =
        (c.resources.configuration.uiMode and android.content.res.Configuration.UI_MODE_NIGHT_MASK) == android.content.res.Configuration.UI_MODE_NIGHT_YES

    fun rounded(c: Context, fill: Int, radiusDp: Int, stroke: Int = 0): GradientDrawable = GradientDrawable().apply {
        setColor(fill)
        cornerRadius = dp(c, radiusDp).toFloat()
        if (stroke != 0) setStroke(dp(c, 1), stroke)
    }

    fun px(c: Context, dimen: Int): Int = c.resources.getDimensionPixelSize(dimen)

    fun card(c: Context): LinearLayout = LinearLayout(c).apply {
        orientation = LinearLayout.VERTICAL
        val p = px(c, R.dimen.cc_space_md)
        setPadding(p, p, p, p)
        background = GradientDrawable().apply {
            setColor(colour(c, R.color.cc_card))
            cornerRadius = px(c, R.dimen.cc_radius_lg).toFloat()
            setStroke(dp(c, 1), colour(c, R.color.cc_stroke))
        }
        elevation = 0f
    }

    /** Text in one of the kit's type styles (R.style.CcText, CcText_Display). */
    fun text(c: Context, text: CharSequence, style: Int): TextView = TextView(c).apply {
        this.text = text
        setTextAppearance(style)
    }

    /** A 48 dp icon to tap: a real vector icon in the accent, a round ripple, and its name for TalkBack. */
    fun iconButton(c: Context, icon: Int, description: String, click: () -> Unit): android.widget.ImageView = android.widget.ImageView(c).apply {
        setImageResource(icon)
        imageTintList = ColorStateList.valueOf(colour(c, R.color.cc_accent))
        scaleType = android.widget.ImageView.ScaleType.CENTER
        contentDescription = description
        isClickable = true
        isFocusable = true
        background = RippleDrawable(ColorStateList.valueOf(colour(c, R.color.cc_ripple)), null, null) // unbounded: a round splash
        setOnClickListener { click() }
    }

    /** The thing gives a little under the finger (to 97%) and springs back. Nothing when animations are off. */
    fun pressable(v: View) {
        if (!motionOk(v.context)) return
        v.stateListAnimator = android.animation.StateListAnimator().apply {
            fun to(scale: Float) = android.animation.AnimatorSet().apply {
                playTogether(android.animation.ObjectAnimator.ofFloat(v, View.SCALE_X, scale), android.animation.ObjectAnimator.ofFloat(v, View.SCALE_Y, scale))
                duration = 110
            }
            addState(intArrayOf(android.R.attr.state_pressed), to(0.97f))
            addState(intArrayOf(), to(1f))
        }
    }

    /** A number that changed counts up (or down) to its new value instead of jumping; [render] writes each step. */
    fun countUp(tv: TextView, from: Int, to: Int, render: (Int) -> CharSequence) {
        (tv.getTag(R.id.cc_count_anim) as? android.animation.Animator)?.cancel()
        if (from == to || !motionOk(tv.context)) { tv.text = render(to); return }
        val a = android.animation.ValueAnimator.ofInt(from, to).apply {
            duration = (220L + 90L * Math.abs(to - from)).coerceAtMost(900L)
            interpolator = android.view.animation.DecelerateInterpolator()
            addUpdateListener { tv.text = render(it.animatedValue as Int) }
        }
        tv.setTag(R.id.cc_count_anim, a)
        tv.text = render(from)
        a.start()
    }

    fun heading(c: Context, text: String): TextView = TextView(c).apply {
        this.text = text
        textSize = 13f
        isAllCaps = true
        letterSpacing = 0.08f
        setTextColor(colour(c, R.color.cc_accent))
        setTypeface(typeface, android.graphics.Typeface.BOLD)
        setPadding(dp(c, 4), dp(c, 24), 0, dp(c, 8))
        // a small coral dot leads each section title
        val dot = rounded(c, colour(c, R.color.cc_accent), 4).apply { setSize(dp(c, 6), dp(c, 6)) }
        setCompoundDrawablesRelativeWithIntrinsicBounds(dot, null, null, null)
        compoundDrawablePadding = dp(c, 8)
        ViewCompat.setAccessibilityHeading(this, true)
    }

    fun body(c: Context, text: String, size: Float = 14f, muted: Boolean = false): TextView = TextView(c).apply {
        this.text = text
        textSize = size
        setTextColor(colour(c, if (muted) R.color.cc_muted else R.color.cc_text))
    }

    /** A button in the app's style: [primary] filled with the accent, otherwise outlined. Still a Button (labels, clicks, tests). */
    fun style(b: Button, primary: Boolean): Button {
        val c = b.context
        b.isAllCaps = false
        b.stateListAnimator = null
        b.minHeight = dp(c, 48)
        b.minimumHeight = dp(c, 48)
        val shape = if (primary) GradientDrawable(GradientDrawable.Orientation.TL_BR, intArrayOf(colour(c, R.color.cc_accent), colour(c, R.color.cc_accent_deep))).apply {
            cornerRadius = px(c, R.dimen.cc_radius_md).toFloat() // the accent, a shade deeper towards the lower right
        } else rounded(c, Color.TRANSPARENT, 12, colour(c, R.color.cc_outline))
        b.background = RippleDrawable(ColorStateList.valueOf(if (primary) 0x40FFFFFF else colour(c, R.color.cc_ripple)), shape, rounded(c, Color.WHITE, 12))
        b.setTextColor(colour(c, if (primary) R.color.cc_on_accent else R.color.cc_accent))
        pressable(b)
        return b
    }

    /** A quiet text action: no fill, no outline, accent text. For the secondary actions on a card (one main button per card). */
    fun quiet(b: Button): Button {
        val c = b.context
        b.isAllCaps = false
        b.stateListAnimator = null
        b.minHeight = dp(c, 48)
        b.minimumHeight = dp(c, 48)
        b.background = RippleDrawable(ColorStateList.valueOf(colour(c, R.color.cc_ripple)), null, rounded(c, Color.WHITE, 12))
        b.setTextColor(colour(c, R.color.cc_accent))
        return b
    }

    /** Edge to edge: system bars and the keyboard become padding on [v], plus [extra] dp around the content. */
    fun fitSystemBars(v: View) {
        ViewCompat.setOnApplyWindowInsetsListener(v) { view, insets ->
            val bars = insets.getInsets(WindowInsetsCompat.Type.systemBars() or WindowInsetsCompat.Type.displayCutout() or WindowInsetsCompat.Type.ime())
            view.setPadding(bars.left, bars.top, bars.right, bars.bottom)
            insets
        }
    }

    /** Status and navigation bar icons: dark ones when the bars are light, light ones when they are dark. */
    fun barIcons(window: android.view.Window, v: View, light: Boolean) {
        androidx.core.view.WindowInsetsControllerCompat(window, v).apply { isAppearanceLightStatusBars = light; isAppearanceLightNavigationBars = light }
    }

    /** Cards come in one after another (alpha and a short rise: transform/opacity only); nothing when motion is off. */
    fun cascade(views: List<View>) {
        if (views.isEmpty() || !motionOk(views[0].context)) return
        val rise = dp(views[0].context, 12).toFloat()
        views.forEachIndexed { i, v ->
            v.alpha = 0f
            v.translationY = rise
            v.animate().alpha(1f).translationY(0f).setStartDelay(40L * i.coerceAtMost(8)).setDuration(260).start()
        }
    }

    /** The shared header entrance for Board-adjacent screens (Settings, Apps): it settles down from just above, once
     *  (transform and opacity only); nothing when animations are off. */
    fun headerIn(header: View) {
        if (!motionOk(header.context)) return
        header.alpha = 0f
        header.translationY = -dp(header.context, 10).toFloat()
        header.animate().alpha(1f).translationY(0f).setDuration(240).setInterpolator(android.view.animation.DecelerateInterpolator()).start()
    }

    /** A short scale pop for a value that just changed (the agents chip count), so a change is noticed, not missed. */
    fun pop(v: View) {
        if (!motionOk(v.context)) return
        v.animate().cancel()
        v.scaleX = 1.08f; v.scaleY = 1.08f
        v.animate().scaleX(1f).scaleY(1f).setDuration(220).start()
    }
}
