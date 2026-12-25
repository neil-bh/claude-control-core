package app.claudecontrol.art

import android.graphics.Canvas
import android.graphics.DashPathEffect
import android.graphics.LinearGradient
import android.graphics.Matrix
import android.graphics.Paint
import android.graphics.Path
import android.graphics.RadialGradient
import android.graphics.RectF
import android.graphics.Shader
import android.graphics.SweepGradient
import kotlin.math.cos
import kotlin.math.sin

/**
 * The bot, drawn: one robot in a medallion, used by the car (as bitmaps, frame by frame: car/CarArt) and by
 * the phone (as a view that moves smoothly: phone/BotView). Everything is Canvas calls on a square of side `s`, with
 * no image files and no text, so it scales from a 20 dp chip to the car's 320 px hero.
 *
 * What a picture says, without words:
 *  - WORKING  green; eyes open and looking about, a blink once a loop, the antenna light ticking, and on the ring
 *             either progress (a lit arc from 12 o'clock with a glint running along it) or, when the session does
 *             not say how far it is, a comet going round.
 *  - NEEDS    red; wide eyes, an "o" mouth, a "!" bubble, and the ring breathing a soft halo.
 *  - IDLE     slate; asleep (closed eyes, "z z"), a hairline ring. It does not move.
 *  - CLEAR    green with happy eyes, a tick badge and two sparkles: nothing needs you.
 *  - OFFLINE  slate with crossed eyes, a dashed ring and an amber badge: the board cannot be reached.
 *
 * `t` is where in the loop the picture is, 0..1 (the loop closes: t = 1 is t = 0). Motion is slow and small on
 * purpose: nothing flashes, nothing jumps more than a few percent of the picture.
 *
 * The phone draws this on every animation frame, so a frame allocates nothing: paints, rectangles and paths are
 * kept here and reused, and the gradients for one size and mood are built once (a [Kit]) and only moved, turned or
 * faded afterwards (a paint's alpha fades its shader). That makes this one-thread code: the three entry points are
 * synchronized, and both users call them on the main thread anyway.
 */
object BotArt {
    enum class Mood { WORKING, NEEDS, IDLE, CLEAR, OFFLINE }

    private const val TAU = (Math.PI * 2).toFloat()

    fun tone(m: Mood): Palette.Tone = when (m) {
        Mood.WORKING, Mood.CLEAR -> Palette.WORKING
        Mood.NEEDS -> Palette.NEEDS
        Mood.IDLE, Mood.OFFLINE -> Palette.IDLE
    }

    /** 0 → 1 → 0 across one loop, eased: the breathing every slow motion here is built on. */
    fun breath(t: Float): Float = 0.5f - 0.5f * cos(TAU * t)

    private fun frac(x: Float): Float = x - Math.floor(x.toDouble()).toFloat()

    /** Does [mood] move at all? The car only redraws on a timer for pictures that do. */
    fun moves(mood: Mood): Boolean = mood == Mood.WORKING || mood == Mood.NEEDS || mood == Mood.CLEAR

    // ------------------------------------------------------------------------------------------- what is kept between frames
    private val p = Paint(Paint.ANTI_ALIAS_FLAG)   // the one paint: every use goes through fill() or stroke()
    private val box = RectF()                      // a rectangle used and forgotten within one call
    private val path = Path()                      // likewise
    private val turn = Matrix()

    private fun fill(colour: Int = Palette.SNOW): Paint = p.apply { reset(); isAntiAlias = true; style = Paint.Style.FILL; color = colour }
    private fun stroke(colour: Int, w: Float, round: Boolean = true): Paint = p.apply {
        reset(); isAntiAlias = true; style = Paint.Style.STROKE; color = colour; strokeWidth = w
        if (round) { strokeCap = Paint.Cap.ROUND; strokeJoin = Paint.Join.ROUND }
    }
    private fun rect(l: Float, t: Float, r: Float, b: Float): RectF = box.apply { set(l, t, r, b) }

