package app.claudecontrol.car

import android.Manifest
import android.content.pm.PackageManager
import androidx.car.app.CarContext
import androidx.car.app.CarToast
import androidx.car.app.constraints.ConstraintManager
import androidx.car.app.model.CarColor
import androidx.car.app.model.CarIcon
import androidx.core.content.ContextCompat
import androidx.core.graphics.drawable.IconCompat
import app.claudecontrol.Prefs
import app.claudecontrol.api.BoardApi
import app.claudecontrol.api.SessionState
import app.claudecontrol.audio.ReplyReader
import app.claudecontrol.audio.VoiceRecorder

/** What the car screens need, built once per car session (fakes in tests). */
class CarDeps(
    val api: BoardApi,
    val prefs: Prefs,
    val store: SessionStore,
    val reader: ReplyReader,
    /** null when this car's host is older than car app API level 5 (no car microphone). */
    val recorder: () -> VoiceRecorder?,
    val hasMicPermission: () -> Boolean,
    /** "Ask Claude Control" (the board's overview assistant); NotThere until the board has it. */
    val ask: AskClient = AskClient.Unavailable,
)

/** May the car's pictures move? The app's switch (Settings › Voice and car) and the phone's own "remove animations". */
internal fun CarDeps.motionOn(c: CarContext): Boolean = prefs.carMotion && CarMotion.systemAllows(c)

internal fun CarContext.hasMic(): Boolean =
    ContextCompat.checkSelfPermission(this, Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED

internal fun CarContext.toast(text: String) {
    CarToast.makeText(this, clip(text, 30), CarToast.LENGTH_LONG).show()
}

/** How many rows a list may show here, as the host says (fewer while driving on some cars); 6 if it will not say. */
internal fun CarContext.listLimit(): Int = try {
    getCarService(ConstraintManager::class.java).getContentLimit(ConstraintManager.CONTENT_LIMIT_TYPE_LIST)
} catch (e: Exception) {
    6
}.coerceIn(1, 100)

/** How many tiles a grid may show (the host's say; 6 if it will not say). */
internal fun CarContext.gridLimit(): Int = try {
    getCarService(ConstraintManager::class.java).getContentLimit(ConstraintManager.CONTENT_LIMIT_TYPE_GRID)
} catch (e: Exception) {
    6
}.coerceIn(1, 100)

internal fun CarContext.icon(res: Int, tint: CarColor? = null): CarIcon {
    val b = CarIcon.Builder(IconCompat.createWithResource(this, res))
    if (tint != null) b.setTint(tint)
    return b.build()
}

internal fun SessionState.colour(): CarColor = when (this) {
    SessionState.NEEDS_INPUT -> CarColor.RED
    SessionState.WORKING -> CarColor.GREEN
    else -> CarColor.DEFAULT
}

/** Shorten for a car screen: whole words, an ellipsis, no line breaks unless kept. */
internal fun clip(s: String, n: Int, keepLines: Boolean = false): String {
    val t = if (keepLines) s.replace(Regex("[ \t]+"), " ").replace(Regex("\n{3,}"), "\n\n").trim()
    else s.replace(Regex("\\s+"), " ").trim()
    if (t.length <= n) return t
    val cut = t.lastIndexOf(' ', n - 1).takeIf { it > n / 2 } ?: (n - 1)
    return t.substring(0, cut).trimEnd(',', ';', ':', ' ') + "…"
}
