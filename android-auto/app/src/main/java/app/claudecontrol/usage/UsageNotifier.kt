package app.claudecontrol.usage

import android.Manifest
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.drawable.Icon
import android.os.Build
import androidx.core.net.toUri
import app.claudecontrol.Prefs
import app.claudecontrol.R
import app.claudecontrol.phone.BoardActivity
import app.claudecontrol.phone.SettingsActivity

/**
 * The usage notification: a quiet, ongoing one ("Usage" channel, low importance: no sound, no pop-up) with the
 * 5-hour ring and number as its status-bar icon, and separate alerts ("Usage alerts", high importance) at 70%
 * and 90%, once per limit window.
 */
object UsageNotifier {
    const val CHANNEL = "usage"
    const val CHANNEL_ALERTS = "usage-alerts"
    const val CHANNEL_NEEDS = "needs-you"
    const val GROUP_SESSIONS = "sessions"
    const val GROUP_USAGE = "usage-group"
    private const val TAG_NEEDS = "needs:"
    private const val ID_NEEDS = 4110
    const val ID = 4100
    private const val ID_ALERT_FH = 4101
    private const val ID_ALERT_SD = 4102

    @Volatile private var channelsFor: java.lang.ref.WeakReference<NotificationManager>? = null

    /** The channels only need creating once per process (keyed on the system's manager, so a fresh system, as in a test, gets them again). */
    private fun ensureChannels(ctx: Context) {
        val nm = ctx.getSystemService(NotificationManager::class.java) ?: return
        if (channelsFor?.get() === nm) return
        channels(ctx)
        channelsFor = java.lang.ref.WeakReference(nm)
    }

    fun channels(ctx: Context) {
        val nm = ctx.getSystemService(NotificationManager::class.java) ?: return
        // two groups in Android's notification settings: what needs you, and the usage readings
        nm.createNotificationChannelGroup(android.app.NotificationChannelGroup(GROUP_SESSIONS, ctx.getString(R.string.group_sessions)))
        nm.createNotificationChannelGroup(android.app.NotificationChannelGroup(GROUP_USAGE, ctx.getString(R.string.group_usage)))
        nm.createNotificationChannel(NotificationChannel(CHANNEL, ctx.getString(R.string.usage_channel), NotificationManager.IMPORTANCE_LOW).apply {
            description = ctx.getString(R.string.usage_channel_about)
            group = GROUP_USAGE
            setShowBadge(false)
        })
        nm.createNotificationChannel(NotificationChannel(CHANNEL_ALERTS, ctx.getString(R.string.usage_alerts_channel), NotificationManager.IMPORTANCE_HIGH).apply {
            description = ctx.getString(R.string.usage_alerts_channel_about)
            group = GROUP_USAGE
        })
        nm.createNotificationChannel(NotificationChannel(CHANNEL_NEEDS, ctx.getString(R.string.needs_channel), NotificationManager.IMPORTANCE_HIGH).apply {
            description = ctx.getString(R.string.needs_channel_about)
            group = GROUP_SESSIONS
            enableVibration(true)
        })
    }

    /** May this app post notifications at all (Android 13+ asks; the person can also turn them off in settings). */
    fun allowed(ctx: Context): Boolean {
        if (Build.VERSION.SDK_INT >= 33 &&
            ctx.checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) return false
        return ctx.getSystemService(NotificationManager::class.java)?.areNotificationsEnabled() == true
    }