    /** Everything about one size and mood that does not change from frame to frame. */
    private class Kit(val s: Float, val mood: Mood) {
        val tone = tone(mood)
        val mid = s / 2
        val ringW = s * 0.066f
        val ringR = mid - ringW / 2 - s * 0.04f
        val hw = s * 0.46f
        val hh = s * 0.35f
        val rest = mid + s * 0.012f                       // the head's centre when it is not bobbing
        val head = RectF(mid - hw / 2, rest - hh / 2, mid + hw / 2, rest + hh / 2)
        val top = rest + hh / 2 + s * 0.035f              // the shoulders' top
        val vw = hw * 0.80f
        val vh = hh * 0.50f
        val vy = rest - hh * 0.07f
        val visor = RectF(mid - vw / 2, vy - vh / 2, mid + vw / 2, vy + vh / 2)
        val er = s * 0.040f
        val eyeR = if (mood == Mood.NEEDS) er * 1.2f else er
        val ball = if (mood == Mood.NEEDS || mood == Mood.OFFLINE) Palette.AMBER else tone
        val ballR = s * 0.037f
        val ballY = head.top - s * 0.06f - ballR * 0.55f

        val clip = Path().apply { addCircle(mid, mid, ringR - ringW * 0.2f, Path.Direction.CW) }
        val halo: Shader = RadialGradient(mid, mid, mid, intArrayOf(0, 0, tone.base, 0),
            floatArrayOf(0f, (ringR - ringW) / mid, ringR / mid, 1f), Shader.TileMode.CLAMP)
        val disc: Shader = RadialGradient(mid - ringR * 0.3f, mid - ringR * 0.45f, ringR * 1.7f,
            intArrayOf(Palette.mix(Palette.NIGHT2, tone.base, 0.24f), Palette.NIGHT1, Palette.NIGHT0), floatArrayOf(0f, 0.6f, 1f), Shader.TileMode.CLAMP)
        val shoulders: Shader = LinearGradient(0f, top, 0f, top + s * 0.2f, tone.deep, Palette.mix(tone.deep, Palette.NIGHT0, 0.6f), Shader.TileMode.CLAMP)
        val headFill: Shader = LinearGradient(0f, head.top, 0f, head.bottom, tone.light, tone.base, Shader.TileMode.CLAMP)
        val visorFill: Shader = LinearGradient(0f, visor.top, 0f, visor.bottom, Palette.mix(Palette.NIGHT2, tone.deep, 0.18f), Palette.NIGHT0, Shader.TileMode.CLAMP)
        // glows are built round (0,0) at full strength: the canvas is moved to where they go, the paint's alpha dims them
        val ballGlow: Shader = RadialGradient(0f, 0f, ballR * 2.8f, ball.light, Palette.alpha(ball.light, 0f), Shader.TileMode.CLAMP)
        val eyeGlow: Shader = RadialGradient(0f, 0f, eyeR * 2.2f, Palette.alpha(tone.light, 0.45f), Palette.alpha(tone.light, 0f), Shader.TileMode.CLAMP)
        val dash = DashPathEffect(floatArrayOf(s * 0.055f, s * 0.045f), 0f)

        // the ring's lit arcs: a sweep gradient that starts at 3 o'clock, turned each frame to where the arc starts
        val comet: Shader by lazy { arcShader(130f) { f -> Palette.mix(Palette.alpha(tone.base, 0f), tone.light, f) } }
        private var doneSweep = -1f
        private var doneShader: Shader? = null
        fun done(sweep: Float): Shader {
            if (sweep != doneSweep || doneShader == null) { doneSweep = sweep; doneShader = arcShader(sweep) { f -> Palette.mix(tone.deep, tone.light, f * f) } }
            return doneShader!!
        }
        private fun arcShader(sweep: Float, colour: (Float) -> Int): Shader {
            val n = 8 // eight stops are plenty for a smooth run
            val f = sweep / 360f
            return SweepGradient(mid, mid, IntArray(n + 1) { colour(it / n.toFloat()) }, FloatArray(n + 1) { f * it / n })
        }
    }

