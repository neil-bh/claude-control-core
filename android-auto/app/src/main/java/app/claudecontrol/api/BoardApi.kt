package app.claudecontrol.api

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.channels.awaitClose
import kotlinx.coroutines.channels.trySendBlocking
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.buffer
import kotlinx.coroutines.flow.callbackFlow
import kotlinx.coroutines.withContext
import okhttp3.Call
import okhttp3.Callback
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import okhttp3.Response
import org.json.JSONObject
import app.claudecontrol.CompanionInfo
import app.claudecontrol.auth.DeviceHeaderInterceptor
import app.claudecontrol.auth.DropDeviceHeaderOffHost
import java.io.IOException
import java.util.concurrent.TimeUnit

/** Everything the car app asks of the board. An interface so the screens can be tested with a fake. */
interface BoardApi {
    suspend fun state(): BoardSnapshot
    suspend fun whoami(): WhoAmI
    suspend fun speechStatus(): SpeechStatus
    /** Types [text] into the session, then Enter. [enter] = false types the keys only (Approve's "1": the
     *  permission menu takes the digit alone, and a trailing Enter could confirm a prompt queued behind it). */
    suspend fun prompt(session: String, text: String, enter: Boolean = true)
    suspend fun speak(session: String): SpeakPlan
    /** One spoken piece: (content type, bytes). Ogg Opus normally; WAV if the server's ffmpeg could not encode. */
    suspend fun tts(id: String, n: Int, voice: String, speed: Float): Pair<String, ByteArray>
    suspend fun stt(audio: ByteArray): String
    /** The latest reply as text, or null when the board has no car-reply route (older board). */
    suspend fun carReply(session: String): ReplyText?
    /** What the board says about its companion app, or null when it has no such route (a board from before the companion). */
    suspend fun companion(): CompanionInfo?
    /** GET /api/usage (owner only): the 5-hour and weekly limits, as the board's tray app reads them. The JSON as
     *  given, so the last answer can be kept as it was. An older board answers 404 (NotFound). */
    suspend fun usageJson(): String
    /** GET /api/state as the board gave it (the widgets keep only a digest of it), or null when this API has no such call. */
    suspend fun stateJson(): String? = null
    /** GET /api/control/apps/wake (owner only): what the app needs to wake the server while it sleeps, as the board gave it. Null when this API has no such call or the board is older. */
    suspend fun wakeJson(): String? = null
    /** The board's push stream (GET /events, server-sent events): each emission is one message's JSON (a whole snapshot,
     *  then deltas marked "d":1; heartbeats are dropped). Cancelling the collector closes the connection. It fails with a
     *  BoardError (503 when the board has 16 viewers already) and completes when the server ends the stream (hourly).
     *  Null when this API has no such stream: the caller polls [state] instead. */
    fun events(): Flow<String>? = null
}

/** Reads server-sent events line by line; [onData] gets each message's data (events named other than "message", the
 *  board's "hb" heartbeat, are dropped). */
class SseParser(private val onData: (String) -> Unit) {
    private var event: String? = null
    private val data = StringBuilder()
    private var has = false

    fun line(l: String) {
        when {
            l.isEmpty() -> {
                if (has && (event == null || event == "message")) onData(data.toString())
                event = null; data.setLength(0); has = false
            }
            l.startsWith(":") -> {}
            l.startsWith("event:") -> event = l.substring(6).trim()
            l.startsWith("data:") -> {
                if (has) data.append('\n')
                data.append(l.substring(5).removePrefix(" ")); has = true
            }
        }
    }
}

/** A failure, worded for a person in a car. */
sealed class BoardError(message: String) : Exception(message) {
    class Unreachable(cause: Throwable? = null) : BoardError("Can't reach the server: is Tailscale on?") {
        init { cause?.let { initCause(it) } }
    }
    class NotOwner(detail: String) : BoardError(detail.ifBlank { "Claude Control refused: is this phone signed in to Tailscale as the server's owner?" })
    /** 403 not_owner: the board could not confirm this phone is the owner just now (often transient). The sign-in token is kept. */
    class CantConfirm : BoardError("Can't confirm you right now. Try again in a moment.")
    /** 401 device_required: this phone has no (or a revoked) sign-in token. Calm and short: the car shows it as it is. */
    class DeviceRequired : BoardError("Sign in on the phone: open Claude Control there.")
    /** 403 stepup_required: the board wants a fresh 6-digit code, which is only ever entered on the phone. */
    class StepUpRequired : BoardError("Confirm on the phone, then try again.")
    class ServiceDown(detail: String) : BoardError(detail.ifBlank { "The server's speech service is not running." })
    class NotFound(detail: String) : BoardError(detail.ifBlank { "Not found in Claude Control." })
    class Http(val code: Int, detail: String) : BoardError(detail.ifBlank { "Claude Control answered $code." })
    class Bad(detail: String) : BoardError(detail)
}

