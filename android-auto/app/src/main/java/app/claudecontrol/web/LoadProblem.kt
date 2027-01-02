package app.claudecontrol.web

import app.claudecontrol.api.BoardError
import java.security.cert.CertificateException
import javax.net.ssl.SSLPeerUnverifiedException

/**
 * Why Claude Control cannot be shown, in words, with the one thing to press. The same states show full screen
 * (phone/BoardActivity) and at the top of the Connection screen (phone/SettingsActivity).
 * Pure: the screens pass in what they know about the network.
 */
object LoadProblem {
    enum class Kind { OFFLINE, TAILSCALE_OFF, NOT_ANSWERING, TAILSCALE_SIGN_IN, SIGN_IN, BOARD_DOWN, INSECURE, REFUSED, NO_SERVER, OTHER }

    /** What a button does. [OPEN_TAILSCALE] falls back when that app is not on the phone ([Problem.buttons]). */
    enum class Act { TRY, WAKE, OPEN_TAILSCALE, USE_BUILT_IN, SIGN_IN_TAILSCALE, SIGN_IN, SET_ADDRESS }

    /** [technical] is the program's own error: only ever shown under "Help with a problem". */
    data class Problem(
        val kind: Kind, val title: String, val detail: String, val main: Act? = Act.TRY, val quiet: Act? = null,
        val signInUrl: String? = null, val technical: String? = null,
    ) {
        /** Offer Wake the Server: nothing answered, and it may be asleep. Only ever acted on by a tap. */
        val offerWake: Boolean get() = kind == Kind.NOT_ANSWERING

        /** The filled button and the quiet one, given what this phone can do. Never the same one twice. */
        fun buttons(tailscaleApp: Boolean, canBuiltIn: Boolean): Pair<Act?, Act?> {
            fun can(a: Act?) = when (a) { Act.OPEN_TAILSCALE -> tailscaleApp; Act.USE_BUILT_IN -> canBuiltIn; else -> true }
            val m = if (can(main)) main else Act.TRY
            val q = if (can(quiet)) quiet else if (canBuiltIn && quiet == Act.OPEN_TAILSCALE) Act.USE_BUILT_IN else Act.TRY
            return m to q.takeIf { it != m }
        }
    }

    // android.webkit.WebViewClient.ERROR_* values, repeated so this stays plain Kotlin
    const val ERROR_HOST_LOOKUP = -2
    const val ERROR_CONNECT = -6
    const val ERROR_IO = -7
    const val ERROR_TIMEOUT = -8
    const val ERROR_FAILED_SSL_HANDSHAKE = -11

    /** What to call the server: the first part of a Tailscale name ("my-server"), else the whole host. */
    fun nameOf(host: String): String = if (host.endsWith(".ts.net")) host.substringBefore('.') else host

    /** A network-level error (WebResourceError) on the main frame. [online]: the phone has a network at all;
     *  [vpn]: a VPN (Tailscale) is up. */
    fun network(code: Int, description: String?, host: String, online: Boolean, vpn: Boolean, builtIn: Boolean = false): Problem {
        val name = nameOf(host)
        val why = "$host: " + (description?.takeIf { it.isNotBlank() } ?: "no answer") + " ($code)"
        if (!online) return Problem(Kind.OFFLINE, "This phone is offline", "Connect to Wi-Fi or mobile data, then try again.", technical = why)
        if (code == ERROR_FAILED_SSL_HANDSHAKE) return insecure(host, why)
        if (builtIn) return unreachableBuiltIn(host, why)
        if (host.endsWith(".ts.net") && !vpn) return Problem(Kind.TAILSCALE_OFF, "Tailscale is off on this phone",
            "$name can only be reached through Tailscale. Turn it on, then come back here.", Act.OPEN_TAILSCALE, Act.USE_BUILT_IN, technical = why)
        return when (code) {
            ERROR_HOST_LOOKUP, ERROR_CONNECT, ERROR_TIMEOUT ->
                if (vpn) notAnswering(host, why)
                // another kind of address: it may still need Tailscale, which this phone does not have on
                else notAnswering(host, why).copy(detail = "It may be asleep or switched off, or it may need Tailscale, which is off on this phone.", quiet = Act.OPEN_TAILSCALE)
            else -> Problem(Kind.OTHER, "Claude Control could not be opened", "Something went wrong on the way to $name. Try again in a moment.", technical = why)
        }
    }

