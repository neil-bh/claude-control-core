package app.claudecontrol.glance

import android.appwidget.AppWidgetManager
import android.appwidget.AppWidgetProvider
import android.content.ComponentName
import android.content.Context
import android.os.Build
import android.util.SizeF
import android.view.View
import android.widget.RemoteViews
import app.claudecontrol.Prefs
import app.claudecontrol.R
import app.claudecontrol.api.SessionState
import app.claudecontrol.usage.Band
import app.claudecontrol.usage.BoardColours
import app.claudecontrol.usage.UsageNotifier
import app.claudecontrol.usage.UsageSchedule
import app.claudecontrol.usage.UsageText
import app.claudecontrol.usage.UsageView
import app.claudecontrol.usage.UsageWidgets

/**
 * six more home-screen widgets for the owner's sessions. They share the usage widgets' refresh (UsageWorker: no
 * polling of their own) and draw from what it keeps: the usage answer (who is waiting, the two rings) and a small digest
 * of the board's /api/state (session names and states, the last events, the server's power). Only names, states and times
 * are ever kept or drawn: no task, request, reply or command text, so a widget never shows more than the usage ones do.
 */
enum class GlanceKind(val provider: Class<out AppWidgetProvider>, val needsState: Boolean) {
    NEEDS(GlanceNeeds::class.java, false),
    SESSIONS(GlanceSessions::class.java, true),
    REPLY(GlanceReply::class.java, true),
    FEED(GlanceFeed::class.java, true),
    STRIP(GlanceStrip::class.java, false),
    SERVER(GlanceDell::class.java, true),
}

abstract class GlanceProvider(private val kind: GlanceKind) : AppWidgetProvider() {
    override fun onUpdate(ctx: Context, m: AppWidgetManager, ids: IntArray) = GlanceWidgets.placed(ctx, m, ids, kind)
    override fun onEnabled(ctx: Context) = UsageSchedule.apply(ctx)
    override fun onDisabled(ctx: Context) = UsageSchedule.apply(ctx)
}

/** Needs you (2x2): how many sessions wait for you and the first three by name. */
class GlanceNeeds : GlanceProvider(GlanceKind.NEEDS)
/** Sessions (4x3): up to five sessions with a status dot. */
class GlanceSessions : GlanceProvider(GlanceKind.SESSIONS)
/** Quick reply (3x1): one tap into the session that needs you, else the busiest. */
class GlanceReply : GlanceProvider(GlanceKind.REPLY)
/** Live feed (4x2): the last three events in plain words. */
class GlanceFeed : GlanceProvider(GlanceKind.FEED)
/** Usage strip (4x1): both rings and their reset countdowns. */
class GlanceStrip : GlanceProvider(GlanceKind.STRIP)
/** Server (2x2): power hold or idle, how many sessions are busy, whether the board is reachable.
 *  The class keeps its first name: Android ties placed widgets to it, so renaming it would remove them from home screens. */
class GlanceDell : GlanceProvider(GlanceKind.SERVER)

object GlanceWidgets {
    private val GREEN = 0xFF2E9B63.toInt() to 0xFF4FC98A.toInt()

    fun ids(ctx: Context, kind: GlanceKind): IntArray =
        AppWidgetManager.getInstance(ctx)?.getAppWidgetIds(ComponentName(ctx, kind.provider)) ?: IntArray(0)

    /** How many glance widgets are placed (the usage worker runs while any widget exists). */
    fun count(ctx: Context): Int = GlanceKind.entries.sumOf { ids(ctx, it).size }

    /** Is a widget that needs the board's state digest (not only the usage answer) placed? */
    fun needsState(ctx: Context): Boolean = GlanceKind.entries.any { it.needsState && ids(ctx, it).isNotEmpty() }

    fun placed(ctx: Context, m: AppWidgetManager, ids: IntArray, kind: GlanceKind) {
        val prefs = Prefs(ctx)
        val v = UsageView.load(prefs)
        val g = GlanceView.load(prefs, v)
        for (id in ids) m.updateAppWidget(id, responsive(ctx, prefs, kind, v, g))
        UsageSchedule.apply(ctx)
        UsageSchedule.now(ctx)
    }

    fun updateAll(ctx: Context, prefs: Prefs, v: UsageView) {
        val m = AppWidgetManager.getInstance(ctx) ?: return
        val g = GlanceView.load(prefs, v)
        for (k in GlanceKind.entries) ids(ctx, k).forEach { m.updateAppWidget(it, responsive(ctx, prefs, k, v, g)) }
    }

    /** The default look (every row): what Android 11 and older always get, and the fallback on newer ones. */
    fun build(ctx: Context, prefs: Prefs, kind: GlanceKind, v: UsageView, g: GlanceView): RemoteViews =
        build(ctx, prefs, kind, v, g, WidgetSizing.maxRows(kind))

