package app.claudecontrol

import kotlinx.coroutines.async
import kotlinx.coroutines.runBlocking
import okhttp3.OkHttpClient
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import app.claudecontrol.auth.AuthApi
import app.claudecontrol.auth.AuthBioApi
import app.claudecontrol.auth.BioApi
import app.claudecontrol.auth.BioCodec
import app.claudecontrol.auth.BioHttp
import app.claudecontrol.auth.BioKeyInvalid
import app.claudecontrol.auth.BioKeys
import app.claudecontrol.auth.BioOutcome
import app.claudecontrol.auth.BioPrompter
import app.claudecontrol.auth.BioUnavailable
import app.claudecontrol.auth.BioVerdict
import app.claudecontrol.auth.BiometricStepUp
import app.claudecontrol.auth.PromptResult
import java.io.IOException
import java.security.KeyPair
import java.security.KeyPairGenerator
import java.security.Signature
import java.security.spec.ECGenParameterSpec

/**
 * The fingerprint step-up's phone side, with the Keystore and the system dialog replaced by software fakes (Robolectric has
 * neither). What is NOT proved here: that the real Keystore key demands a fingerprint, that StrongBox/TEE works on a given phone,
 * or that the real dialog behaves: see docs/plans/2026-11-21-fingerprint.md.
 */
class BiometricStepUpTest {
    private val DID = "d0123456789ab"
    private val NONCE = ByteArray(32) { (it * 7 + 1).toByte() }

    private fun p256(): KeyPair = KeyPairGenerator.getInstance("EC").apply { initialize(ECGenParameterSpec("secp256r1")) }.generateKeyPair()

    private class FakeKeys(var pair: KeyPair? = null, var invalid: Boolean = false, var unavailable: Boolean = false) : BioKeys {
        var deleted = 0
        var staged: KeyPair? = null
        override fun hasKey() = pair != null
        override fun createKey(): ByteArray {
            if (unavailable) throw BioUnavailable("no fingerprint")
            staged = KeyPairGenerator.getInstance("EC").apply { initialize(ECGenParameterSpec("secp256r1")) }.generateKeyPair()
            return staged!!.public.encoded // the active key (pair) is untouched until commitKey
        }
        override fun commitKey() { pair = staged; staged = null }
        override fun discardKey() { staged = null }
        override fun deleteKey() { pair = null; staged = null; deleted++ }
        override fun signer(): Signature {
            if (invalid) throw BioKeyInvalid()
            return Signature.getInstance("SHA256withECDSA").apply { initSign(pair!!.private) }
        }
    }

    private class FakePrompter(val result: (Signature) -> PromptResult) : BioPrompter {
        var shown = 0
        override suspend fun authenticate(signature: Signature): PromptResult { shown++; return result(signature) }
    }

    private class FakeApi(
        var challenge: BioHttp<BioApi.Challenge> = BioHttp(BioVerdict.OK, BioApi.Challenge("d0123456789ab", BioCodec.b64u(ByteArray(32) { (it * 7 + 1).toByte() }))),
        var verify: BioHttp<Unit> = BioHttp(BioVerdict.OK, Unit),
        var enrol: BioHttp<Unit> = BioHttp(BioVerdict.OK, Unit),
        var remove: BioHttp<Unit> = BioHttp(BioVerdict.OK, Unit),
        var offline: Boolean = false,
    ) : BioApi {
        var log: MutableList<String>? = null
        var sentNonce: String? = null
        var sentSig: String? = null
        var sentPub: String? = null
        override suspend fun challenge(): BioHttp<BioApi.Challenge> { log?.add("challenge"); if (offline) throw IOException("x"); return challenge }
        override suspend fun verify(nonce: String, sig: String): BioHttp<Unit> { if (offline) throw IOException("x"); sentNonce = nonce; sentSig = sig; return verify }
        override suspend fun enrol(pub: String): BioHttp<Unit> { if (offline) throw IOException("x"); sentPub = pub; return enrol }
        override suspend fun remove(): BioHttp<Unit> { if (offline) throw IOException("x"); return remove }
    }

    private val unlock = FakePrompter { PromptResult.Unlocked(it) }

    // ---- the signing message and the encodings