    private val kits = HashMap<Long, Kit>()
    private fun kit(s: Float, mood: Mood): Kit {
        val key = (java.lang.Float.floatToIntBits(s).toLong() shl 8) or mood.ordinal.toLong()
        kits[key]?.let { return it }
        if (kits.size >= 24) kits.clear() // a handful of sizes are ever in use; this only stops it growing without end
        return Kit(s, mood).also { kits[key] = it }
    }

    // ------------------------------------------------------------------------------------------------ the medallion
    /**
     * The whole picture on [c], in the square (0,0)-([s],[s]). [progress] 0..1 (WORKING only; null = unknown).
     * [bubble] false leaves out the "!" bubble where the host draws its own badge in that corner (the car's grid).
     */
    @Synchronized
    fun draw(c: Canvas, s: Float, mood: Mood, progress: Float? = null, t: Float = 0f, bubble: Boolean = true) {
        val k = kit(s, mood)
        val tone = k.tone
        val mid = k.mid
        val b = breath(t)

        // a soft halo outside the ring: breathing when it needs you, a steady faint glow while it works
        val halo = when (mood) { Mood.NEEDS -> 0.28f + 0.50f * b; Mood.WORKING -> 0.20f; Mood.CLEAR -> 0.26f; else -> 0f }
        if (halo > 0f) {
            fill().apply { shader = k.halo; alpha = (halo * 255).toInt() }
            c.drawCircle(mid, mid, mid, p)
        }
        // the disc: night blue, lit from the upper left, with a little of the state's colour in the light
        fill().shader = k.disc
        c.drawCircle(mid, mid, k.ringR, p)

        if (s >= 256f && mood == Mood.WORKING) sparks(c, s, tone, t)

        // the bot, cut to the disc (the ring is drawn over the cut, so its edge is never seen)
        c.save()
        c.clipPath(k.clip)
        bot(c, k, t)
        c.restore()

        ring(c, k, progress, t)

        val bx = mid + s * 0.275f
        val br = s * 0.105f
        when (mood) {
            Mood.NEEDS -> if (bubble) {
                val y = mid - s * 0.275f - s * 0.012f * b
                badge(c, s, bx, y, br, Palette.SNOW)
                stroke(tone.deep, br * 0.26f)
                c.drawLine(bx, y - br * 0.48f, bx, y + br * 0.08f, p)
                c.drawCircle(bx, y + br * 0.50f, br * 0.15f, fill(tone.deep))
            }
            Mood.IDLE -> zzz(c, s, tone, t)
            Mood.CLEAR -> {
                val y = mid + s * 0.275f
                badge(c, s, bx, y, br, Palette.SNOW)
                path.rewind(); path.moveTo(bx - br * 0.45f, y + br * 0.02f); path.lineTo(bx - br * 0.12f, y + br * 0.36f); path.lineTo(bx + br * 0.48f, y - br * 0.32f)
                c.drawPath(path, stroke(tone.deep, br * 0.26f))
                sparkle(c, mid - s * 0.27f, mid - s * 0.26f, s * 0.055f * (0.65f + 0.35f * b), Palette.AMBER.light)
                sparkle(c, mid + s * 0.29f, mid - s * 0.21f, s * 0.038f * (1f - 0.35f * b), Palette.AMBER.light)
            }
            Mood.OFFLINE -> {
                val y = mid + s * 0.275f
                badge(c, s, bx, y, br, Palette.AMBER.base)
                stroke(Palette.INK, br * 0.22f)
                c.drawCircle(bx, y, br * 0.50f, p)
                c.drawLine(bx - br * 0.36f, y + br * 0.36f, bx + br * 0.36f, y - br * 0.36f, p)
            }
            else -> {}
        }
    }

