package app.claudecontrol.car

import android.content.Context
import androidx.car.app.Screen
import androidx.lifecycle.DefaultLifecycleObserver
import androidx.lifecycle.LifecycleOwner
import androidx.lifecycle.lifecycleScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

/**
 * Motion on a car screen. A car host shows templates, not views, so nothing can be animated there in the
 * usual sense: the only way a picture moves is to hand the host the same template again with the next picture of
 * a loop (CarArt's frames). This is the clock for that, one per screen, and its rules:
 *
 *  - it runs only between the screen's onStart and onStop (not while another screen covers it, not after the car
 *    is unplugged), and only when something on the screen moves ([moving]): a list of sleeping bots never ticks;
 *  - it is slow: a step every [periodMs] (seconds, not frames per second). The host may space redraws out further
 *    while driving; then steps are simply skipped and the loop looks slower, nothing queues up;
 *  - after [EASE_AFTER] steps with nothing new on the screen it goes to half speed, until [touched] says the
 *    content changed;
 *  - it is off when the phone has animations off (Accessibility › Remove animations) or the app's own switch is
 *    off (Settings › Voice and car › Moving pictures in the car).
 *
 * A step only changes pictures, never a title or a row's text, so the host counts it as a refresh of the same
 * screen and not as a new step in the task (which is limited to five).
 */
internal class CarMotion(
    private val screen: Screen,
    private val periodMs: Long,
    private val enabled: () -> Boolean,
    private val moving: () -> Boolean,
) : DefaultLifecycleObserver {
    /** Which step of the loop the screen should draw now. */
    var frame = 0
        private set
    /** Redraws this clock has asked for (tests watch it). */
    var ticks = 0
        private set
    private var quiet = 0
    private var job: Job? = null

    init { screen.lifecycle.addObserver(this) }

    /** The screen's content changed (a state, a line of text): back to full speed. */
    fun touched() { quiet = 0 }

    override fun onStart(owner: LifecycleOwner) {
        job?.cancel()
        quiet = 0
        job = owner.lifecycleScope.launch {
            while (true) {
                delay(periodMs)
                if (!enabled() || !moving()) continue
                quiet++
                if (quiet > EASE_AFTER && quiet % 2 == 1) continue // eased: every other beat
                frame = (frame + 1) % CarArt.FRAMES
                ticks++
                screen.invalidate()
            }
        }
    }

    override fun onStop(owner: LifecycleOwner) {
        job?.cancel()
        job = null
    }

    companion object {
        /** One picture on the screen (a session, the microphone): a step every 1.2 s, a loop in about 10 s. */
        const val HERO_MS = 1200L
        /** Many pictures (the lists and the grid): a step every 2.4 s. */
        const val LIST_MS = 2400L
        /** Steps at full speed before easing to half (two minutes on a hero, four on a list). */
        const val EASE_AFTER = 100

        /** False when the phone's animations are off: then nothing in the car moves either. */
        fun systemAllows(c: Context): Boolean = app.claudecontrol.phone.Ui.motionOk(c)
    }
}