    @Test fun messageIsPrefixThenDeviceIdThenBarThenRawNonce() {
        val m = BioCodec.message(DID, NONCE)
        assertArrayEquals("cc-stepup-v1|d0123456789ab|".toByteArray() + NONCE, m)
        assertEquals(27 + 32, m.size)
        assertEquals(BioCodec.PREFIX, "cc-stepup-v1|") // the board's BIO_PREFIX: change both or neither
    }

    @Test fun base64urlRoundTripsAndHasNoPaddingOrPlusSlash() {
        val raw = ByteArray(91) { (it * 13).toByte() } + byteArrayOf(0xfb.toByte(), 0xff.toByte())
        val s = BioCodec.b64u(raw)
        assertFalse(s.contains('=') || s.contains('+') || s.contains('/'))
        assertArrayEquals(raw, BioCodec.unb64u(s))
        assertArrayEquals(raw, BioCodec.unb64u(s + "=".repeat((4 - s.length % 4) % 4))) // padding is tolerated on the way in
    }

    @Test fun base64urlRefusesWhatIsNotBase64url() {
        for (bad in listOf("", "a b", "ab+/", "é", "x".repeat(401), "AAA\n")) assertNull(bad, BioCodec.unb64u(bad))
    }

    @Test fun aRealP256PublicKeyEncodesToTheDerTheBoardExpects() {
        val der = p256().public.encoded
        assertEquals(91, der.size)
        assertTrue(BioCodec.looksLikeP256Der(der))
        val p384 = KeyPairGenerator.getInstance("EC").apply { initialize(ECGenParameterSpec("secp384r1")) }.generateKeyPair().public.encoded
        assertFalse(BioCodec.looksLikeP256Der(p384))
        assertFalse(BioCodec.looksLikeP256Der(ByteArray(91)))
        assertTrue(BioCodec.b64u(der).length <= 400)
    }

    @Test fun deviceIdsMustLookLikeTheBoardsOwn() {
        assertTrue(BioCodec.validDeviceId(DID))
        for (bad in listOf("", "d", "x0123", "dXYZ", "d0123|45", "d" + "0".repeat(40))) assertFalse(bad, BioCodec.validDeviceId(bad))
    }

    // ---- the verdict mapping

    @Test fun verdictMapping() {
        assertEquals(BioVerdict.OK, BioVerdict.of(200, ""))
        assertEquals(BioVerdict.SIGN_IN, BioVerdict.of(401, "device_invalid"))
        assertEquals(BioVerdict.STEPUP, BioVerdict.of(403, "stepup_required"))
        assertEquals(BioVerdict.REFUSED, BioVerdict.of(403, "not_owner"))
        assertEquals(BioVerdict.REFUSED, BioVerdict.of(403, "totp_required"))
        assertEquals(BioVerdict.LIMITED, BioVerdict.of(429, "rate_limited"))
        assertEquals(BioVerdict.REFUSED, BioVerdict.of(400, "bad_request"))
        assertEquals(BioVerdict.REFUSED, BioVerdict.of(404, "no_key"))
        assertEquals(BioVerdict.REFUSED, BioVerdict.of(500, ""))
    }

    @Test fun outcomeWordsAreTheOnesThePageUnderstands() {
        assertEquals(
            listOf("ok", "cancelled", "failed", "stepup", "limited", "signin", "invalid", "unavailable"),
            BioOutcome.values().map { it.word },
        )
    }

    // ---- confirm

    @Test fun confirmSignsExactlyWhatTheBoardRebuildsAndTheBoardCanVerifyIt() = runBlocking {
        val keys = FakeKeys(p256()); val api = FakeApi()
        assertEquals(BioOutcome.OK, BiometricStepUp(keys, unlock, api).confirm())
        assertEquals(BioCodec.b64u(NONCE), api.sentNonce)
        val v = Signature.getInstance("SHA256withECDSA").apply { initVerify(keys.pair!!.public); update(BioCodec.message(DID, NONCE)) }
        assertTrue("the posted signature verifies over prefix|device|nonce", v.verify(BioCodec.unb64u(api.sentSig!!)))
        val other = Signature.getInstance("SHA256withECDSA").apply { initVerify(keys.pair!!.public); update(NONCE) }
        assertFalse("and not over the bare nonce", other.verify(BioCodec.unb64u(api.sentSig!!)))
    }

