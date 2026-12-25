package app.claudecontrol

import android.app.Application
import android.os.Looper
import androidx.car.app.Screen
import androidx.car.app.model.MessageTemplate
import androidx.car.app.testing.ScreenController
import androidx.lifecycle.Lifecycle
import androidx.test.core.app.ApplicationProvider
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config
import app.claudecontrol.audio.CarVoiceRecorder
import app.claudecontrol.audio.MIC_UNAVAILABLE
import app.claudecontrol.audio.MicSource
import app.claudecontrol.audio.MicUnavailableException
import app.claudecontrol.audio.Recording
import app.claudecontrol.audio.VoiceRecorder
import app.claudecontrol.car.CarDeps
import app.claudecontrol.car.TalkScreen

/** The car microphone: the projected artifact must ship, and every failure path must clean up and speak plainly. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34])
class CarMicTest {
    private val car = testCarContext(8)

    @Test fun projectedCarAudioRecordIsOnTheRuntimeClasspath() {
        // CarAudioRecord.create reflects to this class; without app-projected the car shows a developer error.
        assertNotNull(Class.forName("androidx.car.app.media.ProjectedCarAudioRecord"))
    }

    private fun allowMic() = shadowOf(ApplicationProvider.getApplicationContext<Application>())
        .grantPermissions(android.Manifest.permission.RECORD_AUDIO)

    private fun abandoned() = shadowOf(car.getSystemService(android.content.Context.AUDIO_SERVICE) as android.media.AudioManager)
        .lastAbandonedAudioFocusRequest

    @Test fun anUnavailableCarMicBecomesAPlainErrorAndFocusIsReleased() {
        allowMic()
        val rec = CarVoiceRecorder(car) { throw IllegalStateException("CarAudioRecord not configured. Did you forget to add a dependency") }
        try {
            runBlocking { rec.record() }
            fail("expected MicUnavailableException")
        } catch (e: MicUnavailableException) {
            assertEquals(MIC_UNAVAILABLE, e.message)
        }
        assertNotNull(abandoned())
    }

    @Test fun aMissingClassIsAlsoPlain() {
        allowMic()
        val rec = CarVoiceRecorder(car) { throw NoClassDefFoundError("x") }
        try {
            runBlocking { rec.record() }
            fail("expected MicUnavailableException")
        } catch (e: MicUnavailableException) {
            assertEquals(MIC_UNAVAILABLE, e.message)
        }
        assertNotNull(abandoned())
    }

    @Test fun theMicIsStoppedAndFocusReleasedWhenReadingFails() {
        allowMic()
        val mic = object : MicSource {
            var started = false; var stopped = false
            override fun startRecording() { started = true }
            override fun read(buf: ByteArray, off: Int, len: Int): Int = throw RuntimeException("boom")
            override fun stopRecording() { stopped = true }
        }
        try {
            runBlocking { CarVoiceRecorder(car) { mic }.record() }
            fail("expected exception")
        } catch (e: RuntimeException) {
            assertEquals("boom", e.message)
        }
        assertTrue(mic.started && mic.stopped)
        assertNotNull(abandoned())
    }

    @Test fun talkScreenShowsTheCarSafeMessage() {
        for (err in listOf<Exception>(MicUnavailableException(), IllegalStateException("CarAudioRecord not configured"))) {
            val h = Harness()
            val failing = object : VoiceRecorder {
                override suspend fun record(onLevel: (Float) -> Unit): Recording = throw err
                override fun finish() {}
            }
            val deps = CarDeps(h.api, h.prefs, h.store, h.reader, { failing }, { h.mic }, h.ask)
            val s: Screen = TalkScreen(car, deps, null, "Claude Control")
            ScreenController(s).moveToState(Lifecycle.State.RESUMED)
            shadowOf(Looper.getMainLooper()).idle()
            assertEquals(MIC_UNAVAILABLE, (s.onGetTemplate() as MessageTemplate).message.toString())
        }
    }
}
