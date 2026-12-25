package app.claudecontrol.usage

import android.appwidget.AppWidgetManager
import android.appwidget.AppWidgetProvider
import android.content.ComponentName
import android.content.Context
import android.content.res.Configuration
import android.os.Build
import android.widget.RemoteViews
import app.claudecontrol.Prefs
import app.claudecontrol.R

/** The small (2x1) usage widget: the 5-hour ring with its %, the weekly % beside it. */
class UsageWidgetSmall : AppWidgetProvider() {
    override fun onUpdate(ctx: Context, m: AppWidgetManager, ids: IntArray) = UsageWidgets.placed(ctx, m, ids, small = true)
    override fun onEnabled(ctx: Context) = UsageSchedule.apply(ctx)
    override fun onDisabled(ctx: Context) = UsageSchedule.apply(ctx)
}

/** The medium (4x2) usage widget: both rings with their resets, who is waiting, the fullest context, when it was read. */
class UsageWidgetMedium : AppWidgetProvider() {
    override fun onUpdate(ctx: Context, m: AppWidgetManager, ids: IntArray) = UsageWidgets.placed(ctx, m, ids, small = false)
    override fun onEnabled(ctx: Context) = UsageSchedule.apply(ctx)
    override fun onDisabled(ctx: Context) = UsageSchedule.apply(ctx)
}

object UsageWidgets {
    internal val FG = 0xFF10131C.toInt() to 0xFFEEF0F6.toInt()
    internal val MUTED = 0xFF5D6475.toInt() to 0xFF9AA3B8.toInt()

    fun count(ctx: Context): Int {
        val m = AppWidgetManager.getInstance(ctx) ?: return 0
        return m.getAppWidgetIds(ComponentName(ctx, UsageWidgetSmall::class.java)).size +
            m.getAppWidgetIds(ComponentName(ctx, UsageWidgetMedium::class.java)).size +
            app.claudecontrol.glance.GlanceWidgets.count(ctx)
    }

    /** A widget was placed or the launcher asked: draw what is known now, then fetch a fresh reading. */
    fun placed(ctx: Context, m: AppWidgetManager, ids: IntArray, small: Boolean) {
        val prefs = Prefs(ctx)
        val v = UsageView.load(prefs)
        for (id in ids) m.updateAppWidget(id, if (small) small(ctx, prefs, v) else medium(ctx, prefs, v))
        UsageSchedule.apply(ctx)
        UsageSchedule.now(ctx)
    }

    fun updateAll(ctx: Context, prefs: Prefs, v: UsageView) {
        val m = AppWidgetManager.getInstance(ctx) ?: return
        m.getAppWidgetIds(ComponentName(ctx, UsageWidgetSmall::class.java)).forEach { m.updateAppWidget(it, small(ctx, prefs, v)) }
        m.getAppWidgetIds(ComponentName(ctx, UsageWidgetMedium::class.java)).forEach { m.updateAppWidget(it, medium(ctx, prefs, v)) }
    }

    private fun dark(ctx: Context) = (ctx.resources.configuration.uiMode and Configuration.UI_MODE_NIGHT_MASK) == Configuration.UI_MODE_NIGHT_YES

    /** A colour that follows the home screen's light or dark theme (Android 12+ picks at draw time; older ones get today's). */
    internal fun colour(ctx: Context, rv: RemoteViews, id: Int, method: String, pair: Pair<Int, Int>) {
        if (Build.VERSION.SDK_INT >= 31) rv.setColorInt(id, method, pair.first, pair.second)
        else rv.setInt(id, method, if (dark(ctx)) pair.second else pair.first)
    }

