package app.claudecontrol.net

import android.content.Context
import android.util.Log
import okhttp3.Authenticator
import okhttp3.Credentials
import okhttp3.Request
import org.json.JSONObject
import app.claudecontrol.Prefs
import app.claudecontrol.web.BoardOrigin
import java.io.File
import java.io.IOException
import java.net.InetSocketAddress
import java.net.Proxy
import java.net.ProxySelector
import java.net.SocketAddress
import java.net.URI
import java.util.concurrent.Executors
import java.util.concurrent.ScheduledFuture
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicInteger

/**
 * "Built-in Tailscale": when it is on, the app's own web view and HTTP calls reach the server through a Tailscale
 * node inside the app, so the phone needs no Tailscale app. Only the board's own host goes that way; everything
 * else (GitHub for updates) goes out as before. Off until switched on.
 */
object Tailnet {
    const val NODE_NAME = "claude-control-phone"
    const val PROXY_USER = "cc"

    var node: TailNode = GoNode
    private var app: Context? = null
    @Volatile private var started = false
    /** The proxy's port and password, kept here so the main thread never waits on the node for them. */
    @Volatile private var address: Pair<Int, String>? = null

    /**
     * 1.14.2: the node no longer stays up for as long as the process lives. With no screen of the app open (no
     * [hold]) and no request through it for [IDLE_MS], it stops; the next request starts it again. A widget or
     * usage refresh in the background used to leave it running (and the battery draining) for hours.
     */
    const val IDLE_MS = 5 * 60_000L
    var now: () -> Long = { android.os.SystemClock.elapsedRealtime() }
    @Volatile private var lastUse = 0L
    private val holds = AtomicInteger(0)
    private var idleCheck: ScheduledFuture<*>? = null
    private val timer by lazy { Executors.newSingleThreadScheduledExecutor { r -> Thread(r, "cc-tailnet-idle").apply { isDaemon = true } } }

    /** A screen that shows the board holds the node up while it is visible (onStart / onStop, balanced). */
    fun hold(on: Boolean) {
        if (on) holds.incrementAndGet() else holds.updateAndGet { maxOf(0, it - 1) }
        lastUse = now()
    }

    /** Tests: screens of other tests (Robolectric) may have left holds behind. */
    internal fun clearHolds() = holds.set(0)

    /** Stop the node if nothing holds it and nothing used it for [IDLE_MS]; true when it stopped. */
    @Synchronized
    fun stopIfIdle(): Boolean {
        if (!started || holds.get() > 0 || now() - lastUse < IDLE_MS) return false
        halt()
        return true
    }

    private fun halt() {
        started = false
        address = null
        idleCheck?.cancel(false)
        idleCheck = null
        try { node.stop() } catch (e: Throwable) { Log.w("cc-tailnet", "stop failed: ${e.message}") }
    }

    fun init(context: Context) {
        app = context.applicationContext
    }

    private fun prefs(): Prefs? = app?.let { Prefs(it) }

    val enabled: Boolean get() = prefs()?.builtInTailscale == true

    /** The linked board's origin when it can be reached this way (https only), else null. */
    private fun board(): BoardOrigin? = prefs()?.let { BoardOrigin.of(it.boardUrl) }?.takeIf { it.scheme == "https" }

    /** Does a request for [host] go through the built-in node. */
    fun routes(host: String?): Boolean = enabled && host != null && host.equals(board()?.host, ignoreCase = true)

    /** Start the node and its proxy if the switch is on. Safe to call often; blocks briefly, so not on the main thread. */
    @Synchronized
    fun ensureStarted(): Boolean {
        val ctx = app ?: return false
        val b = board() ?: return false
        if (!enabled) return false
        return try {
            node.start(File(ctx.noBackupFilesDir, "tailscale").absolutePath, NODE_NAME, "${b.host}:${b.port}")
            started = true
            lastUse = now()
            if (idleCheck == null) idleCheck = try {
                timer.scheduleWithFixedDelay({ try { stopIfIdle() } catch (_: Throwable) {} }, 1, 1, TimeUnit.MINUTES)
            } catch (_: Throwable) { null }
            address = node.proxyPort().takeIf { it > 0 }?.let { it to node.proxyPassword() }
            true
        } catch (e: Throwable) { // a missing native library is an Error, and must not take the app down
            Log.w("cc-tailnet", "start failed: ${e.message}")
            false
        }
    }

    /** Stop the node, unless it is wanted again by now. It can take seconds: never on the main thread. */
    @Synchronized
    fun stop() {
        if (!started || (enabled && board() != null)) return
        halt()
    }

    data class State(val state: String, val authUrl: String?, val account: String?, val expiry: String?, val error: String?) {
        val running: Boolean get() = state == "Running"
        /** Only a person can move things on: there is a sign-in page to visit. */
        val needsSignIn: Boolean get() = state == "NeedsLogin" && authUrl != null
    }

    fun parse(json: String): State {
        val o = JSONObject(json)
        fun s(k: String) = o.optString(k).takeIf { it.isNotBlank() }
        // the sign-in page is only ever Tailscale's, over https: nothing else is opened from it
        val url = s("authURL")?.takeIf { it.startsWith("https://") }
        return State(o.optString("state", "Off"), url, s("account"), s("expiry"), s("error"))
    }

    fun status(): State = try {
        if (started) parse(node.status()) else State("Off", null, null, null, null)
    } catch (e: Throwable) {
        State("Off", null, null, null, e.message)
    }

    fun login() = node.login()
    fun logout() = node.logout()

    /** The loopback proxy, or null when there is none to use. */
    fun proxyAddress(): Pair<Int, String>? = address

    /** For OkHttp: the board's host through the node, everything else as the system says. */
    val proxySelector: ProxySelector = object : ProxySelector() {
        override fun select(uri: URI?): List<Proxy> {
            if (uri != null && uri.scheme == "https" && routes(uri.host) && ensureStarted()) {
                lastUse = now()
                proxyAddress()?.let { (port, _) -> return listOf(Proxy(Proxy.Type.HTTP, InetSocketAddress.createUnresolved("127.0.0.1", port).resolved())) }
            }
            return getDefault()?.select(uri) ?: listOf(Proxy.NO_PROXY)
        }

        override fun connectFailed(uri: URI?, sa: SocketAddress?, ioe: IOException?) {}
    }

    private fun InetSocketAddress.resolved() = InetSocketAddress(hostString, port)

    /** Answers our own proxy's challenge, and nobody else's. */
    val proxyAuthenticator = Authenticator { route, response ->
        val address = route?.proxy?.address() as? InetSocketAddress
        val ours = proxyAddress()
        if (address == null || ours == null || address.hostString != "127.0.0.1" || address.port != ours.first || response.request.header("Proxy-Authorization") != null) null
        else Request.Builder().url(response.request.url).headers(response.request.headers)
            .header("Proxy-Authorization", Credentials.basic(PROXY_USER, ours.second)).build()
    }
}
