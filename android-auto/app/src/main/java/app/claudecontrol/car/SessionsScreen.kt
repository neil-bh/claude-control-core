package app.claudecontrol.car

import android.text.SpannableString
import android.text.Spanned
import androidx.annotation.OptIn
import androidx.car.app.CarContext
import androidx.car.app.annotations.ExperimentalCarApi
import androidx.car.app.Screen
import androidx.car.app.model.Action
import androidx.car.app.model.ActionStrip
import androidx.car.app.model.CarColor
import androidx.car.app.model.Badge
import androidx.car.app.model.CarText
import androidx.car.app.model.GridItem
import androidx.car.app.model.GridTemplate
import androidx.car.app.model.ForegroundCarColorSpan
import androidx.car.app.model.ItemList
import androidx.car.app.model.ListTemplate
import androidx.car.app.model.MessageTemplate
import androidx.car.app.model.Row
import androidx.car.app.model.Tab
import androidx.car.app.model.TabContents
import androidx.car.app.model.TabTemplate
import androidx.car.app.model.Template
import androidx.car.app.versioning.CarAppApiLevels
import androidx.lifecycle.DefaultLifecycleObserver
import androidx.lifecycle.LifecycleOwner
import androidx.lifecycle.lifecycleScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.launch
import app.claudecontrol.R
import app.claudecontrol.api.BoardSession
import app.claudecontrol.api.BoardSnapshot
import app.claudecontrol.api.SessionState

/**
 * The root screen. On car API 6+ it is a TabTemplate: Needs you (opens first when anything waits), Working, All,
 * and Ask (a big microphone: "Ask Claude Control"). On older hosts, one list with an Ask button.
 * The state is in words and colour, never colour alone.
 */
class SessionsScreen(carContext: CarContext, private val deps: CarDeps) : Screen(carContext) {
    private var shown: Any? = null
    private var watch: Job? = null
    private var picked: String? = null
    private val limit by lazy { carContext.listLimit() }
    private val tabs get() = carContext.carAppApiLevel >= CarAppApiLevels.LEVEL_6

    /** The slow clock that moves the pictures: only while a bot on this screen is working or waiting (CarMotion). */
    private val motion = CarMotion(this, CarMotion.LIST_MS, { deps.motionOn(carContext) }) { moves(picked) }

    /**
     * Is a moving picture on the screen now? Only what the showing tab actually draws counts: the Ask tab's
     * microphone is still, sleeping bots are still, and a working session that is cut off by the host's limit or
     * is on another tab moves nothing here. [asList]: the plain list of everything (old hosts, and "+N more").
     */
    private fun moves(tab: String?, asList: Boolean = false): Boolean {
        val v = deps.store.view.value
        val snap = v.snapshot ?: return false
        val all = snap.forCar()
        fun live(l: List<BoardSession>) = l.any { it.state == SessionState.NEEDS_INPUT || it.state == SessionState.WORKING }
        val rows = if (v.error != null) limit - 1 else limit
        if (asList) return live(all.take(rows))
        if (!tabs) return live(all.take(limit))
        return when (val now = tab ?: CarLines.defaultTab(all)) {
            CarLines.TAB_ASK -> false
            CarLines.TAB_ALL -> live(gridPlan(all, v.error).shown)
            // nothing needs you: the "All clear" row's bot is the one moving picture there
            CarLines.TAB_NEEDS -> if (all.none { it.state == SessionState.NEEDS_INPUT }) all.isNotEmpty() else true
            else -> live(CarLines.forTab(now, all).take(rows))
        }
    }

    /** The sessions the grid gives a tile of their own (the rest fold into "N idle" or "+N more"). */
    private class GridPlan(val max: Int, val idle: List<BoardSession>, val fold: Boolean, val tiles: List<BoardSession>, val shown: List<BoardSession>)

