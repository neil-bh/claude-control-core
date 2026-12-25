package app.claudecontrol

import kotlinx.coroutines.runBlocking
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import okio.Buffer
import org.json.JSONObject
import org.junit.After
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Before
import org.junit.Test
import app.claudecontrol.api.BoardError
import app.claudecontrol.api.HttpBoardApi

/** The HTTP client against a fake board: the right routes, headers and bodies, and failures worded plainly. */
class BoardApiTest {
    private lateinit var server: MockWebServer
    private lateinit var api: HttpBoardApi

    @Before fun up() {
        server = MockWebServer()
        server.start()
        api = HttpBoardApi({ server.url("/").toString() })
    }

    @After fun down() = server.shutdown()

    private fun json(code: Int, body: String) = MockResponse().setResponseCode(code).setHeader("Content-Type", "application/json").setBody(body)

    @Test fun stateIsAPlainGet() = runBlocking {
        server.enqueue(json(200, javaClass.getResource("/state-demo.json")!!.readText()))
        val s = api.state()
        assertEquals(7, s.sessions.size)
        val r = server.takeRequest()
        assertEquals("GET", r.method)
        assertEquals("/api/state", r.path)
    }

    @Test fun promptPostsJsonWithXBoardAndNoOrigin() = runBlocking {
        server.enqueue(json(200, """{"ok":true,"pane":"%3"}"""))
        api.prompt("my-app", "1")
        val r = server.takeRequest()
        assertEquals("POST", r.method)
        assertEquals("/api/control/prompt", r.path)
        assertEquals("1", r.getHeader("X-Board"))
        assertNull(r.getHeader("Origin"))
        assertTrue(r.getHeader("Content-Type")!!.startsWith("application/json"))
        val body = JSONObject(r.body.readUtf8())
        assertEquals("my-app", body.getString("session"))
        assertEquals("1", body.getString("text"))
    }

    @Test fun keysOnlyPromptSendsEnterFalseAndANormalOneOmitsIt() = runBlocking {
        server.enqueue(json(200, """{"ok":true,"pane":"%3","enter":false}"""))
        server.enqueue(json(200, """{"ok":true,"pane":"%3"}"""))
        api.prompt("home-assistant", "1", enter = false)
        api.prompt("home-assistant", "hello")
        val keys = JSONObject(server.takeRequest().body.readUtf8())
        assertEquals(false, keys.get("enter"))
        assertEquals("1", keys.getString("text"))
        val normal = JSONObject(server.takeRequest().body.readUtf8())
        assertTrue(!normal.has("enter"))
    }

    @Test fun speakThenTtsPieces() = runBlocking {
        server.enqueue(json(200, """{"ok":true,"id":"abc123","parts":3,"chars":400,"done":true,"preview":"The build passed."}"""))
        server.enqueue(MockResponse().setHeader("Content-Type", "audio/ogg").setBody(Buffer().write(byteArrayOf(79, 103, 103, 83))))
        val plan = api.speak("zz")
        assertEquals("abc123", plan.id)
        assertEquals(3, plan.parts)
        val (type, bytes) = api.tts(plan.id, 1, "bf_emma", 1.2f)
        assertEquals("audio/ogg", type)
        assertArrayEquals(byteArrayOf(79, 103, 103, 83), bytes)
        assertEquals("/api/control/speak", server.takeRequest().path)
        val t = server.takeRequest()
        assertEquals("/api/control/tts/abc123/1?voice=bf_emma&speed=1.2", t.path)
        assertEquals("GET", t.method)
    }

    @Test fun sttPostsTheRawRecording() = runBlocking {
        server.enqueue(json(200, """{"ok":true,"text":" Ship it now. "}"""))
        val wav = byteArrayOf(82, 73, 70, 70, 1, 2, 3)
        assertEquals("Ship it now.", api.stt(wav))
        val r = server.takeRequest()
        assertEquals("/api/control/stt", r.path)
        assertEquals("1", r.getHeader("X-Board"))
        assertEquals("application/octet-stream", r.getHeader("Content-Type"))
        assertArrayEquals(wav, r.body.readByteArray())
    }

    @Test fun speechDownIsServiceDownWithTheBoardsReason() = runBlocking {
        server.enqueue(json(503, """{"ok":false,"error":"the speech service is not running on the server (systemctl --user start claude-speech)"}"""))
        try {
            api.tts("x", 0, "af_heart", 1f); fail()
        } catch (e: BoardError.ServiceDown) {
            assertTrue(e.message!!.contains("not running"))
        }
    }

    @Test fun strangerIsNotOwner() = runBlocking {
        server.enqueue(json(403, """{"ok":false,"error":"controls need the board opened through Tailscale HTTPS by its owner"}"""))
        try {
            api.prompt("a", "b"); fail()
        } catch (e: BoardError.NotOwner) {
            assertTrue(e.message!!.contains("owner"))
        }
    }

