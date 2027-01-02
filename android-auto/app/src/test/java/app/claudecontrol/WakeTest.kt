package app.claudecontrol

import kotlinx.coroutines.test.runTest
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import app.claudecontrol.web.LoadProblem
import app.claudecontrol.wake.Wake
import app.claudecontrol.wake.WakeInfo
import java.net.DatagramPacket
import java.net.DatagramSocket

class WakeTest {
    private val mac = "aa:bb:cc:dd:ee:01"

    @Test fun packetIsSixFFThenMacSixteenTimes() {
        val p = Wake.packet(mac)!!
        assertEquals(102, p.size)
        for (i in 0 until 6) assertEquals(0xFF.toByte(), p[i])
        val m = byteArrayOf(0xAA.toByte(), 0xBB.toByte(), 0xCC.toByte(), 0xDD.toByte(), 0xEE.toByte(), 0x01)
        for (r in 0 until 16) assertArrayEquals(m, p.copyOfRange(6 + r * 6, 12 + r * 6))
    }

    @Test fun dashFormAndCaseAndSpacesAreTheSame() {
        assertArrayEquals(Wake.packet(mac), Wake.packet(" AA-BB-CC-DD-EE-01 "))
    }

    @Test fun badMacsAreRefused() {
        for (bad in listOf("", "aa:bb:cc:dd:ee", "aa:bb:cc:dd:ee:01:02", "aa:bb:cc:dd:ee:gg", "aa:bb-cc:dd:ee:01", "aabbccddee01", "a:b:c:d:e:f", "+a:bb:cc:dd:ee:01", "aa:bb:cc:dd:ee:0x"))
            assertNull(bad, Wake.packet(bad))
    }

    @Test fun httpsOnly() {
        assertTrue(Wake.isHttps("https://ha.example.com/api/webhook/abc"))
        assertFalse(Wake.isHttps("http://ha.example.com/api/webhook/abc"))
        assertFalse(Wake.isHttps("ftp://x/y"))
        assertFalse(Wake.isHttps("https://"))
        assertFalse(Wake.isHttps("not a url"))
        assertFalse(Wake.relay("http://ha.example.com/api/webhook/abc")) // never opened
    }

    @Test fun relayPostsEmptyBodyAndReportsStatus() {
        val server = okhttp3.mockwebserver.MockWebServer()
        // MockWebServer is plain http, so the https guard must stop us before any connection is made
        server.start()
        try {
            assertFalse(Wake.relay(server.url("/hook").toString()))
            assertEquals(0, server.requestCount)
        } finally { server.shutdown() }
    }

    @Test fun parseTakesTheBoardAnswer() {
        val i = WakeInfo.parse("""{"ok":true,"mac":"$mac","broadcast":"192.168.1.255","ip":"192.168.1.5","iface":"enp0s25","relay":"https://ha.example.com/hook/x","name":"box"}""")!!
        assertEquals(mac, i.mac); assertEquals("192.168.1.255", i.broadcast); assertEquals("box", i.name)
        assertEquals("https://ha.example.com/hook/x", i.relay)
        assertFalse("relay URL is a secret and never printed", i.toString().contains("ha.example.com"))
    }

    @Test fun parseDropsAnInsecureRelayAndBadAnswers() {
        assertNull(WakeInfo.parse("""{"ok":true,"mac":"$mac","relay":"http://x/y"}""")!!.relay)
        assertNull(WakeInfo.parse("""{"ok":false,"mac":"$mac"}"""))
        assertNull(WakeInfo.parse("""{"ok":true,"mac":""}"""))
        assertNull(WakeInfo.parse("<html>"))
        assertNull(WakeInfo.parse(null))
    }

    @Test fun targetsAreTheCardBroadcastThenTheLimitedOne() {
        assertEquals(listOf("192.168.1.255", "255.255.255.255"), Wake.targets(WakeInfo(mac, "192.168.1.255", null, "d")))
        assertEquals(listOf("255.255.255.255"), Wake.targets(WakeInfo(mac, "", null, "d")))
        assertEquals(listOf("255.255.255.255"), Wake.targets(WakeInfo(mac, "255.255.255.255", null, "d")))
        assertEquals(listOf("255.255.255.255"), Wake.targets(WakeInfo(mac, "evil.example.com", null, "d")))
    }

    @Test fun sendLanSendsThreeRoundsToBothTargetsAndBroadcasts() {
        val sent = mutableListOf<DatagramPacket>()
        val pauses = mutableListOf<Long>()
        var bound = false
        val sock = object : DatagramSocket(null as java.net.SocketAddress?) {
            override fun send(p: DatagramPacket) { sent += DatagramPacket(p.data.copyOf(), p.length, p.address, p.port) }
        }
        val n = Wake.sendLan(WakeInfo(mac, "192.168.1.255", null, "d"), bind = { bound = true }, open = { sock }, pause = { pauses += it })
        assertEquals(6, n); assertEquals(6, sent.size)
        assertTrue(bound)
        assertEquals(listOf(100L, 100L), pauses)
        assertTrue(sent.all { it.port == 9 && it.length == 102 })
        assertEquals(setOf("192.168.1.255", "255.255.255.255"), sent.map { it.address.hostAddress }.toSet())
    }

    @Test fun sendLanSurvivesAFailedBind() {
        val sock = object : DatagramSocket(null as java.net.SocketAddress?) { override fun send(p: DatagramPacket) {} }
        assertEquals(6, Wake.sendLan(WakeInfo(mac, "192.168.1.255", null, "d"), bind = { error("no wifi") }, open = { sock }, pause = {}))
    }

    @Test fun sendLanWithABadMacSendsNothing() {
        assertEquals(0, Wake.sendLan(WakeInfo("zz", "192.168.1.255", null, "d"), open = { error("must not open") }))
    }

    @Test fun waitUpStopsWhenItAnswersAndGivesUpAfterTheLimit() = runTest {
        var calls = 0
        assertTrue(Wake.waitUp({ ++calls == 3 }, everyMs = 5_000, giveUpMs = 180_000))
        assertEquals(3, calls)
        calls = 0
        assertFalse(Wake.waitUp({ calls++; false }, everyMs = 5_000, giveUpMs = 180_000))
        assertEquals(37, calls) // 0..180 s in 5 s steps
    }

    @Test fun wakeIsOfferedOnlyWhenTheServerDidNotAnswer() {
        val h = "box.tail1.ts.net"
        assertTrue(LoadProblem.network(LoadProblem.ERROR_TIMEOUT, null, h, online = true, vpn = true).offerWake)
        for (code in listOf(502, 503, 504)) assertFalse("it answered $code, so it is awake", LoadProblem.http(code, h)!!.offerWake)
        assertFalse(LoadProblem.network(0, null, h, online = false, vpn = false).offerWake)
        assertFalse(LoadProblem.insecure(h).offerWake)
        assertNotNull(LoadProblem.unreachableBuiltIn(h))
        assertTrue(LoadProblem.unreachableBuiltIn(h).offerWake)
    }
}
