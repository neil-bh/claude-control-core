package app.claudecontrol.net

import java.time.Instant
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.util.Locale

/** The one line Settings says about the built-in Tailscale. */
object TailnetLine {
    fun of(s: Tailnet.State, zone: ZoneId = ZoneId.systemDefault()): String = when {
        s.running -> {
            val who = s.account?.let { " as $it" } ?: ""
            val until = s.expiry?.let { e -> runCatching { DateTimeFormatter.ofPattern("d MMM yyyy", Locale.UK).withZone(zone).format(Instant.parse(e)) }.getOrNull() }
            "Connected$who." + if (until != null) " Sign-in lasts until $until." else ""
        }
        s.needsSignIn -> "Not signed in."
        s.state == "NeedsMachineAuth" -> "Waiting for approval in the Tailscale admin console."
        s.error != null -> "Problem: ${s.error}"
        else -> "Connecting…"
    }
}
