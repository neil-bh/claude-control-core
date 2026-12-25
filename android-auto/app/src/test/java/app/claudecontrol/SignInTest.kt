package app.claudecontrol

import android.content.Context
import androidx.test.core.app.ApplicationProvider
import kotlinx.coroutines.runBlocking
import okhttp3.OkHttpClient
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import app.claudecontrol.api.BoardError
import app.claudecontrol.api.HttpBoardApi
import app.claudecontrol.auth.AuthApi
import app.claudecontrol.auth.AuthVerdict
import app.claudecontrol.auth.Claim
import app.claudecontrol.auth.DeviceAuth
import app.claudecontrol.auth.DeviceHeaderInterceptor
import app.claudecontrol.auth.DeviceTokenStore
import app.claudecontrol.auth.Enrol
import app.claudecontrol.auth.SecretBox
import app.claudecontrol.auth.SignInFlow
import app.claudecontrol.auth.StepUpResult
import app.claudecontrol.auth.StepUpWait
import app.claudecontrol.car.AskClient
import app.claudecontrol.car.AskResult
import app.claudecontrol.car.HttpAskClient
import javax.crypto.Cipher
import javax.crypto.spec.GCMParameterSpec
import javax.crypto.spec.SecretKeySpec

/** A software AES-GCM box: the same shape as the Keystore one (Robolectric has no AndroidKeyStore). */
private class SoftBox(private val keyBytes: ByteArray = ByteArray(32) { it.toByte() }) : SecretBox {
    override fun seal(plain: ByteArray): ByteArray {
        val c = Cipher.getInstance("AES/GCM/NoPadding")
        c.init(Cipher.ENCRYPT_MODE, SecretKeySpec(keyBytes, "AES"))
        return c.iv + c.doFinal(plain)
    }

    override fun open(sealed: ByteArray): ByteArray {
        val c = Cipher.getInstance("AES/GCM/NoPadding")
        c.init(Cipher.DECRYPT_MODE, SecretKeySpec(keyBytes, "AES"), GCMParameterSpec(128, sealed, 0, 12))
        return c.doFinal(sealed, 12, sealed.size - 12)
    }
}

/** The sign-in pieces against a fake board: token store, header attach, 401 and 403 handling, enrol/claim/step-up, the car's lines. */
@RunWith(RobolectricTestRunner::class)
class SignInTest {
    private lateinit var server: MockWebServer
    private lateinit var store: DeviceTokenStore
    private val TOKEN = "d1234abcd.SECRETPART_abc-123.SIGNATURE_xyz"

    @Before fun up() {
        server = MockWebServer()
        server.start()
        val sp = ApplicationProvider.getApplicationContext<Context>().getSharedPreferences("signin-test", Context.MODE_PRIVATE)
        sp.edit().clear().commit()
        store = DeviceTokenStore(sp, SoftBox())
        DeviceAuth.provider = { store }
    }

    @After fun down() {
        DeviceAuth.provider = { null }
        server.shutdown()
    }

    private fun url() = server.url("/").toString()
    private fun json(code: Int, body: String) = MockResponse().setResponseCode(code).setHeader("Content-Type", "application/json").setBody(body)
    private fun signedIn() = store.save(TOKEN, server.hostName, "Test phone")
    private fun api(stepUp: (suspend () -> Boolean)? = null) = HttpBoardApi({ url() }, stepUp = stepUp)

    // ---- the token store

    @Test fun tokenRoundTripsAndIsNotOnDiskInThePlain() {
        signedIn()
        assertEquals(TOKEN, store.token())
        assertEquals("Test phone", store.name())
        val sp = ApplicationProvider.getApplicationContext<Context>().getSharedPreferences("signin-test", Context.MODE_PRIVATE)
        for ((k, v) in sp.all) {
            assertFalse("plaintext token under $k", v.toString().contains("SECRETPART"))
            assertFalse(v.toString().contains(TOKEN))
        }
    }

    @Test fun anUnreadableTokenIsForgottenNotCrashedOn() {
        signedIn()
        val sp = ApplicationProvider.getApplicationContext<Context>().getSharedPreferences("signin-test", Context.MODE_PRIVATE)
        val other = DeviceTokenStore(sp, SoftBox(ByteArray(32) { 9 })) // a different key: what a lost Keystore key looks like
        assertNull(other.token())
        assertNull(store.token()) // and it was cleared
        assertFalse(store.signedIn)
    }

