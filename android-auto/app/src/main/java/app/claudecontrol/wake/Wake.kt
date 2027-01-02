package app.claudecontrol.wake

import android.content.SharedPreferences
import android.util.Base64
import androidx.core.content.edit
import kotlinx.coroutines.delay
import org.json.JSONObject
import app.claudecontrol.auth.SecretBox
import java.net.DatagramPacket
import java.net.DatagramSocket
import java.net.HttpURLConnection
import java.net.InetAddress
import java.net.URL

/** What the app keeps so it can wake the server while the server cannot answer (the board's GET /api/control/apps/wake). */
data class WakeInfo(val mac: String, val broadcast: String, val relay: String?, val name: String) {
    /** Never shows the relay URL (it is a secret): this is what a log line or a crash report would print. */
    override fun toString() = "WakeInfo(mac=$mac, broadcast=$broadcast, relay=${if (relay == null) "none" else "set"}, name=$name)"

    companion object {
        /** Null when the answer is not a good one (not ok, or no usable MAC). */
        fun parse(json: String?): WakeInfo? = try {
            val o = JSONObject(json ?: return null)
            val mac = o.optString("mac")
            if (!o.optBoolean("ok") || Wake.packet(mac) == null) null
            else WakeInfo(
                mac = mac,
                broadcast = o.optString("broadcast").trim(),
                relay = o.optString("relay").trim().takeIf { Wake.isHttps(it) },
                name = o.optString("name").trim().ifBlank { "server" },
            )
        } catch (e: Exception) {
            null
        }
    }
}

/** Wake-on-LAN: the magic packet, the LAN broadcast, and the optional relay (a Home Assistant webhook). Pure; no Android classes. */
object Wake {
    const val PORT = 9
    const val PACKET_SIZE = 102
    const val POLL_EVERY_MS = 5_000L
    const val GIVE_UP_MS = 180_000L

    /** 6 x 0xFF then the MAC 16 times; null for anything that is not six hex pairs split by ':' or '-' (or none). */
    fun packet(mac: String): ByteArray? {
        val t = mac.trim()
        val parts = when {
            t.contains(':') && !t.contains('-') -> t.split(':')
            t.contains('-') && !t.contains(':') -> t.split('-')
            else -> return null
        }
        if (parts.size != 6) return null
        val bytes = ByteArray(6)
        for ((i, p) in parts.withIndex()) {
            if (p.length != 2) return null
            bytes[i] = (p.toIntOrNull(16) ?: return null).toByte()
            if (!p.all { it in '0'..'9' || it in 'a'..'f' || it in 'A'..'F' }) return null
        }
        val out = ByteArray(PACKET_SIZE)
        for (i in 0 until 6) out[i] = 0xFF.toByte()
        for (r in 0 until 16) System.arraycopy(bytes, 0, out, 6 + r * 6, 6)
        return out
    }

    fun isHttps(url: String): Boolean = try {
        val u = java.net.URI(url.trim())
        u.scheme.equals("https", ignoreCase = true) && !u.host.isNullOrBlank()
    } catch (e: Exception) {
        false
    }

    /** Where the packet goes: the card's own broadcast address (when it is a plain IPv4 one) and the limited broadcast. */
    fun targets(info: WakeInfo): List<String> =
        listOfNotNull(info.broadcast.takeIf { Regex("""\d{1,3}(\.\d{1,3}){3}""").matches(it) }, "255.255.255.255").distinct()

    /**
     * Sends the magic packet three times, 100 ms apart, to every target. Blocking: call it off the main thread.
     * [bind] is where the caller points the socket at the Wi-Fi network (so a Tailscale VPN does not swallow a LAN
     * broadcast). [open] is the socket factory, replaceable in a test. Returns how many sends went out.
     */
    fun sendLan(info: WakeInfo, bind: (DatagramSocket) -> Unit = {}, open: () -> DatagramSocket = { DatagramSocket() }, pause: (Long) -> Unit = { Thread.sleep(it) }): Int {
        val data = packet(info.mac) ?: return 0
        var sent = 0
        open().use { s ->
            s.broadcast = true
            try { bind(s) } catch (e: Exception) { /* no Wi-Fi to bind: send on the default network */ }
            for (round in 0 until 3) {
                if (round > 0) pause(100)
                for (t in targets(info)) {
                    try { s.send(DatagramPacket(data, data.size, InetAddress.getByName(t), PORT)); sent++ } catch (e: Exception) { /* that route is down; the others may work */ }
                }
            }
        }
        return sent
    }

