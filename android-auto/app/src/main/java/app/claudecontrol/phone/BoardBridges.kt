package app.claudecontrol.phone

import android.util.Base64
import android.webkit.JavascriptInterface
import android.widget.Toast
import androidx.activity.ComponentActivity
import androidx.lifecycle.lifecycleScope
import kotlinx.coroutines.launch
import app.claudecontrol.AppSettings
import app.claudecontrol.Prefs
import app.claudecontrol.R
import app.claudecontrol.auth.AuthApi
import app.claudecontrol.auth.AuthBioApi
import app.claudecontrol.auth.BioOutcome
import app.claudecontrol.auth.BioSupport
import app.claudecontrol.auth.BiometricStepUp
import app.claudecontrol.auth.KeystoreBioKeys
import app.claudecontrol.auth.PlatformBioPrompter

/** What the page bridges need from the board screen. BoardActivity implements it privately (an object, so its own API stays small). */
internal interface BoardBridgeHost {
    val activity: ComponentActivity
    val prefs: Prefs
    /** The random per-screen key the page was given (main frame only); every change needs it. */
    val settingsKey: String
    /** True while the main frame is the board (not another site, not a sandboxed frame's say-so). */
    fun isBoard(): Boolean
    fun host(): String
    fun buzz(kind: AgentStatus.Buzz)
    fun openApps()
    fun openSettings()
    fun openConnection()
    fun reload()
    fun facts(): AppSettings.Facts
    fun usageChanged(on: Boolean)
    fun settingsChanged()
    fun confirmSignOut()
    fun confirmBoardUrl(url: String)
    fun askNotifications()
    fun askMicOrSettings()
    fun refreshUsageNow()
    fun deliverBio(cb: String, out: BioOutcome)
}

/** What the board's page may call, as window.ClaudeControlAndroid. Every call checks the main frame is the board. */
internal class BoardBridge(private val h: BoardBridgeHost) {
    private val act get() = h.activity

    @JavascriptInterface fun version(): String = if (h.isBoard()) BoardActivity.appVersion(act) else ""

    /** "android", so the board can tell this app from a browser without parsing the user agent. */
    @JavascriptInterface fun platform(): String = if (h.isBoard()) "android" else ""

    /** what this app can do for the page, as JSON. */
    @JavascriptInterface fun capabilities(): String = if (h.isBoard()) """{"settings":1,"apps":1,"haptic":1,"reload":1,"closeApp":1,"platform":"android"}""" else "{}"

    @JavascriptInterface fun openApps() { if (h.isBoard()) act.runOnUiThread { h.openApps() } }

    /** a short buzz for the page ("tick", "done", "needs"). Respects the Settings switch. */
    @JavascriptInterface fun haptic(kind: String) {
        if (!h.isBoard()) return
        act.runOnUiThread {
            if (h.prefs.agentHaptics) h.buzz(when (kind) { "needs" -> AgentStatus.Buzz.NEEDS_YOU; "tick", "done" -> AgentStatus.Buzz.FINISHED; else -> AgentStatus.Buzz.NONE })
        }
    }

    @JavascriptInterface fun openSettings() { if (h.isBoard()) act.runOnUiThread { h.openSettings() } }

    /** the menu's "Connection" row: the native screen with Built-in Tailscale (since 1.14.1). */
    @JavascriptInterface fun openConnection() { if (h.isBoard()) act.runOnUiThread { h.openConnection() } }

    /** the menu's "Close app" row: leave the app now (its screens finish; nothing else is stopped). */
    @JavascriptInterface fun closeApp() { if (h.isBoard()) act.runOnUiThread { act.finishAffinity() } }

    @JavascriptInterface fun reload() { if (h.isBoard()) act.runOnUiThread { h.reload() } }

    /** Every setter needs the main-frame key as well: the bridge object is reachable from any frame, so the URL check alone cannot tell a sandboxed iframe from the page. */
    private fun allowed(k: String) = h.isBoard() && k == h.settingsKey

    // ---- the app's settings for the board's one Settings page. Reading is harmless; every change needs the main-frame key,
    // and anything that signs out or moves the board is confirmed in a NATIVE dialog the page cannot tap.
    @JavascriptInterface fun getSettings(k: String): String = if (allowed(k)) AppSettings.json(h.prefs, h.facts()) else "{}"

    /** "ok" or why not. */
    @JavascriptInterface fun setSetting(key: String, value: String, k: String): String {
        if (!allowed(k)) return "refused"
        return when (val r = AppSettings.set(h.prefs, key, value)) {
            AppSettings.Result.Ok -> { act.runOnUiThread { if (key in AppSettings.USAGE_KEYS) h.usageChanged(value == "true"); h.settingsChanged() }; "ok" }
            is AppSettings.Result.Bad -> r.why
        }
    }

    @JavascriptInterface fun signOut(k: String): String {
        if (!allowed(k)) return "refused"
        act.runOnUiThread { h.confirmSignOut() }
        return "asked"
    }

