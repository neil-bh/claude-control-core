package app.claudecontrol.auth

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.withContext
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONObject
import app.claudecontrol.api.HttpBoardApi
import java.io.IOException

data class AuthStatus(
    val mode: String,
    val deviceName: String?,
    val stepup: Boolean,
    val totp: Boolean,
    val bootstrapNeeded: Boolean,
    /** pending | approved | expired, when asked about a request id. */
    val request: String?,
    /** This device has a fingerprint key on the board. */
    val bio: Boolean = false,
) {
    val on: Boolean get() = mode == "on"
}

sealed interface Enrol {
    data class Pending(val id: String, val code: String, val expiresAt: Long) : Enrol

    /** No device has ever existed: the first one needs the server's one-time code, which the board's /signin page takes. */
    data object NeedsBootstrap : Enrol

    data class Failed(val why: String) : Enrol
}

sealed interface Claim {
    data class Token(val token: String) : Claim
    data object Pending : Claim
    data object Expired : Claim
    data class Failed(val why: String) : Claim
}

enum class StepUpResult { OK, BAD_CODE, LIMITED, SIGN_IN_FIRST, FAILED }

/** The board's /api/auth/ routes (docs/board.md, "Sign-in enforcement"). Writes carry X-Board: 1 and no Origin, like every call the app makes. */
class AuthApi(
    private val baseUrl: () -> String,
    private val client: OkHttpClient = HttpBoardApi.defaultClient(),
) {
    class AuthUnreachable(cause: Throwable) : IOException("Can't reach the server: is Tailscale on?", cause)

    internal suspend fun postRaw(path: String, body: JSONObject): Pair<Int, JSONObject> = post(path, body)

    private suspend fun post(path: String, body: JSONObject): Pair<Int, JSONObject> = withContext(Dispatchers.IO) {
        try {
            val req = Request.Builder().url(baseUrl().trim().trimEnd('/') + "/api/auth/" + path).header("X-Board", "1")
                .post(body.toString().toRequestBody("application/json".toMediaType())).build()
            client.newCall(req).execute().use { r ->
                val o = try { JSONObject(r.body?.string().orEmpty()) } catch (e: Exception) { JSONObject() }
                r.code to o
            }
        } catch (e: IOException) {
            throw AuthUnreachable(e)
        } catch (e: IllegalArgumentException) {
            throw AuthUnreachable(e)
        }
    }

    suspend fun status(requestId: String? = null): AuthStatus {
        val (code, o) = post("status", JSONObject().also { if (requestId != null) it.put("id", requestId) })
        if (code == 404) return AuthStatus("off", null, false, false, false, null) // a board from before sign-in
        if (code !in 200..299 || !o.optBoolean("ok")) throw IOException("Claude Control answered $code.")
        return AuthStatus(
            mode = o.optString("mode", "off"),
            deviceName = if (o.isNull("name")) null else o.optString("name").ifBlank { null },
            stepup = o.optBoolean("stepup"),
            totp = o.optBoolean("totp"),
            bootstrapNeeded = o.optBoolean("bootstrap_code_needed"),
            request = if (o.isNull("request")) null else o.optString("request").ifBlank { null },
            bio = o.optBoolean("bio"),
        )
    }

    suspend fun enrol(name: String): Enrol {
        val (code, o) = post("enrol", JSONObject().put("name", name))
        return when {
            code == 200 && o.optString("id").isNotBlank() -> Enrol.Pending(o.getString("id"), o.optString("code"), o.optLong("expires"))
            o.optString("error") == "bootstrap_code_required" -> Enrol.NeedsBootstrap
            o.optString("error") == "too_many_requests" || o.optString("error") == "rate_limited" -> Enrol.Failed("Too many requests: wait a few minutes.")
            else -> Enrol.Failed("Claude Control answered $code.")
        }
    }

    /** The waiting phone collects its token, once. */
    suspend fun claim(id: String): Claim {
        val (code, o) = post("claim", JSONObject().put("id", id))
        return when {
            code == 200 && o.optString("token").isNotBlank() -> Claim.Token(o.getString("token"))
            code == 409 -> Claim.Pending
            code == 404 -> Claim.Expired
            else -> Claim.Failed("Claude Control answered $code.")
        }
    }

    suspend fun stepup(digits: String): StepUpResult {
        val (code, o) = post("stepup", JSONObject().put("code", digits))
        return when {
            code == 200 && o.optBoolean("ok") -> StepUpResult.OK
            code == 401 -> StepUpResult.SIGN_IN_FIRST
            code == 429 -> StepUpResult.LIMITED
            code == 400 -> StepUpResult.BAD_CODE
            else -> StepUpResult.FAILED
        }
    }
}

/** Polls an enrol request until the server side approves it, then claims the token. */
object SignInFlow {
    sealed interface Outcome {
        data class Signed(val token: String) : Outcome
        data object Expired : Outcome
        data object TimedOut : Outcome
        data class Failed(val why: String) : Outcome
    }

    suspend fun waitAndClaim(api: AuthApi, id: String, everyMs: Long = 2000, maxMs: Long = 10 * 60_000L): Outcome {
        var waited = 0L
        while (waited <= maxMs) {
            try {
                when (api.status(id).request) {
                    "approved" -> when (val c = api.claim(id)) {
                        is Claim.Token -> return Outcome.Signed(c.token)
                        Claim.Expired -> return Outcome.Expired
                        is Claim.Failed -> return Outcome.Failed(c.why)
                        Claim.Pending -> {}
                    }
                    "expired", null -> return Outcome.Expired
                    else -> {}
                }
            } catch (e: IOException) {
                // a short Tailscale drop: keep waiting
            }
            delay(everyMs)
            waited += everyMs
        }
        return Outcome.TimedOut
    }

    /** Is [url] the board's sign-in page (which the app answers natively, except for the first device). */
    fun isSignInPath(url: String?): Boolean {
        val p = try { java.net.URI(url ?: return false).path.orEmpty() } catch (e: Exception) { return false }
        return p == "/signin" || p.startsWith("/signin/")
    }

    /** `board_device` out of a WebView cookie header ("a=b; board_device=TOKEN; c=d"). */
    fun cookieToken(cookieHeader: String?): String? =
        cookieHeader?.split(';')?.map { it.trim() }?.firstOrNull { it.startsWith(DeviceAuth.COOKIE + "=") }
            ?.substringAfter('=')?.takeIf { it.isNotBlank() }
}

/** Holds a native call while the person confirms on the phone: posts a notice, then waits (up to [maxMs]) for the step-up to show in status. */
class StepUpWait(
    private val notify: () -> Unit,
    private val stepupDone: suspend () -> Boolean,
    private val everyMs: Long = 2000,
    private val maxMs: Long = 45_000,
) {
    suspend fun await(): Boolean {
        notify()
        var waited = 0L
        while (waited < maxMs) {
            delay(everyMs)
            waited += everyMs
            if (try { stepupDone() } catch (e: IOException) { false }) return true
        }
        return false
    }
}
