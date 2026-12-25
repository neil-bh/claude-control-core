package app.claudecontrol.auth

import java.io.IOException
import java.security.Signature
import java.util.Base64
import java.util.concurrent.atomic.AtomicBoolean

/**
 * The fingerprint step-up's pure parts (docs/plans/2026-11-21-fingerprint.md): the exact bytes that are signed, base64url,
 * and the flow. The Keystore and the system fingerprint dialog sit behind small interfaces ([BioKeys], [BioPrompter]) so the
 * flow runs in plain unit tests with fakes. Nothing here ever logs, shows or stores a nonce, signature or key.
 */
object BioCodec {
    /** Must equal board_auth.BIO_PREFIX. A different value, or a different layout, makes the board refuse the signature. */
    const val PREFIX = "cc-stepup-v1|"
    const val NONCE_BYTES = 32
    const val MAX_PUB = 200
    private val enc = Base64.getUrlEncoder().withoutPadding()

    fun b64u(b: ByteArray): String = enc.encodeToString(b)

    /** Raw bytes for a base64url string (padding optional), or null when it is not base64url. */
    fun unb64u(s: String): ByteArray? = try {
        val ok = s.isNotEmpty() && s.length <= 400 && s.all { (it.code < 128 && it.isLetterOrDigit()) || it == '-' || it == '_' || it == '=' }
        if (ok) Base64.getUrlDecoder().decode(s) else null
    } catch (e: IllegalArgumentException) {
        null
    }

    /** `cc-stepup-v1|` + device id + `|` + the nonce's raw bytes: what the fingerprint signs, byte for byte what the board rebuilds. */
    fun message(deviceId: String, nonce: ByteArray): ByteArray =
        PREFIX.toByteArray(Charsets.UTF_8) + deviceId.toByteArray(Charsets.UTF_8) + '|'.code.toByte() + nonce

    /** A device id as the board makes them: `d` and lower-case hex. Anything else is not signed over. */
    fun validDeviceId(id: String): Boolean = id.length in 2..40 && id[0] == 'd' && id.drop(1).all { it in '0'..'9' || it in 'a'..'f' }

    /** An X.509 SubjectPublicKeyInfo for a P-256 key is 91 bytes and starts 30 59 30 13 06 07 (SEQUENCE, SEQUENCE, OID ecPublicKey). */
    fun looksLikeP256Der(der: ByteArray): Boolean =
        der.size == 91 && der[0] == 0x30.toByte() && der[1] == 0x59.toByte() && der[2] == 0x30.toByte() &&
            der[3] == 0x13.toByte() && der[4] == 0x06.toByte() && der[5] == 0x07.toByte()
}

/** The phone's key, in the Keystore. [signer] is a signature object armed for one use, to be unlocked by a fingerprint. */
interface BioKeys {
    fun hasKey(): Boolean

    /**
     * Makes a NEW key pair BESIDE any current one (which stays the active, working key) and returns the new public half as
     * X.509 DER. Throws [BioUnavailable] when the phone cannot. Call [commitKey] once the board has accepted it, or [discardKey].
     */
    fun createKey(): ByteArray

    /** The board accepted the new key: it becomes the key, and the old one is deleted. */
    fun commitKey()

    /** The board did not accept the new key: delete it; the old key (if any) is untouched. */
    fun discardKey()

    /** Deletes every key of this device. */
    fun deleteKey()

    /** A Signature initialised for signing, not yet unlocked. Throws [BioKeyInvalid] when the key was lost (fingerprints changed). */
    fun signer(): Signature
}

class BioUnavailable(why: String) : Exception(why)
class BioKeyInvalid : Exception("key invalidated")

sealed interface PromptResult {
    /** The person's fingerprint unlocked [signature] (the same object, now usable once). */
    class Unlocked(val signature: Signature) : PromptResult
    data object Cancelled : PromptResult
    data object Failed : PromptResult
}

/** The system fingerprint dialog. Strong biometrics only: no screen-lock PIN, pattern or password fallback. */
interface BioPrompter {
    suspend fun authenticate(signature: Signature): PromptResult
}

/** The board's four routes, for the fingerprint. Each says only what happened; nothing secret comes back through it but the nonce. */
interface BioApi {
    class Challenge(val deviceId: String, val nonce: String)

    suspend fun challenge(): BioHttp<Challenge>
    suspend fun verify(nonce: String, sig: String): BioHttp<Unit>
    suspend fun enrol(pub: String): BioHttp<Unit>
    suspend fun remove(): BioHttp<Unit>
}

/** The board's answer in the app's terms: [BioVerdict] decides what the app says and does. */
class BioHttp<T>(val verdict: BioVerdict, val value: T? = null)

enum class BioVerdict {
    OK,

    /** 403 stepup_required: confirm with the code first (enrol and remove). */
    STEPUP,

    /** 429: too many tries. */
    LIMITED,

    /** 401: this phone is not signed in (or the token was revoked). */
    SIGN_IN,

    /** 400 or anything else the board says without detail (wrong, stale, replayed, no key, bad key, not the owner). */
    REFUSED;