class HttpBoardApi(
    private val baseUrl: () -> String,
    client: OkHttpClient = defaultClient(),
    /** Called on a 403 stepup_required: tell the phone to ask for the code and wait; true = confirmed, then the call is retried once. */
    private val stepUp: (suspend () -> Boolean)? = null,
) : BoardApi {

    private val quick = client
    private val slow = client.newBuilder().readTimeout(150, TimeUnit.SECONDS).callTimeout(180, TimeUnit.SECONDS).build()

    private fun url(path: String): String = baseUrl().trim().trimEnd('/') + path

    private fun get(path: String): Request.Builder = Request.Builder().url(url(path)).get()

    /** Every write: X-Board: 1 and no Origin header (board_control.same_origin refuses a foreign Origin). */
    private fun post(path: String, body: ByteArray, type: String): Request.Builder =
        Request.Builder().url(url(path)).header("X-Board", "1").post(body.toRequestBody(type.toMediaType()))

    private fun postJson(path: String, json: JSONObject) = post(path, json.toString().toByteArray(), "application/json")

    private suspend fun <T> call(client: OkHttpClient, req: Request, read: (Response) -> T): T =
        try {
            callOnce(client, req, read)
        } catch (e: BoardError.StepUpRequired) {
            if (stepUp?.invoke() == true) callOnce(client, req, read) else throw e
        }

    private suspend fun <T> callOnce(client: OkHttpClient, req: Request, read: (Response) -> T): T = withContext(Dispatchers.IO) {
        val resp = try {
            client.newCall(req).execute()
        } catch (e: IOException) {
            throw BoardError.Unreachable(e)
        } catch (e: IllegalArgumentException) {
            throw BoardError.Bad("The address in Settings is not a web address.")
        }
        resp.use {
            if (!it.isSuccessful) throw errorFor(it)
            try {
                read(it)
            } catch (e: IOException) {
                throw BoardError.Unreachable(e)
            }
        }
    }

    private suspend fun json(client: OkHttpClient, req: Request): JSONObject = call(client, req) { r ->
        val body = r.body?.string().orEmpty()
        try {
            JSONObject(body)
        } catch (e: Exception) {
            // tailscale serve or a captive portal can answer with a page instead of the board's JSON
            throw BoardError.Bad("Claude Control's answer was not readable. Is the address right?")
        }
    }

    override suspend fun state(): BoardSnapshot = call(quick, get("/api/state").build()) { r ->
        try {
            BoardSnapshot.parse(r.body?.string().orEmpty())
        } catch (e: Exception) {
            throw BoardError.Bad("Claude Control's answer was not readable. Is the address right?")
        }
    }

    override suspend fun whoami(): WhoAmI {
        val o = json(quick, get("/api/control/whoami").build())
        return WhoAmI(o.optBoolean("allowed"), if (o.isNull("login")) null else o.optString("login"))
    }

    override suspend fun speechStatus(): SpeechStatus {
        val o = json(quick, postJson("/api/control/speech", JSONObject()).build())
        val v = o.optJSONArray("voices")
        return SpeechStatus(o.optBoolean("up"), o.optBoolean("ready"),
            (0 until (v?.length() ?: 0)).map { v!!.optString(it) }, o.optString("error").ifBlank { null })
    }

    override suspend fun prompt(session: String, text: String, enter: Boolean) {
        val body = JSONObject().put("session", session).put("text", text)
        if (!enter) body.put("enter", false)
        val o = json(quick, postJson("/api/control/prompt", body).build())
        if (!o.optBoolean("ok")) throw BoardError.Bad(o.optString("error", "Claude Control did not take the message."))
    }

    override suspend fun speak(session: String): SpeakPlan {
        val o = json(quick, postJson("/api/control/speak", JSONObject().put("session", session)).build())
        if (!o.optBoolean("ok")) throw BoardError.Bad(o.optString("error", "Nothing to read aloud."))
        return SpeakPlan(o.getString("id"), o.optInt("parts"), o.optString("preview"), o.optBoolean("done"))
    }

    override suspend fun tts(id: String, n: Int, voice: String, speed: Float): Pair<String, ByteArray> {
        val req = get("/api/control/tts/$id/$n?voice=$voice&speed=${"%.1f".format(java.util.Locale.ROOT, speed)}").build()
        return call(slow, req) { r -> (r.header("Content-Type") ?: "audio/ogg") to (r.body?.bytes() ?: ByteArray(0)) }
    }

    override suspend fun stt(audio: ByteArray): String {
        val o = json(slow, post("/api/control/stt", audio, "application/octet-stream").build())
        if (!o.optBoolean("ok", true)) throw BoardError.Bad(o.optString("error", "The server could not hear that."))
        return o.optString("text").trim()
    }

    override suspend fun carReply(session: String): ReplyText? = try {
        val o = json(quick, postJson("/api/control/car-reply", JSONObject().put("session", session)).build())
        if (!o.optBoolean("ok")) null else ReplyText(o.optString("text"), o.optBoolean("done"), true)
    } catch (e: BoardError.NotFound) {
        null // an older board without the route, or no reply yet
    }

    override suspend fun companion(): CompanionInfo? = try {
        val o = json(quick, get("/api/control/companion").build())
        if (!o.optBoolean("ok")) null else CompanionInfo(
            api = o.optInt("api", 0),
            boardVersion = o.str("board_version").orEmpty(),
            minAppVersion = o.str("min_app_version").orEmpty(),
            available = o.optBoolean("available"),
            latestVersion = o.str("latest_version"),
            latestCode = if (o.isNull("latest_code")) null else o.optInt("latest_code"),
            apkSha256 = o.str("apk_sha256"),
            problem = o.str("problem")?.take(200),
            apkSize = if (o.isNull("apk_size")) null else o.optLong("apk_size").takeIf { it > 0 },
        )
    } catch (e: BoardError.NotFound) {
        null
    }

    override suspend fun stateJson(): String? = call(quick, get("/api/state").build()) { r -> r.body?.string().orEmpty() }

    override suspend fun wakeJson(): String? = try {
        call(quick, get("/api/control/apps/wake").build()) { r -> r.body?.string().orEmpty() }
    } catch (e: BoardError.NotFound) {
        null
    }

    override suspend fun usageJson(): String = call(quick, get("/api/usage").build()) { r -> r.body?.string().orEmpty() }

    /** Heartbeats come every ~2 s, so a stream silent for 30 s is dead; no call timeout (it lasts up to an hour). */
    private val streaming = client.newBuilder().readTimeout(30, TimeUnit.SECONDS).callTimeout(0, TimeUnit.SECONDS).build()

    override fun events(): Flow<String>? = callbackFlow<String> {
        val req = try {
            get("/events").header("Accept", "text/event-stream").build()
        } catch (e: IllegalArgumentException) {
            close(BoardError.Bad("The address in Settings is not a web address.")); return@callbackFlow
        }
        val call = streaming.newCall(req)
        call.enqueue(object : Callback {
            override fun onFailure(call: Call, e: IOException) { close(BoardError.Unreachable(e)) }
            override fun onResponse(call: Call, response: Response) {
                response.use { r ->
                    if (!r.isSuccessful) { close(errorFor(r)); return }
                    try {
                        val parser = SseParser { trySendBlocking(it) }
                        val src = r.body!!.source()
                        while (true) parser.line(src.readUtf8Line() ?: break)
                        close()
                    } catch (e: IOException) {
                        close(if (call.isCanceled()) null else BoardError.Unreachable(e))
                    }
                }
            }
        })
        awaitClose { call.cancel() }
    }.buffer(64)

    private fun JSONObject.str(k: String): String? = if (isNull(k)) null else optString(k).ifBlank { null }

    private fun errorFor(r: Response): BoardError {
        val detail = try {
            val body = r.body?.string().orEmpty()
            JSONObject(body).optString("error").ifBlank { body.trim().take(160) }
        } catch (e: Exception) {
            ""
        }
        return when (r.code) {
            401 -> if (detail == "device_required" || detail == "device_invalid" || detail.isBlank()) BoardError.DeviceRequired() else BoardError.Http(401, detail)
            403 -> when (detail) {
                "stepup_required" -> BoardError.StepUpRequired()
                "not_owner" -> BoardError.CantConfirm()
                else -> BoardError.NotOwner(detail)
            }
            404 -> BoardError.NotFound(detail)
            502 -> BoardError.Http(502, "The server answered, but Claude Control is not running on it.")
            503, 504 -> BoardError.ServiceDown(detail)
            else -> BoardError.Http(r.code, detail)
        }
    }

    companion object {
        /** Claude Control Companion, as the board's logs see it (before: "CCCC/…", Car Companion). */
        const val USER_AGENT = "ClaudeControlCompanion/1.0 (Android)"

        /** One base client for the process, so every API (and newBuilder copy) shares one connection pool and dispatcher. */
        private val base: OkHttpClient by lazy { build() }

        fun defaultClient(): OkHttpClient = base

        private fun build(): OkHttpClient = OkHttpClient.Builder()
            .connectTimeout(8, TimeUnit.SECONDS)
            .readTimeout(20, TimeUnit.SECONDS)
            .callTimeout(30, TimeUnit.SECONDS)
            .retryOnConnectionFailure(true)
            .proxySelector(app.claudecontrol.net.Tailnet.proxySelector) // built-in Tailscale, for the board's host only
            .proxyAuthenticator(app.claudecontrol.net.Tailnet.proxyAuthenticator)
            .addInterceptor { chain ->
                chain.proceed(chain.request().newBuilder().header("User-Agent", USER_AGENT).build())
            }
            .addInterceptor(DeviceHeaderInterceptor()) // X-Board-Device, to the board's own host only; nothing when not signed in
            .addNetworkInterceptor(DropDeviceHeaderOffHost()) // and never onto another host after a redirect
            .build()
    }
}
