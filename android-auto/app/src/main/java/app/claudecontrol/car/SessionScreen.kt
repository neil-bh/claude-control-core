package app.claudecontrol.car

import android.text.SpannableString
import android.text.Spanned
import androidx.car.app.CarContext
import androidx.car.app.Screen
import androidx.car.app.model.Action
import androidx.car.app.model.ActionStrip
import androidx.car.app.model.CarColor
import androidx.car.app.model.CarText
import androidx.car.app.model.ForegroundCarColorSpan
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
import app.claudecontrol.api.BoardSession
import app.claudecontrol.api.SessionState

/**
 * One session: its state, its latest reply (shortened), and what you can do with your voice:
 * Read aloud / Stop, Reply by voice, and Approve when it is waiting on a permission prompt.
 */
class SessionScreen(carContext: CarContext, private val deps: CarDeps, val tmux: String) : Screen(carContext) {
    private var reply: String? = null
    private var replyKey: Any? = null
    private var shown: Any? = null
    private var jobs = mutableListOf<Job>()
    private var sending = false

    /** The hero moves while this session works or waits (a step every 1.2 s: CarMotion); asleep, it is still. */
    private val motion = CarMotion(this, CarMotion.HERO_MS, { deps.motionOn(carContext) }) {
        session()?.state.let { it == SessionState.WORKING || it == SessionState.NEEDS_INPUT }
    }

    init {
        lifecycle.addObserver(object : DefaultLifecycleObserver {
            override fun onStart(owner: LifecycleOwner) {
                jobs += lifecycleScope.launch { deps.store.view.collect { onStore() } }
                jobs += lifecycleScope.launch { deps.reader.reading.collect { redrawIfChanged() } }
            }

            override fun onStop(owner: LifecycleOwner) {
                jobs.forEach { it.cancel() }
                jobs.clear()
            }
        })
    }

    private fun session(): BoardSession? = deps.store.view.value.snapshot?.find(tmux)

    private fun onStore() {
        val s = session()
        val key = s?.let { listOf(it.sayTs, it.state) }
        if (s != null && key != replyKey) {
            replyKey = key
            lifecycleScope.launch {
                val r = try { deps.api.carReply(tmux) } catch (e: Exception) { null }
                reply = r?.text?.takeIf { it.isNotBlank() } ?: session()?.sayText
                redrawIfChanged()
            }
        }
        redrawIfChanged()
    }

    private fun signature(): Any {
        val s = session()
        val now = deps.store.view.value.snapshot?.now ?: 0.0
        return listOf(s?.state, s?.since, s?.waitWhat, s?.title, s?.doingTool, s?.doingWhat, s?.command, reply, deps.reader.reading.value == tmux, sending, s?.let { CarLines.stateLine(it, now) }, s?.let { CarLines.workingClock(it, now) })
    }

    private fun redrawIfChanged() {
        if (signature() != shown) { motion.touched(); invalidate() }
    }

    override fun onGetTemplate(): Template {
        shown = signature()
        val s = session()
        if (s == null) {
            val v = deps.store.view.value
            val msg = when {
                v.snapshot == null && v.error != null -> v.error
                v.snapshot == null -> "Loading…"
                else -> "This session is not in Claude Control any more. It may have ended."
            }
            val gone = MessageTemplate.Builder(msg).setTitle(clip(tmux, 40)).setHeaderAction(Action.BACK)
            // a picture for the two dead ends (no board; the session ended); "Loading…" stays bare
            if (v.snapshot == null && v.error != null) gone.setIcon(CarArt.icon(CarArt.offline(CarArt.HERO)))
            else if (v.snapshot != null) gone.setIcon(CarArt.icon(CarArt.avatar(SessionState.IDLE, null, CarArt.HERO)))
            return gone.build()
        }
        val readingThis = deps.reader.reading.value == tmux
        val readText: suspend () -> String? = { reply ?: session()?.sayText }
        val read = { primary: Boolean ->
            act(if (readingThis) "Stop" else "Read aloud", if (readingThis) R.drawable.ic_stop else R.drawable.ic_speaker, primary) {
                if (deps.reader.reading.value == tmux) deps.reader.stop()
                else if (s.isPermission) deps.reader.say(CarLines.approvalSpeech(s)) // the question and its detail, not the last reply
                else deps.reader.read(tmux, readText)
            }
        }
        val talk = { primary: Boolean ->
            act(if (s.state == SessionState.NEEDS_INPUT) "Answer" else "Reply", R.drawable.ic_mic, primary) {
                screenManager.push(TalkScreen(carContext, deps, tmux, s.title))
            }
        }

        val now = deps.store.view.value.snapshot?.now ?: 0.0
        val pane = Pane.Builder().setImage(CarArt.icon(CarArt.avatar(s, CarArt.HERO, motion.frame)))
        pane.addRow(stateRow(s, now))
        headline(s)?.let { pane.addRow(it) }
        (if (s.isPermission) null else body(s, reply))?.let { pane.addRow(Row.Builder().setTitle("Latest").addText(it).build()) }
        val strip = ActionStrip.Builder()
        val about = Action.Builder().setTitle("Ask about this").setIcon(carContext.icon(R.drawable.ic_mic))
            .setOnClickListener { screenManager.push(TalkScreen(carContext, deps, null, "Claude Control", askAbout = s.tmux)) }.build()
        strip.addAction(about)
        when {
            s.isPermission -> {
                // no Reply here: free text typed into a permission menu would be Enter on "Yes" or a digit choosing an option.
                // The actions are Approve (only for a harmless, visible step), Read aloud, and "Ask about this" in the strip.
                pane.addAction(approveAction(s))
                pane.addAction(read(false))
            }
            s.state == SessionState.NEEDS_INPUT -> {
                pane.addAction(talk(true))
                pane.addAction(read(false))
            }
            else -> {
                pane.addAction(read(true))
                pane.addAction(talk(false))
            }
        }
        val t = PaneTemplate.Builder(pane.build()).setTitle(clip(s.title, 40)).setHeaderAction(Action.BACK)
        // the secondary: ask Claude Control about THIS session ("how long will it take?") instead of replying into it
        t.setActionStrip(strip.build())
        return t.build()
    }