    /** One drawing per height step on Android 12+ (the launcher picks the one that fits); a single drawing otherwise. */
    fun responsive(ctx: Context, prefs: Prefs, kind: GlanceKind, v: UsageView, g: GlanceView): RemoteViews {
        val steps = WidgetSizing.breakpoints(kind)
        if (Build.VERSION.SDK_INT < 31 || steps.isEmpty()) return build(ctx, prefs, kind, v, g)
        val map = LinkedHashMap<SizeF, RemoteViews>()
        for (h in steps) map[SizeF(MIN_WIDTH_DP, maxOf(h.toFloat(), MIN_HEIGHT_DP))] =
            build(ctx, prefs, kind, v, g, WidgetSizing.rows(kind, h.toFloat()))
        return RemoteViews(map)
    }

    // the smallest a resizable widget can be made (minResizeWidth/Height in res/xml)
    private const val MIN_WIDTH_DP = 110f
    private const val MIN_HEIGHT_DP = 40f

    private fun build(ctx: Context, prefs: Prefs, kind: GlanceKind, v: UsageView, g: GlanceView, rows: Int): RemoteViews = when (kind) {
        GlanceKind.NEEDS -> needs(ctx, prefs, v, g, rows)
        GlanceKind.SESSIONS -> sessions(ctx, prefs, g, rows)
        GlanceKind.REPLY -> reply(ctx, prefs, v, g)
        GlanceKind.FEED -> feed(ctx, prefs, g, rows)
        GlanceKind.STRIP -> strip(ctx, prefs, v)
        GlanceKind.SERVER -> server(ctx, prefs, v, g)
    }

    // ---- drawing helpers -------------------------------------------------------------------------------------

    private fun text(ctx: Context, rv: RemoteViews, id: Int, s: String, greyed: Boolean = false, muted: Boolean = false) {
        rv.setTextViewText(id, s)
        UsageWidgets.colour(ctx, rv, id, "setTextColor", if (greyed || muted) UsageWidgets.MUTED else UsageWidgets.FG)
    }

    private fun show(rv: RemoteViews, id: Int, on: Boolean) = rv.setViewVisibility(id, if (on) View.VISIBLE else View.GONE)

    private fun dotColour(ctx: Context, rv: RemoteViews, id: Int, pair: Pair<Int, Int>) =
        UsageWidgets.colour(ctx, rv, id, "setColorFilter", pair)

    private fun band(b: Band) = BoardColours.of(b, false) to BoardColours.of(b, true)

    private fun stateDot(s: SessionState, greyed: Boolean): Pair<Int, Int> = when {
        greyed -> band(Band.IDLE)
        s == SessionState.NEEDS_INPUT -> band(Band.NEED)
        s == SessionState.WORKING -> GREEN
        else -> band(Band.IDLE)
    }

    private fun open(ctx: Context, prefs: Prefs, fragment: String, request: Int) = UsageNotifier.open(ctx, prefs, fragment, request)

    private fun status(ctx: Context, rv: RemoteViews, s: String) = text(ctx, rv, R.id.status, s, muted = true)

    // ---- Needs you -------------------------------------------------------------------------------------------

    private val needRows = intArrayOf(R.id.need_row_1, R.id.need_row_2, R.id.need_row_3)
    private val needDots = intArrayOf(R.id.need_dot_1, R.id.need_dot_2, R.id.need_dot_3)
    private val needNames = intArrayOf(R.id.need_name_1, R.id.need_name_2, R.id.need_name_3)

    fun needs(ctx: Context, prefs: Prefs, v: UsageView, g: GlanceView, rows: Int = needRows.size): RemoteViews {
        val rv = RemoteViews(ctx.packageName, R.layout.widget_needs)
        val r = v.reading
        val list = r?.waiting.orEmpty().take(rows)
        val n = r?.needs ?: 0
        rv.setTextViewText(R.id.needs_count, if (r == null) "" else n.toString())
        UsageWidgets.colour(ctx, rv, R.id.needs_count, "setTextColor", band(if (n > 0 && !v.greyed) Band.NEED else Band.IDLE))
        for (i in needRows.indices) {
            val w = list.getOrNull(i)
            show(rv, needRows[i], w != null)
            if (w != null) {
                text(ctx, rv, needNames[i], w.project, v.greyed)
                dotColour(ctx, rv, needDots[i], band(if (v.greyed) Band.IDLE else Band.NEED))
                rv.setOnClickPendingIntent(needRows[i], open(ctx, prefs, GlanceText.fragment(w.project), 210 + i))
            }
        }
        val empty = when {
            r == null -> v.problem?.short ?: "Reading…"
            n <= 0 -> "Nobody is waiting on you"
            list.isEmpty() -> "$n waiting"
            else -> null
        }
        show(rv, R.id.needs_empty, empty != null)
        if (empty != null) text(ctx, rv, R.id.needs_empty, empty, v.greyed)
        status(ctx, rv, v.status)
        rv.setContentDescription(R.id.root, if (r == null) "Needs you: ${v.status}" else UsageText.waitingLine(r))
        rv.setOnClickPendingIntent(R.id.root, open(ctx, prefs, "", 200))
        return rv
    }