    @JavascriptInterface fun setBoardUrl(url: String, k: String): String {
        if (!allowed(k)) return "refused"
        val ok = AppSettings.checkBoardUrl(url) ?: return "That is not a board address (it must start with https; plain http is not allowed)."
        act.runOnUiThread { h.confirmBoardUrl(ok) }
        return "asked"
    }

    /** kind: "notifications" or "mic". Asks Android (or opens its settings page when it was refused before). */
    @JavascriptInterface fun requestPermission(kind: String, k: String): String {
        if (!allowed(k)) return "refused"
        return when (kind) {
            "notifications" -> { act.runOnUiThread { h.askNotifications() }; "asked" }
            "mic" -> { act.runOnUiThread { h.askMicOrSettings() }; "asked" }
            else -> "unknown permission"
        }
    }

    @JavascriptInterface fun refreshUsage(k: String): String {
        if (!allowed(k)) return "refused"
        act.runOnUiThread { h.refreshUsageNow() }
        return "asked"
    }

    @JavascriptInterface fun saveDownload(dataUrl: String, name: String, mime: String, k: String) {
        if (!allowed(k)) return // a sandboxed frame must not be able to write files
        val comma = dataUrl.indexOf(',')
        val ok = comma > 0 && dataUrl.length <= BoardDownloads.MAX_DATA_URL && try {
            BoardDownloads.saveBytes(act, Base64.decode(dataUrl.substring(comma + 1), Base64.DEFAULT), BoardDownloads.safeName(name), mime)
        } catch (e: Exception) { false }
        act.runOnUiThread {
            Toast.makeText(act, if (ok) "Saved $name to Downloads" else "Could not save $name", Toast.LENGTH_SHORT).show()
        }
    }
}

/**
 * fingerprint step-up, as window.CCBio. The page asks; the phone does the whole exchange (nonce, fingerprint, signature)
 * and answers with one word. Every call checks the main frame is the board; the page never sees a key or a signature.
 */
internal class BoardBioBridge(private val h: BoardBridgeHost) {
    private val act get() = h.activity
    private val bioKeys by lazy { KeystoreBioKeys() }
    private var busy = false
    /** What the person agreed to in a native dialog, and until when (ms). */
    private var consentGiven: Pair<String, Long>? = null

    /** ready | no_key | none_enrolled | unsupported ("" off the board). */
    @JavascriptInterface fun available(): String = if (h.isBoard()) BioSupport.state(act, bioKeys) else ""

    @JavascriptInterface fun confirm(cb: String, k: String) = go(cb, k) { it.confirm() }

    // Turning it on or off is never silent: a NATIVE dialog (outside the page, which cannot tap it) asks first. The bridge is
    // reachable from any frame, so a page script alone must not be able to change the key.
    @JavascriptInterface fun enrol(cb: String, k: String) = go(cb, k, "enrol") { it.enrol() }

    @JavascriptInterface fun remove(cb: String, k: String) = go(cb, k, "remove") { it.remove() }

    private fun go(cb: String, k: String, consent: String? = null, act: suspend (BiometricStepUp) -> BioOutcome) {
        // the main-frame key, like the settings setters: the bridge is injected in every frame, so the URL check alone
        // cannot stop a sandboxed iframe raising a fingerprint prompt. No key, no prompt (and no callback).
        if (!h.isBoard() || k != h.settingsKey || !Regex("b[0-9]{1,9}").matches(cb)) return
        val a = this.act
        a.runOnUiThread {
            if (busy) { h.deliverBio(cb, BioOutcome.CANCELLED); return@runOnUiThread }
            val start = {
                busy = true
                a.lifecycleScope.launch {
                    val out = try {
                        act(BiometricStepUp(bioKeys, PlatformBioPrompter(a, a.getString(R.string.bio_prompt_for, h.host())), AuthBioApi(AuthApi({ h.prefs.boardUrl }))))
                    } catch (e: Exception) {
                        BioOutcome.FAILED
                    }
                    busy = false
                    h.deliverBio(cb, out)
                }
            }
            if (consent == null || (consentGiven?.first == consent && System.currentTimeMillis() < consentGiven!!.second)) { start(); return@runOnUiThread }
            val on = consent == "enrol"
            android.app.AlertDialog.Builder(a)
                .setTitle(if (on) R.string.bio_ask_on_title else R.string.bio_ask_off_title)
                .setMessage(if (on) R.string.bio_ask_on_msg else R.string.bio_ask_off_msg)
                .setPositiveButton(if (on) R.string.bio_ask_on else R.string.bio_ask_off) { _, _ ->
                    consentGiven = consent to (System.currentTimeMillis() + 120_000L) // the retry after typing the code needs no second tap
                    start()
                }
                .setNegativeButton(android.R.string.cancel) { _, _ -> h.deliverBio(cb, BioOutcome.CANCELLED) }
                .setOnCancelListener { h.deliverBio(cb, BioOutcome.CANCELLED) }
                .show()
        }
    }
}