    companion object {
        /** HTTP answer -> verdict. 403 with `stepup_required` is STEPUP; any other 403 (not the owner, totp_required) is REFUSED. */
        fun of(code: Int, error: String): BioVerdict = when {
            code in 200..299 -> OK
            code == 401 -> SIGN_IN
            code == 403 && error == "stepup_required" -> STEPUP
            code == 429 -> LIMITED
            else -> REFUSED
        }
    }
}

/** What the page (or the notice screen) is told, one word each. */
enum class BioOutcome(val word: String) {
    OK("ok"), CANCELLED("cancelled"), FAILED("failed"), STEPUP("stepup"), LIMITED("limited"), SIGN_IN("signin"),

    /** The phone's fingerprints changed and the key is gone: the person must turn fingerprint on again. */
    INVALID("invalid"), UNAVAILABLE("unavailable")
}

/**
 * The flow, with every outside thing injected. Only one of confirm/enrol/remove runs at a time in the app: a second start
 * while one is in flight (the car notice's auto-start and the web sheet, say) answers CANCELLED at once and asks the board for nothing.
 */
class BiometricStepUp(
    private val keys: BioKeys,
    private val prompter: BioPrompter,
    private val api: BioApi,
) {
    private companion object {
        val busy = AtomicBoolean(false)
    }

    private suspend fun single(f: suspend () -> BioOutcome): BioOutcome {
        if (!busy.compareAndSet(false, true)) return BioOutcome.CANCELLED
        try { return f() } finally { busy.set(false) }
    }

    /**
     * Confirm with a fingerprint: arm the key, take the fingerprint FIRST, only then ask the board for a nonce (so its 60 s of
     * life never includes the time a person takes), sign what the board will rebuild, post the signature.
     */
    suspend fun confirm(): BioOutcome = single {
        if (!keys.hasKey()) return@single BioOutcome.UNAVAILABLE
        val armed = try {
            keys.signer()
        } catch (e: BioKeyInvalid) {
            keys.deleteKey()
            return@single BioOutcome.INVALID
        } catch (e: Exception) {
            return@single BioOutcome.UNAVAILABLE
        }
        val unlocked = when (val r = prompter.authenticate(armed)) {
            PromptResult.Cancelled -> return@single BioOutcome.CANCELLED
            PromptResult.Failed -> return@single BioOutcome.FAILED
            is PromptResult.Unlocked -> r.signature
        }
        val ch = try { api.challenge() } catch (e: IOException) { return@single BioOutcome.FAILED }
        val c = ch.value
        if (ch.verdict != BioVerdict.OK || c == null) return@single fromVerdict(ch.verdict)
        val nonce = BioCodec.unb64u(c.nonce)
        // Never sign something that is not a 32-byte nonce for a well-formed device id: the board's own challenge is always that.
        if (nonce == null || nonce.size != BioCodec.NONCE_BYTES || !BioCodec.validDeviceId(c.deviceId)) return@single BioOutcome.FAILED
        val sig = try {
            unlocked.update(BioCodec.message(c.deviceId, nonce))
            unlocked.sign()
        } catch (e: Exception) {
            return@single BioOutcome.FAILED
        }
        val v = try { api.verify(c.nonce, BioCodec.b64u(sig)) } catch (e: IOException) { return@single BioOutcome.FAILED }
        fromVerdict(v.verdict)
    }

    /**
     * Turn it on: a NEW key is made beside any old one (the old one keeps working), its public half goes to the board (which
     * wants a code-earned step-up), and only when the board says 200 does the new key replace the old. Any other answer discards the new key.
     */
    suspend fun enrol(): BioOutcome = single {
        val pub = try { keys.createKey() } catch (e: Exception) { return@single BioOutcome.UNAVAILABLE }
        if (pub.size > BioCodec.MAX_PUB) {
            keys.discardKey()
            return@single BioOutcome.UNAVAILABLE
        }
        val r = try { api.enrol(BioCodec.b64u(pub)) } catch (e: IOException) { keys.discardKey(); return@single BioOutcome.FAILED }
        if (r.verdict == BioVerdict.OK) keys.commitKey() else keys.discardKey()
        fromVerdict(r.verdict)
    }

    /** Turn it off: the board forgets the key first (it wants a code-earned step-up); only then is the phone's key deleted. */
    suspend fun remove(): BioOutcome = single {
        val r = try { api.remove() } catch (e: IOException) { return@single BioOutcome.FAILED }
        // The board's "no key on that device" (404) reads as REFUSED: it has none, so deleting ours is right.
        when (r.verdict) {
            BioVerdict.OK, BioVerdict.REFUSED -> { keys.deleteKey(); BioOutcome.OK }
            else -> fromVerdict(r.verdict)
        }
    }

    private fun fromVerdict(v: BioVerdict): BioOutcome = when (v) {
        BioVerdict.OK -> BioOutcome.OK
        BioVerdict.STEPUP -> BioOutcome.STEPUP
        BioVerdict.LIMITED -> BioOutcome.LIMITED
        BioVerdict.SIGN_IN -> BioOutcome.SIGN_IN
        BioVerdict.REFUSED -> BioOutcome.FAILED
    }
}
