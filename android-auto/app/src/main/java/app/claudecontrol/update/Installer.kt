package app.claudecontrol.update

import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.pm.PackageInstaller
import android.net.Uri
import android.os.Build
import android.provider.Settings
import android.widget.Toast
import java.io.File

/**
 * Hands a checked APK (Updater.download) to Android's package installer, as a session of this app's own package:
 * Android shows its own "Do you want to update this app?" and the user confirms. The first time, Android needs this
 * app allowed to install apps (Settings › Install unknown apps): [canInstall] says whether it is, and
 * [askPermission] opens that screen. Needs REQUEST_INSTALL_PACKAGES in the manifest.
 */
object Installer {
    const val ACTION = "app.claudecontrol.INSTALL_STATUS"

    fun canInstall(ctx: Context): Boolean = ctx.packageManager.canRequestPackageInstalls()

    fun askPermission(ctx: Context) {
        ctx.startActivity(Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES, Uri.parse("package:" + ctx.packageName))
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
    }

    /** The session's parameters. [pkg] pins the session to one package (this app's own, so Android refuses any
     *  other APK); null leaves it unpinned. */
    fun params(pkg: String?): PackageInstaller.SessionParams =
        PackageInstaller.SessionParams(PackageInstaller.SessionParams.MODE_FULL_INSTALL).apply {
            if (pkg != null) setAppPackageName(pkg)
            if (Build.VERSION.SDK_INT >= 31) setRequireUserAction(PackageInstaller.SessionParams.USER_ACTION_REQUIRED)
        }

    /** Starts the install; the outcome arrives at [InstallReceiver]. [pkg] defaults to this app's own package. */
    fun install(ctx: Context, apk: File, pkg: String? = ctx.packageName) {
        val pi = ctx.packageManager.packageInstaller
        val params = params(pkg)
        val id = pi.createSession(params)
        pi.openSession(id).use { s ->
            s.openWrite("update.apk", 0, apk.length()).use { w ->
                apk.inputStream().use { it.copyTo(w) }
                s.fsync(w)
            }
            val flags = PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_MUTABLE
            val back = PendingIntent.getBroadcast(ctx, id, Intent(ACTION).setPackage(ctx.packageName), flags)
            s.commit(back.intentSender)
        }
    }
}

/** The installer's answer: ask the user (Android's own confirm screen), or say how it ended. */
class InstallReceiver : BroadcastReceiver() {
    override fun onReceive(ctx: Context, intent: Intent) {
        when (intent.getIntExtra(PackageInstaller.EXTRA_STATUS, PackageInstaller.STATUS_FAILURE)) {
            PackageInstaller.STATUS_PENDING_USER_ACTION -> {
                @Suppress("DEPRECATION")
                val confirm = if (Build.VERSION.SDK_INT >= 33) intent.getParcelableExtra(Intent.EXTRA_INTENT, Intent::class.java)
                else intent.getParcelableExtra(Intent.EXTRA_INTENT)
                confirm?.let { ctx.startActivity(it.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)) }
            }
            PackageInstaller.STATUS_SUCCESS -> Unit // the new build restarts the app
            else -> {
                val why = intent.getStringExtra(PackageInstaller.EXTRA_STATUS_MESSAGE)?.take(160) ?: "no reason given"
                Toast.makeText(ctx, "The update was not installed: $why", Toast.LENGTH_LONG).show()
            }
        }
    }
}
