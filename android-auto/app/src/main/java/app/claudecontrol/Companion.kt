package app.claudecontrol

/** What the board says about its companion app: GET /api/control/companion (server/bin/board_companion.py). */
data class CompanionInfo(
    val api: Int,
    val boardVersion: String,
    val minAppVersion: String,
    /** Is a build published on the board at all. */
    val available: Boolean,
    val latestVersion: String?,
    val latestCode: Int?,
    val apkSha256: String?,
    /** Why nothing usable is published (nothing yet, or a file that is missing or fails its checksum), in the board's words. */
    val problem: String? = null,
    /** The published APK's size in bytes (the app checks a download from the board against it). */
    val apkSize: Long? = null,
)

/** Do this app and its board fit together. Pure, so it can be tested; the phone screen only words the answer. */
object Compat {
    /** The lowest board_companion.API this app can work with. */
    const val NEEDS_BOARD_API = 1

    enum class Verdict { UP_TO_DATE, UPDATE_AVAILABLE, APP_TOO_OLD, BOARD_TOO_OLD, NOTHING_PUBLISHED }

    data class Finding(val verdict: Verdict, val words: String) {
        /** Should the screen offer "Get the update" (which opens the board's companion sheet). */
        val offerUpdate: Boolean get() = verdict == Verdict.UPDATE_AVAILABLE || verdict == Verdict.APP_TOO_OLD
    }

    /** [info] is null when the board has no companion route at all (a board from before the companion). */
    fun judge(info: CompanionInfo?, appVersion: String, appCode: Int): Finding {
        if (info == null) return Finding(Verdict.BOARD_TOO_OLD,
            "This Claude Control is too old to know about its companion app. Update Claude Control on the server; the car screens still work with what it has.")
        if (info.api < NEEDS_BOARD_API) return Finding(Verdict.BOARD_TOO_OLD,
            "This Claude Control is too old for this app (it speaks companion version ${info.api}, the app needs $NEEDS_BOARD_API). Update Claude Control on the server.")
        if (newer(info.minAppVersion, appVersion)) return Finding(Verdict.APP_TOO_OLD,
            "This app ($appVersion) is too old for Claude Control, which needs ${info.minAppVersion} or later. Get the update below.")
        if (!info.available || info.latestVersion == null) return Finding(Verdict.NOTHING_PUBLISHED,
            "This app ($appVersion) works with Claude Control. " + (info.problem?.takeIf { it.isNotBlank() } ?: "Claude Control has no build published.") +
                " So Claude Control cannot say whether this is the latest.")
        val update = if (info.latestCode != null) info.latestCode > appCode else newer(info.latestVersion, appVersion)
        return if (update) Finding(Verdict.UPDATE_AVAILABLE, "Update available: ${info.latestVersion} is on Claude Control, this is $appVersion.")
        else Finding(Verdict.UP_TO_DATE, "Up to date ($appVersion).")
    }

    /** Is version [a] newer than [b]: numbers between dots, compared as numbers (0.10 is newer than 0.9).
     *  A debug build's "-debug" and anything else after the numbers is ignored; unreadable counts as 0. */
    fun newer(a: String, b: String): Boolean {
        val x = parts(a)
        val y = parts(b)
        for (i in 0 until 4) if (x[i] != y[i]) return x[i] > y[i]
        return false
    }

    private fun parts(v: String): List<Int> {
        val nums = Regex("^\\d+(\\.\\d+)*").find(v.trim())?.value?.split('.')?.map { it.take(6).toIntOrNull() ?: 0 } ?: emptyList()
        return (nums + listOf(0, 0, 0, 0)).take(4)
    }
}