    // ------------------------------------------------------------------------------------------------------ the ring
    private fun ring(c: Canvas, k: Kit, progress: Float?, t: Float) {
        val mid = k.mid
        val r = k.ringR
        val w = k.ringW
        val tone = k.tone
        when (k.mood) {
            Mood.WORKING -> {
                c.drawCircle(mid, mid, r, stroke(Palette.TRACK, w, round = false))
                if (progress != null && progress >= 0.999f) {
                    c.drawCircle(mid, mid, r, stroke(tone.base, w, round = false))
                } else if (progress != null) {
                    val sweep = (360f * progress).coerceIn(14f, 352f)
                    arc(c, k, k.done(sweep), -90f, sweep, tone.deep, tone.light)
                    // a glint runs along what is done, fading in and out at the ends: "still going"
                    val a = Math.toRadians((-90f + sweep * t).toDouble())
                    fill(Palette.alpha(Palette.SNOW, 0.9f * sin(Math.PI * t).toFloat()))
                    c.drawCircle(mid + r * cos(a).toFloat(), mid + r * sin(a).toFloat(), w * 0.3f, p)
                } else {
                    // it does not say how far it is: a comet going round, and a faint one opposite
                    val head = -90f + 360f * t
                    arc(c, k, k.comet, head - 130f, 130f, null, tone.light)
                    val a = Math.toRadians((head + 180f).toDouble())
                    c.drawCircle(mid + r * cos(a).toFloat(), mid + r * sin(a).toFloat(), w * 0.28f, fill(Palette.alpha(tone.base, 0.55f)))
                }
            }
            Mood.NEEDS, Mood.CLEAR -> {
                c.drawCircle(mid, mid, r, stroke(tone.base, if (k.mood == Mood.NEEDS) w * (1f + 0.16f * breath(t)) else w, round = false))
                stroke(Palette.alpha(tone.light, 0.55f), w * 0.22f)
                c.drawArc(rect(mid - r, mid - r, mid + r, mid + r), 200f, 70f, false, p)
            }
            Mood.IDLE -> c.drawCircle(mid, mid, r, stroke(Palette.TRACK, w * 0.5f, round = false))
            Mood.OFFLINE -> {
                stroke(Palette.mix(Palette.TRACK, Palette.AMBER.deep, 0.5f), w * 0.5f, round = false).pathEffect = k.dash
                c.drawCircle(mid, mid, r, p)
            }
        }
    }

    /** An arc whose colour changes along it ([shader], built for this sweep), with round ends ([startCap] null: none there). */
    private fun arc(c: Canvas, k: Kit, shader: Shader, start: Float, sweep: Float, startCap: Int?, endCap: Int) {
        val mid = k.mid
        val r = k.ringR
        turn.setRotate(start, mid, mid)
        shader.setLocalMatrix(turn)
        stroke(Palette.SNOW, k.ringW, round = false).shader = shader
        c.drawArc(rect(mid - r, mid - r, mid + r, mid + r), start, sweep, false, p)
        if (startCap != null) {
            val a = Math.toRadians(start.toDouble())
            c.drawCircle(mid + r * cos(a).toFloat(), mid + r * sin(a).toFloat(), k.ringW / 2, fill(startCap))
        }
        val a = Math.toRadians((start + sweep).toDouble())
        c.drawCircle(mid + r * cos(a).toFloat(), mid + r * sin(a).toFloat(), k.ringW / 2, fill(endCap))
    }

