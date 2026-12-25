package app.claudecontrol.phone

import android.animation.LayoutTransition
import android.animation.ObjectAnimator
import android.content.Intent
import android.view.MotionEvent
import android.widget.FrameLayout
import android.widget.ProgressBar
import android.os.Bundle
import android.view.Gravity
import android.view.View
import android.view.ViewGroup.LayoutParams.MATCH_PARENT
import android.view.ViewGroup.LayoutParams.WRAP_CONTENT
import android.widget.Button
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import androidx.activity.ComponentActivity
import androidx.core.view.ViewCompat
import androidx.core.view.WindowCompat
import androidx.lifecycle.lifecycleScope
import kotlinx.coroutines.launch
import app.claudecontrol.Prefs
import app.claudecontrol.R
import app.claudecontrol.update.AppReleases
import app.claudecontrol.update.Family
import app.claudecontrol.update.FamilyFeed
import app.claudecontrol.update.FamilySource
import app.claudecontrol.update.Installer
import app.claudecontrol.update.UpdateError
import app.claudecontrol.update.UpdateRoute
import app.claudecontrol.api.HttpBoardApi
import java.io.File

/**
 * The Claude Control family on this phone: every app in the update feed, what runs here and what does not.
 * Claude Control for Windows is a Windows app, so on Android it says "N/A on
 * Android" and offers nothing; Claude Control (this app) can be installed or updated here, from
 * the newest published build, checked (size and SHA-256) before Android is asked to install it. Each app has a
 * "What's new" that reads its changelog from the update feed.
 */
class AppsActivity : ComponentActivity() {
    private lateinit var list: LinearLayout
    private lateinit var status: TextView
    private val rows = mutableMapOf<String, Row>()
    private var latest: Map<String, Family.Latest>? = null

    private class Row(
        val app: Family.App, val version: TextView, val action: Button, val notesButton: Button?, val notes: TextView?,
        val skeleton: View? = null, val progress: ProgressBar? = null, val ok: TextView? = null,
    )

