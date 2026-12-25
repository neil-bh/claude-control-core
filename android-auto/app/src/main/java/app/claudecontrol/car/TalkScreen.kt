package app.claudecontrol.car

import android.Manifest
import androidx.car.app.CarContext
import androidx.car.app.Screen
import androidx.car.app.model.Action
import androidx.car.app.model.ActionStrip
import androidx.car.app.model.CarColor
import androidx.car.app.model.ItemList
import androidx.car.app.model.ListTemplate
import androidx.car.app.model.MessageTemplate
import androidx.car.app.model.Pane
import androidx.car.app.model.PaneTemplate
import androidx.car.app.model.Row
import androidx.car.app.model.Template
import androidx.car.app.versioning.CarAppApiLevels
import androidx.lifecycle.DefaultLifecycleObserver
import androidx.lifecycle.LifecycleOwner
import androidx.lifecycle.lifecycleScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.launch
import app.claudecontrol.R
import app.claudecontrol.api.SessionState
import app.claudecontrol.audio.VoiceRecorder
import app.claudecontrol.audio.Wav

/**
 * Dictate a message to a session: listen on the car microphone (it stops when you pause, or on Done),
 * send the recording to the server to be written down, then Send / Try again (or send straight away when
 * "auto-send" is on in the phone settings). Sending pops back to the session with a toast, so the flow
 * stays within the host's template step budget.
 */
