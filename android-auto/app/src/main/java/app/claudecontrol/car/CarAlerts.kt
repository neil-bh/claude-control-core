package app.claudecontrol.car

import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.net.Uri
import androidx.car.app.model.CarColor
import androidx.car.app.notification.CarAppExtender
import androidx.car.app.notification.CarPendingIntent
import androidx.core.app.NotificationManagerCompat
import app.claudecontrol.R

/**
 * A "needs you" alert that also appears on the car screen as a heads-up, and opens that session's screen
 * (with its big Approve) when tapped. Android Auto shows a notification on the car only if it carries a
 * CarAppExtender; the IOT category has no messaging templates (ConversationItem is for messaging apps), so
 * this is the car's proactive channel.
 *
 * Wiring (phone-side alert code, not in the car package): when the phone alert for a waiting session is built,
 * add `.extend(CarAlerts.extender(context, tmux, title, text))` to the NotificationCompat.Builder, and use a
 * channel with high importance.
 */
object CarAlerts {
    fun openIntent(context: Context, tmux: String): Intent =
        Intent(Intent.ACTION_VIEW, Uri.parse(CarLines.sessionLink(tmux)))
            .setComponent(ComponentName(context, ClaudeCarAppService::class.java))

    fun extender(context: Context, tmux: String, title: String, text: String): CarAppExtender {
        val open = CarPendingIntent.getCarApp(context, tmux.hashCode(), openIntent(context, tmux), 0)
        return CarAppExtender.Builder()
            .setContentTitle(clip(title, 40))
            .setContentText(clip(text, 60))
            .setSmallIcon(R.drawable.ic_alert)
            .setColor(CarColor.RED)
            .setImportance(NotificationManagerCompat.IMPORTANCE_HIGH)
            .setContentIntent(open)
            .addAction(R.drawable.ic_check, "Open", open)
            .build()
    }
}