    /** Opens the board in this app (Claude Control itself, no longer the browser or the web app) at
     *  [fragment]; until a board is linked, opens Settings to link one. */
    fun open(ctx: Context, prefs: Prefs, fragment: String, request: Int): PendingIntent {
        val i = if (prefs.linked) Intent(Intent.ACTION_VIEW, (prefs.boardUrl + fragment).toUri(), ctx, BoardActivity::class.java)
        else Intent(ctx, SettingsActivity::class.java)
        i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        return PendingIntent.getActivity(ctx, request, i, PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
    }

    private fun dark(ctx: Context) = app.claudecontrol.phone.Ui.isNight(ctx)

    fun build(ctx: Context, prefs: Prefs, v: UsageView): Notification {
        val r = v.reading
        val size = (24 * ctx.resources.displayMetrics.density).toInt().coerceAtLeast(24)
        val title = if (r != null) UsageText.title(r) + if (v.greyed) " (last known)" else "" else ctx.getString(R.string.usage_title)
        val line = if (r != null && v.problem == null && !v.old) UsageText.line(r) else v.status
        val big = buildString {
            if (r != null) append(UsageText.detail(r, v.now)).append('\n')
            append(v.status)
        }
        val b = Notification.Builder(ctx, CHANNEL)
            .setSmallIcon(Icon.createWithBitmap(RingArt.statusIcon(size, r?.fh?.pct)))
            .setColor(BoardColours.of(v.band(r?.fh), dark(ctx)))
            .setContentTitle(title)
            .setContentText(line)
            .setStyle(Notification.BigTextStyle().bigText(big))
            .setOngoing(true)
            .setOnlyAlertOnce(true)
            .setCategory(Notification.CATEGORY_STATUS)
            .setShowWhen(v.readAtMs > 0)
            .setWhen(if (v.readAtMs > 0) v.readAtMs else System.currentTimeMillis())
            .setContentIntent(open(ctx, prefs, "", 1))
            .addAction(Notification.Action.Builder(null, ctx.getString(R.string.usage_open), open(ctx, prefs, "#usage", 2)).build())
            .setVisibility(Notification.VISIBILITY_PRIVATE)
            .setPublicVersion(Notification.Builder(ctx, CHANNEL).setSmallIcon(R.drawable.ic_ring).setContentTitle(title).build())
        return b.build()
    }

    /** Show, update or remove the ongoing notification to match the settings. */
    fun update(ctx: Context, prefs: Prefs, v: UsageView) {
        val nm = ctx.getSystemService(NotificationManager::class.java) ?: return
        if (!prefs.usageNotify || !allowed(ctx)) {
            nm.cancel(ID)
            return
        }
        ensureChannels(ctx)
        nm.notify(ID, build(ctx, prefs, v))
    }

    fun alert(ctx: Context, prefs: Prefs, a: UsageAlerts.Alert, nowSec: Double) {
        if (!allowed(ctx)) return
        ensureChannels(ctx)
        val n = Notification.Builder(ctx, CHANNEL_ALERTS)
            .setSmallIcon(R.drawable.ic_ring)
            .setColor(BoardColours.of(if (a.level >= 90) Band.NEED else Band.WARN, dark(ctx)))
            .setContentTitle(a.title)
            .setContentText(a.body(nowSec))
            .setStyle(Notification.BigTextStyle().bigText(a.body(nowSec)))
            .setAutoCancel(true)
            .setCategory(Notification.CATEGORY_STATUS)
            .setContentIntent(open(ctx, prefs, "#usage", 3))
            .build()
        ctx.getSystemService(NotificationManager::class.java)?.notify(if (a.key.startsWith("fh")) ID_ALERT_FH else ID_ALERT_SD, n)
    }

    /** one notification per session that started waiting on you; an answered one is taken back. */
    fun needs(ctx: Context, prefs: Prefs, c: NeedsAlerts.Change) {
        val nm = ctx.getSystemService(NotificationManager::class.java) ?: return
        for (k in c.gone) nm.cancel(TAG_NEEDS + k, ID_NEEDS)
        if (c.new.isEmpty() || !allowed(ctx)) return
        ensureChannels(ctx)
        for (w in c.new) {
            val b = androidx.core.app.NotificationCompat.Builder(ctx, CHANNEL_NEEDS)
                .setSmallIcon(R.drawable.ic_dot)
                .setColor(BoardColours.of(Band.NEED, dark(ctx)))
                .setContentTitle(NeedsAlerts.title(w))
                .setContentText(NeedsAlerts.body(w))
                .setStyle(androidx.core.app.NotificationCompat.BigTextStyle().bigText(NeedsAlerts.body(w)))
                .setAutoCancel(true)
                .setCategory(androidx.core.app.NotificationCompat.CATEGORY_REMINDER)
                .setContentIntent(open(ctx, prefs, NeedsAlerts.fragment(w), 10 + (w.key.hashCode() and 0xffff)))
            // the same alert shows on the car screen and opens that session's pane (needs the board's tmux name)
            app.claudecontrol.car.CarLines.validTmux(w.tmux)?.let { t ->
                b.extend(app.claudecontrol.car.CarAlerts.extender(ctx, t, NeedsAlerts.title(w), NeedsAlerts.carBody(w)))
            }
            val n = b.build()
            nm.notify(TAG_NEEDS + w.key, ID_NEEDS, n)
        }
    }

    fun cancel(ctx: Context) {
        ctx.getSystemService(NotificationManager::class.java)?.cancel(ID)
    }
}