    @Test fun noKeyMeansUnavailableAndNothingIsAsked() = runBlocking {
        val api = FakeApi(); val pr = unlock
        assertEquals(BioOutcome.UNAVAILABLE, BiometricStepUp(FakeKeys(null), pr, api).confirm())
        assertEquals(0, pr.shown)
        assertNull(api.sentNonce)
    }

    @Test fun cancellingTheDialogSendsNothing() = runBlocking {
        val api = FakeApi()
        assertEquals(BioOutcome.CANCELLED, BiometricStepUp(FakeKeys(p256()), FakePrompter { PromptResult.Cancelled }, api).confirm())
        assertNull(api.sentSig)
        assertEquals(BioOutcome.FAILED, BiometricStepUp(FakeKeys(p256()), FakePrompter { PromptResult.Failed }, api).confirm())
        assertNull(api.sentSig)
    }

    @Test fun aKeyTheSystemInvalidatedIsDeletedAndReportedAsInvalid() = runBlocking {
        val keys = FakeKeys(p256(), invalid = true); val pr = unlock
        assertEquals(BioOutcome.INVALID, BiometricStepUp(keys, pr, FakeApi()).confirm())
        assertFalse(keys.hasKey())
        assertEquals(0, pr.shown)
    }

    @Test fun aChallengeThatIsNotA32ByteNonceForAWellFormedDeviceIsNeverSigned() = runBlocking {
        for (c in listOf(
            BioApi.Challenge(DID, BioCodec.b64u(ByteArray(16))), BioApi.Challenge(DID, BioCodec.b64u(ByteArray(33))), BioApi.Challenge(DID, "!!!"),
            BioApi.Challenge("evil|id", BioCodec.b64u(NONCE)), BioApi.Challenge("", BioCodec.b64u(NONCE)),
        )) {
            val pr = unlock; val api = FakeApi(challenge = BioHttp(BioVerdict.OK, c))
            assertEquals(BioOutcome.FAILED, BiometricStepUp(FakeKeys(p256()), pr, api).confirm())
            assertNull("a bad challenge is never signed or posted", api.sentSig)
        }
    }

    @Test fun refusedChallengesAndVerifiesMapToOutcomes() = runBlocking {
        fun run(api: FakeApi) = runBlocking { BiometricStepUp(FakeKeys(p256()), unlock, api).confirm() }
        assertEquals(BioOutcome.LIMITED, run(FakeApi(challenge = BioHttp(BioVerdict.LIMITED))))
        assertEquals(BioOutcome.SIGN_IN, run(FakeApi(challenge = BioHttp(BioVerdict.SIGN_IN))))
        assertEquals(BioOutcome.FAILED, run(FakeApi(challenge = BioHttp(BioVerdict.REFUSED))))
        assertEquals(BioOutcome.FAILED, run(FakeApi(verify = BioHttp(BioVerdict.REFUSED))))
        assertEquals(BioOutcome.LIMITED, run(FakeApi(verify = BioHttp(BioVerdict.LIMITED))))
        assertEquals(BioOutcome.FAILED, run(FakeApi(offline = true)))
    }

    // ---- enrol and remove

    @Test fun enrolSendsAFreshP256PublicKeyAndKeepsTheKeyOnSuccess() = runBlocking {
        val keys = FakeKeys(null); val api = FakeApi()
        assertEquals(BioOutcome.OK, BiometricStepUp(keys, unlock, api).enrol())
        assertTrue(keys.hasKey())
        val der = BioCodec.unb64u(api.sentPub!!)!!
        assertTrue(BioCodec.looksLikeP256Der(der))
        assertArrayEquals("only the PUBLIC half leaves the phone", keys.pair!!.public.encoded, der)
        assertFalse(api.sentPub!!.contains(BioCodec.b64u(keys.pair!!.private.encoded ?: ByteArray(1))))
    }