    fun notAnswering(host: String, why: String? = null) = Problem(Kind.NOT_ANSWERING, "${nameOf(host)} isn't answering",
        "It may be asleep or switched off.", Act.WAKE, Act.TRY, technical = why)

    fun unreachableBuiltIn(host: String, why: String? = null) =
        notAnswering(host, listOfNotNull(why, "Asked through the built-in Tailscale").joinToString(". "))

    /** The built-in Tailscale wants its own sign-in. */
    fun signIn(url: String) = Problem(Kind.TAILSCALE_SIGN_IN, "Sign in to Tailscale",
        "Use the account that owns the server. It is needed once, and again when it runs out.", Act.SIGN_IN_TAILSCALE, signInUrl = url)

    /** No address has been set, and nothing has ever answered at the one the app came with. */
    fun noServer(why: String?, main: Act) = Problem(Kind.NO_SERVER, "Not connected to a server yet",
        "Enter the address of your server to get started.", main, technical = why)

    fun needsApproval() = Problem(Kind.OTHER, "This phone needs approving",
        "Approve ${app.claudecontrol.net.Tailnet.NODE_NAME} under Machines in the Tailscale admin console.")

    fun builtInFailed(why: String) = Problem(Kind.OTHER, "Built-in Tailscale did not start",
        "$why You can switch it off in Connection details and use the Tailscale app instead.", technical = why)

    /** Claude Control's own sign-in. */
    fun signInNeeded() = Problem(Kind.SIGN_IN, "Sign in to use Claude Control", "This phone isn't signed in yet.", Act.SIGN_IN)

    /** The main frame answered with an HTTP error status. Null when the status is not worth leaving the page for. */
    fun http(status: Int, host: String): Problem? = when (status) {
        502, 503, 504 -> Problem(Kind.BOARD_DOWN, "Claude Control isn't running on ${nameOf(host)}",
            "The server is awake, but Claude Control did not answer. Start it there, or try again in a moment.", technical = "$host answered $status")
        403 -> refused(host, "$host answered 403")
        else -> null
    }

    fun refused(host: String, why: String?) = Problem(Kind.REFUSED, "${nameOf(host)} refused this phone",
        "Its Tailscale is probably signed in to a different account. Use the account that owns the server.", technical = why)

    /** The server could not confirm this phone is the owner right now (403 not_owner / an unreadable 401). The sign-in is kept. */
    fun cantConfirm(host: String) = Problem(Kind.OTHER, "Can't confirm you right now",
        "${nameOf(host)} could not confirm this phone just now. You are still signed in, so try again in a moment.")

    fun insecure(host: String, why: String? = null) = Problem(Kind.INSECURE, "The connection isn't secure",
        "${nameOf(host)} offered a certificate this phone does not trust, so nothing was loaded.", main = null, quiet = Act.TRY, technical = why)

    /** The app's own question to the server failed with [e]: the state that means, or null when it answered well enough to open. */
    fun of(e: Exception, host: String, online: Boolean, vpn: Boolean, builtIn: Boolean): Problem? = when {
        badCertificate(e) -> insecure(host, e.cause?.message)
        e is BoardError.Unreachable -> network(ERROR_TIMEOUT, e.cause?.let { it.javaClass.simpleName + (it.message?.let { m -> ": $m" } ?: "") }, host, online, vpn, builtIn)
        e is BoardError.DeviceRequired -> signInNeeded()
        e is BoardError.CantConfirm -> cantConfirm(host)
        e is BoardError.NotOwner -> refused(host, e.message)
        e is BoardError.ServiceDown -> http(503, host)
        e is BoardError.Http && e.code >= 500 -> http(503, host)?.copy(technical = "$host answered ${e.code}")
        e is BoardError.StepUpRequired -> null
        else -> Problem(Kind.OTHER, "Claude Control could not be opened", "${nameOf(host)} gave an answer this app could not use. Check the address is right.", technical = e.message)
    }

    private fun badCertificate(e: Exception) =
        generateSequence(e as Throwable) { it.cause }.take(8).any { it is CertificateException || it is SSLPeerUnverifiedException }
}