    @Test fun signOutDeletesTheToken() {
        signedIn()
        DeviceAuth.signOut()
        assertNull(store.token())
        assertNull(store.host())
    }

    // ---- the header

    @Test fun signedInCallsCarryXBoardDevice() = runBlocking {
        signedIn()
        server.enqueue(json(200, """{"ok":true}"""))
        api().prompt("my-app", "hi")
        assertEquals(TOKEN, server.takeRequest().getHeader("X-Board-Device"))
    }

    @Test fun notSignedInSendsNoHeaderAndAuthOffIsUntouched() = runBlocking {
        server.enqueue(json(200, """{"ok":true}"""))
        api().prompt("my-app", "hi")
        assertNull(server.takeRequest().getHeader("X-Board-Device"))
    }

    @Test fun theTokenOnlyGoesToItsOwnHost() = runBlocking {
        store.save(TOKEN, "some-other-host.example", "Test phone")
        server.enqueue(json(200, """{"ok":true}"""))
        api().prompt("my-app", "hi")
        assertNull(server.takeRequest().getHeader("X-Board-Device"))
    }

    @Test fun noStoreMeansNoHeader() = runBlocking {
        DeviceAuth.provider = { null }
        server.enqueue(json(200, """{"ok":true}"""))
        api().prompt("my-app", "hi")
        assertNull(server.takeRequest().getHeader("X-Board-Device"))
    }

    // ---- 401 / 403

    @Test fun a401DeviceInvalidIsOneCalmLineAndForgetsARevokedToken() = runBlocking {
        signedIn()
        server.enqueue(json(401, """{"error":"device_invalid"}"""))
        try { api().state(); fail() } catch (e: BoardError.DeviceRequired) { assertEquals("Sign in on the phone: open Claude Control there.", e.message) }
        assertFalse("a revoked token is dropped", store.signedIn)
    }

    @Test fun anOldBoardsDeviceRequiredWhileSignedInKeepsTheToken() = runBlocking {
        signedIn()
        server.enqueue(json(401, """{"error":"device_required"}"""))
        try { api().state(); fail() } catch (e: BoardError.DeviceRequired) { }
        assertTrue("device_required is not proof the token is bad", store.signedIn)
        assertEquals(TOKEN, store.token())
    }

    @Test fun a403NotOwnerIsACalmTryAgainAndKeepsTheToken() = runBlocking {
        signedIn()
        server.enqueue(json(403, """{"error":"not_owner"}"""))
        try { api().state(); fail() } catch (e: BoardError.CantConfirm) { assertEquals("Can't confirm you right now. Try again in a moment.", e.message) }
        assertTrue(store.signedIn)
        assertEquals(AskResult.Failed("Can't confirm you right now. Try again in a moment."), AskClient.parse(403, """{"error":"not_owner"}"""))
    }

    @Test fun verdictsFollowTheBoardsContract() {
        assertEquals(AuthVerdict.INVALID, AuthVerdict.classify(401, """{"error":"device_invalid"}"""))
        assertEquals(AuthVerdict.REQUIRED, AuthVerdict.classify(401, """{"error":"device_required"}"""))
        assertEquals(AuthVerdict.REQUIRED, AuthVerdict.classify(401, "not json"))
        assertEquals(AuthVerdict.CANT_CONFIRM, AuthVerdict.classify(403, """{"error":"not_owner"}"""))
        assertEquals(AuthVerdict.OTHER, AuthVerdict.classify(403, """{"error":"stepup_required"}"""))
        assertEquals(AuthVerdict.OTHER, AuthVerdict.classify(200, "{}"))
    }

    // ---- a redirect off the board never carries the token

    @Test fun aRedirectToAnotherHostDoesNotCarryTheToken() = runBlocking {
        val other = MockWebServer()
        other.start()
        try {
            store.save(TOKEN, "localhost", "Test phone")
            val target = other.url("/api/state").newBuilder().host("127.0.0.1").build().toString()
            server.enqueue(MockResponse().setResponseCode(302).setHeader("Location", target))
            other.enqueue(json(200, """{"ok":true}"""))
            val client = HttpBoardApi.defaultClient()
            val boardUrl = server.url("/x").newBuilder().host("localhost").build()
            client.newCall(okhttp3.Request.Builder().url(boardUrl).build()).execute().use { assertEquals(200, it.code) }
            assertEquals("the board itself gets the token", TOKEN, server.takeRequest().getHeader("X-Board-Device"))
            assertNull("the other host does not", other.takeRequest().getHeader("X-Board-Device"))
        } finally { other.shutdown() }
    }