    // ------------------------------------------------------------------------------------------------------- the bot
    private fun bot(c: Canvas, k: Kit, t: Float) {
        val s = k.s
        val mood = k.mood
        val tone = k.tone
        val mid = k.mid
        val b = breath(t)
        val asleep = mood == Mood.IDLE || mood == Mood.OFFLINE
        // the head bobs a little; everything on it is drawn where it rests, on a canvas moved by the bob
        val bob = when (mood) { Mood.WORKING -> s * 0.008f * sin(TAU * t); Mood.NEEDS -> -s * 0.010f * b; else -> 0f }
        val head = k.head
        val visor = k.visor

        // shoulders and neck (they stay put while the head bobs), a chest light
        fill().shader = k.shoulders
        c.drawRoundRect(rect(mid - s * 0.2f, k.top, mid + s * 0.2f, s * 1.1f), s * 0.075f, s * 0.075f, p)
        c.drawRect(mid - s * 0.05f, head.bottom + bob - s * 0.01f, mid + s * 0.05f, k.top + s * 0.012f, fill(Palette.mix(tone.deep, Palette.NIGHT0, 0.4f)))
        fill(if (asleep) Palette.mix(tone.deep, tone.base, 0.5f) else Palette.mix(tone.base, Palette.SNOW, if (mood == Mood.WORKING) 0.25f + 0.55f * b else 0.6f))
        c.drawCircle(mid, k.top + s * 0.07f, s * 0.021f, p)

        c.save()
        c.translate(0f, bob)

        // antenna: a stem and a light. Working: the light ticks on and off twice a loop; needs you: amber, breathing.
        c.drawLine(mid, head.top + s * 0.01f, mid, head.top - s * 0.06f, stroke(tone.deep, s * 0.026f))
        val lit = when (mood) { Mood.WORKING -> 0.5f + 0.5f * sin(2 * TAU * t + 0.4f); Mood.NEEDS -> 0.55f + 0.45f * b; Mood.CLEAR -> 1f; else -> 0f }
        if (lit > 0.05f) {
            c.save()
            c.translate(mid, k.ballY)
            fill().apply { shader = k.ballGlow; alpha = (0.6f * lit * 255).toInt() }
            c.drawCircle(0f, 0f, k.ballR * 2.8f, p)
            c.restore()
        }
        c.drawCircle(mid, k.ballY, k.ballR, fill(Palette.mix(k.ball.deep, k.ball.light, lit)))

        // ears, then the head: lit from above
        fill(tone.deep)
        c.drawRoundRect(rect(head.left - s * 0.032f, k.rest - s * 0.055f, head.left + s * 0.02f, k.rest + s * 0.055f), s * 0.02f, s * 0.02f, p)
        c.drawRoundRect(rect(head.right - s * 0.02f, k.rest - s * 0.055f, head.right + s * 0.032f, k.rest + s * 0.055f), s * 0.02f, s * 0.02f, p)
        fill().shader = k.headFill
        c.drawRoundRect(head, k.hh * 0.42f, k.hh * 0.42f, p)

        // the visor: a dark glass the eyes glow in
        fill().shader = k.visorFill
        c.drawRoundRect(visor, k.vh * 0.46f, k.vh * 0.46f, p)

        // eyes
        val ex = k.vw * 0.24f
        val er = k.er
        val vy = k.vy
        val look = if (mood == Mood.WORKING) s * 0.016f * sin(TAU * t) else 0f
        val blink = mood == Mood.WORKING && frac(t) >= 0.72f && frac(t) < 0.80f
        val glow = when (mood) {
            Mood.IDLE, Mood.OFFLINE -> tone.base
            Mood.NEEDS -> Palette.mix(Palette.SNOW, tone.light, 0.25f)
            else -> Palette.mix(Palette.SNOW, tone.light, 0.4f)
        }
        var side = -1
        while (side <= 1) {
            val x = mid + side * ex + look
            when {
                mood == Mood.IDLE -> // asleep: closed, curved down
                    c.drawArc(rect(x - er, vy - er * 1.1f, x + er, vy + er * 0.5f), 20f, 140f, false, stroke(glow, s * 0.022f))
                mood == Mood.OFFLINE -> { // out: crosses
                    stroke(glow, s * 0.02f)
                    val q = er * 0.7f
                    c.drawLine(x - q, vy - q, x + q, vy + q, p); c.drawLine(x - q, vy + q, x + q, vy - q, p)
                }
                mood == Mood.CLEAR -> // happy: arches
                    c.drawArc(rect(x - er, vy - er * 0.6f, x + er, vy + er * 1.2f), 200f, 140f, false, stroke(glow, s * 0.024f))
                blink -> c.drawLine(x - er, vy, x + er, vy, stroke(glow, s * 0.022f))
                else -> {
                    c.save()
                    c.translate(x, vy)
                    fill().shader = k.eyeGlow
                    c.drawCircle(0f, 0f, k.eyeR * 2.2f, p)
                    c.restore()
                    c.drawCircle(x, vy, k.eyeR, fill(glow))
                }
            }
            side += 2
        }

        // the mouth, on the chin under the visor: a smile, an "o", or a flat line
        val my = (visor.bottom + head.bottom) / 2 + s * 0.004f
        val ink = Palette.mix(tone.deep, Palette.INK, 0.6f)
        val hw = k.hw
        when (mood) {
            Mood.WORKING -> c.drawArc(rect(mid - hw * 0.13f, my - s * 0.04f, mid + hw * 0.13f, my + s * 0.018f), 25f, 130f, false, stroke(ink, s * 0.024f))
            Mood.CLEAR -> c.drawArc(rect(mid - hw * 0.19f, my - s * 0.06f, mid + hw * 0.19f, my + s * 0.024f), 20f, 140f, false, stroke(ink, s * 0.024f))
            Mood.NEEDS -> c.drawCircle(mid, my, s * 0.024f, fill(ink))
            else -> c.drawLine(mid - hw * 0.1f, my, mid + hw * 0.1f, my, stroke(ink, s * 0.024f))
        }
        c.restore()
    }