class TalkScreen(
    carContext: CarContext,
    private val deps: CarDeps,
    /** null: "Ask Claude Control", the overview assistant, instead of one session. */
    private val tmux: String?,
    private val title: String,
    /** "Ask about this": Ask Claude Control, pinned to one session (its tmux name goes as the project). */
    private val askAbout: String? = null,
) : Screen(carContext) {

    sealed class Step {
        data object NeedsPermission : Step()
        data object TooOld : Step()
        data object Listening : Step()
        data object Hearing : Step()
        data object Asking : Step()
        data class Answer(val text: String) : Step()
        data class Clarify(val r: AskResult.Clarify) : Step()
        data class Confirm(val r: AskResult.Confirm) : Step()
        data class Review(val text: String) : Step()
        data class Failed(val why: String) : Step()
        /** The car must not type into this session (a permission prompt is waiting): nothing is recorded or sent. */
        data class Refused(val why: String) : Step()
    }

    var step: Step = Step.Listening
        private set
    private var recorder: VoiceRecorder? = null
    private var job: Job? = null
    private var started = false

    init {
        lifecycle.addObserver(object : DefaultLifecycleObserver {
            override fun onStart(owner: LifecycleOwner) {
                if (!started) {
                    started = true
                    begin()
                }
            }

            override fun onDestroy(owner: LifecycleOwner) {
                job?.cancel()
            }
        })
    }

    private var frame = 0

    /** The listening picture's ripples go out a step every 1.2 s, while listening and while this screen is the one
     *  showing (not when another screen covers it or the car has let go of it); gentle on the host's redraw limits,
     *  and the title and message stay the same, so each step is a refresh, not a new step in the task. */
    private var animJob: Job? = null

    private fun animate() {
        animJob?.cancel() // one loop only, however many times begin() runs (Try again, Ask again)
        animJob = lifecycleScope.launch {
            while (step == Step.Listening) {
                kotlinx.coroutines.delay(CarMotion.HERO_MS)
                if (step != Step.Listening) break
                if (!lifecycle.currentState.isAtLeast(androidx.lifecycle.Lifecycle.State.STARTED)) continue // stopped: no redraws
                if (!deps.motionOn(carContext)) continue
                frame = (frame + 1) % CarArt.FRAMES
                invalidate()
            }
        }
    }

    private fun go(s: Step) {
        step = s
        invalidate()
    }

    private fun theSession() = tmux?.let { deps.store.view.value.snapshot?.find(it) }

    private fun begin() {
        deps.reader.stop() // never record over our own read-aloud
        CarLines.typingBlocked(theSession())?.let { return go(Step.Refused(it)) }
        if (carContext.carAppApiLevel < CarAppApiLevels.LEVEL_5) return go(Step.TooOld)
        if (!deps.hasMicPermission()) return go(Step.NeedsPermission)
        val rec = deps.recorder() ?: return go(Step.TooOld)
        recorder = rec
        go(Step.Listening)
        animate()
        job?.cancel()
        job = lifecycleScope.launch {
            try {
                val r = rec.record()
                if (!r.heardSpeech || r.seconds < 0.4f) return@launch go(Step.Failed("I didn't hear anything."))
                go(Step.Hearing)
                val text = deps.api.stt(Wav.wrap(r.pcm))
                if (text.isBlank()) return@launch go(Step.Failed("I couldn't make out any words."))
                // straight in only when nothing is waiting on the session; a question or prompt always gets the review step
                if (deps.prefs.autoSend && (tmux == null || CarLines.autoSendAllowed(theSession()))) send(text) else go(Step.Review(text))
            } catch (e: kotlinx.coroutines.CancellationException) {
                throw e
            } catch (e: SecurityException) {
                go(Step.NeedsPermission)
            } catch (e: app.claudecontrol.audio.MicUnavailableException) {
                go(Step.Failed(app.claudecontrol.audio.MIC_UNAVAILABLE))
            } catch (e: IllegalStateException) {
                go(Step.Failed(app.claudecontrol.audio.MIC_UNAVAILABLE))
            } catch (e: Exception) {
                go(Step.Failed(e.message ?: "Something went wrong."))
            }
        }
    }

    /** Ask Claude Control: one short answer on this same screen (no extra push: the host limits template steps). */
    private var lastAsk = ""

    private fun ask(text: String, project: String? = null) {
        lastAsk = text
        run { deps.ask.ask(text, project ?: askAbout) }
    }

    /** Send what the confirm card showed: the only thing in the car that makes the board relay anything. */
    private fun confirm(c: AskResult.Confirm) {
        if (c.strong) return // a destructive request is never confirmable here (the screen offers no Send)
        if (inFlight || c.token == confirmedToken) return // a double tap must not post the token twice
        confirmedToken = c.token
        run { deps.ask.confirm(c.token) }
    }

    private var inFlight = false
    private var confirmedToken: String? = null // a token is single-use: once sent, never again

    private fun run(call: suspend () -> AskResult) {
        inFlight = true
        go(Step.Asking)
        job = lifecycleScope.launch {
            val r = try {
                call()
            } catch (e: kotlinx.coroutines.CancellationException) {
                throw e
            } catch (e: Exception) {
                confirmedToken = null // it did not go: allow a retry
                AskResult.Failed(e.message ?: "Something went wrong.")
            } finally {
                inFlight = false
            }
            when (r) {
                is AskResult.Answer -> { deps.reader.say(r.speak.ifBlank { clip(r.text, 160) }); go(Step.Answer(r.text)) }
                is AskResult.Clarify -> { deps.reader.say(r.speak); go(Step.Clarify(r)) }
                is AskResult.Confirm -> {
                    // the board's line says "say send or cancel": the car has buttons only, so it speaks its own
                    deps.reader.say(confirmPrompt(r))
                    if (r.strong) deps.ask.cancel(r.token) // drop the card: it cannot be sent from the car
                    go(Step.Confirm(r))
                }
                is AskResult.Sent -> {
                    carContext.toast("Sent to " + clip(r.session, 20))
                    deps.reader.say(r.speak.ifBlank { "Sent to ${r.session}." })
                    deps.store.refresh()
                    screenManager.pop()
                    return@launch
                }
                AskResult.NotThere -> go(Step.Failed("Ask Claude Control is not on your Claude Control yet. Open a session and talk to it instead."))
                is AskResult.Failed -> { deps.reader.say(r.speak); go(Step.Failed(r.why)) }
            }
            deps.store.refresh()
        }
    }

    /** What the car says for a confirm card (never the board's "say send or cancel"). */
    internal fun confirmPrompt(c: AskResult.Confirm): String =
        if (c.strong) "Do this on your phone." else "Send to ${clip(c.session, 30)}? Use the Send button."

    private fun send(text: String) {
        if (tmux == null) return ask(text)
        if (sending) return // a double tap on Send must not type the prompt into the session twice
        sending = true
        job = lifecycleScope.launch {
            try {
                deps.store.refresh() // it may have started waiting on a permission while you were speaking
                CarLines.typingBlocked(theSession())?.let { return@launch go(Step.Refused(it)) }
                deps.api.prompt(tmux, text)
                carContext.toast("Sent to ${clip(title, 20)}")
                deps.store.refresh()
                screenManager.pop()
            } catch (e: kotlinx.coroutines.CancellationException) {
                throw e
            } catch (e: Exception) {
                go(Step.Failed("Not sent. " + (e.message ?: "")))
            } finally {
                sending = false
            }
        }
    }

    private var sending = false

    private fun act(label: String, icon: Int?, primary: Boolean = false, click: () -> Unit): Action {
        val b = Action.Builder().setTitle(label).setOnClickListener(click)
        if (icon != null) b.setIcon(carContext.icon(icon))
        if (primary && carContext.carAppApiLevel >= CarAppApiLevels.LEVEL_4) b.setFlags(Action.FLAG_PRIMARY)
        return b.build()
    }

    /** The request as the driver said it, without the board's "the owner asks (via Claude Control):" wrapper. */
    private fun shortMessage(c: AskResult.Confirm): String =
        c.message.substringAfter("(via Claude Control):", c.message).trim().ifBlank { c.text }

    override fun onGetTemplate(): Template {
        val head = if (tmux == null) "Ask Claude Control" else "Talk to " + clip(title, 30)
        val cancel = act("Cancel", null) { job?.cancel(); screenManager.pop() }
        return when (val s = step) {
            Step.TooOld -> MessageTemplate.Builder(
                "This car's Android Auto is too old for the car microphone (it needs car app API level 5; this car has ${carContext.carAppApiLevel}).")
                .setIcon(CarArt.icon(CarArt.avatar(SessionState.IDLE, null, CarArt.HERO)))
                .setTitle(head).setHeaderAction(Action.BACK).build()
            Step.NeedsPermission -> MessageTemplate.Builder(
                "Allow the microphone on your phone, then try again.")
                .setIcon(CarArt.icon(CarArt.listening(CarArt.HERO)))
                .setTitle(head).setHeaderAction(Action.BACK)
                .addAction(act("Allow on phone", R.drawable.ic_mic, true) {
                    carContext.requestPermissions(listOf(Manifest.permission.RECORD_AUDIO)) { granted, _ ->
                        if (Manifest.permission.RECORD_AUDIO in granted) begin()
                    }
                })
                .build()
            Step.Listening -> MessageTemplate.Builder("Listening… speak now. I stop when you pause.")
                .setTitle(head).setHeaderAction(Action.BACK)
                .setIcon(CarArt.icon(CarArt.listening(CarArt.HERO, frame)))
                .addAction(act("Done", R.drawable.ic_check, true) { recorder?.finish() })
                .addAction(cancel)
                .build()
            Step.Hearing -> MessageTemplate.Builder("Writing down what you said…")
                .setTitle(head).setHeaderAction(Action.BACK).setLoading(true).build()
            Step.Asking -> MessageTemplate.Builder("Asking Claude Control…")
                .setTitle(head).setHeaderAction(Action.BACK).setLoading(true).build()
            is Step.Answer -> MessageTemplate.Builder(clip(s.text, GLANCE, keepLines = true))
                .setIcon(CarArt.icon(CarArt.avatar(SessionState.WORKING, null, CarArt.HERO)))
                .setTitle(head).setHeaderAction(Action.BACK)
                .addAction(act("Ask again", R.drawable.ic_mic, true) { begin() })
                .addAction(act("Done", R.drawable.ic_check) { screenManager.pop() })
                .build()
            is Step.Confirm -> {
                val c = s.r
                if (c.strong) MessageTemplate.Builder("This one is risky, so do this on your phone.\n" + clip(c.text, 120))
                    .setIcon(CarArt.icon(CarArt.avatar(SessionState.NEEDS_INPUT, null, CarArt.HERO)))
                    .setTitle(head).setHeaderAction(Action.BACK)
                    .addAction(act("Back", R.drawable.ic_check, true) { screenManager.pop() })
                    .build()
                else PaneTemplate.Builder(
                    Pane.Builder()
                        .setImage(CarArt.icon(CarArt.avatar(SessionState.NEEDS_INPUT, null, CarArt.HERO)))
                        .addRow(Row.Builder().setTitle("Send to " + clip(c.session, 30)).build())
                        .addRow(Row.Builder().setTitle(clip(shortMessage(c), 150)).build())
                        .addAction(Action.Builder().setTitle("Send").setIcon(carContext.icon(R.drawable.ic_send))
                            .setBackgroundColor(CarColor.GREEN)
                            .also { if (carContext.carAppApiLevel >= CarAppApiLevels.LEVEL_4) it.setFlags(Action.FLAG_PRIMARY) }
                            .setOnClickListener { confirm(c) }.build())
                        .addAction(act("Cancel", null) { lifecycleScope.launch { try { deps.ask.cancel(c.token) } catch (_: Exception) {} }; screenManager.pop() })
                        .build())
                    .setTitle(head).setHeaderAction(Action.BACK).build()
            }
            is Step.Clarify -> {
                val items = ItemList.Builder().setNoItemsMessage(clip(s.r.text, 200))
                for (o in s.r.options.take(carContext.listLimit())) {
                    items.addItem(Row.Builder().setTitle(clip(o.label, 40)).setOnClickListener { ask(lastAsk, o.project) }.build())
                }
                if (s.r.options.isEmpty()) MessageTemplate.Builder(clip(s.r.text, 200))
                    .setTitle(head).setHeaderAction(Action.BACK)
                    .addAction(act("Try again", R.drawable.ic_mic, true) { begin() })
                    .build()
                else ListTemplate.Builder().setTitle("Which one?").setHeaderAction(Action.BACK).setSingleList(items.build()).build()
            }
            is Step.Review -> MessageTemplate.Builder("“" + clip(s.text, GLANCE) + "”")
                .setIcon(CarArt.icon(CarArt.avatar(SessionState.WORKING, null, CarArt.HERO)))
                .setTitle(head).setHeaderAction(Action.BACK)
                .addAction(act("Send", R.drawable.ic_send, true) { send(s.text) })
                .addAction(act("Try again", R.drawable.ic_mic) { begin() })
                .build()
            is Step.Refused -> MessageTemplate.Builder(s.why)
                .setIcon(CarArt.icon(CarArt.avatar(SessionState.NEEDS_INPUT, null, CarArt.HERO)))
                .setTitle(head).setHeaderAction(Action.BACK)
                .addAction(act("Back", null, true) { screenManager.pop() })
                .build()
            is Step.Failed -> MessageTemplate.Builder(s.why)
                .setIcon(CarArt.icon(CarArt.avatar(SessionState.IDLE, null, CarArt.HERO)))
                .setTitle(head).setHeaderAction(Action.BACK)
                .addAction(act("Try again", R.drawable.ic_mic, true) { begin() })
                .addAction(cancel)
                .build()
        }
    }

    internal companion object {
        /** the longest Review or Answer text on the car screen: a glance, not a read. The full answer is still spoken. */
        const val GLANCE = 120
    }
}
