package app.claudecontrol

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/** The board's "Set up the app" link: only a plain https board address gets as far as being asked about. */
class SetupLinkTest {
    private fun ok(link: String) = SetupLink.parse(link) as SetupLink.Proposal
    private fun refused(link: String?): String {
        val r = SetupLink.parse(link)
        assertTrue("should be refused: $link -> $r", r is SetupLink.Refused)
        return (r as SetupLink.Refused).why
    }

    @Test fun theBoardsOwnLinkIsReadAndNormalised() {
        val p = ok("cccc://setup?board=https%3A%2F%2Fmy-server.example.ts.net")
        assertEquals("https://my-server.example.ts.net/", p.url)
        assertEquals("my-server.example.ts.net", p.host)
        assertTrue(p.tailscale)
        // what the page builds from location.origin is what the app reads back
        assertEquals(p, SetupLink.parse(SetupLink.build("https://my-server.example.ts.net")))
        assertEquals(Prefs.normaliseUrl(p.url), p.url)
    }

    @Test fun caseATrailingSlashAndThePortAreTidied() {
        assertEquals("https://server.example.ts.net/", ok("CCCC://SETUP?board=HTTPS://server.Example.ts.net/").url)
        assertEquals("https://server.example.ts.net/", ok("cccc://setup?board=https://server.example.ts.net:443").url)
        assertEquals("https://server.example.ts.net:8443/", ok("cccc://setup?board=https://server.example.ts.net:8443/").url)
        assertEquals("https://server.example.ts.net/", ok("cccc://setup?x=1&board=https://server.example.ts.net&y=2").url)
    }

    @Test fun anAddressOffTailscaleIsAllowedButFlagged() {
        val p = ok("cccc://setup?board=https://board.example.com")
        assertFalse(p.tailscale)
        assertTrue(p.words("").contains("not a Tailscale address"))
        assertFalse(ok("cccc://setup?board=https://evil-ts.net").tailscale)
        assertFalse(ok("cccc://setup?board=https://x.ts.net.evil.com").tailscale)
    }

    @Test fun theQuestionShowsTheWholeAddressAndWhatItReplaces() {
        val w = ok("cccc://setup?board=https://other.example.ts.net").words("https://my-server.example.ts.net/")
        assertTrue(w.contains("\nhttps://other.example.ts.net/\n"))
        assertTrue(w.contains("It replaces https://my-server.example.ts.net/"))
        assertFalse(w.contains("not a Tailscale address"))
    }

    @Test fun aTailscaleAddressOnSomeoneElsesNetworkIsFlaggedToo() {
        val mine = "https://my-server.tail1.ts.net/"
        val w = ok("cccc://setup?board=https://board.tail99zz99.ts.net").words(mine)
        assertTrue(w, w.contains("different Tailscale network (tail99zz99.ts.net)") && w.contains("(tail1.ts.net)"))
        assertFalse(ok("cccc://setup?board=https://other-box.tail1.ts.net").words(mine).contains("Careful"))
        assertTrue(ok("cccc://setup?board=https://board.tail99zz99.ts.net").words("https://board.example.com/").contains("different Tailscale network"))
        assertTrue(w.contains("take its updates from there"))
        assertEquals("tail1.ts.net", SetupLink.tailnet("MY-server.tail1.ts.net"))
        assertEquals(null, SetupLink.tailnet("ts.net"))
        assertEquals(null, SetupLink.tailnet("board.example.com"))
    }

    @Test fun plainHttpIsRefused() {
        assertTrue(refused("cccc://setup?board=http://server.example.ts.net").contains("not https"))
        assertTrue(refused("cccc://setup?board=server.example.ts.net").contains("not https"))
        refused("cccc://setup?board=javascript:alert(1)")
        refused("cccc://setup?board=file:///etc/passwd")
        refused("cccc://setup?board=intent://x%23Intent;end")
    }

    @Test fun anAddressThatHidesItsRealHostIsRefused() {
        refused("cccc://setup?board=https://my-server.example.ts.net@evil.example.com")
        refused("cccc://setup?board=https://user:pw@evil.example.com")
        refused("cccc://setup?board=https%3A%2F%2Fbox.ts.net%40evil.example.com")
        refused("cccc://setup?board=https://xn--my-dll-9xa.ts.net")            // look-alike letters
        refused("cccc://setup?board=https://my-dеll.ts.net")                   // a Cyrillic е
        refused("cccc://setup?board=https://evil.example.com%2F.ts.net")
        refused("cccc://setup?board=https://evil.example.com\\.ts.net")
        refused("cccc://setup?board=https://10.0.0.1")                           // not a name
        refused("cccc://setup?board=https://localhost")
        refused("cccc://setup?board=https://[::1]")
        refused("cccc://setup?board=https://")
    }

    @Test fun anythingBeyondTheOriginIsRefused() {
        refused("cccc://setup?board=https://server.example.ts.net/path")
        refused("cccc://setup?board=https://server.example.ts.net/%3Fx")
        refused("cccc://setup?board=https%3A%2F%2Fserver.example.ts.net%2F%3Fp%3Dreal")
        refused("cccc://setup?board=https%3A%2F%2Fserver.example.ts.net%23frag")
        refused("cccc://setup?board=https://server.example.ts.net:99999")
        refused("cccc://setup?board=https%3A%2F%2Fserver.example.ts.net%0A.evil.com")
        refused("cccc://setup?board=https%3A%2F%2Fserver.example.ts.net%20")
    }

    @Test fun otherLinksAndBrokenOnesAreRefused() {
        refused(null)
        refused("")
        refused("https://setup?board=https://server.example.ts.net")
        refused("cccc://other?board=https://server.example.ts.net")
        refused("cccc://setup")
        refused("cccc://setup?board=")
        refused("cccc://setup?board=https://a.ts.net&board=https://b.ts.net")
        refused("cccc://setup?board=%ZZ")
        refused("cccc://setup?board=https://" + "a".repeat(300) + ".ts.net")
        refused("cccc:setup?board=https://server.example.ts.net")
    }
}
