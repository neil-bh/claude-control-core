package app.claudecontrol.auth

import android.content.Context
import android.hardware.biometrics.BiometricManager
import android.hardware.biometrics.BiometricPrompt
import android.os.Build
import android.os.CancellationSignal
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyPermanentlyInvalidatedException
import android.security.keystore.KeyProperties
import android.security.keystore.StrongBoxUnavailableException
import kotlinx.coroutines.suspendCancellableCoroutine
import org.json.JSONObject
import app.claudecontrol.R
import java.security.KeyPairGenerator
import java.security.KeyStore
import java.security.PrivateKey
import java.security.Signature
import java.security.spec.ECGenParameterSpec
import kotlin.coroutines.resume

/**
 * The phone side of the fingerprint step-up (docs/plans/2026-11-21-fingerprint.md): a P-256 key pair in the Android Keystore
 * whose private half can only sign after a STRONG biometric (fingerprint or a class-3 face), once per use, with no screen-lock
 * fallback, and which the system deletes if fingerprints are added. One key per signed-in device record: the alias carries the
 * device id, so a phone that signs out and in again as a new device starts with no key (the board has none for it either).
 *
 * NEVER RUN ON A REAL PHONE when this was written: Robolectric has no Keystore and no fingerprint sensor. Everything here is
 * the thin edge; the flow it plugs into ([BiometricStepUp]) is unit tested with fakes.
 */
class KeystoreBioKeys(private val deviceId: () -> String? = { DeviceAuth.store()?.token()?.substringBefore('.') }) : BioKeys {
    // Two slots, "a" and "b" (a Keystore alias cannot be renamed). The ACTIVE key is slot a if it exists, else slot b. A new key
    // is made in the other slot and only becomes the key on commitKey (which deletes the old slot), so a refused or failed enrol
    // never costs the working key. If the app dies with both slots present, slot a is taken as active; if that is the wrong one
    // the fingerprint simply fails and the code and "turn on again" still work (fail closed).
    private var staged: String? = null

    private fun base(): String? = deviceId()?.takeIf { BioCodec.validDeviceId(it) }?.let { "cc_bio_v1_$it" }

    private fun ks(): KeyStore = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }

    private fun active(): String? {
        val b = base() ?: return null
        val k = ks()
        return when {
            k.containsAlias(b + "_a") -> b + "_a"
            k.containsAlias(b + "_b") -> b + "_b"
            else -> null
        }
    }

    override fun hasKey(): Boolean = try { active() != null } catch (e: Exception) { false }

    override fun createKey(): ByteArray {
        val b = base() ?: throw BioUnavailable("not signed in")
        try {
            val k = ks()
            val cur = active()
            val target = if (cur == b + "_a") b + "_b" else b + "_a"
            k.deleteEntry(target) // a stale or half-made slot
            staged = target
            return try { generate(target, strongBox = true) } catch (e: StrongBoxUnavailableException) { generate(target, strongBox = false) }
        } catch (e: BioUnavailable) {
            throw e
        } catch (e: Exception) {
            staged = null
            throw BioUnavailable("no strong fingerprint is set up") // e.g. IllegalStateException: no biometric enrolled
        }
    }

    override fun commitKey() {
        val s = staged ?: return
        staged = null
        try {
            val b = base() ?: return
            val old = if (s == b + "_a") b + "_b" else b + "_a"
            ks().deleteEntry(old)
        } catch (e: Exception) { /* the old slot stays: harmless, replaced at the next enrol */ }
    }

    override fun discardKey() {
        val s = staged ?: return
        staged = null
        try { ks().deleteEntry(s) } catch (e: Exception) { /* nothing to delete */ }
    }

    private fun generate(a: String, strongBox: Boolean): ByteArray {
        val b = KeyGenParameterSpec.Builder(a, KeyProperties.PURPOSE_SIGN)
            .setAlgorithmParameterSpec(ECGenParameterSpec("secp256r1"))
            .setDigests(KeyProperties.DIGEST_SHA256)
            .setUserAuthenticationRequired(true)
            .setInvalidatedByBiometricEnrollment(true)
        if (Build.VERSION.SDK_INT >= 30) b.setUserAuthenticationParameters(0, KeyProperties.AUTH_BIOMETRIC_STRONG) // 0 = every single use
        else b.setUserAuthenticationValidityDurationSeconds(-1) // API 29: -1 = every use, fingerprint only
        if (strongBox) b.setIsStrongBoxBacked(true)
        val gen = KeyPairGenerator.getInstance(KeyProperties.KEY_ALGORITHM_EC, "AndroidKeyStore")
        gen.initialize(b.build())
        return gen.generateKeyPair().public.encoded // X.509 SubjectPublicKeyInfo DER
    }

    override fun deleteKey() {
        staged = null
        try { base()?.let { b -> ks().apply { deleteEntry(b + "_a"); deleteEntry(b + "_b") } } } catch (e: Exception) { /* nothing to delete */ }
    }

    override fun signer(): Signature {
        val a = (try { active() } catch (e: Exception) { null }) ?: throw BioUnavailable("no key")
        val key = try { ks().getKey(a, null) as? PrivateKey } catch (e: Exception) { null } ?: throw BioKeyInvalid()
        return try {
            Signature.getInstance("SHA256withECDSA").apply { initSign(key) }
        } catch (e: KeyPermanentlyInvalidatedException) {
            throw BioKeyInvalid()
        }
    }
}