    private lateinit var scroll: ScrollView
    private lateinit var indicator: PullIndicator
    private val shimmers = mutableListOf<ObjectAnimator>()
    private var refreshing = false

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        WindowCompat.setDecorFitsSystemWindows(window, false)
        title = getString(R.string.apps_title)
        val pad = Ui.dp(this, 16)
        val col = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL; setPadding(pad, pad, pad, pad * 2) }
        val top = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL; gravity = Gravity.CENTER_VERTICAL }
        top.addView(Ui.iconButton(this, R.drawable.ic_back, getString(R.string.back)) { finish() }, LinearLayout.LayoutParams(Ui.dp(this, 48), Ui.dp(this, 48)).apply { marginStart = -Ui.dp(this@AppsActivity, 8) })
        top.addView(Ui.text(this, getString(R.string.apps_title), R.style.CcText_Display).apply {
            androidx.core.view.ViewCompat.setAccessibilityHeading(this, true)
        }, LinearLayout.LayoutParams(0, WRAP_CONTENT, 1f))
        // the agents, live, in the header (the same chip as over the board)
        val chip = AgentChip(this)
        top.addView(chip)
        col.addView(top)
        if (savedInstanceState == null) Ui.headerIn(top)
        lifecycleScope.launch {
            try {
                val st = SettingsActivity.apiFor { Prefs(this@AppsActivity).boardUrl }.state()
                chip.show(AgentStatus.words(st.working, st.needs), st.working > 0)
            } catch (e: Exception) { if (e is kotlinx.coroutines.CancellationException) throw e }
        }
        list = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        col.addView(list)
        status = Ui.body(this, "", 13f, muted = true).apply { setPadding(Ui.dp(this@AppsActivity, 4), pad, 0, 0); setTextIsSelectable(true) }
        col.addView(status)

        val cards = mutableListOf<View>()
        for (a in Family.ordered(platform)) {
            val card = buildRow(a)
            list.addView(card, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT).apply { topMargin = Ui.dp(this@AppsActivity, 12) })
            cards += card
        }
        scroll = ScrollView(this).apply { addView(col); clipToPadding = false }
        Ui.fitSystemBars(scroll)
        indicator = PullIndicator(this)
        val root = FrameLayout(this)
        root.addView(scroll, FrameLayout.LayoutParams(MATCH_PARENT, MATCH_PARENT))
        root.addView(indicator, FrameLayout.LayoutParams(Ui.dp(this, 40), Ui.dp(this, 40), Gravity.TOP or Gravity.CENTER_HORIZONTAL).apply { topMargin = Ui.dp(this@AppsActivity, 8) })
        pullToRefresh()
        setContentView(root)
        Ui.barIcons(window, scroll, !Ui.isNight(this))
        Ui.cascade(cards)
        refresh()
    }

    private fun buildRow(a: Family.App): View {
        val c = Ui.card(this)
        val here = Family.runsHere(a, platform)
        val head = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL; gravity = Gravity.CENTER_VERTICAL }
        head.addView(TextView(this).apply {
            text = a.name.first().toString()
            textSize = 18f
            gravity = Gravity.CENTER
            setTypeface(typeface, android.graphics.Typeface.BOLD)
            setTextColor(Ui.colour(this@AppsActivity, if (here) R.color.cc_on_accent else R.color.cc_muted))
            background = Ui.rounded(this@AppsActivity, Ui.colour(this@AppsActivity, if (here) R.color.cc_accent else R.color.cc_stroke), 12)
            importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_NO // decorative: the name beside it says it
        }, LinearLayout.LayoutParams(Ui.dp(this, 44), Ui.dp(this, 44)).apply { marginEnd = Ui.dp(this@AppsActivity, 12) })
        head.addView(Ui.body(this, a.name, 17f).apply { setTypeface(typeface, android.graphics.Typeface.BOLD) }, LinearLayout.LayoutParams(0, WRAP_CONTENT, 1f))
        if (!here) head.addView(Ui.body(this, getString(R.string.apps_na, platformName), 12f, muted = true).apply {
            background = Ui.rounded(this@AppsActivity, Ui.colour(this@AppsActivity, R.color.cc_stroke), 8)
            setPadding(Ui.dp(this@AppsActivity, 8), Ui.dp(this@AppsActivity, 2), Ui.dp(this@AppsActivity, 8), Ui.dp(this@AppsActivity, 2))
        })
        c.addView(head)
        // the settings icon sits on the app's own card, where the app has settings (this app: the one Settings screen)
        if (a.self) head.addView(Ui.iconButton(this, R.drawable.ic_settings, getString(R.string.apps_settings)) {
            startActivity(BoardActivity.settingsIntent(this@AppsActivity, Prefs(this@AppsActivity)))
        }, LinearLayout.LayoutParams(Ui.dp(this, 48), Ui.dp(this, 48)))
        val version = Ui.body(this, getString(R.string.apps_checking), 14f).apply { setPadding(0, Ui.dp(this@AppsActivity, 8), 0, 0) }
        if (here) c.addView(version)
        var skeleton: View? = null
        var progress: ProgressBar? = null
        if (here) {
            // a quiet pulsing placeholder until the update feed answers (opacity only; still when animations are off)
            version.visibility = View.GONE
            skeleton = skeleton(a)
            c.addView(skeleton)
            progress = SweepBar(this).apply { max = 100; visibility = View.GONE }
            c.addView(progress, LinearLayout.LayoutParams(MATCH_PARENT, Ui.dp(this, 6)).apply { topMargin = Ui.dp(this@AppsActivity, 8) })
            if (Ui.motionOk(this)) c.layoutTransition = LayoutTransition().apply { enableTransitionType(LayoutTransition.CHANGING); setDuration(220) }
        }
        val action = Ui.style(Button(this), true).apply { visibility = View.GONE }
        var notesButton: Button? = null
        var notes: TextView? = null
        var ok: TextView? = null
        if (here) {
            // ONE action: Update (when a newer build is published), else the quiet line below; granular facts sit behind Details
            c.addView(action, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT).apply { topMargin = Ui.dp(this@AppsActivity, 8) })
            ok = Ui.body(this, getString(R.string.latest_version_ok), 14f, muted = true).apply { visibility = View.GONE; setPadding(0, Ui.dp(this@AppsActivity, 8), 0, 0) }
            c.addView(ok)
            notesButton = Button(this).apply {
                text = getString(R.string.apps_details)
                background = null
                isAllCaps = false
                setTextColor(Ui.colour(this@AppsActivity, R.color.cc_accent))
                minHeight = Ui.dp(this@AppsActivity, 48); minimumHeight = Ui.dp(this@AppsActivity, 48)
            }
            c.addView(notesButton, LinearLayout.LayoutParams(WRAP_CONTENT, WRAP_CONTENT))
            notes = Ui.body(this, "", 13f, muted = true).apply { visibility = View.GONE; setPadding(0, Ui.dp(this@AppsActivity, 4), 0, 0) }
            c.addView(notes)
            notesButton.setOnClickListener { toggleNotes(a) }
            ViewCompat.setStateDescription(notesButton, getString(R.string.apps_collapsed))
        } else {
            // dimmed, and nothing to press: it does not run on this device
            c.alpha = 0.6f
        }
        c.contentDescription = if (here) null else "${a.name}: not available on $platformName"
        rows[a.key] = Row(a, version, action, notesButton, notes, skeleton, progress, ok)
        return c
    }

    private fun refresh() {
        if (refreshing) return
        refreshing = true
        for (r in rows.values) if (r.skeleton != null) { r.skeleton.visibility = View.VISIBLE; r.version.visibility = View.GONE; pulse(r.skeleton) }
        lifecycleScope.launch {
            val got = try { feed().all(Family.APPS.filter { Family.runsHere(it, platform) }) } catch (e: Exception) { null }
            latest = got
            for ((key, r) in rows) draw(r, got)
            stopShimmer()
            status.text = when {
                !app.claudecontrol.update.AppReleases.enabled -> app.claudecontrol.update.AppReleases.NO_FEED + "."
                got == null || got.values.all { it.unreachable } -> getString(R.string.apps_offline)
                got.values.all { it.offer == null } -> getString(R.string.apps_none_published)
                else -> ""
            }
            refreshing = false
        }
    }

    /** A bar the size of the line it stands in for, in the card's stroke colour. */
    private fun skeleton(a: Family.App): View = LinearLayout(this).apply {
        orientation = LinearLayout.VERTICAL
        contentDescription = getString(R.string.apps_checking)
        ViewCompat.setAccessibilityLiveRegion(this, ViewCompat.ACCESSIBILITY_LIVE_REGION_POLITE)
        for (w in listOf(200, 140)) addView(View(this@AppsActivity).apply {
            background = Ui.rounded(this@AppsActivity, Ui.colour(this@AppsActivity, R.color.cc_stroke), 6)
        }, LinearLayout.LayoutParams(Ui.dp(this@AppsActivity, w), Ui.dp(this@AppsActivity, 12)).apply { topMargin = Ui.dp(this@AppsActivity, 10) })
        pulse(this)
    }

    private fun pulse(v: View) {
        if (!Ui.motionOk(this)) return
        shimmers += ObjectAnimator.ofFloat(v, View.ALPHA, 0.35f, 1f).apply { duration = 800; repeatCount = ObjectAnimator.INFINITE; repeatMode = ObjectAnimator.REVERSE; start() }
    }

    private fun stopShimmer() { shimmers.forEach { it.cancel() }; shimmers.clear(); rows.values.forEach { it.skeleton?.alpha = 1f } }

    override fun onDestroy() { stopShimmer(); super.onDestroy() }

    /** Pull down at the top of the list to look again (a coral ring grows, then the skeletons pulse). Only watches touches. */
    private fun pullToRefresh() {
        var startY = -1f
        var active = false
        val trigger = Ui.dp(this, 96)
        val slop = Ui.dp(this, 16)
        scroll.setOnTouchListener { _, e ->
            when (e.actionMasked) {
                MotionEvent.ACTION_DOWN -> { startY = if (scroll.scrollY == 0) e.y else -1f; active = false }
                MotionEvent.ACTION_MOVE -> if (startY >= 0f && e.pointerCount == 1) {
                    val dy = e.y - startY
                    if (!active && dy > slop && scroll.scrollY == 0) active = true
                    if (active) indicator.set((dy / trigger).coerceIn(0f, 1f), 0f)
                }
                MotionEvent.ACTION_UP -> {
                    if (active && e.y - startY >= trigger) refresh()
                    indicator.set(0f, 0f); active = false; startY = -1f
                }
                MotionEvent.ACTION_CANCEL -> { indicator.set(0f, 0f); active = false; startY = -1f }
            }
            false
        }
    }

    private fun draw(r: Row, got: Map<String, Family.Latest>?) {
        val a = r.app
        if (!Family.runsHere(a, platform)) return
        val l = got?.get(a.key)
        r.skeleton?.visibility = View.GONE
        r.version.visibility = View.VISIBLE
        val have = installed(this, a)
        val st = Family.state(a, platform, got != null, l?.offer?.version, have)
        val newest = l?.offer?.version
        r.version.text = when (st) {
            Family.State.UNKNOWN -> getString(R.string.apps_checking)
            Family.State.NOT_PUBLISHED -> l?.why ?: getString(R.string.apps_not_published)
            Family.State.INSTALL -> getString(R.string.apps_latest, newest ?: "") + "\n" + getString(R.string.apps_current_none)
            Family.State.UPDATE, Family.State.UP_TO_DATE -> getString(R.string.apps_latest, newest ?: "") + "\n" + getString(R.string.apps_installed, have ?: "")
            Family.State.NOT_HERE -> ""
        }
        val offer = l?.offer
        val show = offer != null && (st == Family.State.UPDATE || st == Family.State.INSTALL)
        r.action.visibility = if (show) View.VISIBLE else View.GONE
        r.ok?.visibility = if (st == Family.State.UP_TO_DATE) View.VISIBLE else View.GONE
        r.action.text = getString(R.string.update_to, newest ?: "")
        r.action.setOnClickListener { if (offer != null) install(r, offer) }
        if (r.notes != null && r.notes.visibility == View.VISIBLE) showNotes(a)
    }

    private fun toggleNotes(a: Family.App) {
        val r = rows[a.key] ?: return
        val n = r.notes ?: return
        if (n.visibility == View.VISIBLE) {
            n.visibility = View.GONE
            r.notesButton?.let { it.text = getString(R.string.apps_details); ViewCompat.setStateDescription(it, getString(R.string.apps_collapsed)) }
            return
        }
        n.visibility = View.VISIBLE
        r.notesButton?.let { it.text = getString(R.string.apps_hide_details); ViewCompat.setStateDescription(it, getString(R.string.apps_expanded)) }
        n.text = getString(R.string.apps_checking)
        showNotes(a)
    }

    /** The granular facts, only when asked for: what it is, size, checksum, source, then the release notes. */
    private val notesCache = HashMap<String, List<Family.Entry>>()

    private fun showNotes(a: Family.App) {
        lifecycleScope.launch {
            val entries = notesCache[a.key] ?: try { feed().notes(a).also { notesCache[a.key] = it } } catch (e: Exception) { emptyList() }
            val n = rows[a.key]?.notes ?: return@launch
            val o = latest?.get(a.key)?.offer
            val facts = buildList {
                add(a.about)
                if (o != null) {
                    if (o.size > 0) add("Size: %.1f MB".format(o.size / 1048576.0))
                    if (o.sha256.isNotBlank()) add("SHA-256: ${o.sha256}")
                    add("Source: ${o.from}")
                }
            }.joinToString("\n")
            val notes = if (entries.isEmpty()) getString(R.string.apps_no_notes)
            else entries.joinToString("\n\n") { e ->
                "${e.version}${if (e.date.isNotBlank()) " · " + e.date else ""}\n${e.title}" + e.notes.joinToString("") { "\n• $it" }
            }
            n.text = facts + "\n\n" + notes
        }
    }

    /** Download (checked: size and SHA-256), then through UnknownAuto when it is on the phone, else Android's own installer. */
    private fun install(r: Row, o: AppReleases.Offer) {
        val route = UpdateRoute.choose(SettingsActivity.unknownAutoPresent(this), SettingsActivity.canInstall(this))
        if (route == UpdateRoute.Route.ASK_PERMISSION) {
            status.text = getString(R.string.apps_allow_install)
            try { Installer.askPermission(this) } catch (e: Exception) { /* the words above say where to go */ }
            return
        }
        r.action.isEnabled = false
        val label = r.action.text
        status.text = getString(R.string.apps_downloading, r.app.name, o.version)
        r.progress?.apply { progress = 0; visibility = View.VISIBLE }
        var lastPct = -1
        lifecycleScope.launch {
            try {
                val apk = SettingsActivity.releasesFor().download(o, File(cacheDir, "updates")) { n ->
                    val pct = if (o.size > 0) (n * 100 / o.size).toInt().coerceIn(0, 100) else 0
                    if (pct != lastPct) {
                        lastPct = pct
                        runOnUiThread {
                            r.progress?.progress = pct
                            r.action.text = getString(R.string.apps_downloading_pct, pct)
                        }
                    }
                }
                status.text = getString(if (route == UpdateRoute.Route.THROUGH_UNKNOWN_AUTO) R.string.apps_downloaded_auto else R.string.apps_downloaded, r.app.name, o.version)
                if (route == UpdateRoute.Route.THROUGH_UNKNOWN_AUTO) SettingsActivity.giveToUnknownAuto(this@AppsActivity, apk)
                else SettingsActivity.installApk(this@AppsActivity, apk)
            } catch (e: UpdateError) {
                status.text = e.message
            } catch (e: Exception) {
                status.text = getString(R.string.apps_failed, e.message ?: "")
            } finally { r.action.isEnabled = true; r.action.text = label; r.progress?.visibility = View.GONE }
        }
    }

    companion object {
        /** What this build runs on. A field so tests can look at the Windows table too. */
        @androidx.annotation.VisibleForTesting
        var platform: Family.Platform = Family.Platform.ANDROID
        private val platformName get() = if (platform == Family.Platform.ANDROID) "Android" else "Windows"

        /** Where the family's versions come from (the update feed on GitHub). Tests put a fake here: never GitHub. */
        @androidx.annotation.VisibleForTesting
        var feedFor: () -> FamilyFeed = { FamilySource(HttpBoardApi.defaultClient()) }
        private fun feed() = feedFor()

        /** The version of [a] on this phone: this app's own; others are not tracked (null), so they offer "Get". */
        @androidx.annotation.VisibleForTesting
        var installed: (android.content.Context, Family.App) -> String? = { c, a -> if (a.self) BoardActivity.appVersion(c).substringBefore('-') else null }

        fun intent(c: android.content.Context) = Intent(c, AppsActivity::class.java)
    }
}
