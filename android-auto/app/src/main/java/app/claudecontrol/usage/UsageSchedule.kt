package app.claudecontrol.usage

import android.content.Context
import android.os.BatteryManager
import android.os.PowerManager
import android.util.Log
import androidx.work.Constraints
import androidx.work.CoroutineWorker
import androidx.work.ExistingPeriodicWorkPolicy
import androidx.work.ExistingWorkPolicy
import androidx.work.OneTimeWorkRequestBuilder
import androidx.work.PeriodicWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.WorkerParameters
import androidx.work.workDataOf
import app.claudecontrol.Prefs
import app.claudecontrol.api.BoardApi
import app.claudecontrol.api.HttpBoardApi
import app.claudecontrol.glance.GlanceFetch
import app.claudecontrol.glance.GlanceWidgets
import kotlinx.coroutines.flow.first
import java.util.concurrent.TimeUnit

/** One refresh of the usage reading: fetch, keep, then redraw the notification and every widget and give due alerts. */
object UsageRefresh {
    /** How the refresh reaches the board. Tests put a fake here so nothing leaves the machine. */
    @androidx.annotation.VisibleForTesting
    var apiFor: (Prefs) -> BoardApi = { p -> HttpBoardApi({ p.boardUrl }) }

    suspend fun run(ctx: Context, nowMs: Long = System.currentTimeMillis(), api: BoardApi? = null): UsageView {
        val prefs = Prefs(ctx)
        val board = api ?: apiFor(prefs)
        val out = UsageFetch.run(prefs, board, nowMs)
        // the sessions, feed, server and reply widgets also want the board's session list: one more call in this same run
        if (GlanceWidgets.needsState(ctx)) GlanceFetch.run(prefs, board, nowMs)
        redraw(ctx, prefs, out.view)
        for (a in out.alerts) UsageNotifier.alert(ctx, prefs, a, nowMs / 1000.0)
        out.needs?.let { UsageNotifier.needs(ctx, prefs, it) }
        return out.view
    }

    /** Redraw from what is kept, without asking the board (a setting changed). */
    fun redraw(ctx: Context, prefs: Prefs = Prefs(ctx), view: UsageView = UsageView.load(prefs)) {
        UsageNotifier.update(ctx, prefs, view)
        UsageWidgets.updateAll(ctx, prefs, view)
        GlanceWidgets.updateAll(ctx, prefs, view)
    }
}

/**
 * When the reading is refreshed. Android lets background work run every 15 minutes at the most often (WorkManager's
 * floor), and that is the default. "Every minute while the screen is on or charging" chains one-off jobs a minute
 * apart for as long as either holds, with no foreground service: the chain starts at the next 15-minute run, when
 * the phone is plugged in, or when the app's own screen is opened, and stops when the screen goes off unplugged.
 */
object UsageSchedule {
    private const val PERIODIC = "usage-periodic"
    private const val NOW = "usage-now"
    private const val FAST = "usage-fast"
    private const val CHARGING = "usage-charging"
    private const val KIND = "kind"
    private const val TAG = "CCCC-usage"

    /** Is anything on that needs the reading: the notification, the alerts (usage or "needs you"), or a widget. */
    fun wanted(prefs: Prefs, widgets: Int): Boolean = prefs.usageNotify || prefs.usageAlerts || prefs.needsAlerts || widgets > 0

    private fun wm(ctx: Context): WorkManager? = try {
        WorkManager.getInstance(ctx)
    } catch (e: IllegalStateException) {
        Log.w(TAG, "WorkManager unavailable", e)
        null
    }

    /** Match the scheduled work to the settings and widgets. Safe to call any time. */
    fun apply(ctx: Context) {
        val prefs = Prefs(ctx)
        val w = wm(ctx) ?: return
        if (!wanted(prefs, UsageWidgets.count(ctx))) {
            listOf(PERIODIC, NOW, FAST, CHARGING).forEach(w::cancelUniqueWork)
            UsageNotifier.cancel(ctx)
            return
        }
        w.enqueueUniquePeriodicWork(PERIODIC, ExistingPeriodicWorkPolicy.KEEP,
            PeriodicWorkRequestBuilder<UsageWorker>(15, TimeUnit.MINUTES).setInputData(workDataOf(KIND to PERIODIC)).build())
        if (prefs.usageFast) whenPlugged(ctx, w) else listOf(FAST, CHARGING).forEach(w::cancelUniqueWork)
    }

    /** Refresh as soon as possible (a widget was placed, a setting turned on, the app's screen opened). */
    fun now(ctx: Context) {
        wm(ctx)?.enqueueUniqueWork(NOW, ExistingWorkPolicy.REPLACE,
            OneTimeWorkRequestBuilder<UsageWorker>().setInputData(workDataOf(KIND to NOW)).build())
    }

    private fun whenPlugged(ctx: Context, w: WorkManager) {
        if (charging(ctx)) return // it would run at once, and again after it: the minute chain covers charging
        w.enqueueUniqueWork(CHARGING, ExistingWorkPolicy.KEEP, OneTimeWorkRequestBuilder<UsageWorker>()
            .setConstraints(Constraints.Builder().setRequiresCharging(true).build())
            .setInputData(workDataOf(KIND to CHARGING)).build())
    }

    fun screenOn(ctx: Context) = ctx.getSystemService(PowerManager::class.java)?.isInteractive == true
    fun charging(ctx: Context) = ctx.getSystemService(BatteryManager::class.java)?.isCharging == true

    /** After any run: keep the minute chain going while the screen is on or charging (fast mode only). */
    internal suspend fun afterRun(ctx: Context, kind: String?) {
        val prefs = Prefs(ctx)
        val w = wm(ctx) ?: return
        if (!prefs.usageFast || !wanted(prefs, UsageWidgets.count(ctx))) return
        if (!charging(ctx)) whenPlugged(ctx, w)
        if (!screenOn(ctx) && !charging(ctx)) return
        val next = OneTimeWorkRequestBuilder<UsageWorker>().setInitialDelay(1, TimeUnit.MINUTES).setInputData(workDataOf(KIND to FAST)).build()
        if (kind == FAST) {
            // this run is the chain's link: the next one follows it (REPLACE here would cancel this very run)
            w.enqueueUniqueWork(FAST, ExistingWorkPolicy.APPEND_OR_REPLACE, next)
        } else {
            val pending = try {
                w.getWorkInfosForUniqueWorkFlow(FAST).first().any { !it.state.isFinished }
            } catch (e: Exception) {
                false
            }
            if (!pending) w.enqueueUniqueWork(FAST, ExistingWorkPolicy.KEEP, next)
        }
    }

    internal fun kindOf(p: WorkerParameters): String? = p.inputData.getString(KIND)
}

class UsageWorker(ctx: Context, private val params: WorkerParameters) : CoroutineWorker(ctx, params) {
    override suspend fun doWork(): Result {
        UsageRefresh.run(applicationContext)
        UsageSchedule.afterRun(applicationContext, UsageSchedule.kindOf(params))
        return Result.success()
    }
}