    // ---- Sessions --------------------------------------------------------------------------------------------

    private val sRows = intArrayOf(R.id.sess_row_1, R.id.sess_row_2, R.id.sess_row_3, R.id.sess_row_4, R.id.sess_row_5)
    private val sDots = intArrayOf(R.id.sess_dot_1, R.id.sess_dot_2, R.id.sess_dot_3, R.id.sess_dot_4, R.id.sess_dot_5)
    private val sNames = intArrayOf(R.id.sess_name_1, R.id.sess_name_2, R.id.sess_name_3, R.id.sess_name_4, R.id.sess_name_5)
    private val sStates = intArrayOf(R.id.sess_state_1, R.id.sess_state_2, R.id.sess_state_3, R.id.sess_state_4, R.id.sess_state_5)

    fun sessions(ctx: Context, prefs: Prefs, g: GlanceView, rows: Int = sRows.size): RemoteViews {
        val rv = RemoteViews(ctx.packageName, R.layout.widget_sessions)
        val d = g.digest
        val list = d?.sessions.orEmpty().take(rows)
        rv.setTextViewText(R.id.sess_count, if (d == null) "" else GlanceText.counts(d))
        UsageWidgets.colour(ctx, rv, R.id.sess_count, "setTextColor", band(if (g.greyed) Band.IDLE else Band.ACCENT))
        for (i in sRows.indices) {
            val s = list.getOrNull(i)
            val message = i == 0 && s == null // the first row carries "Reading…", the problem, or "No sessions running"
            show(rv, sRows[i], s != null || message)
            show(rv, sDots[i], s != null)
            show(rv, sStates[i], s != null)
            if (s != null) {
                text(ctx, rv, sNames[i], s.title, g.greyed)
                text(ctx, rv, sStates[i], GlanceText.stateWords(s.state), muted = true)
                dotColour(ctx, rv, sDots[i], stateDot(s.state, g.greyed))
                rv.setOnClickPendingIntent(sRows[i], open(ctx, prefs, GlanceText.fragment(s.project), 230 + i))
            } else if (message) {
                text(ctx, rv, sNames[i], if (d != null && g.problem == null) "No sessions running" else g.status, muted = true)
            }
        }
        status(ctx, rv, g.status)
        rv.setContentDescription(R.id.root, "Sessions: " + (d?.let { GlanceText.counts(it) } ?: g.status))
        rv.setOnClickPendingIntent(R.id.root, open(ctx, prefs, "", 220))
        return rv
    }

    // ---- Quick reply -----------------------------------------------------------------------------------------

    fun reply(ctx: Context, prefs: Prefs, v: UsageView, g: GlanceView): RemoteViews {
        val rv = RemoteViews(ctx.packageName, R.layout.widget_reply)
        val t = GlanceText.replyTarget(v.reading, g.digest)
        val name: String
        val fragment: String
        when {
            t != null -> {
                name = t.name
                fragment = GlanceText.fragment(t.project)
                text(ctx, rv, R.id.reply_hint, v.problem?.short ?: if (t.waiting) "Needs you · reply to" else "Talk to", muted = true)
            }
            else -> {
                name = v.problem?.short ?: if (g.digest == null) "Reading…" else "No session running"
                fragment = ""
                text(ctx, rv, R.id.reply_hint, "Claude Control", muted = true)
            }
        }
        text(ctx, rv, R.id.reply_name, name, v.greyed && t == null)
        val tap = open(ctx, prefs, fragment, 240)
        rv.setOnClickPendingIntent(R.id.root, tap)
        rv.setOnClickPendingIntent(R.id.reply_open, tap)
        rv.setOnClickPendingIntent(R.id.reply_go, open(ctx, prefs, fragment, 241))
        rv.setContentDescription(R.id.root, if (t != null) "Reply to ${t.name}" else "Open Claude Control: $name")
        return rv
    }

    // ---- Live feed -------------------------------------------------------------------------------------------

    private val fRows = intArrayOf(R.id.feed_row_1, R.id.feed_row_2, R.id.feed_row_3)
    private val fTimes = intArrayOf(R.id.feed_time_1, R.id.feed_time_2, R.id.feed_time_3)
    private val fTexts = intArrayOf(R.id.feed_text_1, R.id.feed_text_2, R.id.feed_text_3)

