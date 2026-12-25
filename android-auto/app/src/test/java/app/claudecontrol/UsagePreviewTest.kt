package app.claudecontrol

import android.app.Notification
import android.content.Context
import android.graphics.Bitmap
import android.graphics.Canvas
import android.os.Looper
import android.view.View
import android.view.ViewGroup
import android.widget.FrameLayout
import android.widget.RemoteViews
import androidx.test.core.app.ApplicationProvider
import kotlinx.coroutines.runBlocking
import org.junit.Assume.assumeTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Robolectric
import org.robolectric.RobolectricTestRunner
import org.robolectric.Shadows.shadowOf
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode
import app.claudecontrol.api.BoardError
import app.claudecontrol.phone.SettingsActivity
import app.claudecontrol.usage.UsageFetch
import app.claudecontrol.usage.UsageNotifier
import app.claudecontrol.usage.UsageView
import app.claudecontrol.usage.UsageWidgets
import java.io.File

/**
 * Pictures of the widgets, the notification and the phone screen (the top, and the whole scroll), drawn by Robolectric's native graphics (not a phone: fonts and the
 * launcher's frame differ). Only when CCCC_PREVIEW_DIR is set:
 *   CCCC_PREVIEW_DIR=/some/dir ./gradlew testDebugUnitTest --tests '*UsagePreviewTest*'
 */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34])
@GraphicsMode(GraphicsMode.Mode.NATIVE)
class UsagePreviewTest {
    private val dir = System.getenv("CCCC_PREVIEW_DIR")?.takeIf { it.isNotBlank() }?.let(::File)
    private val t0 = 1794945600_000L

    private fun shoot(theme: String) {
        assumeTrue("set CCCC_PREVIEW_DIR to draw previews", dir != null)
        RuntimeEnvironment.setQualifiers("$theme-xxhdpi")
        val ctx = ApplicationProvider.getApplicationContext<Context>()
        ctx.getSharedPreferences("claude-control", Context.MODE_PRIVATE).edit().clear().commit()
        val prefs = Prefs(ctx)
        prefs.boardUrl = "https://box.example.ts.net/"
        val fake = FakeApi()
        val wall = if (theme == "night") 0xFF1B2333.toInt() else 0xFFC9D6E8.toInt()
        val d = ctx.resources.displayMetrics.density
        fun dp(v: Int) = (v * d).toInt()
        fun save(name: String, rv: RemoteViews, wDp: Int, hDp: Int) {
            val v: View = rv.apply(ctx, FrameLayout(ctx))
            val pad = dp(12)
            val w = dp(wDp); val h = dp(hDp)
            v.measure(View.MeasureSpec.makeMeasureSpec(w, View.MeasureSpec.EXACTLY), View.MeasureSpec.makeMeasureSpec(h, View.MeasureSpec.EXACTLY))
            v.layout(0, 0, w, h)
            val bmp = Bitmap.createBitmap(w + 2 * pad, h + 2 * pad, Bitmap.Config.ARGB_8888)
            val c = Canvas(bmp)
            c.drawColor(wall)
            c.translate(pad.toFloat(), pad.toFloat())
            v.draw(c)
            dir!!.mkdirs()
            File(dir, "$name-$theme.png").outputStream().use { bmp.compress(Bitmap.CompressFormat.PNG, 100, it) }
        }
        runBlocking { UsageFetch.run(prefs, fake, t0) }
        var v = UsageView.load(prefs, t0)
        save("widget-small", UsageWidgets.small(ctx, prefs, v), 160, 64)
        save("widget-medium", UsageWidgets.medium(ctx, prefs, v), 320, 150)
        val n = UsageNotifier.build(ctx, prefs, v)
        save("notification", Notification.Builder.recoverBuilder(ctx, n).createContentView(), 360, 76)
        save("notification-expanded", Notification.Builder.recoverBuilder(ctx, n).createBigContentView(), 360, 290)
        // a hot reading, then the board unreachable: last-known numbers greyed
        fake.usageBody = fake.usageBody.replace("\"pct\": 59.0", "\"pct\": 92.0").replace("\"pct\": 43.0", "\"pct\": 74.0")
        runBlocking { UsageFetch.run(prefs, fake, t0) }
        v = UsageView.load(prefs, t0)
        save("widget-small-hot", UsageWidgets.small(ctx, prefs, v), 160, 64)
        save("widget-medium-hot", UsageWidgets.medium(ctx, prefs, v), 320, 150)
        fake.usageError = BoardError.Unreachable()
        runBlocking { UsageFetch.run(prefs, fake, t0 + 60_000L) }
        v = UsageView.load(prefs, t0 + 60_000L)
        save("widget-small-unreachable", UsageWidgets.small(ctx, prefs, v), 160, 64)
        save("widget-medium-unreachable", UsageWidgets.medium(ctx, prefs, v), 320, 150)
    }

    /** The app's own phone screen, whole (the scroll unrolled), and the first screenful as a phone shows it. */
    private fun phone(theme: String) {
        assumeTrue("set CCCC_PREVIEW_DIR to draw previews", dir != null)
        RuntimeEnvironment.setQualifiers("w411dp-h891dp-$theme-xxhdpi")
        val ctx = ApplicationProvider.getApplicationContext<Context>()
        ctx.getSharedPreferences("claude-control", Context.MODE_PRIVATE).edit().clear().commit()
        Prefs(ctx).boardUrl = "https://box.example.ts.net/"
        val fake = FakeApi()
        SettingsActivity.apiFor = { fake }
        SettingsActivity.releasesFor = { FakeReleases() } // never GitHub
        val a = Robolectric.buildActivity(SettingsActivity::class.java).setup().get()
        repeat(20) { shadowOf(Looper.getMainLooper()).idle(); Thread.sleep(50) }
        val root = a.window.decorView
        val w = root.width.takeIf { it > 0 } ?: (411 * ctx.resources.displayMetrics.density).toInt()
        val screen = (891 * ctx.resources.displayMetrics.density).toInt()
        // the content's full height: measure it unbounded
        val content = a.findViewById<ViewGroup>(android.R.id.content).getChildAt(0)
        val inner = (content as? ViewGroup)?.getChildAt(0) ?: content
        inner.measure(View.MeasureSpec.makeMeasureSpec(w, View.MeasureSpec.EXACTLY), View.MeasureSpec.makeMeasureSpec(0, View.MeasureSpec.UNSPECIFIED))
        val full = inner.measuredHeight
        inner.layout(0, 0, w, full)
        val bg = if (theme == "night") 0xFF121212.toInt() else 0xFFFFFFFF.toInt()
        dir!!.mkdirs()
        fun out(name: String, h: Int) {
            val bmp = Bitmap.createBitmap(w, h, Bitmap.Config.ARGB_8888)
            val c = Canvas(bmp)
            c.drawColor(bg)
            inner.draw(c)
            File(dir, "$name-$theme.png").outputStream().use { bmp.compress(Bitmap.CompressFormat.PNG, 100, it) }
        }
        out("phone-screen-full", full)
        out("phone-screen-top", minOf(full, screen))
    }

    @Test fun phoneLight() = phone("notnight")
    @Test fun phoneDark() = phone("night")
    @Test fun light() = shoot("notnight")
    @Test fun dark() = shoot("night")
}
