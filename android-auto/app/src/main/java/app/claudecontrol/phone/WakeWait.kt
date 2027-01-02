package app.claudecontrol.phone

import android.os.SystemClock
import androidx.activity.ComponentActivity
import androidx.lifecycle.lifecycleScope
import app.claudecontrol.R
import app.claudecontrol.wake.WakeEstimate
import app.claudecontrol.wake.WakeInfo
import app.claudecontrol.wake.WakeStore
import app.claudecontrol.web.LoadProblem
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.async
import kotlinx.coroutines.cancelAndJoin
import kotlinx.coroutines.delay
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import kotlinx.coroutines.withTimeoutOrNull

/**
 * Wake the Server from the tap to the answer: send the signal, count down to when the server should be back, say so when it
 * is. Nothing starts here by itself: [start] is only called for a tap, and nothing of it is kept when the screen is rebuilt.
 */
class WakeWait(
    private val a: ComponentActivity,
    private val view: ConnectionView,
    private val host: () -> String,
    /** Asks the server once: what is wrong, or null when all is well. */
    private val ask: suspend () -> LoadProblem.Problem?,
    private val lan: (WakeInfo) -> Int,
    private val relay: (String) -> Boolean,
    private val onBack: () -> Unit,
    private val onStop: () -> Unit,
    private val onTry: () -> Unit,
    private val onAgain: () -> Unit,
    private val onGaveUp: () -> Unit,
) {
    private var job: Job? = null
    val active: Boolean get() = job?.isActive == true

    /** Stops counting, asking and (if it has not gone yet) sending. */
    fun cancel() { job?.cancel(); job = null; view.ring.stop() }

    private fun s(id: Int, vararg args: Any) = a.getString(id, *args)
    private fun name() = LoadProblem.nameOf(host())
    private val stop get() = ConnectionView.Choice(s(R.string.wake_stop)) { cancel(); onStop() }

    fun start(store: WakeStore, info: WakeInfo) {
        if (active) return
        val est = store.estimate()
        val off = est.probablyOff(store.seen, System.currentTimeMillis() / 1000)
        val began = SystemClock.elapsedRealtime()
        fun waited() = ((SystemClock.elapsedRealtime() - began) / 1000).toInt()
        view.show(ConnectionView.Picture.RING, s(if (off) R.string.wake_starting else R.string.wake_waking, name()), s(R.string.wake_sending), null, stop, details = false)
        view.ring.sending()
        job = a.lifecycleScope.launch {
            val sent = withContext(Dispatchers.IO) { try { lan(info) } catch (e: Exception) { 0 } }
            ensureActive() // stopped while the first signal went: do not send the second
            val relayed = info.relay?.let { url -> async(Dispatchers.IO) { relay(url) } }
            if (sent == 0 && relayed?.await() != true) {
                failed(s(R.string.wake_not_sent_title), s(R.string.wake_not_sent), R.string.wake_button)
                onGaveUp()
                return@launch
            }
            // is the time it takes worth remembering? Not if it says more about this phone than about the server
            var failedAt: Long? = null // the last look that found nothing
            var spoilt = false // the phone slept, the app was frozen, the phone had no way there, or the server was up all along
            val ticking = launch {
                var was: WakeEstimate.Moment? = null
                var ticked = SystemClock.elapsedRealtime()
                while (true) {
                    SystemClock.elapsedRealtime().let { if (it - ticked > GAP_MS) spoilt = true; ticked = it }
                    val p = est.at(off, waited())
                    val m = est.moment(off, p)
                    if (m != was) { was = m; words(m, p) } // the words change with the moment, not with the clock
                    view.ring.show(p.part, p.clock ?: p.overClock.orEmpty(), late = p.overdue)
                    delay(1000)
                }
            }
            val up = withTimeoutOrNull(est.giveUp * 1000L) {
                app.claudecontrol.wake.Wake.waitUp({
                    val p = ask()
                    awake(p).also { up ->
                        if (p?.kind == LoadProblem.Kind.OFFLINE || p?.kind == LoadProblem.Kind.TAILSCALE_OFF) spoilt = true
                        if (failedAt == null && p?.kind == LoadProblem.Kind.BOARD_DOWN) spoilt = true // it answered the first look: not asleep
                        if (!up) failedAt = SystemClock.elapsedRealtime()
                    }
                }, everyMs = 2_000, giveUpMs = est.giveUp * 1000L)
            } == true
            ticking.cancelAndJoin()
            if (up) {
                val seenDown = failedAt?.let { SystemClock.elapsedRealtime() - it < GAP_MS } == true
                if (seenDown && !spoilt) waited().let { store.learn(est.wasOff(off, it), it) }
                view.show(ConnectionView.Picture.RING, s(R.string.wake_back, name()), s(R.string.wake_back_note), details = false)
                view.ring.finish()
                delay(BACK_MS)
                job = null
                onBack()
            } else {
                failed(s(R.string.wake_gave_up_title, name()), s(R.string.wake_gave_up), R.string.wake_again)
                onGaveUp()
            }
        }
    }

    private fun failed(title: String, line: String, again: Int) {
        job = null
        view.show(ConnectionView.Picture.ASLEEP, title, line, ConnectionView.Choice(s(again)) { onAgain() })
    }

    private fun words(m: WakeEstimate.Moment, p: WakeEstimate.Progress) {
        val about = WakeEstimate.about(p.left)
        val (title, line) = when (m) {
            WakeEstimate.Moment.ASLEEP -> s(R.string.wake_waking, name()) to s(R.string.wake_note_sleep, about)
            WakeEstimate.Moment.OFF -> s(R.string.wake_starting, name()) to s(R.string.wake_note_off, about)
            WakeEstimate.Moment.LONGER -> s(R.string.wake_starting, name()) to s(R.string.wake_note_longer, about.replaceFirstChar { it.uppercase() })
            WakeEstimate.Moment.OVERDUE -> s(R.string.wake_overdue_title) to s(R.string.wake_overdue)
        }
        val late = m == WakeEstimate.Moment.OVERDUE
        view.show(ConnectionView.Picture.RING, title, line, if (late) ConnectionView.Choice(s(R.string.try_now)) { onTry() } else null, stop, details = false)
    }

    companion object {
        /** Longer than this without looking, and when the server came back is anyone's guess. Two looks are at most about 10 s apart. */
        const val GAP_MS = 15_000L
        const val BACK_MS = 1_200L

        /** Any answer but "not running yet" means it is awake, a refusal or a sign-in included. */
        fun awake(p: LoadProblem.Problem?): Boolean = p == null || p.kind !in setOf(
            LoadProblem.Kind.NOT_ANSWERING, LoadProblem.Kind.BOARD_DOWN, LoadProblem.Kind.OFFLINE, LoadProblem.Kind.TAILSCALE_OFF, LoadProblem.Kind.NO_SERVER)
    }
}
