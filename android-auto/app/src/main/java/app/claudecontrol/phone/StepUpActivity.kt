package app.claudecontrol.phone

import android.os.Bundle
import android.text.InputType
import android.view.ViewGroup.LayoutParams.MATCH_PARENT
import android.view.ViewGroup.LayoutParams.WRAP_CONTENT
import android.widget.Button
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.TextView
import androidx.activity.ComponentActivity
import androidx.lifecycle.lifecycleScope
import kotlinx.coroutines.launch
import app.claudecontrol.Prefs
import app.claudecontrol.R
import app.claudecontrol.auth.AuthApi
import app.claudecontrol.auth.AuthBioApi
import app.claudecontrol.auth.BioOutcome
import app.claudecontrol.auth.BiometricStepUp
import app.claudecontrol.auth.KeystoreBioKeys
import app.claudecontrol.auth.PlatformBioPrompter
import app.claudecontrol.auth.StepUpNotice
import app.claudecontrol.auth.StepUpResult

/**
 * "Confirm it's you": a fingerprint first when this phone has turned it on, and always the 6-digit authenticator code,
 * posted to /api/auth/stepup. Opened from the notice a native call (the car) leaves.
 */
class StepUpActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val prefs = Prefs(this)
        val pad = Ui.dp(this, 20)
        val col = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL; setPadding(pad, pad * 2, pad, pad) }
        col.addView(Ui.text(this, getString(R.string.stepup_title), R.style.CcText_Display))
        col.addView(Ui.body(this, getString(R.string.stepup_help), 15f, muted = true).apply { setPadding(0, pad / 2, 0, pad / 2) })
        val code = EditText(this).apply {
            inputType = InputType.TYPE_CLASS_NUMBER or InputType.TYPE_NUMBER_VARIATION_PASSWORD
            hint = getString(R.string.stepup_hint)
            filters = arrayOf(android.text.InputFilter.LengthFilter(6))
            setSingleLine()
            textSize = 24f
            importantForAutofill = android.view.View.IMPORTANT_FOR_AUTOFILL_NO
        }
        val keys = KeystoreBioKeys()
        val finger = Button(this).apply { text = getString(R.string.stepup_fingerprint) }
        Ui.style(finger, true)
        if (keys.hasKey()) col.addView(finger, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT).apply { bottomMargin = pad / 2 })
        col.addView(code, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT))
        val note = TextView(this).apply { textSize = 14f; setPadding(0, pad / 2, 0, 0) }
        val go = Button(this).apply { text = getString(R.string.stepup_confirm) }
        Ui.style(go, true)
        col.addView(go, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT).apply { topMargin = pad / 2 })
        col.addView(note)
        note.accessibilityLiveRegion = android.view.View.ACCESSIBILITY_LIVE_REGION_POLITE
        val scroll = android.widget.ScrollView(this).apply { addView(col); clipToPadding = false; isFillViewport = true }
        Ui.fitSystemBars(scroll)
        setContentView(scroll)
        val api = AuthApi({ prefs.boardUrl })
        var fingerBusy = false
        fun useFingerprint() {
            if (fingerBusy) return
            fingerBusy = true
            finger.isEnabled = false
            lifecycleScope.launch {
                val out = try { BiometricStepUp(keys, PlatformBioPrompter(this@StepUpActivity), AuthBioApi(api)).confirm() } catch (e: Exception) { BioOutcome.FAILED }
                fingerBusy = false
                finger.isEnabled = true
                note.text = when (out) {
                    BioOutcome.OK -> getString(R.string.stepup_ok)
                    BioOutcome.CANCELLED -> ""
                    BioOutcome.LIMITED -> getString(R.string.stepup_limited)
                    BioOutcome.SIGN_IN -> getString(R.string.stepup_signin)
                    BioOutcome.INVALID -> getString(R.string.stepup_finger_changed)
                    else -> getString(R.string.stepup_finger_failed)
                }
                if (out == BioOutcome.OK) { StepUpNotice.clear(this@StepUpActivity); finish() } else if (out == BioOutcome.INVALID) finger.visibility = android.view.View.GONE
            }
        }
        finger.setOnClickListener { useFingerprint() }
        if (keys.hasKey() && savedInstanceState == null) useFingerprint()
        go.setOnClickListener {
            val digits = code.text.toString().filter { it.isDigit() }
            if (digits.length != 6) { note.text = getString(R.string.stepup_six); return@setOnClickListener }
            go.isEnabled = false
            lifecycleScope.launch {
                val r = try { api.stepup(digits) } catch (e: java.io.IOException) { StepUpResult.FAILED }
                code.text.clear() // a code is never kept
                note.text = getString(when (r) {
                    StepUpResult.OK -> R.string.stepup_ok
                    StepUpResult.BAD_CODE -> R.string.stepup_bad
                    StepUpResult.LIMITED -> R.string.stepup_limited
                    StepUpResult.SIGN_IN_FIRST -> R.string.stepup_signin
                    StepUpResult.FAILED -> R.string.stepup_failed
                })
                if (r == StepUpResult.OK) { StepUpNotice.clear(this@StepUpActivity); finish() } else go.isEnabled = true
            }
        }
    }
}
