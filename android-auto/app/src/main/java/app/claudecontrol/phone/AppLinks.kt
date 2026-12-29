package app.claudecontrol.phone

import android.content.Context
import android.content.Intent
import android.content.pm.verify.domain.DomainVerificationManager
import android.content.pm.verify.domain.DomainVerificationUserState
import android.net.Uri
import android.os.Build
import android.provider.Settings
import app.claudecontrol.BuildConfig

/**
 * Whether Android opens Claude Control links in this app. Android 12+ does so by itself only for a site it can check
 * over the public internet; a board on a private network never passes that, so the person switches it on once, in
 * Android's own "Open by default" screen. Before Android 12 the usual "Open with" question covers it.
 */
object AppLinks {
    /** The build's default: no board named, so there is nothing to offer. */
    private const val NOT_SET = "cc.example.com"

    val host: String get() = BuildConfig.BOARD_HOST

    /** true or false on Android 12+; null where there is nothing to switch on. */
    fun on(c: Context): Boolean? {
        if (Build.VERSION.SDK_INT < 31 || host == NOT_SET) return null
        val s = try { c.getSystemService(DomainVerificationManager::class.java)?.getDomainVerificationUserState(c.packageName) } catch (e: Exception) { null } ?: return null
        val state = s.hostToStateMap[host] ?: return null
        return s.isLinkHandlingAllowed && state != DomainVerificationUserState.DOMAIN_STATE_NONE
    }

    /** Android's "Open by default" screen for this app; its app-info page where a phone has no such screen. */
    fun openSettings(c: Context) {
        val app = Uri.parse("package:" + c.packageName)
        if (Build.VERSION.SDK_INT >= 31) {
            try { c.startActivity(Intent(Settings.ACTION_APP_OPEN_BY_DEFAULT_SETTINGS, app)); return } catch (e: Exception) { /* some makers leave it out */ }
        }
        try { c.startActivity(Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, app)) } catch (e: Exception) { /* nothing to open */ }
    }
}
