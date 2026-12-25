package app.claudecontrol.web

import java.net.URI

/**
 * The one origin the app's WebView may show: the linked board's scheme, host and port.
 * Everything else that tries to load at the top level is routed elsewhere by [LinkRouter].
 */
data class BoardOrigin(val scheme: String, val host: String, val port: Int) {
    /** "https://my-server.example.ts.net" (no trailing slash; the default port is left out), as WebView reports origins. */
    val text: String get() = "$scheme://$host" + if (port == defaultPort(scheme)) "" else ":$port"

    /** Is [url] on this origin. Unreadable, relative, user@host and other-scheme addresses are not. */
    fun owns(url: String?): Boolean {
        val o = of(url ?: return false) ?: return false
        return o == this
    }

    companion object {
        private fun defaultPort(scheme: String) = if (scheme == "http") 80 else 443

        /** The origin of an http(s) address, or null when it has none a WebView could be limited to. */
        fun of(url: String): BoardOrigin? {
            val u = try { URI(url.trim()) } catch (e: Exception) { return null }
            val scheme = u.scheme?.lowercase() ?: return null
            if (scheme != "https" && scheme != "http") return null
            if (u.rawUserInfo != null) return null
            val host = u.host?.lowercase()?.trimEnd('.')?.takeIf { it.isNotEmpty() } ?: return null
            val port = if (u.port == -1) defaultPort(scheme) else u.port
            return BoardOrigin(scheme, host, port)
        }
    }
}
