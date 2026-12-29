package app.claudecontrol

import kotlinx.coroutines.runBlocking
import okhttp3.OkHttpClient
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Assume.assumeTrue
import org.junit.Before
import org.junit.Test
import app.claudecontrol.api.BoardError
import app.claudecontrol.api.HttpBoardApi
import app.claudecontrol.audio.Wav
import java.io.File

/**
 * The real client against a real (throwaway) board, started by tools/e2e.sh: BOARD_E2E_URL points at it.
 * The header tailscale serve would add (Tailscale-User-Login) is added here by an interceptor, as the
 * phone's request would carry it after tailscale serve. Skipped when BOARD_E2E_URL is not set.
 * With BOARD_E2E_SPEECH=1 the server's speech service is used for a real round trip: the board speaks a
 * reply (Ogg Opus), ffmpeg turns that into 16 kHz PCM, the app's own WAV wrapper wraps it, and dictation
 * must hear the same words.
 */
class LiveBoardTest {
    private val base = System.getenv("BOARD_E2E_URL")
    private lateinit var owner: HttpBoardApi
    private lateinit var stranger: HttpBoardApi

    @Before fun up() {
        assumeTrue("BOARD_E2E_URL not set", !base.isNullOrBlank())
        fun as_(login: String) = HttpBoardApi({ base!! }, HttpBoardApi.defaultClient().newBuilder()
            .addInterceptor { it.proceed(it.request().newBuilder().header("Tailscale-User-Login", login).build()) }
            .build())
        owner = as_("owner@test")
        stranger = as_("someone@else")
    }

    @Test fun whoamiTellsOwnerFromStranger() = runBlocking {
        assertTrue(owner.whoami().allowed)
        assertFalse(stranger.whoami().allowed)
    }

    @Test fun stateParses() = runBlocking {
        owner.state() // the throwaway board has no hook data; parsing its real shape must still work
        Unit
    }

    @Test fun promptToASessionWithNoPaneIs404NotTyped() = runBlocking {
        try {
            owner.prompt("zz-car", "hello"); throw AssertionError("expected 404")
        } catch (e: BoardError.NotFound) {
            assertTrue(e.message!!.contains("no running Claude session"))
        }
    }

    @Test fun keysOnlyPromptIsAcceptedByTheRouteAndStill404sWithNoPane() = runBlocking {
        try {
            owner.prompt("zz-car", "1", enter = false); throw AssertionError("expected 404")
        } catch (e: BoardError.NotFound) {
            assertTrue(e.message!!.contains("no running Claude session"))
        }
        try {
            stranger.prompt("zz-car", "1", enter = false); throw AssertionError("expected 403")
        } catch (e: BoardError.NotOwner) {
            Unit
        }
    }

    @Test fun strangerCannotPrompt() = runBlocking {
        try {
            stranger.prompt("zz-car", "hello"); throw AssertionError("expected 403")
        } catch (e: BoardError.NotOwner) {
            assertTrue(e.message!!.contains("owner"))
        }
    }

    @Test fun carReplyRoute() = runBlocking {
        val r = owner.carReply("zz-car")!!
        assertEquals("The build passed. Everything is published and the stamp reads back.", r.text)
        assertTrue(r.done)
    }

    @Test fun companionInfoComesFromTheBoardAndOnlyForItsOwner() = runBlocking {
        // tools/e2e.sh publishes a stand-in build, version 9.9.9, to the throwaway board's own folder
        val info = owner.companion()!!
        assertEquals(1, info.api)
        assertTrue(info.available)
        assertEquals("9.9.9", info.latestVersion)
        assertEquals(64, info.apkSha256!!.length)
        assertEquals(Compat.Verdict.UPDATE_AVAILABLE, Compat.judge(info, "0.2.0", 2).verdict)
        try {
            stranger.companion()
            org.junit.Assert.fail("a stranger must be refused")
        } catch (e: BoardError.NotOwner) {
            assertTrue(e.message!!.contains("owner"))
        }
    }

    @Test fun speakPreparesPieces() = runBlocking {
        val plan = owner.speak("zz-car")
        assertTrue(plan.parts >= 1)
        assertTrue(plan.preview.startsWith("The build passed"))
    }

    @Test fun speechStatusAnswers() = runBlocking {
        val s = owner.speechStatus()
        assertTrue(s.voices.contains("af_heart"))
    }

    @Test fun realRoundTripThroughTheServersSpeechService() = runBlocking {
        assumeTrue("BOARD_E2E_SPEECH not set", System.getenv("BOARD_E2E_SPEECH") == "1")
        val plan = owner.speak("zz-car")
        val pcm = java.io.ByteArrayOutputStream()
        for (n in 0 until plan.parts) {
            val (type, ogg) = owner.tts(plan.id, n, "bf_emma", 1.0f)
            assertTrue("got $type", type.startsWith("audio/"))
            if (type.contains("ogg")) assertEquals("OggS", String(ogg, 0, 4))
            val f = File.createTempFile("piece", ".audio")
            f.writeBytes(ogg)
            val p = ProcessBuilder("ffmpeg", "-nostdin", "-v", "error", "-i", f.path, "-f", "s16le", "-ac", "1", "-ar", "16000", "pipe:1")
                .redirectError(ProcessBuilder.Redirect.INHERIT).start()
            pcm.write(p.inputStream.readBytes())
            assertEquals(0, p.waitFor())
            f.delete()
        }
        val heard = owner.stt(Wav.wrap(pcm.toByteArray())).lowercase()
        assertTrue("heard: $heard", heard.contains("build") && heard.contains("published"))
    }
}
