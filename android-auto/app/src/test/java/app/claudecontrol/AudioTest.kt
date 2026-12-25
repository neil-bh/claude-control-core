package app.claudecontrol

import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import app.claudecontrol.audio.Endpointer
import app.claudecontrol.audio.Endpointer.Verdict
import app.claudecontrol.audio.Wav
import java.nio.ByteBuffer
import java.nio.ByteOrder
import kotlin.math.PI
import kotlin.math.sin

class AudioTest {
    private fun tone(ms: Int, amp: Double): ByteArray {
        val n = Wav.SAMPLE_RATE * ms / 1000
        val b = ByteBuffer.allocate(n * 2).order(ByteOrder.LITTLE_ENDIAN)
        for (i in 0 until n) b.putShort((amp * 32767 * sin(2 * PI * 440 * i / Wav.SAMPLE_RATE)).toInt().toShort())
        return b.array()
    }

    @Test fun wavHeaderIsACanonicalPcmHeader() {
        val pcm = tone(500, 0.3)
        val wav = Wav.wrap(pcm)
        val b = ByteBuffer.wrap(wav).order(ByteOrder.LITTLE_ENDIAN)
        fun tag(at: Int) = String(wav, at, 4, Charsets.US_ASCII)
        assertEquals(44 + pcm.size, wav.size)
        assertEquals("RIFF", tag(0)); assertEquals(36 + pcm.size, b.getInt(4)); assertEquals("WAVE", tag(8))
        assertEquals("fmt ", tag(12)); assertEquals(16, b.getInt(16))
        assertEquals(1, b.getShort(20).toInt())          // PCM
        assertEquals(1, b.getShort(22).toInt())          // mono
        assertEquals(16000, b.getInt(24))                // sample rate
        assertEquals(32000, b.getInt(28))                // byte rate
        assertEquals(2, b.getShort(32).toInt())          // block align
        assertEquals(16, b.getShort(34).toInt())         // bits
        assertEquals("data", tag(36)); assertEquals(pcm.size, b.getInt(40))
        assertArrayEquals(pcm, wav.copyOfRange(44, wav.size))
    }

    @Test fun rmsOfSilenceAndATone() {
        assertEquals(0f, Wav.rms(ByteArray(640)), 0.0001f)
        assertEquals(0.3f / kotlin.math.sqrt(2f), Wav.rms(tone(100, 0.3)), 0.01f)
    }

    @Test fun endsAfterAPauseFollowingSpeech() {
        val e = Endpointer(silenceMs = 1000)
        repeat(10) { assertEquals(Verdict.CONTINUE, e.feed(0.002f, 100)) } // room noise
        repeat(20) { assertEquals(Verdict.CONTINUE, e.feed(0.2f, 100)) }   // talking
        repeat(9) { assertEquals(Verdict.CONTINUE, e.feed(0.003f, 100)) }
        assertEquals(Verdict.DONE, e.feed(0.003f, 100))
        assertTrue(e.heardSpeech)
    }

    @Test fun aShortBreathDoesNotEndIt() {
        val e = Endpointer(silenceMs = 1500)
        repeat(5) { e.feed(0.2f, 100) }
        repeat(8) { assertEquals(Verdict.CONTINUE, e.feed(0.004f, 100)) }
        repeat(5) { assertEquals(Verdict.CONTINUE, e.feed(0.2f, 100)) }
    }

    @Test fun nothingSaidEndsAsNoSpeech() {
        val e = Endpointer(noSpeechMs = 2000)
        repeat(19) { assertEquals(Verdict.CONTINUE, e.feed(0.004f, 100)) }
        assertEquals(Verdict.NO_SPEECH, e.feed(0.004f, 100))
    }

    @Test fun aLoudCarStillHearsSpeechAboveItsNoise() {
        val e = Endpointer(silenceMs = 1000)
        repeat(30) { e.feed(0.03f, 100) } // engine/road noise above the absolute minimum
        repeat(10) { e.feed(0.25f, 100) }
        assertTrue(e.heardSpeech)
        var v = Verdict.CONTINUE
        repeat(10) { v = e.feed(0.03f, 100) }
        assertEquals(Verdict.DONE, v)
    }

    @Test fun neverLongerThanTheCap() {
        val e = Endpointer(maxMs = 3000)
        var v = Verdict.CONTINUE
        var n = 0
        while (v == Verdict.CONTINUE) { v = e.feed(0.3f, 100); n++ }
        assertEquals(Verdict.TOO_LONG, v)
        assertEquals(30, n)
    }
}
