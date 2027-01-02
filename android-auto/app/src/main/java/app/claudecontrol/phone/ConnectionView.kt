package app.claudecontrol.phone

import android.content.Context
import android.content.Intent
import android.content.res.ColorStateList
import android.net.ConnectivityManager
import android.net.NetworkCapabilities
import android.view.Gravity
import android.view.View
import android.view.ViewGroup.LayoutParams.WRAP_CONTENT
import android.widget.Button
import android.widget.FrameLayout
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.TextView
import androidx.core.view.ViewCompat
import app.claudecontrol.R
import app.claudecontrol.art.BotArt
import app.claudecontrol.web.LoadProblem

/**
 * How the connection is, said one way everywhere: a picture, a title, one line, at most one filled button and one quiet one.
 * Full screen in place of the page (BoardActivity, [dark]: that screen is always on the page's dark background) and as the
 * top card of the Connection screen (SettingsActivity).
 */
class ConnectionView(context: Context, private val dark: Boolean) : LinearLayout(context) {
    enum class Picture { CONNECTED, WORKING, ASLEEP, OFFLINE, KEY, WARNING, RING }

    /** A button: its words and what it does. */
    class Choice(val text: String, val act: () -> Unit)

    private val bot = BotView(context)
    private val key = ImageView(context).apply {
        setImageResource(R.drawable.ic_key)
        imageTintList = ColorStateList.valueOf(Ui.colour(context, R.color.cc_accent))
        importantForAccessibility = IMPORTANT_FOR_ACCESSIBILITY_NO
    }
    val ring = WakeRing(context, dark)
    val title = TextView(context)
    val line = TextView(context)
    val main = Button(context)
    val quiet = Button(context)
    val details = Button(context)

    /** Opens the Connection screen, where there is one to open. Null hides the link. */
    var onDetails: (() -> Unit)? = null

    init {
        orientation = VERTICAL
        gravity = Gravity.CENTER
        val art = FrameLayout(context)
        fun at(dp: Int) = FrameLayout.LayoutParams(Ui.dp(context, dp), Ui.dp(context, dp), Gravity.CENTER)
        val size = if (dark) 104 else 76
        art.addView(bot, at(size))
        art.addView(key, at(size * 2 / 3))
        art.addView(ring, at(148))
        addView(art, LayoutParams(WRAP_CONTENT, WRAP_CONTENT))
        val gap = Ui.dp(context, 12)
        title.textSize = 20f
        title.gravity = Gravity.CENTER
        title.setPadding(0, gap, 0, 0)
        title.setTypeface(title.typeface, android.graphics.Typeface.BOLD)
        title.setTextColor(if (dark) 0xFFFFFFFF.toInt() else Ui.colour(context, R.color.cc_text))
        ViewCompat.setAccessibilityHeading(title, true)
        // read aloud when the title changes, which is when the state does: never for a countdown in the line below it
        title.accessibilityLiveRegion = ACCESSIBILITY_LIVE_REGION_POLITE
        line.textSize = 15f
        line.gravity = Gravity.CENTER
        line.setPadding(0, gap / 2, 0, gap)
        line.setTextColor(if (dark) 0xFFB8BECC.toInt() else Ui.colour(context, R.color.cc_muted))
        addView(title)
        addView(line)
        for (b in listOf(main, quiet, details)) addView(b, LayoutParams(Ui.dp(context, 240), WRAP_CONTENT).apply { topMargin = Ui.dp(context, 4) })
        Ui.style(main, true)
        Ui.quiet(quiet)
        Ui.quiet(details)
        details.text = context.getString(R.string.connection_details)
        details.textSize = 13f
        details.setTextColor(if (dark) 0xFF9AA3B8.toInt() else Ui.colour(context, R.color.cc_muted))
    }

