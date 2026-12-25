package app.claudecontrol.web

import app.claudecontrol.SetupLink

/**
 * Where a top-level navigation in the board's WebView goes. The WebView shows the board's origin and
 * nothing else: a link to anywhere else opens in the phone's browser (or the app that handles it), a setup link
 * opens Settings (where it is still only a proposal), and schemes that could run or read something are refused.
 */
object LinkRouter {
    sealed class Route {
        /** Load it in the app's WebView. */
        object InApp : Route()
        /** Hand it to Android (ACTION_VIEW): the browser for web pages, the dialler for tel:, and so on. */
        data class Outside(val url: String) : Route()
        /** A cccc://setup link: open Settings with it. */
        data class Setup(val link: String) : Route()
        /** An intent: link: parsed by the activity, opened only with its browser fallback or as a browsable intent. */
        data class AndroidIntent(val url: String) : Route()
        /** Never followed. */
        data class Refused(val why: String) : Route()
    }

    /** Schemes other apps handle and that carry no risk of running code in the page. */
    private val HANDED_OUT = setOf("mailto", "tel", "sms", "smsto", "geo", "market", "tailscale")

    fun route(url: String?, board: BoardOrigin?): Route {
        val raw = url?.trim().orEmpty()
        if (raw.isEmpty()) return Route.Refused("empty address")
        val scheme = raw.substringBefore(':', "").lowercase()
        return when {
            scheme == "http" || scheme == "https" ->
                if (board != null && board.owns(raw)) Route.InApp else Route.Outside(raw)
            scheme == "about" && raw.lowercase() == "about:blank" -> Route.InApp
            scheme == SetupLink.SCHEME -> Route.Setup(raw)
            scheme == "intent" -> Route.AndroidIntent(raw)
            scheme in HANDED_OUT -> Route.Outside(raw)
            else -> Route.Refused("$scheme: links are not opened") // javascript:, file:, content:, data:, blob: …
        }
    }
}