    private fun approveAction(s: BoardSession): Action {
        val a = CarLines.approval(s)
        if (!a.ok) return Action.Builder().setTitle("On the phone").setIcon(carContext.icon(R.drawable.ic_check))
            .setOnClickListener { carContext.toast("Approve this on the phone") }.build()
        val b = Action.Builder().setTitle(if (sending) "Sending…" else "Approve")
            .setIcon(carContext.icon(R.drawable.ic_check))
            .setBackgroundColor(CarColor.GREEN)
            .setOnClickListener { approve(s) }
        if (carContext.carAppApiLevel >= CarAppApiLevels.LEVEL_4) b.setFlags(Action.FLAG_PRIMARY)
        return b.build()
    }

    private fun coloured(text: String, colour: CarColor): CarText {
        val sp = SpannableString(text)
        if (SessionsScreen.colourSpans) sp.setSpan(ForegroundCarColorSpan.create(colour), 0, text.length, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE)
        return CarText.create(sp)
    }

    /** Row one: the state in big words and colour, and how long it has been so. */
    private fun stateRow(s: BoardSession, now: Double): Row {
        // the host allows colour in a row's text lines, not in its title: the state word is big and plain, the time under it coloured
        val r = Row.Builder().setTitle(CarLines.stateLine(s, now))
        // ETA from the progress line when the session reports one ("Step 3/5 · ~18 min left")
        if (s.state == SessionState.WORKING && CarLines.left(s, now).isNotEmpty()) r.addText(CarLines.workingClock(s, now))
        return r.build()
    }

    /** Row two: what it wants from you, or what it is doing: one short line. */
    private fun headline(s: BoardSession): Row? {
        val line = (if (s.state == SessionState.WORKING) CarLines.doingLine(s) else CarLines.glance(s)).takeIf { it.isNotBlank() && s.state != SessionState.IDLE } ?: return null
        val r = Row.Builder().setTitle(line)
        if (s.isPermission) { // what Approve says yes to, and why it may not be approved here
            val a = CarLines.approval(s)
            r.addText(a.detail?.let { CarLines.shown(it, 90) } ?: "No command from Claude Control")
            if (!a.ok) r.addText(a.why)
        }
        return r.build()
    }

    private fun body(s: BoardSession, reply: String?): String? =
        (reply?.takeIf { it.isNotBlank() } ?: s.sayText).takeIf { it.isNotBlank() }?.let { CarLines.summary(it, 70) }

    private fun act(title: String, icon: Int, primary: Boolean, click: () -> Unit): Action {
        val b = Action.Builder().setTitle(title).setIcon(carContext.icon(icon)).setOnClickListener(click)
        if (primary && carContext.carAppApiLevel >= CarAppApiLevels.LEVEL_4) b.setFlags(Action.FLAG_PRIMARY)
        return b.build()
    }

    /** Claude Code's permission menu takes the digit: "1" is "Yes". The board types it into the session's pane. */
    /**
     * [drawn] is the session as it was on screen when Approve was tapped. Claude Code's permission menu takes
     * the digit: "1" is "Yes". The board is asked again first, and "1" is sent only if the very same prompt
     * (same wait start, same question) is still waiting: never into an answered prompt (it would arrive as a
     * new prompt) or a different one that arrived meanwhile (it would be approved blind). The digit goes
     * without Enter, so nothing queued behind the prompt is confirmed by its default.
     */
    private fun approve(drawn: BoardSession) {
        if (sending) return
        sending = true
        redrawIfChanged()
        lifecycleScope.launch {
            try {
                deps.store.refresh()
                val now = session()
                when {
                    now?.isPermission != true -> carContext.toast("No longer waiting")
                    !samePrompt(drawn, now) -> carContext.toast("The prompt changed")
                    !CarLines.approval(now).ok -> carContext.toast("Approve this on the phone")
                    else -> {
                        deps.api.prompt(drawn.tmux, "1", enter = false)
                        carContext.toast("Approved ✓")
                        deps.store.refresh()
                        screenManager.pop() // back to the list: the Approve button is gone, nothing to tap twice
                    }
                }
            } catch (e: Exception) {
                carContext.toast("Could not approve")
            } finally {
                sending = false
                invalidate() // always redraw: the screen must show the prompt as it is now
            }
        }
    }

    companion object {
        fun samePrompt(a: BoardSession, b: BoardSession): Boolean = a.since == b.since && a.waitWhat == b.waitWhat && CarLines.approvalDetail(a) == CarLines.approvalDetail(b)
    }
}