    private fun gridPlan(all: List<BoardSession>, error: String?): GridPlan {
        val max = carContext.gridLimit() - if (error != null) 1 else 0
        val idle = all.filter { it.state != SessionState.NEEDS_INPUT && it.state != SessionState.WORKING }
        val fold = idle.size >= 2 && all.size > idle.size
        val tiles = if (fold) all - idle.toSet() else all
        return GridPlan(max, idle, fold, tiles, tiles.take(CarLines.gridShown(tiles.size + if (fold) 1 else 0, max).coerceAtMost(tiles.size)))
    }

    init {
        lifecycle.addObserver(object : DefaultLifecycleObserver {
            override fun onStart(owner: LifecycleOwner) {
                watch = lifecycleScope.launch {
                    deps.store.view.collect { if (signature() != shown) { motion.touched(); invalidate() } }
                }
            }

            override fun onStop(owner: LifecycleOwner) {
                watch?.cancel()
            }
        })
    }

    // a stale pick (the tab emptied) is kept: an empty tab says "Nothing needs you", which is the answer
    private fun active(snap: BoardSnapshot): String = picked ?: CarLines.defaultTab(snap.forCar())

    /** What the template would show; a poll that changes nothing on screen does not redraw (the host rate-limits redraws). */
    private fun signature(): Any {
        val v = deps.store.view.value
        val snap = v.snapshot ?: return listOf(v.loading, v.error)
        val all = snap.forCar()
        return listOf(
            v.error != null, active(snap), all.count { it.state == SessionState.NEEDS_INPUT }, all.count { it.state == SessionState.WORKING },
            all.take(limit).map { listOf(it.tmux, it.state, it.title, CarLines.glance(it), CarLines.since(it, snap.now), CarLines.workingClock(it, snap.now), CarLines.doingLine(it)) },
            CarLines.allClear(all, snap.now),
        )
    }

    override fun onGetTemplate(): Template {
        shown = signature()
        val v = deps.store.view.value
        val snap = v.snapshot
        if (snap == null) {
            if (v.error == null) {
                return ListTemplate.Builder().setTitle(TITLE).setHeaderAction(Action.APP_ICON).setLoading(true).build()
            }
            return MessageTemplate.Builder(v.error)
                .setIcon(CarArt.icon(CarArt.offline(CarArt.HERO)))
                .setTitle(TITLE)
                .setHeaderAction(Action.APP_ICON)
                .addAction(Action.Builder().setTitle("Try again").setOnClickListener {
                    deps.store.set(v.copy(loading = true, error = null))
                    lifecycleScope.launch { deps.store.refresh() }
                }.build())
                .build()
        }
        return if (tabs) tabTemplate(snap, v.error) else listTemplate(snap, v.error)
    }

    // ---------------------------------------------------------------- API 6+: tabs
    private fun tabTemplate(snap: BoardSnapshot, error: String?): Template {
        val all = snap.forCar()
        val needs = all.count { it.state == SessionState.NEEDS_INPUT }
        val working = all.count { it.state == SessionState.WORKING }
        val now = active(snap)
        fun tab(id: String, title: String, icon: Int, tint: CarColor? = null) =
            Tab.Builder().setTitle(title).setContentId(id).setIcon(carContext.icon(icon, tint)).build()
        val b = TabTemplate.Builder(object : TabTemplate.TabCallback {
            override fun onTabSelected(tabContentId: String) {
                picked = tabContentId
                invalidate()
            }
        })
            .setHeaderAction(Action.APP_ICON)
            .addTab(tab(CarLines.TAB_NEEDS, if (needs > 0) "Needs you $needs" else "Needs you", R.drawable.ic_tab_needs, if (needs > 0) CarColor.RED else null))
            .addTab(tab(CarLines.TAB_WORKING, if (working > 0) "Working $working" else "Working", R.drawable.ic_tab_working))
            .addTab(tab(CarLines.TAB_ALL, "All", R.drawable.ic_tab_all))
            .addTab(tab(CarLines.TAB_ASK, "Ask", R.drawable.ic_tab_ask))
        val content: Template = when (now) {
            CarLines.TAB_ASK -> askPane()
            CarLines.TAB_ALL -> gridFor(all, snap.now, error)
            else -> listFor(now, all, snap.now, error, withTitle = false, frame = motion.frame)
        }
        return b.setTabContents(TabContents.Builder(content).build()).setActiveTabContentId(now).build()
    }