    /** POSTs the relay (empty body, 10 s, https only, no redirects). True on a 2xx. The URL is a secret: it is never logged or put in an error. */
    fun relay(url: String, open: (URL) -> HttpURLConnection = { it.openConnection() as HttpURLConnection }): Boolean {
        if (!isHttps(url)) return false
        return try {
            val c = open(URL(url.trim()))
            try {
                c.requestMethod = "POST"
                c.connectTimeout = 10_000
                c.readTimeout = 10_000
                c.instanceFollowRedirects = false
                c.doOutput = true
                c.setFixedLengthStreamingMode(0)
                c.outputStream.close()
                c.responseCode in 200..299
            } finally {
                c.disconnect()
            }
        } catch (e: Exception) {
            false
        }
    }

    /** Asks [probe] every [everyMs] until it says the server is up or [giveUpMs] has gone by. True when it came up. */
    suspend fun waitUp(probe: suspend () -> Boolean, everyMs: Long = POLL_EVERY_MS, giveUpMs: Long = GIVE_UP_MS): Boolean {
        var waited = 0L
        while (waited <= giveUpMs) {
            if (probe()) return true
            delay(everyMs)
            waited += everyMs
        }
        return false
    }
}

/** The wake answer kept on the phone. The MAC and broadcast are plain prefs; the relay URL is sealed like the sign-in token. */
class WakeStore(private val sp: SharedPreferences, private val box: SecretBox) {
    fun load(): WakeInfo? {
        val mac = sp.getString(K_MAC, null)?.takeIf { Wake.packet(it) != null } ?: return null
        val relay = sp.getString(K_RELAY, null)?.let {
            try { String(box.open(Base64.decode(it, Base64.NO_WRAP)), Charsets.UTF_8).takeIf(Wake::isHttps) } catch (e: Exception) { null }
        }
        return WakeInfo(mac, sp.getString(K_BC, "").orEmpty(), relay, sp.getString(K_NAME, null) ?: "server")
    }

    /** [host] is the address it came from: another server's details and times are dropped first. */
    fun save(i: WakeInfo, host: String? = null) {
        if (host != null) { if (!isFor(host)) clear(); sp.edit { putString(K_HOST, host) } }
        val sealed = i.relay?.let { Base64.encodeToString(box.seal(it.toByteArray(Charsets.UTF_8)), Base64.NO_WRAP) }
        sp.edit { putString(K_MAC, i.mac); putString(K_BC, i.broadcast); putString(K_NAME, i.name); if (sealed == null) remove(K_RELAY) else putString(K_RELAY, sealed) }
    }

    fun clear() = sp.edit { clear() }

    /** Are the kept details for the server at [host]? (Kept by an older version: no host, taken as yes.) */
    fun isFor(host: String): Boolean = sp.getString(K_HOST, null)?.equals(host, ignoreCase = true) ?: true

    /** When the server last answered (unix seconds), 0 when it never has. */
    val seen: Long get() = sp.getLong(K_SEEN, 0)
    /** The server at [host] answered. Cheap to call on every answer: written at most once a minute, and only for the server kept here. */
    fun sawServer(host: String, now: Long = System.currentTimeMillis() / 1000) {
        if (isFor(host) && now - seen !in 0 until 60) sp.edit { putLong(K_SEEN, now) }
    }
    /** Has this phone ever reached the server at [host]? (Details kept by an older version count too.) */
    fun everSaw(host: String): Boolean = (seen > 0 || sp.contains(K_MAC)) && isFor(host)

    fun saveTold(t: Triple<Int, Int, Int>) = sp.edit { putInt(K_TOLD_SLEEP, t.first); putInt(K_TOLD_OFF, t.second); putInt(K_OFF_AFTER, t.third) }

    fun estimate(): WakeEstimate =
        WakeEstimate.of(sp.getInt(K_SLEEP, 0), sp.getInt(K_OFF, 0), sp.getInt(K_TOLD_SLEEP, 0), sp.getInt(K_TOLD_OFF, 0), sp.getInt(K_OFF_AFTER, 0))

    /** Keeps how long a real wake took, for the next countdown. */
    fun learn(off: Boolean, took: Int) { if (took in WakeEstimate.SANE) sp.edit { putInt(if (off) K_OFF else K_SLEEP, took) } }

    companion object {
        fun open(c: android.content.Context): WakeStore? = try {
            WakeStore(c.applicationContext.getSharedPreferences("claude-control-wake", android.content.Context.MODE_PRIVATE), app.claudecontrol.auth.KeystoreSecretBox("cc_wake_relay_v1"))
        } catch (e: Exception) { null }

        private const val K_HOST = "host"
        private const val K_SEEN = "seen"
        private const val K_SLEEP = "took_sleep"
        private const val K_OFF = "took_off"
        private const val K_TOLD_SLEEP = "told_sleep"
        private const val K_TOLD_OFF = "told_off"
        private const val K_OFF_AFTER = "off_after"
        private const val K_MAC = "mac"
        private const val K_BC = "broadcast"
        private const val K_NAME = "name"
        private const val K_RELAY = "relay_sealed"
    }
}
