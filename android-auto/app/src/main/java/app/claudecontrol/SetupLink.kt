package app.claudecontrol

import java.net.URI
import java.net.URLDecoder

/**
 * The link the board's "Set up the app" button opens: `cccc://setup?board=<https origin>`.
 *
 * Anything on the phone can open such a link (a web page, a message), so a link is only ever a proposal:
 * [parse] refuses everything that is not a plain https origin, and the phone screen then shows the address
 * and asks before it is taken ([Proposal.words]). Nothing here saves anything.
 */
object SetupLink {
    const val SCHEME = "cccc"
    const val HOST = "setup"

    sealed class Result
    /** A board address a person may be asked about. [url] is normalised the way Prefs stores it. */
    data class Proposal(val url: String, val host: String, val tailscale: Boolean) : Result() {
        /** What the confirmation says. The address is on its own line, whole, so it can be read. */
        fun words(current: String): String = buildString {
            append("Link this app to Claude Control at\n\n").append(url).append("\n\n")
            append("This app will show that address, with your usage and sessions from it, send it what you dictate in the car, approve prompts there, and take its updates from there. ")
            append("Say yes only if you just tapped “Set up the app” in your own Claude Control.")
            val now = try { URI(current).host?.lowercase() } catch (e: Exception) { null }
            if (!tailscale) append("\n\nCareful: this is not a Tailscale address (…ts.net). Yours normally is.")
            // anyone can have a ts.net name on a network of their own: only the same network as now passes unremarked
            else if (now != null && tailnet(now) != tailnet(host)) append("\n\nCareful: this is on a different Tailscale network (")
                .append(tailnet(host)).append(") from the one this app is linked to now (").append(tailnet(now) ?: now).append(").")
            if (current.isNotBlank() && current != url) append("\n\nIt replaces ").append(current)
        }
    }
    data class Refused(val why: String) : Result()

    /** "my-server.example.ts.net" -> "tail1.ts.net": whose Tailscale network a host is on; null off Tailscale. */
    fun tailnet(host: String): String? {
        val l = host.lowercase().split('.')
        return if (l.size >= 4 && host.lowercase().endsWith(".ts.net")) l.takeLast(3).joinToString(".") else null
    }

    fun parse(link: String?): Result {
        val raw = link?.trim().orEmpty()
        if (raw.isEmpty() || raw.length > 600) return Refused("The setup link was empty or far too long.")
        val u = try { URI(raw) } catch (e: Exception) { return Refused("The setup link could not be read.") }
        if (!SCHEME.equals(u.scheme, ignoreCase = true) || !HOST.equals(u.host, ignoreCase = true)) return Refused("That is not a Claude Control setup link.")
        val boards = (u.rawQuery ?: "").split('&').filter { it.startsWith("board=") }
        if (boards.size != 1) return Refused("The setup link must name exactly one address.")
        val value = try { URLDecoder.decode(boards[0].removePrefix("board="), "UTF-8") } catch (e: Exception) { return Refused("The setup link could not be read.") }
        return board(value)
    }

    /** A board address from a link: https only, a plain host name, nothing but the origin. */
    fun board(value: String): Result {
        if (value.isBlank() || value.length > 200) return Refused("The link names no address.")
        if (value.any { it.isWhitespace() || it.isISOControl() || it.code > 126 }) return Refused("The address in the link has characters an address cannot have.")
        val b = try { URI(value) } catch (e: Exception) { return Refused("The address in the link could not be read.") }
        if (!"https".equals(b.scheme, ignoreCase = true)) return Refused("The address in the link is not https, so it was not taken.")
        val host = b.host?.lowercase()
        // b.host is null when the authority is not a plain host (and optional port): user:pass@host, odd characters
        if (host.isNullOrEmpty() || b.rawUserInfo != null || b.rawAuthority?.contains('@') == true) return Refused("The address in the link is not a plain host name.")
        if (!Regex("^[a-z0-9]([a-z0-9-]*[a-z0-9])?(\\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+$").matches(host)) return Refused("The address in the link is not a plain host name.")
        if (!host.substringAfterLast('.').all { it in 'a'..'z' }) return Refused("The address in the link is a number, not a name.")
        if (host.split('.').any { it.startsWith("xn--") }) return Refused("The address in the link uses look-alike letters, so it was not taken.")
        if (!b.rawPath.isNullOrEmpty() && b.rawPath != "/") return Refused("The address in the link has more than the address in it.")
        if (b.rawQuery != null || b.rawFragment != null) return Refused("The address in the link has more than the address in it.")
        if (b.port != -1 && b.port !in 1..65535) return Refused("The address in the link has a bad port.")
        val url = "https://" + host + (if (b.port == -1 || b.port == 443) "" else ":" + b.port) + "/"
        return Proposal(url, host, host.endsWith(".ts.net"))
    }

    /** What the board's page builds: used by the tests and by nothing else in the app. */
    fun build(origin: String): String = "$SCHEME://$HOST?board=" + java.net.URLEncoder.encode(origin, "UTF-8")
}
