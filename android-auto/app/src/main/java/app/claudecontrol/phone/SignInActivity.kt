package app.claudecontrol.phone

import android.content.Intent
import android.os.Build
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
import kotlinx.coroutines.Job
import kotlinx.coroutines.launch
import app.claudecontrol.Prefs
import app.claudecontrol.R
import app.claudecontrol.auth.AuthApi
import app.claudecontrol.auth.DeviceAuth
import app.claudecontrol.auth.Enrol
import app.claudecontrol.auth.SignInFlow
import app.claudecontrol.web.BoardOrigin

/**
 * "Sign in this phone". Asks the board for approval (POST /api/auth/enrol), shows the short code, and polls until a
 * signed-in device or the server approves it; then collects the token once (POST /api/auth/claim) into the Keystore-backed store.
 * The very first device on a board has no one to approve it and needs the server's one-time code: that is the board's own
 * /signin page, so this screen sends the person there (RESULT_WEB) and BoardActivity keeps the token the page's cookie holds.
 */
class SignInActivity : ComponentActivity() {
    private var job: Job? = null

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val prefs = Prefs(this)
        val api = AuthApi({ prefs.boardUrl })
        val pad = Ui.dp(this, 20)
        val col = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL; setPadding(pad, pad * 2, pad, pad) }
        col.addView(Ui.text(this, getString(R.string.signin_title), R.style.CcText_Display))
        val info = Ui.body(this, getString(R.string.signin_help), 15f, muted = true).apply { setPadding(0, pad / 2, 0, pad / 2) }
        col.addView(info)
        val name = EditText(this).apply {
            setText(Build.MODEL ?: "Android phone")
            inputType = InputType.TYPE_CLASS_TEXT
            setSingleLine()
            hint = getString(R.string.signin_name)
        }
        col.addView(name, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT))
        val go = Button(this).apply { text = getString(R.string.signin_ask) }
        Ui.style(go, true)
        col.addView(go, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT).apply { topMargin = pad / 2 })
        val code = TextView(this).apply { textSize = 34f; setTextIsSelectable(true); setPadding(0, pad, 0, 0); letterSpacing = 0.15f }
        val note = TextView(this).apply { textSize = 14f; setPadding(0, pad / 2, 0, 0); setTextIsSelectable(true) }
        col.addView(code)
        col.addView(note)
        val web = Button(this).apply { text = getString(R.string.signin_web); visibility = android.view.View.GONE }
        Ui.quiet(web)
        web.setOnClickListener { setResult(RESULT_WEB); finish() }
        col.addView(web)
        val skip = Button(this).apply { text = getString(R.string.signin_close) }
        Ui.quiet(skip)
        skip.setOnClickListener { finish() }
        col.addView(skip)
        code.accessibilityLiveRegion = android.view.View.ACCESSIBILITY_LIVE_REGION_POLITE
        note.accessibilityLiveRegion = android.view.View.ACCESSIBILITY_LIVE_REGION_POLITE
        // edge to edge at targetSdk 36: the title clears the status bar and cutout, the buttons clear the keyboard and nav bar, and it scrolls
        val scroll = android.widget.ScrollView(this).apply { addView(col); clipToPadding = false; isFillViewport = true }
        Ui.fitSystemBars(scroll)
        setContentView(scroll)

        lifecycleScope.launch {
            try {
                val st = api.status()
                when {
                    !st.on -> note.text = getString(R.string.signin_off)
                    DeviceAuth.signedIn() -> note.text = getString(R.string.signin_already, DeviceAuth.store()?.name() ?: "")
                    st.bootstrapNeeded -> { info.text = getString(R.string.signin_first); go.visibility = android.view.View.GONE; name.visibility = android.view.View.GONE; web.visibility = android.view.View.VISIBLE }
                }
            } catch (e: java.io.IOException) {
                note.text = e.message
            }
        }
        go.setOnClickListener {
            go.isEnabled = false
            note.text = ""
            job?.cancel()
            job = lifecycleScope.launch {
                try {
                    when (val e = api.enrol(name.text.toString().trim().ifBlank { "Android phone" })) {
                        is Enrol.Pending -> {
                            code.text = e.code
                            note.text = getString(R.string.signin_waiting)
                            when (val r = SignInFlow.waitAndClaim(api, e.id)) {
                                is SignInFlow.Outcome.Signed -> {
                                    val host = BoardOrigin.of(prefs.boardUrl)?.host ?: ""
                                    DeviceAuth.save(r.token, host, name.text.toString().trim())
                                    setResult(RESULT_OK); finish()
                                }
                                SignInFlow.Outcome.Expired -> { code.text = ""; note.text = getString(R.string.signin_expired) }
                                SignInFlow.Outcome.TimedOut -> { code.text = ""; note.text = getString(R.string.signin_expired) }
                                is SignInFlow.Outcome.Failed -> { code.text = ""; note.text = r.why }
                            }
                        }
                        Enrol.NeedsBootstrap -> { info.text = getString(R.string.signin_first); web.visibility = android.view.View.VISIBLE }
                        is Enrol.Failed -> note.text = e.why
                    }
                } catch (e: java.io.IOException) {
                    note.text = e.message
                }
                go.isEnabled = true
            }
        }
    }

    companion object {
        /** Result code: load the board's /signin page in the WebView (the first device). */
        const val RESULT_WEB = RESULT_FIRST_USER
    }
}