    /** The home grid: a tile per session, Needs you first: the avatar (state ring), its name, one line (what it needs / its clock). */
    @OptIn(markerClass = [ExperimentalCarApi::class]) // the tile's red dot (Badge) is an experimental car API
    private fun gridFor(all: List<BoardSession>, now: Double, error: String?): Template {
        val items = ItemList.Builder().setNoItemsMessage(CarLines.emptyMessage(CarLines.TAB_ALL))
        val plan = gridPlan(all, error)
        val max = plan.max; val idle = plan.idle; val fold = plan.fold; val tiles = plan.tiles
        if (error != null) items.addItem(GridItem.Builder().setTitle("Offline").setText(coloured("Last known", CarColor.YELLOW))
            .setImage(CarArt.icon(CarArt.offline(CarArt.GRID)), GridItem.IMAGE_TYPE_LARGE).build())
        // Needs you and Working get a tile each; two or more idle ones fold into one "N idle" tile (the list has them all)
        val shownN = plan.shown.size
        for (s in plan.shown) {
            val b = GridItem.Builder().setTitle(clip(s.title, 22)).setText(CarLines.tileLine(s, now))
            val badge = if (s.state == SessionState.NEEDS_INPUT) Badge.Builder().setHasDot(true).setBackgroundColor(CarColor.RED).build() else null
            // the host draws its own red dot in the picture's corner (the badge), so the picture leaves its "!" bubble out
            if (badge != null) b.setImage(CarArt.icon(s, CarArt.GRID, motion.frame, bubble = false), GridItem.IMAGE_TYPE_LARGE, badge)
            else b.setImage(CarArt.icon(s, CarArt.GRID, motion.frame), GridItem.IMAGE_TYPE_LARGE)
            items.addItem(b.setOnClickListener { screenManager.push(SessionScreen(carContext, deps, s.tmux)) }.build())
        }
        if (fold && shownN == tiles.size && tiles.size + 1 <= max) items.addItem(GridItem.Builder().setTitle("${idle.size} idle").setText("See the list")
            .setImage(CarArt.icon(CarArt.group(CarArt.GRID)), GridItem.IMAGE_TYPE_LARGE)
            .setOnClickListener { screenManager.push(AllListScreen()) }.build())
        else if (shownN < all.size) items.addItem(GridItem.Builder().setTitle("+${all.size - shownN} more").setText("See the list")
            .setImage(CarArt.icon(CarArt.group(CarArt.GRID, plus = true)), GridItem.IMAGE_TYPE_LARGE)
            .setOnClickListener { screenManager.push(AllListScreen()) }.build())
        return GridTemplate.Builder().setItemSize(GridTemplate.ITEM_SIZE_LARGE).setSingleList(items.build()).build()
    }

    /** Every session as a list: where "+N more" on the grid leads, so no session is ever hidden. */
    private inner class AllListScreen : Screen(carContext) {
        private val listMotion = CarMotion(this, CarMotion.LIST_MS, { deps.motionOn(carContext) }) { moves(CarLines.TAB_ALL, asList = true) }

        init {
            lifecycle.addObserver(object : DefaultLifecycleObserver {
                private var w: Job? = null
                override fun onStart(owner: LifecycleOwner) { w = lifecycleScope.launch { deps.store.view.collect { listMotion.touched(); invalidate() } } }
                override fun onStop(owner: LifecycleOwner) { w?.cancel() }
            })
        }

        override fun onGetTemplate(): Template {
            val v = deps.store.view.value
            val snap = v.snapshot ?: return ListTemplate.Builder().setTitle("All sessions").setHeaderAction(Action.BACK).setLoading(true).build()
            return ListTemplate.Builder().setTitle("All sessions").setHeaderAction(Action.BACK)
                .setSingleList(itemList(CarLines.TAB_ALL, snap.forCar(), snap.now, v.error, listMotion.frame)).build()
        }
    }

