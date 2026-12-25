package app.claudecontrol.audio

import android.content.Context
import android.media.AudioAttributes
import android.media.AudioFocusRequest
import android.media.AudioManager
import android.media.MediaPlayer
import android.speech.tts.TextToSpeech
import android.speech.tts.UtteranceProgressListener
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Deferred
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.async
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.launch
import kotlinx.coroutines.suspendCancellableCoroutine
import kotlinx.coroutines.withContext
import app.claudecontrol.Prefs
import app.claudecontrol.api.BoardApi
import app.claudecontrol.api.BoardError
import java.io.File
import java.util.Locale
import kotlin.coroutines.resume

/** Reads a session's latest reply aloud. One reading at a time; [reading] is the tmux session being read. */
interface ReplyReader {
    val reading: StateFlow<String?>
    /** [fallbackText] is what the phone's own voice says if the server's speech service is down. */
    fun read(session: String, fallbackText: suspend () -> String?)
    fun stop()

    /** Say a short sentence (an Ask answer) in the phone's own voice, out of the car speakers. */
    fun say(text: String) {}
}

/**
 * The board's voice: POST /api/control/speak, then each piece from /api/control/tts/<id>/<n> played in order
 * (the next piece is fetched while one plays). Audio focus is requested as USAGE_ASSISTANT with
 * may-duck, so it comes out of the car speakers and music dips under it. If the server's speech service
 * is down (503) the phone's TextToSpeech reads the text instead.
 */
class BoardReplyReader(
    context: Context,
    private val api: BoardApi,
    private val prefs: Prefs,
    private val scope: CoroutineScope,
    private val tell: (String) -> Unit,
) : ReplyReader {
    private val app = context.applicationContext
    private val am = app.getSystemService(Context.AUDIO_SERVICE) as AudioManager
    private val attrs = AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_ASSISTANT)
        .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH).build()
    private val focus = AudioFocusRequest.Builder(AudioManager.AUDIOFOCUS_GAIN_TRANSIENT_MAY_DUCK)
        .setAudioAttributes(attrs)
        .setOnAudioFocusChangeListener { change -> if (change == AudioManager.AUDIOFOCUS_LOSS) stop() }
        .build()
    private val state = MutableStateFlow<String?>(null)
    override val reading: StateFlow<String?> = state
    private var job: Job? = null
    private var generation = 0
    private var tts: TextToSpeech? = null

    override fun read(session: String, fallbackText: suspend () -> String?) {
        stop()
        val mine = ++generation
        state.value = session
        job = scope.launch {
            am.requestAudioFocus(focus)
            try {
                playBoard(session)
            } catch (e: BoardError.ServiceDown) {
                tell("The server's voice is off, using the phone's voice")
                val text = fallbackText()
                if (text.isNullOrBlank()) tell("Nothing to read aloud") else speakOnPhone(text)
            } catch (e: BoardError) {
                tell(e.message ?: "Could not read it aloud")
            } finally {
                am.abandonAudioFocusRequest(focus)
                if (generation == mine) state.value = null
            }
        }
    }

    override fun say(text: String) {
        if (text.isBlank()) return
        stop()
        val mine = ++generation
        job = scope.launch {
            am.requestAudioFocus(focus)
            try {
                speakOnPhone(text)
            } finally {
                am.abandonAudioFocusRequest(focus)
                if (generation == mine) state.value = null
            }
        }
    }

    override fun stop() {
        job?.cancel()
        job = null
        tts?.stop()
        state.value = null
    }

    private suspend fun playBoard(session: String) = coroutineScope {
        val plan = api.speak(session)
        val voice = prefs.voice
        val speed = prefs.speed
        var next: Deferred<Pair<String, ByteArray>>? = async { api.tts(plan.id, 0, voice, speed) }
        for (n in 0 until plan.parts) {
            val (type, bytes) = next!!.await()
            next = if (n + 1 < plan.parts) async { api.tts(plan.id, n + 1, voice, speed) } else null
            playBytes(bytes, if (type.contains("wav")) "wav" else "ogg", n)
        }
    }

    private suspend fun playBytes(bytes: ByteArray, ext: String, n: Int) {
        val f = File(app.cacheDir, "reply-$n.$ext")
        withContext(Dispatchers.IO) { f.writeBytes(bytes) }
        val mp = MediaPlayer()
        try {
            suspendCancellableCoroutine { cont ->
                mp.setAudioAttributes(attrs)
                mp.setDataSource(f.absolutePath)
                mp.setOnCompletionListener { if (cont.isActive) cont.resume(Unit) }
                mp.setOnErrorListener { _, _, _ -> if (cont.isActive) cont.resume(Unit); true }
                mp.setOnPreparedListener { it.start() }
                mp.prepareAsync()
                cont.invokeOnCancellation { try { mp.stop() } catch (_: Exception) { } }
            }
        } finally {
            mp.release()
            f.delete()
        }
    }

    private suspend fun speakOnPhone(text: String) {
        val engine = tts ?: run {
            val ready = CompletableDeferred<Boolean>()
            val t = TextToSpeech(app) { ready.complete(it == TextToSpeech.SUCCESS) }
            if (!ready.await()) {
                tell("The phone has no voice installed for read-aloud")
                return
            }
            t.language = Locale.UK
            t.setAudioAttributes(attrs)
            tts = t
            t
        }
        engine.setSpeechRate(prefs.speed)
        val chunks = text.chunked(TextToSpeech.getMaxSpeechInputLength() - 100)
        for ((i, c) in chunks.withIndex()) {
            suspendCancellableCoroutine { cont ->
                engine.setOnUtteranceProgressListener(object : UtteranceProgressListener() {
                    override fun onStart(id: String?) {}
                    override fun onDone(id: String?) { if (cont.isActive) cont.resume(Unit) }
                    @Deprecated("Deprecated in Java")
                    override fun onError(id: String?) { if (cont.isActive) cont.resume(Unit) }
                })
                engine.speak(c, TextToSpeech.QUEUE_FLUSH, null, "reply-$i")
                cont.invokeOnCancellation { engine.stop() }
            }
        }
    }

    fun shutdown() {
        stop()
        tts?.shutdown()
        tts = null
    }
}
