package app.claudecontrol.phone

import java.net.URI

/**
 * What the Back gesture does in the board's window. The page puts a history entry on the stack for everything that opens over it
 * (menu, its pages, sheets, the terminal, a viewer), so a Back inside the document on screen closes the newest of those. Once
 * nothing is open, Back moves between pages, not through every page load: a page visited twice is left once, and the Overview is
 * always the last stop however it was reached. There the app offers to leave, and it asks twice so one stray swipe never exits.
 */
object BackPolicy {
    enum class Action { GO_BACK, WARN, EXIT }

    /** [steps]: how far to move in the web view's history (negative), 0 when not [Action.GO_BACK]. */
    data class Decision(val action: Action, val steps: Int = 0)

    /** A second Back within this long after the "Swipe back again to exit" hint leaves the app (as long as the hint shows). */
    const val EXIT_WINDOW_MS = 3500L

    /** The web view keeps this many entries at most (Chromium's own limit). */
    const val MAX_ENTRIES = 50

    /**
     * [urls] and [index] are the web view's history and where it is in it. [documentAt] is the index the page on screen was
     * loaded at: entries after it are things the page opened over itself. [home] is the board's address. [covered]: a native
     * screen (a connection problem, a wake) is over the page, so there is nothing of the page to go back in.
     */
    fun decide(urls: List<String>, index: Int, documentAt: Int, home: String, covered: Boolean, lastWarnMs: Long, nowMs: Long): Decision {
        if (!covered && index in urls.indices) {
            // a full list drops its oldest entry for each new one, so there the index no longer tells: one step closes what is open, if anything
            if (index > documentAt || (urls.size >= MAX_ENTRIES && index == urls.lastIndex && index > 0)) return Decision(Action.GO_BACK, -1)
            val here = page(urls[index])
            // the first visit to this page since the Overview: what is before it is where Back belongs
            val since = (index - 1 downTo 0).firstOrNull { isHome(urls[it], home) } ?: 0
            val to = if (isHome(urls[index], home)) -1 else (since..index).first { page(urls[it]) == here } - 1
            if (to >= 0) return Decision(Action.GO_BACK, to - index)
        }
        return Decision(if (lastWarnMs > 0 && nowMs - lastWarnMs in 0..EXIT_WINDOW_MS) Action.EXIT else Action.WARN)
    }

    /** An address without its fragment: /files/ and /files/#x are one page. */
    private fun page(url: String) = url.substringBefore('#')

    /** The Overview: the board's own address, whatever view it was left in, but not one project's page (?p=). */
    fun isHome(url: String, home: String): Boolean {
        val u = try { URI(page(url)) } catch (e: Exception) { return false }
        val h = try { URI(page(home)) } catch (e: Exception) { return false }
        return u.scheme == h.scheme && u.rawAuthority.equals(h.rawAuthority, ignoreCase = true) &&
            u.rawPath.orEmpty().trimEnd('/') == h.rawPath.orEmpty().trimEnd('/') &&
            u.rawQuery.orEmpty().split('&').none { it.startsWith("p=") }
    }
}
