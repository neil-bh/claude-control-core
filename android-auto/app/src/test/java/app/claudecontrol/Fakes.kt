package app.claudecontrol

import androidx.car.app.CarContext
import androidx.car.app.testing.TestCarContext
import androidx.test.core.app.ApplicationProvider
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import app.claudecontrol.api.BoardApi
import app.claudecontrol.api.BoardError
import app.claudecontrol.api.BoardSnapshot
import app.claudecontrol.api.ReplyText
import app.claudecontrol.api.SpeakPlan
import app.claudecontrol.api.SpeechStatus
import app.claudecontrol.api.WhoAmI
import app.claudecontrol.audio.Recording
import app.claudecontrol.audio.ReplyReader
import app.claudecontrol.audio.VoiceRecorder
import app.claudecontrol.car.AskClient
import app.claudecontrol.car.AskResult
import app.claudecontrol.car.CarDeps
import app.claudecontrol.car.SessionStore

fun demoSnapshot(): BoardSnapshot = BoardSnapshot.parse(FakeApi::class.java.getResource("/state-demo.json")!!.readText())
    .let { d -> d.copy(sessions = d.sessions.map { if (it.tmux == "home-assistant") it.copy(command = "git status --short") else it }) }

class FakeApi(var snapshot: BoardSnapshot = demoSnapshot()) : BoardApi {
    val prompts = mutableListOf<Pair<String, String>>()
    val enters = mutableListOf<Boolean>()
    var sttText = "Ship it."
    var sttAudio: ByteArray? = null
    var reply: ReplyText? = null
    var stateError: Exception? = null
    var promptError: Exception? = null

    override suspend fun state(): BoardSnapshot = stateError?.let { throw it } ?: snapshot
    override suspend fun whoami(): WhoAmI = whoamiError?.let { throw it } ?: WhoAmI(true, "owner@test")
    override suspend fun speechStatus() = SpeechStatus(true, true, listOf("af_heart"), null)
    override suspend fun prompt(session: String, text: String, enter: Boolean) {
        promptError?.let { throw it }
        prompts += session to text
        enters += enter
    }
    override suspend fun speak(session: String) = SpeakPlan("id", 1, "preview", true)
    override suspend fun tts(id: String, n: Int, voice: String, speed: Float): Pair<String, ByteArray> = throw BoardError.ServiceDown("")
    override suspend fun stt(audio: ByteArray): String {
        sttAudio = audio
        return sttText
    }
    override suspend fun carReply(session: String): ReplyText? = reply
    var companionInfo: CompanionInfo? = CompanionInfo(1, "0.29.0", "0.2.0", true, "0.2.0", 2, "ab".repeat(32))
    var whoamiError: Exception? = null
    override suspend fun companion(): CompanionInfo? = companionInfo
    var usageBody: String = FakeApi::class.java.getResource("/usage-demo.json")!!.readText()
    var usageError: Exception? = null
    var usageCalls = 0
    override suspend fun usageJson(): String {
        usageCalls++
        return usageError?.let { throw it } ?: usageBody
    }
}

/** Updates in tests: what "GitHub" says is set here, downloads are recorded, nothing leaves this machine. */
class FakeReleases(
    var check: app.claudecontrol.update.AppReleases.Check =
        app.claudecontrol.update.AppReleases.Check.Unavailable("GitHub could not be reached"),
) : app.claudecontrol.update.UpdateSource {
    val downloaded = mutableListOf<app.claudecontrol.update.AppReleases.Offer>()
    var downloadError: Exception? = null
    override suspend fun check() = check
    override suspend fun download(o: app.claudecontrol.update.AppReleases.Offer, dir: java.io.File, progress: (Long) -> Unit): java.io.File {
        downloadError?.let { throw it }
        downloaded += o
        dir.mkdirs()
        return java.io.File(dir, "update.apk").apply { writeBytes(byteArrayOf(80, 75)) }
    }
}

class FakeReader : ReplyReader {
    private val s = MutableStateFlow<String?>(null)
    override val reading: StateFlow<String?> = s
    val reads = mutableListOf<String>()
    val said = mutableListOf<String>()
    override fun say(text: String) {
        said += text
    }
    override fun read(session: String, fallbackText: suspend () -> String?) {
        reads += session
        s.value = session
    }
    override fun stop() {
        s.value = null
    }
}

/** A recorder that returns at once, or waits for [finish] when [hold] is set. */
class FakeRecorder(var recording: Recording = Recording(ByteArray(32000), true), var hold: Boolean = false) : VoiceRecorder {
    var calls = 0
    private var gate = CompletableDeferred<Unit>()
    override suspend fun record(onLevel: (Float) -> Unit): Recording {
        calls++
        if (hold) gate.await()
        gate = CompletableDeferred()
        return recording
    }
    override fun finish() {
        gate.complete(Unit)
    }
}

fun testCarContext(apiLevel: Int): TestCarContext {
    val c = TestCarContext.createCarContext(ApplicationProvider.getApplicationContext())
    val f = CarContext::class.java.getDeclaredField("mCarAppApiLevel")
    f.isAccessible = true
    f.setInt(c, apiLevel)
    return c
}

class FakeAsk(
    var answer: AskResult = AskResult.Answer("Done.", "Done."),
    var confirmAnswer: AskResult = AskResult.Sent("Sent to homelab at 14:05", "Sent to homelab.", "homelab"),
) : AskClient {
    val asked = mutableListOf<String>()
    val projects = mutableListOf<String?>()
    val confirmed = mutableListOf<String>()
    val cancelled = mutableListOf<String>()
    override suspend fun ask(text: String, project: String?): AskResult {
        asked += text
        projects += project
        return answer
    }
    override suspend fun confirm(token: String): AskResult {
        confirmed += token
        return confirmAnswer
    }
    override suspend fun cancel(token: String) {
        cancelled += token
    }
}

class Harness(
    val api: FakeApi = FakeApi(),
    val reader: FakeReader = FakeReader(),
    val recorder: FakeRecorder? = FakeRecorder(),
    var mic: Boolean = true,
    val ask: FakeAsk = FakeAsk(),
) {
    val prefs = Prefs(ApplicationProvider.getApplicationContext<android.content.Context>())
    val store = SessionStore(api).also { it.set(SessionStore.View(api.snapshot, null, false)) }
    val deps = CarDeps(api, prefs, store, reader, { recorder }, { mic }, ask)
}