    fun feed(ctx: Context, prefs: Prefs, g: GlanceView, rows: Int = fRows.size): RemoteViews {
        val rv = RemoteViews(ctx.packageName, R.layout.widget_feed)
        val d = g.digest
        val list = d?.events.orEmpty().take(rows)
        for (i in fRows.indices) {
            val e = list.getOrNull(i)
            val message = i == 0 && e == null
            show(rv, fRows[i], e != null || message)
            show(rv, fTimes[i], e != null)
            if (e != null) {
                text(ctx, rv, fTimes[i], UsageText.at(e.ts), muted = true)
                text(ctx, rv, fTexts[i], GlanceText.event(e), g.greyed)
                rv.setOnClickPendingIntent(fRows[i], open(ctx, prefs, GlanceText.fragment(e.project), 260 + i))
            } else if (message) {
                text(ctx, rv, fTexts[i], if (d != null && g.problem == null) "Nothing has happened lately" else g.status, muted = true)
            }
        }
        status(ctx, rv, g.status)
        rv.setContentDescription(R.id.root, "Latest: " + (list.firstOrNull()?.let { GlanceText.event(it) } ?: g.status))
        rv.setOnClickPendingIntent(R.id.root, open(ctx, prefs, "", 250))
        return rv
    }

    // ---- Usage strip -----------------------------------------------------------------------------------------

    fun strip(ctx: Context, prefs: Prefs, v: UsageView): RemoteViews {
        val rv = RemoteViews(ctx.packageName, R.layout.widget_strip)
        val r = v.reading
        for ((w, k, name, far) in listOf(Quad(r?.fh, "fh", "5-hour", false), Quad(r?.sd, "sd", "Weekly", true))) {
            val arc = if (k == "fh") R.id.arc_fh else R.id.arc_sd
            val pct = if (k == "fh") R.id.pct_fh else R.id.pct_sd
            UsageWidgets.ring(ctx, rv, v, w, arc, pct, 44)
            val a = if (k == "fh") R.id.strip_a_fh else R.id.strip_a_sd
            val b = if (k == "fh") R.id.strip_b_fh else R.id.strip_b_sd
            if (w?.reset != null) {
                text(ctx, rv, a, name + " · " + UsageText.at(w.reset, far), v.greyed)
                text(ctx, rv, b, v.problem?.short ?: GlanceText.countdown(w.reset, v.now), muted = true) // a countdown from old numbers would mislead
            } else {
                text(ctx, rv, a, name, v.greyed)
                text(ctx, rv, b, v.problem?.short ?: if (r == null) "Reading…" else "no reading", muted = true)
            }
            rv.setOnClickPendingIntent(if (k == "fh") R.id.ring_fh else R.id.ring_sd, open(ctx, prefs, "#usage", 271))
        }
        rv.setContentDescription(R.id.root, (r?.let { UsageText.title(it) + ". " } ?: "") + v.status)
        rv.setOnClickPendingIntent(R.id.root, open(ctx, prefs, "#usage", 270))
        return rv
    }

    private data class Quad(val w: app.claudecontrol.usage.UsageWindow?, val k: String, val name: String, val far: Boolean)

    // ---- server ------------------------------------------------------------------------------------------------

    fun server(ctx: Context, prefs: Prefs, v: UsageView, g: GlanceView): RemoteViews {
        val rv = RemoteViews(ctx.packageName, R.layout.widget_server)
        val d = g.digest
        val nowSec = v.now
        // power
        text(ctx, rv, R.id.server_power, if (d == null) "Power: no reading yet" else GlanceText.power(d.power, nowSec), g.greyed)
        dotColour(ctx, rv, R.id.server_dot_power, when {
            d?.power == null || g.greyed -> band(Band.IDLE)
            GlanceText.powerQuiet(d.power) -> band(Band.WARN)
            else -> GREEN
        })
        // sessions
        text(ctx, rv, R.id.server_sessions, d?.let { GlanceText.counts(it).replaceFirstChar(Char::uppercase) } ?: "Sessions: no reading yet", g.greyed)
        dotColour(ctx, rv, R.id.server_dot_sessions, when {
            d == null || g.greyed -> band(Band.IDLE)
            d.waiting > 0 -> band(Band.NEED)
            d.working > 0 -> GREEN
            else -> band(Band.IDLE)
        })
        // the board
        val reachable = v.problem == null
        text(ctx, rv, R.id.server_board, if (reachable) "Claude Control reachable" else v.problem!!.short, !reachable)
        dotColour(ctx, rv, R.id.server_dot_board, if (reachable && !g.greyed) GREEN else band(Band.NEED))
        status(ctx, rv, g.status)
        rv.setContentDescription(R.id.root, "server: " + (d?.let { GlanceText.power(it.power, nowSec) } ?: "no reading") + ". " + g.status)
        rv.setOnClickPendingIntent(R.id.root, open(ctx, prefs, "", 280))
        return rv
    }
}