    @Test fun unreachableSaysTailscale() = runBlocking {
        val dead = HttpBoardApi({ "http://127.0.0.1:1/" })
        try {
            dead.state(); fail()
        } catch (e: BoardError.Unreachable) {
            assertEquals("Can't reach the server: is Tailscale on?", e.message)
        }
    }

    @Test fun aWebPageInsteadOfJsonIsReportedNotCrashed() = runBlocking {
        server.enqueue(MockResponse().setHeader("Content-Type", "text/html").setBody("<html>login</html>"))
        try {
            api.whoami(); fail()
        } catch (e: BoardError.Bad) {
            assertTrue(e.message!!.contains("address"))
        }
    }

    @Test fun carReplyMissingRouteFallsBackToNull() = runBlocking {
        server.enqueue(json(404, """{"ok":false,"error":"unknown control"}"""))
        assertNull(api.carReply("zz"))
        server.enqueue(json(200, """{"ok":true,"text":"All done.","done":true}"""))
        val r = api.carReply("zz")!!
        assertEquals("All done.", r.text)
        assertTrue(r.full)
    }

    @Test fun companionInfoIsAPlainGetAndReadsNulls() = runBlocking {
        server.enqueue(json(200, """{"ok":true,"api":1,"board_version":"0.29.0","min_app_version":"0.2.0","available":true,
            "latest_version":"0.3.0","latest_code":3,"apk_sha256":"abc","apk_size":5}"""))
        server.enqueue(json(200, """{"ok":true,"api":1,"board_version":"","min_app_version":"0.2.0","available":false,
            "latest_version":null,"latest_code":null,"apk_sha256":null,"problem":"No build has been published on this board yet."}"""))
        val a = api.companion()!!
        assertEquals(CompanionInfo(1, "0.29.0", "0.2.0", true, "0.3.0", 3, "abc", apkSize = 5), a)
        val r = server.takeRequest()
        assertEquals("GET", r.method)
        assertEquals("/api/control/companion", r.path)
        assertTrue(r.getHeader("User-Agent")!!.startsWith("ClaudeControlCompanion/"))
        val b = api.companion()!!
        assertEquals(CompanionInfo(1, "", "0.2.0", false, null, null, null, "No build has been published on this board yet."), b)
    }

    @Test fun aBoardWithoutTheCompanionRouteGivesNullAndARefusalIsNotHidden() = runBlocking {
        server.enqueue(MockResponse().setResponseCode(404).setBody("not found\n"))
        server.enqueue(json(403, """{"ok":false,"error":"the companion app is for the board's owner, through Tailscale"}"""))
        assertNull(api.companion())
        try {
            api.companion()
            fail("a refusal must not read as an old board")
        } catch (e: BoardError.NotOwner) {
            assertTrue(e.message!!.contains("owner"))
        }
    }

    @Test fun whoamiAndSpeechStatus() = runBlocking {
        server.enqueue(json(200, """{"allowed":true,"login":"owner@test"}"""))
        server.enqueue(json(200, """{"ok":true,"up":false,"ready":false,"voices":["af_heart","bm_george"],"error":"down"}"""))
        val me = api.whoami()
        assertTrue(me.allowed)
        assertEquals("owner@test", me.login)
        val s = api.speechStatus()
        assertEquals(false, s.up)
        assertEquals(listOf("af_heart", "bm_george"), s.voices)
        assertEquals("GET", server.takeRequest().method)
        val sp = server.takeRequest()
        assertEquals("POST", sp.method)
        assertEquals("/api/control/speech", sp.path)
    }

    @Test fun aBoardWithAPathPrefixKeepsIt() = runBlocking {
        val prefixed = HttpBoardApi({ server.url("/board/").toString() })
        server.enqueue(json(200, """{"allowed":false,"login":null}"""))
        val me = prefixed.whoami()
        assertEquals(false, me.allowed)
        assertNull(me.login)
        assertEquals("/board/api/control/whoami", server.takeRequest().path)
    }

    @Test fun usageIsAnOwnerGetAndAnOldBoardIsNotFound() = runBlocking {
        server.enqueue(json(200, javaClass.getResource("/usage-demo.json")!!.readText()))
        server.enqueue(json(404, """{"ok":false,"error":"not found"}"""))
        server.enqueue(json(403, """{"ok":false,"error":"owner only"}"""))
        assertTrue(api.usageJson().contains("\"fh\""))
        val r = server.takeRequest()
        assertEquals("GET", r.method)
        assertEquals("/api/usage", r.path)
        try { api.usageJson(); fail("404") } catch (e: BoardError.NotFound) { }
        try { api.usageJson(); fail("403") } catch (e: BoardError.NotOwner) { }
    }
}