    // No title line (it pushed the button off the bottom of a real car screen): the prompt, then the version as one quiet line.
    private fun askPane(): Template = MessageTemplate.Builder(askText())
        .setIcon(CarArt.icon(CarArt.listening(CarArt.GRID)))
        .addAction(
            Action.Builder().setTitle("Ask Claude Control").setIcon(carContext.icon(R.drawable.ic_mic))
                .setBackgroundColor(CarColor.PRIMARY)
                .setFlags(Action.FLAG_PRIMARY)
                .setOnClickListener { screenManager.push(TalkScreen(carContext, deps, null, "Claude Control")) }.build())
        .build()

    private fun askText(): CarText {
        val v = "v" + app.claudecontrol.phone.BoardActivity.appVersion(carContext)
        val head = "Say what to do. Try “ETA for remote-browser”.\n"
        val sp = SpannableString(head + v)
        if (colourSpans) sp.setSpan(ForegroundCarColorSpan.create(CarColor.createCustom(0xFF8A9199.toInt(), 0xFF6B737B.toInt())),
            head.length, sp.length, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE)
        return CarText.create(sp)
    }

    // ---------------------------------------------------------------- API 2-5: one list
    private fun listTemplate(snap: BoardSnapshot, error: String?): Template {
        val all = snap.forCar()
        val title = when {
            error != null -> "Offline: last known"
            all.size > limit -> "$SHORT: $limit of ${all.size}"
            snap.needs > 0 -> "$SHORT: ${snap.needs} need you"
            else -> TITLE
        }
        val ask = Action.Builder().setTitle("Ask").setIcon(carContext.icon(R.drawable.ic_mic))
            .setOnClickListener { screenManager.push(TalkScreen(carContext, deps, null, "Claude Control")) }.build()
        return ListTemplate.Builder()
            .setTitle(title)
            .setHeaderAction(Action.APP_ICON)
            .setActionStrip(ActionStrip.Builder().addAction(ask).build())
            .setSingleList(itemList(CarLines.TAB_ALL, all, snap.now, null, motion.frame))
            .build()
    }

    private fun listFor(tab: String, all: List<BoardSession>, now: Double, error: String?, withTitle: Boolean, frame: Int): ListTemplate {
        val b = ListTemplate.Builder().setSingleList(
            if (tab == CarLines.TAB_NEEDS && all.any { it.state != SessionState.NEEDS_INPUT } && all.none { it.state == SessionState.NEEDS_INPUT }) allClearList(all, now, error, frame)
            else itemList(tab, CarLines.forTab(tab, all), now, error, frame))
        if (withTitle) b.setTitle(TITLE).setHeaderAction(Action.APP_ICON)
        return b.build()
    }

    private fun itemList(tab: String, sessions: List<BoardSession>, now: Double, error: String?, frame: Int): ItemList {
        val items = ItemList.Builder().setNoItemsMessage(CarLines.emptyMessage(tab))
        if (error != null) items.addItem(offlineRow())
        for (s in sessions.take(if (error != null) limit - 1 else limit)) items.addItem(row(s, now, tab == CarLines.TAB_ALL, frame))
        return items.build()
    }

