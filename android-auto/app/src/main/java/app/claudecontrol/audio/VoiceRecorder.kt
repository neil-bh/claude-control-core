package app.claudecontrol.audio

import android.content.Context
import android.media.AudioAttributes
import android.media.AudioFocusRequest
import android.media.AudioManager
import android.content.pm.PackageManager
import androidx.car.app.CarContext
import androidx.car.app.annotations.RequiresCarApi
import androidx.car.app.media.CarAudioRecord
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.withContext
import java.io.ByteArrayOutputStream
import android.annotation.SuppressLint
import kotlin.coroutines.coroutineContext

/** A short recording: 16 kHz mono 16-bit PCM, plus whether any speech was heard. */
class Recording(val pcm: ByteArray, val heardSpeech: Boolean) {
    val seconds: Float get() = pcm.size / 2f / Wav.SAMPLE_RATE
}

interface VoiceRecorder {
    /** Records until the speaker pauses, [finish] is called, or the time limit. Cancelling the coroutine discards it. */
    suspend fun record(onLevel: (Float) -> Unit = {}): Recording
    /** Ends the recording now and keeps what was said. */
    fun finish()
}

/**
 * The car's microphone through the Car App Library (CarAudioRecord, car app API level 5+). Audio focus is
 * held for the length of the recording (USAGE_ASSISTANT, transient exclusive) so music pauses while you talk,
 * as the library's documentation asks.
 */
@RequiresCarApi(5)
@SuppressLint("MissingPermission") // record() checks RECORD_AUDIO before it calls open, and passes a SecurityException on
class CarVoiceRecorder(
    private val carContext: CarContext,
    private val open: (CarContext) -> MicSource = { RealCarMic(CarAudioRecord.create(it)) },
) : VoiceRecorder {
    @Volatile private var finishing = false

    override fun finish() {
        finishing = true
    }

    override suspend fun record(onLevel: (Float) -> Unit): Recording = withContext(Dispatchers.IO) {
        finishing = false
        if (carContext.checkSelfPermission(android.Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
            throw SecurityException("microphone not allowed")
        }
        val am = carContext.getSystemService(Context.AUDIO_SERVICE) as AudioManager
        val focus = AudioFocusRequest.Builder(AudioManager.AUDIOFOCUS_GAIN_TRANSIENT_EXCLUSIVE)
            .setAudioAttributes(AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_ASSISTANT)
                .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH).build())
            .setOnAudioFocusChangeListener { }
            .build()
        var rec: MicSource? = null
        val out = ByteArrayOutputStream()
        val end = Endpointer()
        try {
            am.requestAudioFocus(focus)
            rec = try {
                open(carContext)
            } catch (e: SecurityException) {
                throw e
            } catch (e: Exception) {
                // The library's own text is for developers; the car shows a plain sentence.
                throw MicUnavailableException(e)
            } catch (e: LinkageError) {
                throw MicUnavailableException(e)
            }
            val buf = ByteArray(CarAudioRecord.AUDIO_CONTENT_BUFFER_SIZE)
            val msPerByte = 1000f / (Wav.SAMPLE_RATE * 2)
            rec.startRecording()
            while (!finishing) {
                coroutineContext.ensureActive()
                val n = rec.read(buf, 0, buf.size)
                if (n < 0) break
                if (n == 0) continue
                out.write(buf, 0, n)
                val level = Wav.rms(buf, n)
                onLevel(level)
                if (end.feed(level, (n * msPerByte).toInt().coerceAtLeast(1)) != Endpointer.Verdict.CONTINUE) break
            }
        } finally {
            try { rec?.stopRecording() } catch (_: Exception) { }
                        try { am.abandonAudioFocusRequest(focus) } catch (_: Exception) { }
        }
        Recording(out.toByteArray(), end.heardSpeech)
    }
}

/** The little part of CarAudioRecord the recorder needs (a seam so tests can fake it). */
interface MicSource {
    fun startRecording()
    fun read(buf: ByteArray, off: Int, len: Int): Int
    fun stopRecording()
}

private class RealCarMic(private val r: CarAudioRecord) : MicSource {
    override fun startRecording() = r.startRecording()
    override fun read(buf: ByteArray, off: Int, len: Int) = r.read(buf, off, len)
    override fun stopRecording() = r.stopRecording()
}

/** The car microphone cannot be opened (missing library part, no car audio, or the host said no). */
class MicUnavailableException(cause: Throwable? = null) : Exception(MIC_UNAVAILABLE, cause)

const val MIC_UNAVAILABLE = "Microphone is not available in the car. Use the phone."
