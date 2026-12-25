package app.claudecontrol.art

import android.graphics.Color

/**
 * The app's colour tokens for everything it draws itself: the car's bitmaps and the phone's bot.
 * One night-blue ground and one coral accent (the board's and the launcher icon's), and a three-step tone
 * (light, base, deep) per state so a shape can have a lit side and a shaded side instead of one flat fill.
 * The phone's XML tokens (res/values/colors.xml, cc_*) carry the same values for views.
 */
object Palette {
    /** A colour in three steps: [light] for the lit side and glints, [base], [deep] for shade and rims. */
    data class Tone(val light: Int, val base: Int, val deep: Int)

    // the ground: the launcher icon's night blue, from the lit corner to the far edge
    const val NIGHT0 = 0xFF070A12.toInt()
    const val NIGHT1 = 0xFF0D1120.toInt()
    const val NIGHT2 = 0xFF1B2034.toInt()
    const val TRACK = 0xFF2B3349.toInt()
    const val INK = 0xFF0A0D16.toInt()
    const val SNOW = 0xFFF4F7FF.toInt()

    // the accent: Claude Control's coral
    val CORAL = Tone(0xFFF6B48F.toInt(), 0xFFEC8A63.toInt(), 0xFFC4552B.toInt())
    /** The car theme's primary (res cc_car_primary): the one coral that reads 4.5:1 under white and under black text. */
    val CAR_PRIMARY = 0xFFC2542B.toInt()

    // states. The base values are the car host's own red and green (CarColor.RED / GREEN on a dark screen), so
    // the picture and the coloured words beside it agree.
    val NEEDS = Tone(0xFFFFC3BB.toInt(), 0xFFF28B82.toInt(), 0xFFC9564C.toInt())
    val WORKING = Tone(0xFFC4F2D1.toInt(), 0xFF81C995.toInt(), 0xFF3E9A63.toInt())
    val IDLE = Tone(0xFFAEB6CB.toInt(), 0xFF7C859C.toInt(), 0xFF4B5369.toInt())
    val AMBER = Tone(0xFFFFE9A6.toInt(), 0xFFFDD663.toInt(), 0xFFC79A1E.toInt())

    /** [a] towards [b] by [f] (0..1), channel by channel, alpha included. */
    fun mix(a: Int, b: Int, f: Float): Int {
        val t = f.coerceIn(0f, 1f)
        fun ch(shift: Int): Int {
            val x = (a ushr shift) and 0xFF
            val y = (b ushr shift) and 0xFF
            return (x + (y - x) * t + 0.5f).toInt().coerceIn(0, 255)
        }
        return Color.argb(ch(24), ch(16), ch(8), ch(0))
    }

    /** [c] with its alpha set to [a] (0..1). */
    fun alpha(c: Int, a: Float): Int = (c and 0x00FFFFFF) or ((a.coerceIn(0f, 1f) * 255f + 0.5f).toInt() shl 24)

    /** WCAG contrast ratio of two opaque colours (1..21): the car guidance asks 4.5 for anything read at a glance. */
    fun contrast(a: Int, b: Int): Double {
        fun lum(c: Int): Double {
            fun lin(v: Int): Double { val x = v / 255.0; return if (x <= 0.03928) x / 12.92 else Math.pow((x + 0.055) / 1.055, 2.4) }
            return 0.2126 * lin(Color.red(c)) + 0.7152 * lin(Color.green(c)) + 0.0722 * lin(Color.blue(c))
        }
        val x = lum(a); val y = lum(b)
        return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05)
    }
}