    internal fun ring(ctx: Context, rv: RemoteViews, v: UsageView, w: UsageWindow?, arc: Int, pct: Int, sizeDp: Int) {
        // drawn at twice the layout size so it stays sharp when the launcher stretches the widget
        val px = (sizeDp * 2 * ctx.resources.displayMetrics.density).toInt().coerceAtLeast(32)
        rv.setImageViewBitmap(arc, RingArt.ring(px, w?.pct, track = false, stroke = px / 7.5f, round = true))
        val band = v.band(w)
        colour(ctx, rv, arc, "setColorFilter", BoardColours.of(band, false) to BoardColours.of(band, true))
        rv.setTextViewText(pct, w?.pct?.let { if (it >= 100) "!" else Math.round(it).toString() } ?: "–")
        colour(ctx, rv, pct, "setTextColor", if (v.greyed) MUTED else FG)
    }

    fun small(ctx: Context, prefs: Prefs, v: UsageView): RemoteViews {
        val rv = RemoteViews(ctx.packageName, R.layout.widget_usage_small)
        val r = v.reading
        ring(ctx, rv, v, r?.fh, R.id.arc_fh, R.id.pct_fh, 56)
        rv.setTextViewText(R.id.wk, "wk " + UsageText.pct(r?.sd?.pct))
        colour(ctx, rv, R.id.wk, "setTextColor", if (v.greyed) MUTED else FG)
        rv.setTextViewText(R.id.status, when {
            v.problem != null -> v.problem.short
            r?.fh?.reset != null && !v.greyed -> "resets " + UsageText.at(r.fh.reset)
            else -> v.status
        })
        rv.setContentDescription(R.id.root, (r?.let { UsageText.title(it) + ". " } ?: "") + v.status)
        clicks(ctx, prefs, rv, listOf(R.id.ring_fh))
        return rv
    }

    fun medium(ctx: Context, prefs: Prefs, v: UsageView): RemoteViews {
        val rv = RemoteViews(ctx.packageName, R.layout.widget_usage_medium)
        val r = v.reading
        for ((w, ids, name, far) in listOf(
            Slot(r?.fh, intArrayOf(R.id.arc_fh, R.id.pct_fh, R.id.name_fh, R.id.reset_fh, R.id.pace_fh), "5-hour", false),
            Slot(r?.sd, intArrayOf(R.id.arc_sd, R.id.pct_sd, R.id.name_sd, R.id.reset_sd, R.id.pace_sd), "Weekly", true),
        )) {
            ring(ctx, rv, v, w, ids[0], ids[1], 64)
            rv.setTextViewText(ids[2], name)
            rv.setTextViewText(ids[3], w?.reset?.let { "resets " + UsageText.at(it, far) } ?: "no reading")
            rv.setTextViewText(ids[4], pace(w, far))
            colour(ctx, rv, ids[3], "setTextColor", if (v.greyed) MUTED else FG)
        }
        rv.setTextViewText(R.id.waiting, r?.let { UsageText.waitingLine(it) } ?: "")
        rv.setTextViewText(R.id.busiest, r?.let { UsageText.busiestLine(it) } ?: "")
        colour(ctx, rv, R.id.waiting, "setTextColor", if (v.greyed) MUTED else FG)
        colour(ctx, rv, R.id.busiest, "setTextColor", if (v.greyed) MUTED else FG)
        rv.setTextViewText(R.id.status, v.status)
        clicks(ctx, prefs, rv, listOf(R.id.ring_fh, R.id.ring_sd))
        return rv
    }

    /** "limit ≈ 20:55", "≈ 62% at reset", or nothing yet. */
    fun pace(w: UsageWindow?, far: Boolean): String = when {
        w == null -> ""
        w.eta != null -> "limit ≈ " + UsageText.at(w.eta, far)
        w.atReset != null -> "≈ ${Math.round(w.atReset)}% at reset"
        else -> ""
    }

    private fun clicks(ctx: Context, prefs: Prefs, rv: RemoteViews, rings: List<Int>) {
        rv.setOnClickPendingIntent(R.id.root, UsageNotifier.open(ctx, prefs, "", 10))
        for (id in rings) rv.setOnClickPendingIntent(id, UsageNotifier.open(ctx, prefs, "#usage", 11))
    }

    private data class Slot(val w: UsageWindow?, val ids: IntArray, val name: String, val far: Boolean)
}