    /** Nothing needs you: a calm "All clear" row (tap: see what is working) and the way to ask, nothing else. No bulk actions. */
    private fun allClearList(all: List<BoardSession>, now: Double, error: String?, frame: Int): ItemList {
        val items = ItemList.Builder().setNoItemsMessage(CarLines.emptyMessage(CarLines.TAB_NEEDS))
        if (error != null) items.addItem(offlineRow())
        val working = all.any { it.state == SessionState.WORKING }
        val clear = Row.Builder().setTitle("All clear").addText("Nothing needs you")
            .addText(CarLines.counts(all) + CarLines.allClear(all, now).substringAfter(" · ", "").let { if (it.isBlank()) "" else " · $it" })
            .setImage(CarArt.icon(CarArt.allClear(CarArt.ROW, frame)), Row.IMAGE_TYPE_LARGE)
        if (working) clear.setOnClickListener { picked = CarLines.TAB_WORKING; invalidate() }
        items.addItem(clear.build())
        items.addItem(Row.Builder().setTitle("Ask Claude Control").addText("Say what to do, hands free")
            .setImage(CarArt.icon(CarArt.listening(CarArt.ROW)), Row.IMAGE_TYPE_LARGE)
            .setOnClickListener { screenManager.push(TalkScreen(carContext, deps, null, "Claude Control")) }.build())
        return items.build()
    }

    private fun offlineRow(): Row = Row.Builder()
        .setTitle("Offline: showing the last known")
        .addText(coloured("Is Tailscale on?", CarColor.YELLOW))
        .setImage(CarArt.icon(CarArt.offline(CarArt.ROW)), Row.IMAGE_TYPE_LARGE)
        .build()

    private fun coloured(text: String, colour: CarColor, upTo: Int = text.length): CarText {
        val sp = SpannableString(text)
        if (colourSpans) sp.setSpan(ForegroundCarColorSpan.create(colour), 0, upTo, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE)
        return CarText.create(sp)
    }

    private fun row(s: BoardSession, now: Double, withState: Boolean, frame: Int): Row {
        if (s.state == SessionState.WORKING && !withState) return workingRow(s, now, frame)
        val line = CarLines.glance(s)
        val first = when {
            withState && line.isNotBlank() -> s.state.words + " · " + line
            withState -> s.state.words
            else -> line
        }
        val upTo = if (withState) s.state.words.length else if (s.state == SessionState.NEEDS_INPUT) first.length else 0
        val b = Row.Builder()
            .setTitle(clip(s.title, 40))
            .addText(if (upTo > 0) coloured(first, s.state.colour(), upTo) else CarText.create(first))
        if (s.state == SessionState.NEEDS_INPUT && !withState) b.addText(CarLines.needDetail(s))
        else (if (s.state == SessionState.WORKING) CarLines.workingClock(s, now) else CarLines.since(s, now)).takeIf { it.isNotBlank() }?.let { b.addText(it) }
        return b.setImage(CarArt.icon(s, CarArt.ROW, frame), Row.IMAGE_TYPE_LARGE)
            .setOnClickListener { screenManager.push(SessionScreen(carContext, deps, s.tmux)) }
            .build()
    }

    /** Working tab: the name, what it is doing in 40 characters, and "Step 3/5 · ~18 min left" (or time in state). */
    private fun workingRow(s: BoardSession, now: Double, frame: Int): Row = Row.Builder()
        .setTitle(clip(s.title, 40))
        .addText(coloured(CarLines.doingLine(s), s.state.colour()))
        .addText(CarLines.workingClock(s, now))
        .setImage(CarArt.icon(s, CarArt.ROW, frame), Row.IMAGE_TYPE_LARGE)
        .setOnClickListener { screenManager.push(SessionScreen(carContext, deps, s.tmux)) }
        .build()

    companion object {
        /** The short name, for a car title that has room for a few words (the full one is on the phone). */
        const val SHORT = "Claude Control"
        const val TITLE = "$SHORT: Claude sessions"

        /** Tests turn this off only to serialise templates under Robolectric, whose instrumented
         *  CharacterStyle carries an extra field the car serialiser refuses (a test artefact, not a car one). */
        internal var colourSpans = true

        /** The one line under a session's name: what it waits for, what it is doing, or what it last said. */
        fun line(s: BoardSession): String = CarLines.glance(s)
    }
}