/** The system's fingerprint dialog around a [Signature]. Strong biometrics only; the negative button is "Use code instead". */
class PlatformBioPrompter(private val ctx: Context, private val subtitle: String? = null) : BioPrompter {
    override suspend fun authenticate(signature: Signature): PromptResult = suspendCancellableCoroutine { cont ->
        val exec = ctx.mainExecutor
        val cancel = CancellationSignal()
        cont.invokeOnCancellation { cancel.cancel() }
        fun finish(r: PromptResult) { if (cont.isActive) cont.resume(r) }
        try {
            val prompt = BiometricPrompt.Builder(ctx)
                .setTitle(ctx.getString(R.string.stepup_title))
                .setSubtitle(subtitle ?: ctx.getString(R.string.bio_prompt_sub))
                .setNegativeButton(ctx.getString(R.string.bio_use_code), exec) { _, _ -> finish(PromptResult.Cancelled) }
                .setConfirmationRequired(true)
                .apply { if (Build.VERSION.SDK_INT >= 30) setAllowedAuthenticators(BiometricManager.Authenticators.BIOMETRIC_STRONG) }
                .build()
            prompt.authenticate(BiometricPrompt.CryptoObject(signature), cancel, exec, object : BiometricPrompt.AuthenticationCallback() {
                override fun onAuthenticationSucceeded(result: BiometricPrompt.AuthenticationResult) {
                    val s = result.cryptoObject?.signature
                    finish(if (s != null) PromptResult.Unlocked(s) else PromptResult.Failed)
                }

                override fun onAuthenticationError(errorCode: Int, errString: CharSequence?) {
                    finish(if (errorCode == BiometricPrompt.BIOMETRIC_ERROR_USER_CANCELED || errorCode == BiometricPrompt.BIOMETRIC_ERROR_CANCELED) PromptResult.Cancelled else PromptResult.Failed)
                }
            })
        } catch (e: Exception) {
            finish(PromptResult.Failed)
        }
    }
}

/** What the page's Settings row is told: ready | no_key | none_enrolled | unsupported. */
object BioSupport {
    fun state(ctx: Context, keys: BioKeys = KeystoreBioKeys()): String {
        val bm = ctx.getSystemService(BiometricManager::class.java) ?: return "unsupported"
        val can = try {
            if (Build.VERSION.SDK_INT >= 30) bm.canAuthenticate(BiometricManager.Authenticators.BIOMETRIC_STRONG) else bm.canAuthenticate()
        } catch (e: Exception) {
            return "unsupported"
        }
        return when (can) {
            BiometricManager.BIOMETRIC_SUCCESS -> if (keys.hasKey()) "ready" else "no_key"
            BiometricManager.BIOMETRIC_ERROR_NONE_ENROLLED -> "none_enrolled"
            else -> "unsupported"
        }
    }
}

/** The board's biometric routes under /api/auth/ over the app's own HTTP client (which adds the device token header). */
class AuthBioApi(private val auth: AuthApi) : BioApi {
    private fun <T> map(r: Pair<Int, JSONObject>, value: (JSONObject) -> T?): BioHttp<T> {
        val v = BioVerdict.of(r.first, r.second.optString("error"))
        return BioHttp(v, if (v == BioVerdict.OK) value(r.second) else null)
    }

    override suspend fun challenge(): BioHttp<BioApi.Challenge> =
        map(auth.postRaw("biometric/challenge", JSONObject())) { o ->
            val n = o.optString("nonce"); val d = o.optString("device")
            if (n.isNotBlank() && d.isNotBlank()) BioApi.Challenge(d, n) else null
        }.let { if (it.verdict == BioVerdict.OK && it.value == null) BioHttp(BioVerdict.REFUSED) else it }

    override suspend fun verify(nonce: String, sig: String): BioHttp<Unit> =
        map(auth.postRaw("biometric/verify", JSONObject().put("nonce", nonce).put("sig", sig))) { }

    override suspend fun enrol(pub: String): BioHttp<Unit> =
        map(auth.postRaw("biometric/enrol", JSONObject().put("pub", pub))) { }

    override suspend fun remove(): BioHttp<Unit> =
        map(auth.postRaw("biometric/remove", JSONObject())) { }
}
