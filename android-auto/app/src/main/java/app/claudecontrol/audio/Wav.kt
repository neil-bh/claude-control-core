package app.claudecontrol.audio

import java.nio.ByteBuffer
import java.nio.ByteOrder
import kotlin.math.sqrt

/** Raw 16-bit little-endian PCM wrapped in a RIFF/WAVE header, the safest thing to hand the server's ffmpeg. */
object Wav {
    const val SAMPLE_RATE = 16_000
    const val HEADER = 44

    fun wrap(pcm: ByteArray, sampleRate: Int = SAMPLE_RATE, channels: Int = 1): ByteArray {
        val bits = 16
        val byteRate = sampleRate * channels * bits / 8
        val b = ByteBuffer.allocate(HEADER + pcm.size).order(ByteOrder.LITTLE_ENDIAN)
        b.put("RIFF".toByteArray(Charsets.US_ASCII)).putInt(36 + pcm.size).put("WAVE".toByteArray(Charsets.US_ASCII))
        b.put("fmt ".toByteArray(Charsets.US_ASCII)).putInt(16).putShort(1).putShort(channels.toShort())
            .putInt(sampleRate).putInt(byteRate).putShort((channels * bits / 8).toShort()).putShort(bits.toShort())
        b.put("data".toByteArray(Charsets.US_ASCII)).putInt(pcm.size).put(pcm)
        return b.array()
    }

    /** Root-mean-square level of a block of 16-bit LE samples, 0..1. */
    fun rms(pcm: ByteArray, len: Int = pcm.size): Float {
        val n = len / 2
        if (n == 0) return 0f
        var sum = 0.0
        var i = 0
        while (i + 1 < len) {
            val s = ((pcm[i].toInt() and 0xff) or (pcm[i + 1].toInt() shl 8)).toShort() / 32768.0
            sum += s * s
            i += 2
        }
        return sqrt(sum / n).toFloat()
    }
}

/**
 * Decides when a spoken message has finished, from block levels: speech is a level well above the room's
 * noise floor; the message ends after [silenceMs] of quiet following speech. No speech within [noSpeechMs]
 * ends it too (nothing to send). [maxMs] caps any recording.
 */
class Endpointer(
    private val silenceMs: Int = 1600,
    private val noSpeechMs: Int = 8000,
    private val maxMs: Int = 45_000,
    private val minLevel: Float = 0.02f,
) {
    enum class Verdict { CONTINUE, DONE, NO_SPEECH, TOO_LONG }

    private var floor = minLevel / 2
    private var elapsed = 0
    private var quiet = 0
    var heardSpeech = false
        private set

    /** Feed one block: its level and duration in ms. */
    fun feed(level: Float, ms: Int): Verdict {
        elapsed += ms
        floor = if (level < floor) level else floor * 0.995f + level * 0.005f
        val speech = level > maxOf(minLevel, floor * 3f)
        if (speech) {
            heardSpeech = true
            quiet = 0
        } else {
            quiet += ms
        }
        return when {
            elapsed >= maxMs -> Verdict.TOO_LONG
            heardSpeech && quiet >= silenceMs -> Verdict.DONE
            !heardSpeech && elapsed >= noSpeechMs -> Verdict.NO_SPEECH
            else -> Verdict.CONTINUE
        }
    }
}
