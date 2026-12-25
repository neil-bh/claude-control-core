package app.claudecontrol

import android.content.Context
import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Color
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import android.widget.FrameLayout
import android.widget.ImageView
import android.widget.TextView
import androidx.test.core.app.ApplicationProvider
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Assume.assumeTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode
import java.io.File

/**
 * 1.9.1: the widget picker showed blank widgets because previewLayout inflates the bare layout (no runtime data) and the
 * layout had no text and no ring arc. These guard that the bare layouts carry a sample, that the providers point at
 * real preview resources, and that no text is the colour of the widget's own background.
 *
 * Regenerate the previewImage PNGs (the fallback below Android 12) with:
 *   CCCC_WIDGET_PREVIEW_OUT=$PWD/app/src/main/res ./gradlew testDebugUnitTest --tests '*WidgetPickerTest.regenerate*'
 */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34])
@GraphicsMode(GraphicsMode.Mode.NATIVE)
class WidgetPickerTest {
    private val ctx: Context get() = ApplicationProvider.getApplicationContext()
    private val textIds = listOf(R.id.pct_fh, R.id.pct_sd, R.id.wk, R.id.status, R.id.name_fh, R.id.name_sd, R.id.reset_fh,
        R.id.reset_sd, R.id.pace_fh, R.id.pace_sd, R.id.waiting, R.id.busiest)

    private fun inflate(layout: Int, wDp: Int, hDp: Int): View {
        val d = ctx.resources.displayMetrics.density
        val v = LayoutInflater.from(ctx).inflate(layout, FrameLayout(ctx), false)
        val w = (wDp * d).toInt(); val h = (hDp * d).toInt()
        v.measure(View.MeasureSpec.makeMeasureSpec(w, View.MeasureSpec.EXACTLY), View.MeasureSpec.makeMeasureSpec(h, View.MeasureSpec.EXACTLY))
        v.layout(0, 0, w, h)
        return v
    }

    private fun texts(v: View): List<TextView> = textIds.mapNotNull { v.findViewById<TextView>(it) }

    private fun checkLayout(layout: Int, wDp: Int, hDp: Int, theme: String) {
        RuntimeEnvironment.setQualifiers("$theme-xxhdpi")
        val v = inflate(layout, wDp, hDp)
        val ts = texts(v)
        assertTrue(ts.isNotEmpty())
        val bg = ctx.getColor(R.color.usage_bg) or 0xFF000000.toInt()
        for (t in ts) {
            assertTrue("${ctx.resources.getResourceEntryName(t.id)} has no sample text", t.text.isNotBlank())
            assertNotEquals("${ctx.resources.getResourceEntryName(t.id)} is background-coloured ($theme)", bg, t.currentTextColor or 0xFF000000.toInt())
        }
        // every ring has an arc to draw
        for (id in listOf(R.id.arc_fh, R.id.arc_sd)) v.findViewById<ImageView>(id)?.let { assertNotNull(it.drawable) }
        // and something is actually painted, not only the background
        val bmp = Bitmap.createBitmap(v.width, v.height, Bitmap.Config.ARGB_8888)
        v.draw(Canvas(bmp))
        val bg0 = bmp.getPixel(v.width / 2, 2)
        var different = 0
        for (x in 0 until v.width step 4) for (y in 0 until v.height step 4) if (bmp.getPixel(x, y) != bg0) different++
        assertTrue("the preview paints only its background", different > 50)
    }

    @Test fun smallPreviewHasSample() { for (t in listOf("notnight", "night")) checkLayout(R.layout.widget_usage_small, 160, 64, t) }
    @Test fun mediumPreviewHasSample() { for (t in listOf("notnight", "night")) checkLayout(R.layout.widget_usage_medium, 320, 150, t) }

    @Test fun loadingLayoutShowsWords() {
        val v = inflate(R.layout.widget_usage_loading, 160, 64)
        val all = (v as ViewGroup).let { g -> (0 until g.childCount).map { (g.getChildAt(it) as TextView).text.toString() } }
        assertTrue(all.all { it.isNotBlank() })
    }

    @Test fun providersPointAtRealPreviews() {
        for (name in listOf("small", "medium")) {
            val id = ctx.resources.getIdentifier("widget_usage_$name", "xml", ctx.packageName)
            val p = ctx.resources.getXml(id)
            while (p.next() != org.xmlpull.v1.XmlPullParser.END_DOCUMENT) if (p.eventType == org.xmlpull.v1.XmlPullParser.START_TAG) break
            fun attr(n: String) = p.getAttributeResourceValue("http://schemas.android.com/apk/res/android", n, 0)
            assertEquals(R.layout.widget_usage_loading, attr("initialLayout"))
            assertEquals(ctx.resources.getIdentifier("widget_usage_$name", "layout", ctx.packageName), attr("previewLayout"))
            val img = attr("previewImage")
            assertNotEquals("previewImage missing", 0, img)
            assertNotNull(ctx.getDrawable(img))
        }
    }

    @Test fun regenerate() {
        val out = System.getenv("CCCC_WIDGET_PREVIEW_OUT")?.takeIf { it.isNotBlank() }
        assumeTrue("set CCCC_WIDGET_PREVIEW_OUT to the res/ folder", out != null)
        for ((theme, folder) in listOf("notnight" to "drawable-nodpi", "night" to "drawable-night-nodpi")) {
            RuntimeEnvironment.setQualifiers("$theme-xxhdpi")
            for ((name, layout, w, h) in listOf(Quad("small", R.layout.widget_usage_small, 160, 64), Quad("medium", R.layout.widget_usage_medium, 320, 150))) {
                val v = inflate(layout, w, h)
                val bmp = Bitmap.createBitmap(v.width, v.height, Bitmap.Config.ARGB_8888)
                bmp.eraseColor(Color.TRANSPARENT)
                v.draw(Canvas(bmp))
                File(out, folder).mkdirs()
                File(out, "$folder/widget_preview_$name.png").outputStream().use { bmp.compress(Bitmap.CompressFormat.PNG, 100, it) }
            }
        }
    }

    private data class Quad(val name: String, val layout: Int, val w: Int, val h: Int)
}
