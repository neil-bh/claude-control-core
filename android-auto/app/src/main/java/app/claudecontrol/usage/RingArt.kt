package app.claudecontrol.usage

import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.graphics.RectF
import android.graphics.Typeface
import androidx.core.graphics.createBitmap

/** The board's usage ring, drawn: a faint track, an arc for the %, optionally the number in the middle. */
object RingArt {
    /**
     * The arc is white by default: the widgets tint it day or night with the board's colours, and the status bar
     * uses only the alpha anyway. [text] goes in the middle, white, when given.
     */
    fun ring(size: Int, pct: Double?, arcColour: Int = Color.WHITE, track: Boolean = true, text: String? = null, stroke: Float = size / 8f, round: Boolean = false): Bitmap {
        val bmp = createBitmap(size, size)
        val c = Canvas(bmp)
        val half = stroke / 2f + 0.5f
        val r = RectF(half, half, size - half, size - half)
        val p = Paint(Paint.ANTI_ALIAS_FLAG).apply { style = Paint.Style.STROKE; strokeWidth = stroke; strokeCap = if (round) Paint.Cap.ROUND else Paint.Cap.BUTT }
        if (track) {
            p.color = Color.WHITE
            p.alpha = 90
            c.drawOval(r, p)
        }
        if (pct != null) {
            p.color = arcColour
            p.alpha = 255
            c.drawArc(r, -90f, (360f * (pct / 100.0).coerceIn(0.0, 1.0).toFloat()).coerceAtLeast(4f), false, p)
        }
        if (text != null) {
            val t = Paint(Paint.ANTI_ALIAS_FLAG).apply {
                color = Color.WHITE
                typeface = Typeface.DEFAULT_BOLD
                textAlign = Paint.Align.CENTER
                textSize = size * if (text.length >= 3) 0.34f else if (text.length == 2) 0.44f else 0.52f
            }
            val y = size / 2f - (t.descent() + t.ascent()) / 2f
            c.drawText(text, size / 2f, y, t)
        }
        return bmp
    }

    /** The status-bar icon: the 5-hour ring with its number, like the Windows tray's. */
    fun statusIcon(size: Int, pct: Double?): Bitmap =
        ring(size, pct, text = when { pct == null -> "?"; pct >= 100 -> "!"; else -> Math.round(pct).toString() }, stroke = size / 9f)
}
