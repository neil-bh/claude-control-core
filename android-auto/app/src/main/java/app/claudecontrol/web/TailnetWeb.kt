package app.claudecontrol.web

import androidx.webkit.ProxyConfig
import androidx.webkit.ProxyController
import androidx.webkit.WebViewFeature
import java.util.concurrent.Executor

/** Points the web view at the built-in Tailscale proxy for the board's host alone, or takes that away again. */
object TailnetWeb {
    /** Is a proxy rule of ours in place (they are per process, and outlive the activity). */
    var routed: String? = null
        private set

    fun supported(): Boolean = WebViewFeature.isFeatureSupported(WebViewFeature.PROXY_OVERRIDE) &&
        WebViewFeature.isFeatureSupported(WebViewFeature.PROXY_OVERRIDE_REVERSE_BYPASS)

    fun key(host: String, port: Int?): String = "$host>$port"

    fun route(host: String, port: Int, main: Executor, then: () -> Unit) {
        val key = key(host, port)
        if (routed == key) return then()
        val config = ProxyConfig.Builder()
            .addProxyRule("127.0.0.1:$port")
            .addBypassRule(host)
            .setReverseBypassEnabled(true) // the listed host is the only one that uses the proxy
            .build()
        ProxyController.getInstance().setProxyOverride(config, main) { routed = key; then() }
    }

    fun clear(main: Executor, then: () -> Unit) {
        if (routed == null) return then()
        ProxyController.getInstance().clearProxyOverride(main) { routed = null; then() }
    }
}
