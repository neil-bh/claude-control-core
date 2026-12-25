package app.claudecontrol.net

import app.claudecontrol.go.tailnet.Host
import app.claudecontrol.go.tailnet.Tailnet as Go
import java.net.NetworkInterface

/** The Tailscale node inside the app (android-auto/tsnet). Behind an interface so the tests need no native library. */
interface TailNode {
    fun start(stateDir: String, name: String, allowed: String)
    fun stop()
    fun proxyPort(): Int
    fun proxyPassword(): String
    fun status(): String
    fun login()
    fun logout()
}

object GoNode : TailNode {
    override fun start(stateDir: String, name: String, allowed: String) = Go.start(stateDir, name, allowed, Interfaces)
    override fun stop() = Go.stop()
    override fun proxyPort(): Int = Go.proxyPort().toInt()
    override fun proxyPassword(): String = Go.proxyPassword()
    override fun status(): String = Go.status()
    override fun login() = Go.login()
    override fun logout() = Go.logout()

    /** Go may not list the interfaces itself on Android 11+, so it asks here (the format: tsnet/interfaces.go). */
    private object Interfaces : Host {
        override fun interfaces(): String = try {
            NetworkInterface.getNetworkInterfaces()?.toList().orEmpty().joinToString("\n") { n ->
                val flags = buildString {
                    if (n.isUp) append('u')
                    if (n.isLoopback) append('l')
                    if (n.isPointToPoint) append('p')
                    if (n.supportsMulticast()) append('m')
                    if (n.interfaceAddresses.any { it.broadcast != null }) append('b')
                }.ifEmpty { "-" }
                val addrs = n.interfaceAddresses.mapNotNull { a ->
                    a.address?.hostAddress?.substringBefore('%')?.let { "$it/${a.networkPrefixLength}" }
                }
                "${n.name} ${n.index} ${n.mtu} $flags ${addrs.joinToString(" ")}"
            }
        } catch (e: Exception) {
            ""
        }
    }
}