    fun show(picture: Picture, title: String, line: String, main: Choice? = null, quiet: Choice? = null, details: Boolean = true) {
        bot.mood = when (picture) {
            Picture.CONNECTED -> BotArt.Mood.CLEAR
            Picture.WORKING -> BotArt.Mood.WORKING
            Picture.OFFLINE -> BotArt.Mood.OFFLINE
            Picture.WARNING -> BotArt.Mood.NEEDS
            else -> BotArt.Mood.IDLE // asleep
        }
        bot.visibility = if (picture == Picture.RING || picture == Picture.KEY) View.GONE else View.VISIBLE
        key.visibility = if (picture == Picture.KEY) View.VISIBLE else View.GONE
        ring.visibility = if (picture == Picture.RING) View.VISIBLE else View.GONE
        if (picture != Picture.RING) ring.stop()
        say(title, line)
        button(this.main, main)
        button(this.quiet, quiet)
        this.details.visibility = if (details && onDetails != null) View.VISIBLE else View.GONE
        this.details.setOnClickListener { onDetails?.invoke() }
    }

    /** The words alone; what has not changed is left alone, so nothing is read out twice. */
    fun say(title: String, line: String) {
        if (this.title.text.toString() != title) this.title.text = title
        if (this.line.text.toString() != line) this.line.text = line
        this.line.visibility = if (line.isEmpty()) View.GONE else View.VISIBLE
    }

    private fun button(b: Button, c: Choice?) {
        b.visibility = if (c == null) View.GONE else View.VISIBLE
        b.text = c?.text ?: ""
        b.setOnClickListener(if (c == null) null else View.OnClickListener { c.act() })
    }

    /** [p] with the buttons this phone can offer; [act] does what one says. */
    fun show(p: LoadProblem.Problem, tailscaleApp: Boolean, canBuiltIn: Boolean, line: String = p.detail, act: (LoadProblem.Act) -> Unit) {
        val (m, q) = p.buttons(tailscaleApp, canBuiltIn)
        fun choice(a: LoadProblem.Act?) = a?.let { Choice(context.getString(words(it))) { act(it) } }
        show(picture(p.kind), p.title, line, choice(m), choice(q), details = LoadProblem.Act.SET_ADDRESS != m) // that button opens the same screen
    }

    companion object {
        /** Has this phone a network, and is a VPN (Tailscale) up? */
        fun network(c: Context): Pair<Boolean, Boolean> {
            val cm = c.getSystemService(ConnectivityManager::class.java) ?: return true to true
            val caps = cm.activeNetwork?.let { cm.getNetworkCapabilities(it) }
            val online = caps?.hasCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET) == true
            @Suppress("DEPRECATION")
            val vpn = caps?.hasTransport(NetworkCapabilities.TRANSPORT_VPN) == true ||
                cm.allNetworks.any { cm.getNetworkCapabilities(it)?.hasTransport(NetworkCapabilities.TRANSPORT_VPN) == true }
            return online to vpn
        }

        /** The Tailscale app, when it is on this phone. */
        fun tailscaleApp(c: Context): Intent? = c.packageManager.getLaunchIntentForPackage(BoardActivity.TAILSCALE)

        fun picture(k: LoadProblem.Kind): Picture = when (k) {
            LoadProblem.Kind.NOT_ANSWERING -> Picture.ASLEEP
            LoadProblem.Kind.OFFLINE, LoadProblem.Kind.TAILSCALE_OFF, LoadProblem.Kind.NO_SERVER -> Picture.OFFLINE
            LoadProblem.Kind.SIGN_IN, LoadProblem.Kind.TAILSCALE_SIGN_IN -> Picture.KEY
            else -> Picture.WARNING
        }

        fun words(a: LoadProblem.Act): Int = when (a) {
            LoadProblem.Act.TRY -> R.string.try_now
            LoadProblem.Act.WAKE -> R.string.wake_button
            LoadProblem.Act.OPEN_TAILSCALE -> R.string.open_tailscale
            LoadProblem.Act.USE_BUILT_IN -> R.string.tailnet_use_built_in
            LoadProblem.Act.SIGN_IN_TAILSCALE -> R.string.tailnet_sign_in
            LoadProblem.Act.SIGN_IN -> R.string.signin_in
            LoadProblem.Act.SET_ADDRESS -> R.string.set_address
        }
    }
}
