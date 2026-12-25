package app.claudecontrol.auth

import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import androidx.core.app.NotificationCompat
import app.claudecontrol.R
import app.claudecontrol.phone.StepUpActivity

/** The phone-side nudge when something native (the car's Ask or reply) needs a fresh 6-digit code: tap it, type the code. Never carries a code. */
object StepUpNotice {
    private const val CHANNEL = "stepup"
    private const val ID = 7301

    /** True when Android lets this app post notifications (13+: the POST_NOTIFICATIONS permission, and not switched off). */
    fun canNotify(ctx: Context): Boolean = try {
        (android.os.Build.VERSION.SDK_INT < 33 ||
            ctx.checkSelfPermission(android.Manifest.permission.POST_NOTIFICATIONS) == android.content.pm.PackageManager.PERMISSION_GRANTED) &&
            ctx.getSystemService(NotificationManager::class.java).areNotificationsEnabled()
    } catch (e: Exception) { false }

    /** The notice, or (when notifications are off) the confirm screen itself, opened straight on the phone: otherwise the
     *  car said "Confirm on the phone" and nothing appeared. Returns false when neither could be shown. */
    fun post(ctx: Context): Boolean {
        if (!canNotify(ctx)) {
            return try {
                ctx.startActivity(Intent(ctx, StepUpActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
                true
            } catch (e: Exception) { false } // Android may block a background launch: the car then times out as before
        }
        try {
            val nm = ctx.getSystemService(NotificationManager::class.java)
            nm.createNotificationChannel(NotificationChannel(CHANNEL, ctx.getString(R.string.stepup_channel), NotificationManager.IMPORTANCE_HIGH))
            val open = PendingIntent.getActivity(
                ctx, ID, Intent(ctx, StepUpActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK),
                PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT,
            )
            nm.notify(
                ID,
                NotificationCompat.Builder(ctx, CHANNEL)
                    .setSmallIcon(R.drawable.ic_alert)
                    .setContentTitle(ctx.getString(R.string.stepup_title))
                    .setContentText(ctx.getString(R.string.stepup_notice))
                    .setContentIntent(open)
                    .setAutoCancel(true)
                    .setTimeoutAfter(60_000)
                    .build(),
            )
            return true
        } catch (e: Exception) {
            return false
        }
    }

    fun clear(ctx: Context) {
        try { ctx.getSystemService(NotificationManager::class.java).cancel(ID) } catch (e: Exception) { }
    }
}