    @Test fun replacingKeepsTheOldKeyUntilTheBoardAnswers200() = runBlocking {
        val old = p256()
        var keys = FakeKeys(old)
        assertEquals(BioOutcome.STEPUP, BiometricStepUp(keys, unlock, FakeApi(enrol = BioHttp(BioVerdict.STEPUP))).enrol())
        assertEquals("a refused enrol leaves the old key working", old, keys.pair)
        assertNull(keys.staged)
        keys = FakeKeys(old)
        assertEquals(BioOutcome.FAILED, BiometricStepUp(keys, unlock, FakeApi(offline = true)).enrol())
        assertEquals("an unreachable board leaves the old key working", old, keys.pair)
        assertNull(keys.staged)
        keys = FakeKeys(old)
        assertEquals(BioOutcome.OK, BiometricStepUp(keys, unlock, FakeApi()).enrol())
        assertTrue("the new key replaced the old only after the 200", keys.pair !== old && keys.pair != null)
        assertEquals(0, keys.deleted)
    }

    @Test fun aRefusedEnrolLeavesNoKeyBehindAndAsksForTheCodeWhenNeeded() = runBlocking {
        var keys = FakeKeys(null)
        assertEquals(BioOutcome.STEPUP, BiometricStepUp(keys, unlock, FakeApi(enrol = BioHttp(BioVerdict.STEPUP))).enrol())
        assertFalse(keys.hasKey())
        keys = FakeKeys(null)
        assertEquals(BioOutcome.FAILED, BiometricStepUp(keys, unlock, FakeApi(offline = true)).enrol())
        assertFalse(keys.hasKey())
        keys = FakeKeys(null, unavailable = true)
        assertEquals(BioOutcome.UNAVAILABLE, BiometricStepUp(keys, unlock, FakeApi()).enrol())
    }

    @Test fun removeDeletesThePhonesKeyOnlyAfterTheBoardForgetsIt() = runBlocking {
        var keys = FakeKeys(p256())
        assertEquals(BioOutcome.STEPUP, BiometricStepUp(keys, unlock, FakeApi(remove = BioHttp(BioVerdict.STEPUP))).remove())
        assertTrue("needs the code first: the key stays", keys.hasKey())
        keys = FakeKeys(p256())
        assertEquals(BioOutcome.FAILED, BiometricStepUp(keys, unlock, FakeApi(offline = true)).remove())
        assertTrue(keys.hasKey())
        keys = FakeKeys(p256())
        assertEquals(BioOutcome.OK, BiometricStepUp(keys, unlock, FakeApi()).remove())
        assertFalse(keys.hasKey())
        keys = FakeKeys(p256())
        assertEquals("the board has none (404): ours goes too", BioOutcome.OK, BiometricStepUp(keys, unlock, FakeApi(remove = BioHttp(BioVerdict.REFUSED))).remove())
        assertFalse(keys.hasKey())
    }

    // ---- order and single flight

    @Test fun theFingerprintIsTakenBeforeTheNonceIsRequested() = runBlocking {
        val log = mutableListOf<String>()
        val api = FakeApi().also { it.log = log }
        val pr = FakePrompter { log.add("prompt"); PromptResult.Unlocked(it) }
        assertEquals(BioOutcome.OK, BiometricStepUp(FakeKeys(p256()), pr, api).confirm())
        assertEquals(listOf("prompt", "challenge"), log)
        val log2 = mutableListOf<String>()
        val api2 = FakeApi().also { it.log = log2 }
        BiometricStepUp(FakeKeys(p256()), FakePrompter { PromptResult.Cancelled }, api2).confirm()
        assertTrue("cancelling asks the board for no nonce at all", log2.isEmpty())
    }

    @Test fun aSecondStartWhileOneIsInFlightIsIgnored() = runBlocking {
        val release = kotlinx.coroutines.CompletableDeferred<Unit>()
        val api = FakeApi()
        val slow = object : BioPrompter {
            var shown = 0
            override suspend fun authenticate(signature: Signature): PromptResult { shown++; release.await(); return PromptResult.Unlocked(signature) }
        }
        val keys = FakeKeys(p256())
        val first = async(kotlinx.coroutines.Dispatchers.Default) { BiometricStepUp(keys, slow, api).confirm() }
        while (slow.shown == 0) kotlinx.coroutines.delay(5)
        val second = BiometricStepUp(keys, unlock, FakeApi()).confirm()
        assertEquals("the second start does nothing", BioOutcome.CANCELLED, second)
        release.complete(Unit)
        assertEquals(BioOutcome.OK, first.await())
        assertEquals("and the gate is free again afterwards", BioOutcome.OK, BiometricStepUp(keys, unlock, FakeApi()).confirm())
    }

