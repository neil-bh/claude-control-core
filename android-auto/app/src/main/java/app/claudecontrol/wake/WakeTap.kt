package app.claudecontrol.wake

/**
 * Proof that Wake the Server was tapped in this app. The screen that counts down (phone/BoardActivity) has to be exported,
 * so any app can send it an Intent: it only wakes for one carrying the key made here a moment earlier. The key lives in
 * memory, works once and soon runs out, so an old Intent (Recents, a rebuilt screen, a new process) wakes nothing.
 */
object WakeTap {
    const val GOOD_FOR_MS = 15_000L
    private var key: String? = null
    private var at = 0L

    @Synchronized fun make(now: Long): String =
        java.util.UUID.randomUUID().toString().also { key = it; at = now }

    /** True once for the key just made. A wrong one leaves the real one alone. */
    @Synchronized fun take(k: String?, now: Long): Boolean {
        if (k == null || k != key) return false
        key = null
        return now - at in 0..GOOD_FOR_MS
    }
}