    private val SPARKS = floatArrayOf(-0.29f, -0.10f, -0.31f, 0.07f, 0.30f, -0.03f, 0.29f, 0.13f, -0.20f, -0.27f, 0.21f, -0.27f)

    /** A few specks of light in the disc that come and go while it works (the hero size only). */
    private fun sparks(c: Canvas, s: Float, tone: Palette.Tone, t: Float) {
        val mid = s / 2
        for (i in 0 until SPARKS.size / 2) {
            fill(Palette.alpha(tone.light, 0.12f + 0.5f * breath(frac(t + i / 6f))))
            c.drawCircle(mid + SPARKS[i * 2] * s, mid + SPARKS[i * 2 + 1] * s, s * (0.006f + 0.003f * (i % 3)), p)
        }
    }

    private fun zzz(c: Canvas, s: Float, tone: Palette.Tone, t: Float) {
        val mid = s / 2
        val up = s * 0.02f * t
        z(c, mid + s * 0.165f, mid - s * 0.215f - up, s * 0.07f, Palette.alpha(tone.light, 0.9f - 0.3f * t))
        z(c, mid + s * 0.25f, mid - s * 0.28f - up, s * 0.048f, Palette.alpha(tone.light, 0.6f - 0.3f * t))
    }

    private fun z(c: Canvas, x: Float, y: Float, k: Float, colour: Int) {
        path.rewind(); path.moveTo(x - k / 2, y - k / 2); path.lineTo(x + k / 2, y - k / 2); path.lineTo(x - k / 2, y + k / 2); path.lineTo(x + k / 2, y + k / 2)
        c.drawPath(path, stroke(colour, k * 0.3f))
    }

    /** A round badge with a dark gap round it; the caller draws its glyph on top. */
    private fun badge(c: Canvas, s: Float, x: Float, y: Float, r: Float, colour: Int) {
        c.drawCircle(x, y, r + s * 0.018f, fill(Palette.NIGHT0))
        c.drawCircle(x, y, r, fill(colour))
    }