    @Test fun a401WithoutAnyTokenJustAsksToSignIn() = runBlocking {
        server.enqueue(json(401, """{"error":"device_required"}"""))
        try { api().state(); fail() } catch (e: BoardError.DeviceRequired) { }
    }

    @Test fun a403StepUpRequiredIsNotTakenForNotOwner() = runBlocking {
        signedIn()
        server.enqueue(json(403, """{"error":"stepup_required"}"""))
        try { api().prompt("x", "y"); fail() } catch (e: BoardError.StepUpRequired) { assertEquals("Confirm on the phone, then try again.", e.message) }
        assertTrue("a step-up is not a revoked token", store.signedIn)
    }

    @Test fun anOrdinary403IsStillNotOwner() = runBlocking {
        server.enqueue(json(403, """{"error":"owner_only"}"""))
        try { api().state(); fail() } catch (e: BoardError.NotOwner) { }
    }

    @Test fun stepUpConfirmedOnThePhoneRetriesTheCallOnce() = runBlocking {
        signedIn()
        server.enqueue(json(403, """{"error":"stepup_required"}"""))
        server.enqueue(json(200, """{"ok":true}"""))
        var asked = 0
        api(stepUp = { asked++; true }).prompt("my-app", "hello")
        assertEquals(1, asked)
        assertEquals(2, server.requestCount)
        val a = server.takeRequest().body.readUtf8()
        val b = server.takeRequest().body.readUtf8()
        assertEquals(a, b)
    }

    @Test fun stepUpNotConfirmedSurfacesTheLineAndDoesNotRetry() = runBlocking {
        signedIn()
        server.enqueue(json(403, """{"error":"stepup_required"}"""))
        try { api(stepUp = { false }).prompt("x", "y"); fail() } catch (e: BoardError.StepUpRequired) { }
        assertEquals(1, server.requestCount)
    }

    @Test fun aSecondStepUpAfterTheRetryIsNotLooped() = runBlocking {
        signedIn()
        server.enqueue(json(403, """{"error":"stepup_required"}"""))
        server.enqueue(json(403, """{"error":"stepup_required"}"""))
        var asked = 0
        try { api(stepUp = { asked++; true }).prompt("x", "y"); fail() } catch (e: BoardError.StepUpRequired) { }
        assertEquals(1, asked)
        assertEquals(2, server.requestCount)
    }

    // ---- the car's Ask

    @Test fun askParsesTheBoardsSignInAnswersToCalmLines() {
        assertEquals(AskResult.Failed("Sign in on the phone: open Claude Control there."), AskClient.parse(401, """{"error":"device_required"}"""))
        assertEquals(AskResult.Failed("Confirm on the phone, then try again."), AskClient.parse(403, """{"error":"stepup_required"}"""))
    }

    @Test fun askRetriesOnceAfterStepUp() = runBlocking {
        signedIn()
        server.enqueue(json(403, """{"error":"stepup_required"}"""))
        server.enqueue(json(200, """{"kind":"answer","text":"All quiet."}"""))
        val ask = HttpAskClient({ url() }, OkHttpClient.Builder().addInterceptor(DeviceHeaderInterceptor()).build(), stepUp = { true })
        assertEquals(AskResult.Answer("All quiet.", ""), ask.ask("what is going on"))
        assertEquals(TOKEN, server.takeRequest().getHeader("X-Board-Device"))
    }

    @Test fun askWithoutConfirmationShowsTheLine() = runBlocking {
        server.enqueue(json(403, """{"error":"stepup_required"}"""))
        val ask = HttpAskClient({ url() }, OkHttpClient(), stepUp = { false })
        assertEquals(AskResult.Failed("Confirm on the phone, then try again."), ask.ask("x"))
    }

    // ---- enrol, claim, step-up (/api/auth/)

