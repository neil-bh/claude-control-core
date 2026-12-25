package app.claudecontrol.phone

import android.Manifest
import android.app.Activity
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import android.provider.Settings
import androidx.core.content.ContextCompat
import app.claudecontrol.Prefs
import app.claudecontrol.usage.UsageNotifier

/** The notification permission question, shared by the board screen and the thin Settings screen. */
internal object PermissionAsks {
    /** A usage switch was turned on and one of the notification features needs the permission it lacks. */
    fun usageNeedsNotifications(a: Activity, prefs: Prefs, on: Boolean): Boolean =
        on && (prefs.usageNotify || prefs.usageAlerts || prefs.needsAlerts) && !UsageNotifier.allowed(a)

    /**
     * Ask Android once; after that (refused before, or turned off in the system's settings) only the system's own settings
     * page can turn it back on, so open that. [launch] shows Android's dialog; returns true when it did, so the caller
     * can remember it asked.
     */
    fun notifications(a: Activity, alreadyAsked: Boolean, launch: () -> Unit): Boolean {
        val canAsk = Build.VERSION.SDK_INT >= 33 &&
            ContextCompat.checkSelfPermission(a, Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED
        if (canAsk && !alreadyAsked) { launch(); return true }
        try {
            a.startActivity(Intent(Settings.ACTION_APP_NOTIFICATION_SETTINGS).putExtra(Settings.EXTRA_APP_PACKAGE, a.packageName))
        } catch (e: Exception) { /* no settings page to open */ }
        return false
    }
}
