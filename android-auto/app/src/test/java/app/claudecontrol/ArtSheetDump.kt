package app.claudecontrol

import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Paint
import androidx.core.content.ContextCompat
import androidx.test.core.app.ApplicationProvider
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode
import app.claudecontrol.api.SessionState
import app.claudecontrol.art.BotArt
import app.claudecontrol.car.CarArt
import java.io.File

/**
 * Writes the app's own pictures to build/art-sheets/ as PNG sheets to look at: every state of the bot at the car's
 * three sizes, every step of each moving loop side by side, the microphone, the group tiles and the tab icons.
 * Not an assertion test (CarArtTest and MotionTest assert): it only fails if a picture cannot be drawn. The sheets
 * in docs/reviews/android-auto/overhaul/ are copies of these.
 */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34])
@GraphicsMode(GraphicsMode.Mode.NATIVE)
class ArtSheetDump {
    private val out = File("build/art-sheets").also { it.mkdirs() }
    private val ground = 0xFF17191C.toInt() // a car screen's dark grey, so halos and edges show as they will there

    private fun save(name: String, b: Bitmap) = File(out, "$name.png").outputStream().use { b.compress(Bitmap.CompressFormat.PNG, 100, it) }

    private fun sheet(name: String, cell: Int, rows: List<List<Bitmap>>) {
        val pad = 16
        val w = rows.maxOf { it.size } * (cell + pad) + pad
        val h = rows.size * (cell + pad) + pad
        val bmp = Bitmap.createBitmap(w, h, Bitmap.Config.ARGB_8888)
        val c = Canvas(bmp)
        c.drawColor(ground)
        val p = Paint(Paint.FILTER_BITMAP_FLAG)
        rows.forEachIndexed { y, row ->
            row.forEachIndexed { x, b ->
                val dst = android.graphics.Rect(pad + x * (cell + pad), pad + y * (cell + pad), pad + x * (cell + pad) + cell, pad + y * (cell + pad) + cell)
                c.drawBitmap(b, null, dst, p)
            }
        }
        save(name, bmp)
    }

    @Test fun states() {
        val sizes = listOf(CarArt.HERO, CarArt.GRID, CarArt.ROW)
        // one row per size, drawn at its true pixel size in a hero-sized cell would blur: so one sheet per size
        for (px in sizes) sheet("states-$px", px, listOf(listOf(
            CarArt.avatar(SessionState.NEEDS_INPUT, null, px), CarArt.avatar(SessionState.WORKING, 0.6f, px), CarArt.avatar(SessionState.WORKING, null, px, 1),
            CarArt.avatar(SessionState.IDLE, null, px), CarArt.allClear(px), CarArt.offline(px), CarArt.listening(px), CarArt.group(px), CarArt.group(px, plus = true),
        )))
    }

    @Test fun loops() {
        val f = 0 until CarArt.FRAMES
        sheet("loops", CarArt.GRID, listOf(
            f.map { CarArt.avatar(SessionState.WORKING, null, CarArt.GRID, it) },
            f.map { CarArt.avatar(SessionState.WORKING, 0.6f, CarArt.GRID, it) },
            f.map { CarArt.avatar(SessionState.NEEDS_INPUT, null, CarArt.GRID, it) },
            f.map { CarArt.allClear(CarArt.GRID, it) },
            f.map { CarArt.listening(CarArt.GRID, it) },
        ))
        // each step on its own too, so a loop can be flipped through
        for (i in f) {
            save("frame-working-$i", CarArt.avatar(SessionState.WORKING, null, CarArt.HERO, i))
            save("frame-needs-$i", CarArt.avatar(SessionState.NEEDS_INPUT, null, CarArt.HERO, i))
        }
    }

    @Test fun phoneSizes() {
        // the same drawing as small as the phone uses it (the chip's 22 dp at 3x, a header's 64 dp)
        fun at(px: Int, m: BotArt.Mood, t: Float = 0.3f) = Bitmap.createBitmap(px, px, Bitmap.Config.ARGB_8888).also { BotArt.draw(Canvas(it), px.toFloat(), m, null, t) }
        sheet("phone-sizes", 192, listOf(listOf(66, 96, 192).flatMap { px -> listOf(at(px, BotArt.Mood.WORKING), at(px, BotArt.Mood.NEEDS), at(px, BotArt.Mood.OFFLINE)) }))
    }

    @Test fun tabIcons() {
        val ctx = ApplicationProvider.getApplicationContext<android.content.Context>()
        val ids = listOf(R.drawable.ic_tab_needs, R.drawable.ic_tab_working, R.drawable.ic_tab_all, R.drawable.ic_tab_ask,
            R.drawable.ic_alert, R.drawable.ic_ring, R.drawable.ic_list, R.drawable.ic_mic, R.drawable.ic_back, R.drawable.ic_settings)
        sheet("tab-icons", 96, listOf(ids.map { id ->
            Bitmap.createBitmap(96, 96, Bitmap.Config.ARGB_8888).also { b ->
                ContextCompat.getDrawable(ctx, id)!!.apply { setBounds(8, 8, 88, 88) }.draw(Canvas(b))
            }
        }))
    }
}