    @Test fun enrolShowsTheCodeThenPollsAndClaimsTheTokenOnce() = runBlocking {
        val auth = AuthApi({ url() })
        server.enqueue(json(200, """{"ok":true,"bootstrap":false,"id":"r1","code":"ABCD2345","expires":1}"""))
        val e = auth.enrol("Pixel") as Enrol.Pending
        assertEquals("ABCD2345", e.code)
        val r = server.takeRequest()
        assertEquals("/api/auth/enrol", r.path)
        assertEquals("1", r.getHeader("X-Board"))
        assertNull(r.getHeader("Origin"))
        assertTrue(r.body.readUtf8().contains("Pixel"))

        server.enqueue(json(200, """{"ok":true,"mode":"on","request":"pending"}"""))
        server.enqueue(json(200, """{"ok":true,"mode":"on","request":"approved"}"""))
        server.enqueue(json(200, """{"ok":true,"device":"d1","token":"$TOKEN"}"""))
        val out = SignInFlow.waitAndClaim(auth, e.id, everyMs = 1)
        assertEquals(SignInFlow.Outcome.Signed(TOKEN), out)
        assertEquals("/api/auth/status", server.takeRequest().path)
        assertEquals("/api/auth/status", server.takeRequest().path)
        assertEquals("/api/auth/claim", server.takeRequest().path)
    }

    @Test fun anExpiredRequestEnds() = runBlocking {
        val auth = AuthApi({ url() })
        server.enqueue(json(200, """{"ok":true,"mode":"on","request":"expired"}"""))
        assertEquals(SignInFlow.Outcome.Expired, SignInFlow.waitAndClaim(auth, "r1", everyMs = 1))
    }

    @Test fun theFirstDeviceIsSentToTheWebPage() = runBlocking {
        val auth = AuthApi({ url() })
        server.enqueue(json(403, """{"ok":false,"error":"bootstrap_code_required"}"""))
        assertEquals(Enrol.NeedsBootstrap, auth.enrol("Pixel"))
        server.enqueue(json(200, """{"ok":true,"mode":"on","bootstrap_code_needed":true}"""))
        assertTrue(auth.status().bootstrapNeeded)
    }

    @Test fun claimBeforeApprovalIsPending() = runBlocking {
        server.enqueue(json(409, """{"ok":false,"error":"pending"}"""))
        assertEquals(Claim.Pending, AuthApi({ url() }).claim("r1"))
    }

    @Test fun stepUpCodesMapToResults() = runBlocking {
        val auth = AuthApi({ url() })
        server.enqueue(json(200, """{"ok":true,"stepup_secs":900}"""))
        server.enqueue(json(400, """{"ok":false,"error":"bad_code"}"""))
        server.enqueue(json(429, """{"ok":false,"error":"rate_limited"}"""))
        server.enqueue(json(401, """{"ok":false,"error":"device_required"}"""))
        assertEquals(StepUpResult.OK, auth.stepup("123456"))
        assertEquals("/api/auth/stepup", server.takeRequest().path)
        assertEquals(StepUpResult.BAD_CODE, auth.stepup("000000"))
        assertEquals(StepUpResult.LIMITED, auth.stepup("000000"))
        assertEquals(StepUpResult.SIGN_IN_FIRST, auth.stepup("000000"))
    }

    @Test fun aBoardWithoutSignInReadsAsOff() = runBlocking {
        server.enqueue(json(404, """{"error":"not found"}"""))
        assertFalse(AuthApi({ url() }).status().on)
    }

    // ---- small pure pieces

    @Test fun stepUpWaitSeesTheConfirmation() = runBlocking {
        var noticed = 0
        var polls = 0
        assertTrue(StepUpWait({ noticed++ }, { ++polls >= 2 }, everyMs = 1, maxMs = 100).await())
        assertEquals(1, noticed)
        assertFalse(StepUpWait({}, { false }, everyMs = 1, maxMs = 5).await())
    }

    @Test fun signInPathAndCookieReading() {
        assertTrue(SignInFlow.isSignInPath("https://my-server.example.ts.net/signin?next=%2F"))
        assertFalse(SignInFlow.isSignInPath("https://my-server.example.ts.net/signing"))
        assertFalse(SignInFlow.isSignInPath(null))
        assertEquals(TOKEN, SignInFlow.cookieToken("a=b; board_device=$TOKEN; c=d"))
        assertNull(SignInFlow.cookieToken("a=b; c=d"))
        assertNull(SignInFlow.cookieToken(null))
    }
}
