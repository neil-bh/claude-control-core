package app.claudecontrol.web

/**
 * Why the board did not load, in words for the native error page. The board is reached only through
 * Tailscale, so most failures mean the phone's Tailscale is off or the server is asleep, and the page says so.
 * Pure: the activity passes in what it knows about the network.
 */
object LoadProblem {
    enum class Kind { OFFLINE, TAILSCALE, BOARD_DOWN, INSECURE, OTHER, SIGN_IN }

    data class Problem(val kind: Kind, val title: String, val detail: String, val builtIn: Boolean = false, val signInUrl: String? = null) {
        /** Offer to open the Tailscale app with this problem (not when the app has its own). */
        val offerTailscale: Boolean get() = !builtIn && (kind == Kind.TAILSCALE || kind == Kind.OFFLINE)
        /** Offer to switch the built-in Tailscale on. */
        val offerBuiltIn: Boolean get() = !builtIn && kind == Kind.TAILSCALE
        /** Offer Wake: the server did not answer, and it may be asleep. Only ever acted on by a tap. */
        val offerWake: Boolean get() = kind == Kind.TAILSCALE || kind == Kind.BOARD_DOWN
    }

    // android.webkit.WebViewClient.ERROR_* values, repeated so this stays plain Kotlin
    const val ERROR_HOST_LOOKUP = -2
    const val ERROR_CONNECT = -6
    const val ERROR_TIMEOUT = -8
    const val ERROR_FAILED_SSL_HANDSHAKE = -11

    /** A network-level error (WebResourceError) on the main frame. [online]: the phone has a network at all;
     *  [vpn]: a VPN (Tailscale) is up. [host] is named in the words. */
    fun network(code: Int, description: String?, host: String, online: Boolean, vpn: Boolean, builtIn: Boolean = false): Problem {
        if (!online) return Problem(Kind.OFFLINE, "No internet connection",
            "This phone is not connected to a network. Connect to Wi-Fi or mobile data, then tap Retry.")
        if (code == ERROR_FAILED_SSL_HANDSHAKE) return insecure(host)
        if (builtIn) return unreachableBuiltIn(host)
        val tsHost = host.endsWith(".ts.net")
        if (tsHost && !vpn) return Problem(Kind.TAILSCALE, "Can't reach the server: is Tailscale on?",
            "$host is only reachable through Tailscale, and Tailscale is not connected on this phone. Open Tailscale, connect, then tap Retry.")
        return when (code) {
            ERROR_HOST_LOOKUP, ERROR_CONNECT, ERROR_TIMEOUT -> Problem(Kind.TAILSCALE, "Can't reach the server: is Tailscale on?",
                "$host did not answer. Check Tailscale is connected on this phone and the server is on (if it is asleep, send it a wake signal), then tap Retry.")
            else -> Problem(Kind.OTHER, "Claude Control could not be loaded",
                "$host: " + (description?.takeIf { it.isNotBlank() } ?: "the page failed to load") + ". Tap Retry.")
        }
    }

    fun unreachableBuiltIn(host: String) = Problem(Kind.TAILSCALE, "Can't reach the server",
        "$host did not answer through the app's built-in Tailscale. Check the server is on and still signed in to Tailscale, then tap Retry.", builtIn = true)

    fun signIn(url: String) = Problem(Kind.SIGN_IN, "Sign in to Tailscale",
        "This app has its own Tailscale. Sign in with the account that owns the server; it is needed once, and again when the sign-in expires.",
        builtIn = true, signInUrl = url)

    fun needsApproval() = Problem(Kind.OTHER, "This phone needs approving",
        "Approve ${app.claudecontrol.net.Tailnet.NODE_NAME} under Machines in the Tailscale admin console, then tap Retry.", builtIn = true)

    fun builtInFailed(why: String) = Problem(Kind.OTHER, "Built-in Tailscale did not start",
        "$why You can switch it off in Settings and use the Tailscale app instead.", builtIn = true)

    /** The main frame answered with an HTTP error status. Null when the status is not worth leaving the page for. */
    fun http(status: Int, host: String): Problem? = when (status) {
        502, 503, 504 -> Problem(Kind.BOARD_DOWN, "The server answered, but Claude Control is not running",
            "$host is reachable, but Claude Control did not answer ($status). Start the Claude Control service on the server, then tap Retry.")
        403 -> Problem(Kind.OTHER, "Claude Control refused this phone",
            "$host answered 403. The phone's Tailscale is probably signed in to a different account: sign in with the account that owns the server.")
        else -> null
    }

    /** The board could not confirm this phone is the owner right now (403 not_owner / an unreadable 401). The sign-in is kept. */
    fun cantConfirm(host: String) = Problem(Kind.OTHER, "Can't confirm you right now",
        "$host could not confirm this phone just now. You are still signed in: tap Retry in a moment.")

    fun insecure(host: String) = Problem(Kind.INSECURE, "The connection was not secure",
        "$host offered a certificate this phone does not trust, so nothing was loaded. The app never goes past this.")
}
