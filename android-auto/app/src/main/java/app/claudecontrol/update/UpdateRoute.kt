package app.claudecontrol.update

import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import androidx.core.content.FileProvider
import java.io.File

/**
 * How a checked update gets installed. Android Auto lists a sideloaded car app only while Android records
 * it as installed by Google Play AND started by the phone's own package installer; UnknownAuto
 * (GitMag/UnknownAuto, package com.mag.unknownauto) installs that way. If this app installed its own update
 * (a PackageInstaller session, [Installer]) Android would record this app as the installer and Android Auto would
 * stop showing it. So when UnknownAuto is on the phone the update is handed to it; only without it does the app
 * install itself, with a warning. Pure, so the decision is tested.
 */
object UpdateRoute {
    const val UNKNOWN_AUTO = "com.mag.unknownauto"
    const val UNKNOWN_AUTO_ACTIVITY = "com.mag.unknownauto.InstallActivity"
    const val APK_TYPE = "application/vnd.android.package-archive"

    enum class Route {
        /** Download, check, then hand the APK to UnknownAuto: Android Auto keeps showing the app. */
        THROUGH_UNKNOWN_AUTO,
        /** No UnknownAuto, and this app may install packages: install it here; Android Auto may drop the app. */
        SELF,
        /** No UnknownAuto, and Android has not yet allowed this app to install packages: ask first. */
        ASK_PERMISSION,
    }

    fun choose(unknownAuto: Boolean, mayInstall: Boolean): Route = when {
        unknownAuto -> Route.THROUGH_UNKNOWN_AUTO
        mayInstall -> Route.SELF
        else -> Route.ASK_PERMISSION
    }

    /** The one line the settings screen shows under "Get the update". */
    fun explain(r: Route): String = when (r) {
        Route.THROUGH_UNKNOWN_AUTO -> "Installs through UnknownAuto so Android Auto keeps showing it."
        Route.SELF, Route.ASK_PERMISSION -> "UnknownAuto is not on this phone, so the app installs the update itself: Android Auto may stop showing Claude Control until it is installed again through UnknownAuto."
    }

    fun unknownAutoInstalled(ctx: Context): Boolean = try {
        ctx.packageManager.getPackageInfo(UNKNOWN_AUTO, 0); true
    } catch (e: PackageManager.NameNotFoundException) {
        false
    }

    fun authority(ctx: Context) = ctx.packageName + ".updates"

    /** UnknownAuto's InstallActivity opening [apk] (a content:// URI from this app's FileProvider, read-only, for it). */
    fun unknownAutoIntent(ctx: Context, apk: File): Intent {
        val uri = FileProvider.getUriForFile(ctx, authority(ctx), apk)
        return Intent(Intent.ACTION_VIEW)
            .setClassName(UNKNOWN_AUTO, UNKNOWN_AUTO_ACTIVITY)
            .setDataAndType(uri, APK_TYPE)
            .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_ACTIVITY_NEW_TASK)
    }

    /** Opens UnknownAuto with the update loaded; it shows "Install Claude Control for Android Auto" and the user taps it. */
    fun handToUnknownAuto(ctx: Context, apk: File) {
        val i = unknownAutoIntent(ctx, apk)
        ctx.grantUriPermission(UNKNOWN_AUTO, i.data, Intent.FLAG_GRANT_READ_URI_PERMISSION)
        ctx.startActivity(i)
    }
}
