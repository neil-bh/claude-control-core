package app.claudecontrol.car

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONObject
import app.claudecontrol.api.BoardError
import app.claudecontrol.api.HttpBoardApi
import java.io.IOException
import java.util.concurrent.TimeUnit

/** What "Ask Claude Control" came back with (the board's docs/ask.md: kind answer, clarify, confirm, sent, error). */
sealed interface AskResult {
    /** [speak] is the board's one short car-safe sentence to read aloud. */
    data class Answer(val text: String, val speak: String = "") : AskResult

    data class Option(val label: String, val project: String)

    data class Clarify(val text: String, val speak: String, val options: List<Option>) : AskResult

    /** A request waiting for Send. [strong] = destructive wording: never confirmable from the car. */
    data class Confirm(
        val text: String, val speak: String, val session: String, val message: String, val strong: Boolean, val token: String,
    ) : AskResult

    data class Sent(val text: String, val speak: String, val session: String) : AskResult

    /** The board has no /api/ask yet (a 404/405/501 that is not the board's own JSON error). */
    data object NotThere : AskResult

    data class Failed(val why: String, val speak: String = "") : AskResult
}

/**
 * The overview assistant, hands-free. Writes only happen after a confirm round trip: [ask] may return a
 * Confirm card, and only [confirm] with its token sends anything.
 */
interface AskClient {
    suspend fun ask(text: String, project: String? = null): AskResult
    suspend fun confirm(token: String): AskResult
    suspend fun cancel(token: String)

    companion object {
        val Unavailable = object : AskClient {
            override suspend fun ask(text: String, project: String?): AskResult = AskResult.NotThere
            override suspend fun confirm(token: String): AskResult = AskResult.NotThere
            override suspend fun cancel(token: String) {}
        }

        fun parse(code: Int, body: String): AskResult {
            val o = try { JSONObject(body) } catch (e: Exception) { null }
            val kind = o?.optString("kind").orEmpty()
            if (o != null && kind.isEmpty()) {
                // the board's sign-in answers (never any data): one calm line, the same words the other car calls use
                when (o.optString("error")) {
                    "not_owner" -> return AskResult.Failed(BoardError.CantConfirm().message.orEmpty())
                    "device_required", "device_invalid" -> return AskResult.Failed(BoardError.DeviceRequired().message.orEmpty())
                    "stepup_required" -> return AskResult.Failed(BoardError.StepUpRequired().message.orEmpty())
                }
            }
            if (o == null || kind.isEmpty()) {
                if (code == 404 || code == 405 || code == 501) return AskResult.NotThere
                return AskResult.Failed(if (code in 200..299) "Claude Control's answer was not readable." else "Claude Control answered $code.")
            }
            val text = o.optString("text").trim()
            val speak = o.optString("speak").trim()
            val session = o.optString("session")
            return when (kind) {
                "answer" -> if (text.isBlank()) AskResult.Failed("Claude Control had nothing to say.") else AskResult.Answer(text, speak)
                "clarify" -> {
                    val arr = o.optJSONArray("options")
                    val opts = (0 until (arr?.length() ?: 0)).mapNotNull { i ->
                        arr!!.optJSONObject(i)?.let { AskResult.Option(it.optString("label"), it.optString("project")) }
                            ?.takeIf { it.label.isNotBlank() && it.project.isNotBlank() }
                    }
                    AskResult.Clarify(text, speak, opts)
                }
                "confirm" -> {
                    val token = o.optString("confirm_token").ifBlank { o.optString("token") }
                    if (token.isBlank()) AskResult.Failed("Claude Control could not set that up.")
                    else AskResult.Confirm(text, speak, session, o.optString("message"), o.optBoolean("strong", false), token)
                }
                "sent" -> AskResult.Sent(text, speak, session)
                else -> AskResult.Failed(text.ifBlank { "Claude Control answered $code." }, speak)
            }
        }
    }
}

class HttpAskClient(
    private val baseUrl: () -> String,
    private val client: OkHttpClient = HttpBoardApi.defaultClient().newBuilder()
        .readTimeout(60, TimeUnit.SECONDS).callTimeout(75, TimeUnit.SECONDS).build(),
    /** As HttpBoardApi's: on a 403 stepup_required, notify the phone and wait; true = confirmed, then ask again once. */
    private val stepUp: (suspend () -> Boolean)? = null,
) : AskClient {
    override suspend fun ask(text: String, project: String?): AskResult =
        post(JSONObject().put("text", text).also { if (project != null) it.put("project", project) })

    override suspend fun confirm(token: String): AskResult = post(JSONObject().put("confirm_token", token))

    override suspend fun cancel(token: String) {
        post(JSONObject().put("cancel_token", token))
    }

    private suspend fun post(json: JSONObject): AskResult {
        val r = postOnce(json)
        return if (r is AskResult.Failed && r.why == BoardError.StepUpRequired().message && stepUp?.invoke() == true) postOnce(json) else r
    }

    private suspend fun postOnce(json: JSONObject): AskResult = withContext(Dispatchers.IO) {
        try {
            val req = Request.Builder().url(baseUrl().trim().trimEnd('/') + "/api/ask").header("X-Board", "1")
                .post(json.toString().toRequestBody("application/json".toMediaType())).build()
            client.newCall(req).execute().use { AskClient.parse(it.code, it.body?.string().orEmpty()) }
        } catch (e: IOException) {
            AskResult.Failed("Can't reach the server: is Tailscale on?")
        } catch (e: IllegalArgumentException) {
            AskResult.Failed("The address in Settings is not a web address.")
        }
    }
}
