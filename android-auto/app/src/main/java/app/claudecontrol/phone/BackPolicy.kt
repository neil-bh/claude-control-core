package app.claudecontrol.phone

/**
 * What the Back gesture does in the board's window. The page puts a history entry on the stack for everything that opens over it
 * (menu, its pages, sheets, the terminal, a viewer), so "go back" in the WebView first closes the newest of those and then walks to the
 * previous page. Only when there is nothing left to go back to does the app offer to leave, and it asks twice so one stray swipe never exits.
 */
object BackPolicy {
    enum class Action { GO_BACK, WARN, EXIT }

    /** A second Back within this long after the "Swipe back again to exit" hint leaves the app. */
    const val EXIT_WINDOW_MS = 2000L

    /** [lastWarnMs] is when the hint was last shown (0 = never); [nowMs] is a monotonic clock. */
    fun decide(canGoBack: Boolean, lastWarnMs: Long, nowMs: Long): Action = when {
        canGoBack -> Action.GO_BACK
        lastWarnMs > 0 && nowMs - lastWarnMs in 0..EXIT_WINDOW_MS -> Action.EXIT
        else -> Action.WARN
    }
}
