package app.claudecontrol.phone

import android.app.Activity
import android.content.Intent
import android.os.Bundle

/**
 * The launcher shortcut "Wake the Server". It draws nothing: it passes the tap on to the main screen and ends. Not exported:
 * Android starts a shortcut as the app that published it, so the launcher can open this and no other app can.
 */
class WakeActivity : Activity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        // only a fresh tap wakes: Android rebuilding this, or Recents opening it again, just opens the app
        val tapped = savedInstanceState == null && (intent?.flags ?: 0) and Intent.FLAG_ACTIVITY_LAUNCHED_FROM_HISTORY == 0
        startActivity((if (tapped) BoardActivity.wakeIntent(this) else Intent(this, BoardActivity::class.java)).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
        finish()
    }
}