    // ---- the HTTP edge against a fake board

    @Test fun theHttpApiMapsTheBoardsAnswers() = runBlocking {
        val server = MockWebServer()
        try {
            server.start()
            val api = AuthBioApi(AuthApi({ server.url("/").toString() }, OkHttpClient()))
            val nonce = BioCodec.b64u(NONCE)
            server.enqueue(MockResponse().setBody("""{"ok":true,"device":"$DID","nonce":"$nonce","secs":60}"""))
            val ch = api.challenge()
            assertEquals(BioVerdict.OK, ch.verdict)
            assertEquals(DID, ch.value!!.deviceId)
            assertEquals(nonce, ch.value!!.nonce)
            val rq = server.takeRequest()
            assertEquals("/api/auth/biometric/challenge", rq.path)
            assertEquals("1", rq.getHeader("X-Board"))
            server.enqueue(MockResponse().setBody("""{"ok":true}"""))
            assertEquals(BioVerdict.OK, api.verify(nonce, "SIG").verdict)
            val vq = server.takeRequest()
            assertEquals("/api/auth/biometric/verify", vq.path)
            assertTrue(vq.body.readUtf8().let { it.contains("\"nonce\"") && it.contains("\"sig\":\"SIG\"") })
            server.enqueue(MockResponse().setResponseCode(403).setBody("""{"ok":false,"error":"stepup_required"}"""))
            assertEquals(BioVerdict.STEPUP, api.enrol("PUB").verdict)
            assertEquals("/api/auth/biometric/enrol", server.takeRequest().path)
            server.enqueue(MockResponse().setResponseCode(429).setBody("""{"ok":false,"error":"rate_limited"}"""))
            assertEquals(BioVerdict.LIMITED, api.verify(nonce, "SIG").verdict)
            server.takeRequest()
            server.enqueue(MockResponse().setResponseCode(401).setBody("""{"error":"device_invalid"}"""))
            assertEquals(BioVerdict.SIGN_IN, api.challenge().verdict)
            server.takeRequest()
            server.enqueue(MockResponse().setBody("""{"ok":true}"""))
            assertEquals("a 200 with no nonce is not a challenge", BioVerdict.REFUSED, api.challenge().verdict)
            server.takeRequest()
            server.enqueue(MockResponse().setBody("""{"ok":true}"""))
            assertEquals(BioVerdict.OK, api.remove().verdict)
            assertEquals("/api/auth/biometric/remove", server.takeRequest().path)
            assertNotNull(server)
        } finally {
            server.shutdown()
        }
    }
}

class BiometricManifestTest {
    @org.junit.Test fun manifestAsksForBiometricPermission() {
        val f = java.io.File("src/main/AndroidManifest.xml")
        org.junit.Assert.assertTrue(f.readText().contains("android.permission.USE_BIOMETRIC"))
    }
}

class ManifestHardeningTest {
    private val manifest get() = java.io.File("src/main/AndroidManifest.xml").readText()

    @org.junit.Test fun signInAndStepUpResizeForTheKeyboardAndKeepTheirStateOnConfigChanges() {
        for (name in listOf(".phone.SignInActivity", ".phone.StepUpActivity")) {
            val tag = manifest.substringAfter("android:name=\"$name\"").substringBefore("/>")
            org.junit.Assert.assertTrue("$name adjustResize", tag.contains("adjustResize"))
            for (c in listOf("uiMode", "screenSize", "smallestScreenSize", "screenLayout", "orientation")) org.junit.Assert.assertTrue("$name $c", tag.contains(c))
        }
    }

    @org.junit.Test fun cleartextIsNotPermitted() {
        org.junit.Assert.assertFalse(manifest.contains("usesCleartextTraffic=\"true\""))
        org.junit.Assert.assertFalse(manifest.contains("networkSecurityConfig"))
    }
}
