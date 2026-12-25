package app.claudecontrol.auth

import android.content.Context
import android.content.SharedPreferences
import android.util.Base64
import androidx.core.content.edit
import okhttp3.Interceptor
import okhttp3.Response

/**
 * This phone's sign-in token for the board (board_auth.py device token, `<id>.<secret>.<hmac>`). Only the sealed
 * bytes are written to disk ([SecretBox]); the token is never logged and never shown. The host it was issued for is
 * kept beside it, so it is only ever sent to that host.
 */
class DeviceTokenStore(private val sp: SharedPreferences, private val box: SecretBox) {
    /** The token, or null when there is none or it cannot be opened (a lost key: then it is forgotten, so the app asks to sign in again). */
    fun token(): String? {
        val s = sp.getString(K_TOKEN, null) ?: return null
        cached?.let { (sealed, plain) -> if (sealed == s) return plain } // the Keystore is not asked again for the same sealed bytes
        return try {
            String(box.open(Base64.decode(s, Base64.NO_WRAP)), Charsets.UTF_8).takeIf { it.isNotBlank() }?.also { cached = s to it }
        } catch (e: Exception) {
            clear()
            null
        }
    }

    /** (sealed string, opened token) of the last successful open. */
    @Volatile private var cached: Pair<String, String>? = null

    fun host(): String? = sp.getString(K_HOST, null)
    fun name(): String? = sp.getString(K_NAME, null)
    val signedIn: Boolean get() = token() != null

    fun save(token: String, host: String, name: String?) {
        val sealed = Base64.encodeToString(box.seal(token.toByteArray(Charsets.UTF_8)), Base64.NO_WRAP)
        sp.edit(commit = true) { putString(K_TOKEN, sealed); putString(K_HOST, host.lowercase()); putString(K_NAME, name) }
    }

    fun clear() { cached = null; sp.edit(commit = true) { remove(K_TOKEN); remove(K_HOST); remove(K_NAME) } }

    private companion object {
        const val K_TOKEN = "device_token_sealed"
        const val K_HOST = "device_token_host"
        const val K_NAME = "device_name"
    }
}

/**
 * The one place the app finds its token. The Application installs it; until then (and in plain unit tests) there is
 * no store and nothing is sent, so with the board's sign-in off nothing about any request changes.
 */
object DeviceAuth {
    const val HEADER = "X-Board-Device"
    const val COOKIE = "board_device"

    @Volatile var provider: () -> DeviceTokenStore? = { null }

    fun store(): DeviceTokenStore? = try { provider() } catch (e: Exception) { null }

    /** Called once from the Application. The store is built on first use; a phone whose Keystore will not work has no store. */
    fun install(context: Context) {
        val app = context.applicationContext
        val lazyStore by lazy {
            try {
                DeviceTokenStore(app.getSharedPreferences("claude-control-auth", Context.MODE_PRIVATE), KeystoreSecretBox())
            } catch (e: Exception) {
                null
            }
        }
        provider = { lazyStore }
    }

    fun signedIn(): Boolean = store()?.signedIn == true

    /** A token the board handed over (claim, or the page's cookie): keep it. */
    fun save(token: String, host: String, name: String?) { store()?.save(token, host, name) }

    fun signOut() { store()?.clear() }
}

/** Adds X-Board-Device to a request for the host the token was issued for, and forgets the token if the board says it is no good. */
class DeviceHeaderInterceptor(private val store: () -> DeviceTokenStore? = { DeviceAuth.store() }) : Interceptor {
    override fun intercept(chain: Interceptor.Chain): Response {
        val req = chain.request()
        val s = store()
        val token = if (req.header(DeviceAuth.HEADER) == null && s != null && s.host() == req.url.host.lowercase()) s.token() else null
        if (token == null) return chain.proceed(req)
        val resp = chain.proceed(req.newBuilder().header(DeviceAuth.HEADER, token).build())
        // Only the board's "device_invalid" (a token was presented and is revoked/unknown/bad) forgets the token. An old
        // board's "device_required" while a token is held, and a 403 not_owner (a transient owner check), keep it.
        if (resp.code == 401 && AuthVerdict.classify(resp.code, resp.peekBody(512).string()) == AuthVerdict.INVALID) s?.clear()
        return resp
    }
}

/** What an auth refusal from the board means for the stored token (the board's contract: device_required / device_invalid / not_owner). */
enum class AuthVerdict {
    /** 401 device_invalid: the token we sent is revoked, unknown or bad. Forget it. */
    INVALID,
    /** 401 device_required (or an old board's bare 401): no token was seen. A held token is NOT cleared; sign in is offered once. */
    REQUIRED,
    /** 403 not_owner: the board could not confirm the Tailscale owner right now. Keep the token, say try again. */
    CANT_CONFIRM,
    OTHER;

    companion object {
        fun classify(code: Int, body: String): AuthVerdict {
            val err = try { org.json.JSONObject(body).optString("error") } catch (e: Exception) { "" }
            return when {
                code == 401 && err == "device_invalid" -> INVALID
                code == 401 && (err == "device_required" || err.isBlank()) -> REQUIRED
                code == 403 && err == "not_owner" -> CANT_CONFIRM
                else -> OTHER
            }
        }
    }
}

/**
 * A network interceptor (it sees every redirect hop): X-Board-Device is dropped from any request whose host is not the
 * one the token was issued for, so a redirect off the board never carries the token with it.
 */
class DropDeviceHeaderOffHost(private val store: () -> DeviceTokenStore? = { DeviceAuth.store() }) : Interceptor {
    override fun intercept(chain: Interceptor.Chain): Response {
        val req = chain.request()
        if (req.header(DeviceAuth.HEADER) != null && store()?.host() != req.url.host.lowercase()) {
            return chain.proceed(req.newBuilder().removeHeader(DeviceAuth.HEADER).build())
        }
        return chain.proceed(req)
    }
}