    /** A four-point star. */
    private fun sparkle(c: Canvas, x: Float, y: Float, k: Float, colour: Int) {
        val n = k * 0.22f
        path.rewind()
        path.moveTo(x, y - k); path.lineTo(x + n, y - n); path.lineTo(x + k, y); path.lineTo(x + n, y + n)
        path.lineTo(x, y + k); path.lineTo(x - n, y + n); path.lineTo(x - k, y); path.lineTo(x - n, y - n); path.close()
        c.drawPath(path, fill(colour))
    }

    // ------------------------------------------------------------------------------------------------ other pictures
    // (the car draws these into cached bitmaps a handful of times; they are not on any per-frame path)

    /** The microphone: a coral orb with ripples going out from it ([t] moves them; they loop). */
    @Synchronized
    fun mic(c: Canvas, s: Float, t: Float = 0f) {
        val mid = s / 2
        val tone = Palette.CORAL
        for (i in 0..2) {
            val ph = frac(t + i / 3f)
            c.drawCircle(mid, mid, s * (0.262f + 0.205f * ph), stroke(Palette.alpha(tone.base, 0.75f * (1f - ph) * (1f - ph)), s * (0.022f - 0.008f * ph), round = false))
        }
        fill().shader = RadialGradient(mid, mid, s * 0.36f, Palette.alpha(tone.base, 0.35f), Palette.alpha(tone.base, 0f), Shader.TileMode.CLAMP)
        c.drawCircle(mid, mid, s * 0.36f, p)
        fill().shader = RadialGradient(mid - s * 0.08f, mid - s * 0.1f, s * 0.36f, intArrayOf(tone.light, tone.base, tone.deep), floatArrayOf(0f, 0.55f, 1f), Shader.TileMode.CLAMP)
        c.drawCircle(mid, mid, s * 0.25f, p)
        c.drawRoundRect(rect(mid - s * 0.055f, mid - s * 0.135f, mid + s * 0.055f, mid + s * 0.035f), s * 0.055f, s * 0.055f, fill(Palette.INK))
        stroke(Palette.INK, s * 0.018f)
        c.drawArc(rect(mid - s * 0.095f, mid - s * 0.09f, mid + s * 0.095f, mid + s * 0.078f), 0f, 180f, false, p)
        c.drawLine(mid, mid + s * 0.078f, mid, mid + s * 0.122f, p)
        c.drawLine(mid - s * 0.045f, mid + s * 0.125f, mid + s * 0.045f, mid + s * 0.125f, p)
    }

    /** Several of them, as one tile: two discs behind and a sleeping bot in front ("3 idle"), or with a "+" ("+4 more"). */
    @Synchronized
    fun group(c: Canvas, s: Float, plus: Boolean) {
        val k = 0.78f
        for (i in 2 downTo 1) {
            val r = s * k / 2 * 0.86f
            val x = s * k / 2 + s * (1f - k) * i / 2f
            val y = s - s * k / 2 - s * (1f - k) * i / 2f
            c.drawCircle(x, y, r, fill(Palette.mix(Palette.NIGHT1, Palette.NIGHT2, i / 2f)))
            c.drawCircle(x, y, r, stroke(Palette.TRACK, s * 0.02f, round = false))
        }
        c.save()
        c.translate(0f, s * (1f - k))
        draw(c, s * k, Mood.IDLE)
        c.restore()
        if (plus) {
            val x = s * 0.80f
            val y = s * 0.22f
            val r = s * 0.12f
            badge(c, s, x, y, r, Palette.CORAL.base)
            stroke(Palette.INK, r * 0.26f)
            c.drawLine(x - r * 0.45f, y, x + r * 0.45f, y, p); c.drawLine(x, y - r * 0.45f, x, y + r * 0.45f, p)
        }
    }
}
