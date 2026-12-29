package app.claudecontrol.web

import java.net.URI

/**
 * A Claude Control link tapped in another app (Telegram, mail, a browser page). The manifest claims /s/ and /files/ on
 * the build's `boardHost`; this says what the app opens for one.
 *
 * Only the path is taken from the link: it always opens on the board this app is linked to, so a link can never send
 * the app to another server, and it still works when the link names the board by its other address.
 */
object ShareLink {
    private const val REF = "[A-Za-z0-9_-][A-Za-z0-9._-]{0,79}"
    private val ITEM = Regex("^/(?:s|files/i)/($REF)(?:/dl)?/?$")
    private val LIST = Regex("^/files/(from-you|server)?/?$")

    /** The address to load, or null when [link] is not one of ours. [linkHost] is the host this build claims links for. */
    fun target(link: String?, board: BoardOrigin?, linkHost: String): String? {
        val raw = link?.trim() ?: return null
        val from = BoardOrigin.of(raw) ?: return null
        if (board == null) return null
        if (from != board && from != BoardOrigin("https", linkHost.lowercase(), 443)) return null
        val path = try { URI(raw).path.orEmpty() } catch (e: Exception) { return null } // decoded, as Android matched it
        if (!path.startsWith("/s/") && !path.startsWith("/files/")) return if (from == board) raw else null // the app's own (#usage)
        // The address is built again from the parts that are known, never passed on: "/files/../api/…" is not ours. A share
        // link serves the bare file, which may be a page with scripts, so it always opens as that item in Files.
        ITEM.matchEntire(path)?.let { return board.text + "/files/i/" + it.groupValues[1] }
        LIST.matchEntire(path)?.let { return board.text + "/files/" + it.groupValues[1] }
        return null
    }

    /** Paths that serve a stored file as it is. Such a page is never given the app's settings key. */
    fun isRawFile(url: String?): Boolean {
        val p = try { URI(url ?: return true).path.orEmpty() } catch (e: Exception) { return true }
        return p.startsWith("/s/") || p.startsWith("/api/share/")
    }
}
