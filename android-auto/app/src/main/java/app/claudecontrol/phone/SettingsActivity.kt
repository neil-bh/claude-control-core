package app.claudecontrol.phone

import android.Manifest
import android.app.AlertDialog
import android.content.Intent
import android.net.Uri
import android.os.Bundle
import android.provider.Settings
import android.text.InputType
import android.view.ViewGroup.LayoutParams.MATCH_PARENT
import android.view.ViewGroup.LayoutParams.WRAP_CONTENT
import android.widget.Button
import android.widget.EditText
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.Switch
import android.widget.TextView
import android.view.View
import androidx.activity.ComponentActivity
import androidx.activity.result.contract.ActivityResultContracts
import androidx.core.view.ViewCompat
import androidx.core.view.WindowCompat
import androidx.lifecycle.lifecycleScope
import kotlinx.coroutines.launch
import app.claudecontrol.net.TailnetLine
import app.claudecontrol.net.Tailnet
import kotlinx.coroutines.withContext
import kotlinx.coroutines.isActive
import kotlinx.coroutines.delay
import kotlinx.coroutines.Job
import kotlinx.coroutines.Dispatchers
import app.claudecontrol.Compat
import app.claudecontrol.Prefs
import app.claudecontrol.R
import app.claudecontrol.SetupLink
import app.claudecontrol.api.BoardApi
import app.claudecontrol.auth.AuthApi
import app.claudecontrol.auth.DeviceAuth
import app.claudecontrol.api.BoardError
import app.claudecontrol.api.HttpBoardApi
import app.claudecontrol.usage.UsageNotifier
import app.claudecontrol.usage.UsageRefresh
import app.claudecontrol.usage.UsageSchedule
import app.claudecontrol.usage.UsageWidgets
import app.claudecontrol.update.AppReleases
import app.claudecontrol.update.Installer
import app.claudecontrol.update.UpdateError
import app.claudecontrol.update.UpdateSource
import app.claudecontrol.update.Updater
import app.claudecontrol.update.UpdateRoute

/**
 * Claude Control's settings (before the 1.0 app this screen was the whole app, "CC Companion"). It says which board
 * the app is linked to,
 * whether that board can be reached and whether the two fit together (Compat), with "Open Claude Control" to
 * go to the board itself. Below that, what the car needs set up: the voice, auto-send, the microphone.
 *
 * The board's "Set up the app" button opens this screen with a cccc://setup link (SetupLink). The link only
 * proposes an address: the screen shows it and asks, and nothing is saved until "Link" is tapped.
 */
class SettingsActivity : ComponentActivity() {
    private lateinit var prefs: Prefs
    private lateinit var url: EditText
    private lateinit var status: TextView
    /** Under the Board's Save button: "Saved.", setup-link answers, "Could not open". The Developer `status` is diagnostics only. */
    private lateinit var boardNote: TextView
    /** Under the Update button in About: download progress, checks and errors. */
    private lateinit var updateNote: TextView
    private lateinit var linked: TextView
    private lateinit var fit: TextView
    private lateinit var update: Button
    private lateinit var openButton: Button
    private lateinit var headChip: AgentChip
    private lateinit var setupCard: LinearLayout
    private lateinit var setupSteps: TextView
    private lateinit var updateHow: TextView
    private lateinit var latestNote: TextView
    private lateinit var whatsNew: TextView
    private lateinit var signState: TextView
    private lateinit var signInButton: Button
    private lateinit var signOutButton: Button
    private val signInLauncher = registerForActivityResult(ActivityResultContracts.StartActivityForResult()) { r ->
        if (r.resultCode == SignInActivity.RESULT_WEB) openBoard("signin")
        showSignIn()
    }

    /** Signed-in state and the device's name (the stored one, or what the board says), never the token. */
    private fun showSignIn() {
        val s = DeviceAuth.store()
        val on = s?.signedIn == true
        signState.text = if (on) getString(R.string.signin_state_on, s?.name() ?: "this phone") else getString(R.string.signin_state_off)
        signInButton.visibility = if (on) View.GONE else View.VISIBLE
        signOutButton.visibility = if (on) View.VISIBLE else View.GONE
        if (on && s?.name() == null) lifecycleScope.launch {
            try {
                AuthApi({ prefs.boardUrl }).status().deviceName?.let { n ->
                    signState.text = getString(R.string.signin_state_on, n)
                    DeviceAuth.store()?.let { st -> st.token()?.let { t -> st.save(t, st.host() ?: "", n) } }
                }
            } catch (e: java.io.IOException) { /* keep the generic line */ }
        }
    }
    private var askedNotifications = false
    /** The build "Get the update" installs (from GitHub, or the board when GitHub is unavailable). */
    private var offer: AppReleases.Offer? = null
    private var asking: AlertDialog? = null

    private val askNotify = registerForActivityResult(ActivityResultContracts.RequestPermission()) {
        showSetup()
        UsageRefresh.redraw(this)
    }

    /** The column the screen is built into: [cur] is where rows are added (the current card, or the Developer panel). */
    private inner class Page(val col: LinearLayout, val pad: Int) {
        var cur: LinearLayout = col
        val cards = mutableListOf<View>()

        fun label(text: String, top: Boolean = true) = TextView(this@SettingsActivity).apply {
            this.text = text
            textSize = if (top) 14f else 13f
            setTextColor(Ui.colour(this@SettingsActivity, if (top) R.color.cc_text else R.color.cc_muted))
            if (top) setPadding(0, pad, 0, pad / 4) else setPadding(0, pad / 8, 0, 0)
        }.also { cur.addView(it) }

        /** Each feature is a section; a new one is another section() and its rows. */
        fun section(title: Int): TextView {
            val h = Ui.heading(this@SettingsActivity, getString(title))
            col.addView(h)
            val card = Ui.card(this@SettingsActivity)
            col.addView(card, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT))
            cur = card
            cards += card
            return h
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        prefs = Prefs(this)
        val pad = (16 * resources.displayMetrics.density).toInt()
        WindowCompat.setDecorFitsSystemWindows(window, false)
        val page = Page(LinearLayout(this).apply { orientation = LinearLayout.VERTICAL; setPadding(pad, pad, pad, pad * 2) }, pad)
        buildHeader(page, savedInstanceState == null)
        val setupGo = buildSetupCard(page)
        buildBoardSection(page)
        buildConnectionSection(page)
        buildSignInSection(page)
        buildSettingsSection(page)
        buildDeveloperSection(page)
        buildAboutSection(page)

        // one main button per card; every other button is a quiet text action
        val mainButtons = setOf<Button>(openButton, update, setupGo, signInButton)
        fun styleButtons(v: View) {
            if (v is Switch) { v.minHeight = Ui.dp(this, 48); v.minimumHeight = Ui.dp(this, 48) }
            if (v is Button) {
                if (v in mainButtons) Ui.style(v, true) else Ui.quiet(v)
                return
            }
            if (v is android.view.ViewGroup) for (i in 0 until v.childCount) styleButtons(v.getChildAt(i))
        }
        styleButtons(page.col)
        val scroll = ScrollView(this).apply { addView(page.col); clipToPadding = false }
        Ui.fitSystemBars(scroll)
        setContentView(scroll)
        Ui.barIcons(window, scroll, !Ui.isNight(this))
        if (savedInstanceState == null) Ui.cascade(page.cards)
        showLinked()
        showSetup()
        // a link is acted on once: not again when the screen is rebuilt (rotation)
        val link = if (savedInstanceState == null) setupLink(intent) else null
        if (link != null) propose(link) else test()
    }

    private fun buildHeader(page: Page, firstShow: Boolean) {
        val pad = page.pad
        val head = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL; gravity = android.view.Gravity.CENTER_VERTICAL }
        val side = (48 * resources.displayMetrics.density).toInt()
        head.addView(Ui.iconButton(this, R.drawable.ic_back, getString(R.string.back)) { finish() }, LinearLayout.LayoutParams(side, side).apply { marginStart = -pad / 2 })
        head.addView(Ui.text(this, getString(R.string.settings_device), R.style.CcText_Display).apply {
            ViewCompat.setAccessibilityHeading(this, true)
        }, LinearLayout.LayoutParams(0, WRAP_CONTENT, 1f))
        // the live status of the agents, quiet until the board has been asked
        headChip = AgentChip(this)
        head.addView(headChip)
        page.cur.addView(head)
        if (firstShow) Ui.headerIn(head)
    }

    /** First run: three steps with their state, until all are done. Returns its main button. */
    private fun buildSetupCard(page: Page): Button {
        val pad = page.pad
        setupCard = Ui.card(this)
        setupCard.addView(Ui.body(this, getString(R.string.setup_title), 17f).apply {
            setTypeface(typeface, android.graphics.Typeface.BOLD); ViewCompat.setAccessibilityHeading(this, true) })
        setupSteps = Ui.body(this, "", 14f).apply { setPadding(0, pad / 2, 0, pad / 2) }
        setupCard.addView(setupSteps)
        val setupGo = Button(this).apply {
            text = getString(R.string.setup_go)
            setOnClickListener { prefs.needsAlerts = true; usageChanged(true); recreate() }
        }
        setupCard.addView(setupGo)
        page.col.addView(setupCard, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT).apply { topMargin = pad })
        page.cards += setupCard
        return setupGo
    }

    /** Board: what it is linked to, and its address. */
    private fun buildBoardSection(page: Page) {
        page.section(R.string.section_board)
        val cur = page.cur
        page.label(getString(R.string.companion_of))
        linked = TextView(this).apply { textSize = 16f; setTextIsSelectable(true) }
        cur.addView(linked)
        openButton = Button(this).apply {
            text = getString(R.string.open_board)
            setOnClickListener { openBoard("") }
        }
        cur.addView(openButton, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT).apply { topMargin = page.pad / 2 })
        page.label(getString(R.string.board_url))
        url = EditText(this).apply {
            setText(prefs.boardUrl)
            inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_URI
            setSingleLine()
        }
        cur.addView(url, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT))
        cur.addView(Button(this).apply {
            text = getString(R.string.save)
            setOnClickListener { saveUrl(); boardNote.text = "Saved."; showLinked(); test() }
        })
        boardNote = page.label("", top = false)
        boardNote.setTextIsSelectable(true)
    }

    private lateinit var tailState: TextView
    private lateinit var tailSignIn: Button
    private lateinit var tailSignOut: Button
    private var tailWatch: Job? = null
    private var tailUrl: String? = null

    /** Connection: the Tailscale built into the app. Off, the phone's Tailscale app is what connects. */
    private fun buildConnectionSection(page: Page) {
        page.section(R.string.section_connection)
        val cur = page.cur
        @Suppress("UseSwitchCompatOrMaterialCode")
        val use = Switch(this).apply {
            text = getString(R.string.tailnet_switch)
            textSize = 16f
            setTextColor(Ui.colour(this@SettingsActivity, R.color.cc_text))
            isChecked = prefs.builtInTailscale
            setOnCheckedChangeListener { _, on ->
                prefs.builtInTailscale = on
                if (!on) Thread { Tailnet.stop() }.start() // it can take seconds
                watchTailnet()
            }
        }
        cur.addView(use, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT))
        page.label(getString(R.string.tailnet_about), top = false)
        tailState = page.label("", top = false)
        tailSignIn = Button(this).apply {
            text = getString(R.string.tailnet_sign_in)
            visibility = View.GONE
            setOnClickListener {
                tailUrl?.let {
                    try { startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(it))) }
                    catch (e: android.content.ActivityNotFoundException) { tailState.text = getString(R.string.tailnet_no_browser) }
                }
            }
        }
        cur.addView(tailSignIn)
        tailSignOut = Button(this).apply {
            text = getString(R.string.tailnet_sign_out)
            visibility = View.GONE
            setOnClickListener {
                AlertDialog.Builder(this@SettingsActivity)
                    .setMessage(R.string.tailnet_sign_out_ask)
                    .setPositiveButton(R.string.tailnet_sign_out) { _, _ -> lifecycleScope.launch { withContext(Dispatchers.IO) { runCatching { Tailnet.logout() } } } }
                    .setNegativeButton(android.R.string.cancel, null)
                    .show()
            }
        }
        cur.addView(tailSignOut)
        // links to shared files: Android 12+ hands them to the app only once the person allows it
        linksState = page.label("", top = false)
        linksButton = Button(this).apply {
            text = getString(R.string.links_button)
            setOnClickListener { AppLinks.openSettings(this@SettingsActivity) }
        }
        cur.addView(linksButton)
        showLinks()
    }

    private lateinit var linksState: TextView
    private lateinit var linksButton: Button

    private fun showLinks() {
        val on = AppLinks.on(this)
        linksState.text = if (on == true) getString(R.string.links_on) else getString(R.string.links_off, AppLinks.host)
        linksState.visibility = if (on == null) View.GONE else View.VISIBLE
        linksButton.visibility = if (on == null) View.GONE else View.VISIBLE
    }

    /** Keep the line under the switch true while the screen is up. */
    private fun watchTailnet() {
        tailWatch?.cancel()
        tailSignIn.visibility = View.GONE
        tailSignOut.visibility = View.GONE
        tailState.text = ""
        if (!prefs.builtInTailscale) return
        tailState.text = getString(R.string.tailnet_starting)
        tailWatch = lifecycleScope.launch {
            if (!withContext(Dispatchers.IO) { Tailnet.ensureStarted() }) {
                tailState.text = getString(R.string.tailnet_failed)
                return@launch
            }
            var waited = 0
            while (isActive) {
                val s = withContext(Dispatchers.IO) { Tailnet.status() }
                tailUrl = s.authUrl
                tailState.text = TailnetLine.of(s)
                tailSignIn.visibility = if (s.needsSignIn) View.VISIBLE else View.GONE
                tailSignOut.visibility = if (s.running) View.VISIBLE else View.GONE
                if (s.state == "NeedsLogin" && !s.needsSignIn && waited % 5 == 3) withContext(Dispatchers.IO) { runCatching { Tailnet.login() } }
                waited++
                delay(2000)
            }
        }
    }

    override fun onStart() {
        super.onStart()
        Tailnet.hold(true)
    }

    override fun onStop() {
        Tailnet.hold(false)
        tailWatch?.cancel()
        super.onStop()
    }

    /** Sign-in: this phone's token for the board's sign-in; the token itself is never shown. */
    private fun buildSignInSection(page: Page) {
        page.section(R.string.section_signin)
        val cur = page.cur
        signState = page.label("", top = false)
        signState.setTextIsSelectable(true)
        signInButton = Button(this).apply {
            text = getString(R.string.signin_in)
            setOnClickListener { signInLauncher.launch(Intent(this@SettingsActivity, SignInActivity::class.java)) }
        }
        cur.addView(signInButton)
        signOutButton = Button(this).apply {
            text = getString(R.string.signin_out)
            setOnClickListener {
                DeviceAuth.signOut()
                WebCookie.expire(prefs.boardUrl)
                showSignIn()
                signState.text = getString(R.string.signin_out_done)
            }
        }
        cur.addView(signOutButton)
        showSignIn()
    }

    /** Everything else (alerts, voice, the car, widgets, the usage switches) is on the board's own Settings page. */
    private fun buildSettingsSection(page: Page) {
        page.section(R.string.section_settings)
        page.label(getString(R.string.settings_moved), top = false)
        page.cur.addView(Button(this).apply {
            text = getString(R.string.settings_open_web)
            setOnClickListener { startActivity(BoardActivity.settingsIntent(this@SettingsActivity, prefs)); finish() }
        })
    }

    /** Developer: diagnostics (the checks that used to sit among the settings), folded away until asked for. */
    private fun buildDeveloperSection(page: Page) {
        page.section(R.string.section_developer)
        val devHost = page.cur
        val dev = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL; visibility = View.GONE }
        val devRow = Ui.body(this, getString(R.string.developer_show), 15f).apply {
            setTextColor(Ui.colour(this@SettingsActivity, R.color.cc_accent))
            minHeight = Ui.dp(this@SettingsActivity, 48)
            gravity = android.view.Gravity.CENTER_VERTICAL
            isClickable = true
            isFocusable = true
            setOnClickListener {
                val open = dev.visibility != View.VISIBLE
                dev.visibility = if (open) View.VISIBLE else View.GONE
                text = getString(if (open) R.string.developer_hide else R.string.developer_show)
            }
        }
        devHost.addView(devRow, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT))
        devHost.addView(dev, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT))
        page.cur = dev
        dev.addView(Button(this).apply {
            text = getString(R.string.test_connection)
            setOnClickListener { saveUrl(); test() }
        }, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT).apply { topMargin = page.pad / 2 })
        status = page.label("", top = false)
        status.setTextIsSelectable(true)
        fit = TextView(this).apply { textSize = 13f; setTextColor(Ui.colour(this@SettingsActivity, R.color.cc_muted)) }
        dev.addView(fit)
    }

    /** About: version, the one update action, what's new, the other apps, licences. */
    private fun buildAboutSection(page: Page) {
        val pad = page.pad
        page.section(R.string.section_about)
        val cur = page.cur
        cur.addView(Ui.body(this, getString(R.string.app_name) + " " + appVersion().first + " · " + getString(R.string.publisher), 16f))
        latestNote = Ui.body(this, getString(R.string.latest_version_ok), 14f, muted = true).apply { visibility = View.GONE; setPadding(0, pad / 4, 0, 0) }
        cur.addView(latestNote)
        update = Button(this).apply {
            text = getString(R.string.get_update)
            visibility = View.GONE
            setOnClickListener { offer?.let { getUpdate(it) } ?: openBoard("#companion") }
        }
        cur.addView(update)
        updateNote = TextView(this).apply { textSize = 13f; visibility = View.GONE; setTextIsSelectable(true) }
        cur.addView(updateNote)
        updateHow = TextView(this).apply { textSize = 13f; visibility = View.GONE }
        cur.addView(updateHow)
        whatsNew = Ui.body(this, "", 13f, muted = true).apply { visibility = View.GONE; setPadding(0, pad / 2, 0, 0) }
        cur.addView(Button(this).apply {
            text = getString(R.string.apps_whats_new)
            setOnClickListener { toggleWhatsNew() }
        })
        cur.addView(whatsNew)
        cur.addView(Button(this).apply {
            text = getString(R.string.apps_open)
            setOnClickListener { startActivity(Intent(this@SettingsActivity, AppsActivity::class.java)) }
        })
        page.label(getString(R.string.licences), top = false)
        // the One Development signature: the gold badge (a circle on its own dark disc, so it reads in light mode too) and the name as text
        cur.addView(LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = android.view.Gravity.CENTER_VERTICAL
            setPadding(0, pad, 0, 0)
            addView(ImageView(this@SettingsActivity).apply {
                setImageResource(R.drawable.one_development)
                background = android.graphics.drawable.GradientDrawable().apply { shape = android.graphics.drawable.GradientDrawable.OVAL; setColor(0xFF070707.toInt()) }
                contentDescription = getString(R.string.publisher)
            }, LinearLayout.LayoutParams(Ui.dp(this@SettingsActivity, 40), Ui.dp(this@SettingsActivity, 40)))
            addView(Ui.body(this@SettingsActivity, getString(R.string.publisher), 14f).apply { setPadding(Ui.dp(this@SettingsActivity, 12), 0, 0, 0) })
        })
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        setupLink(intent)?.let(::propose)
    }

    override fun onDestroy() {
        asking?.dismiss()
        asking = null
        super.onDestroy()
    }

    private fun setupLink(i: Intent?): String? =
        i?.takeIf { it.action == Intent.ACTION_VIEW }?.dataString?.takeIf { it.startsWith(SetupLink.SCHEME + ":", ignoreCase = true) }

    /** A setup link arrived. It may be from anywhere, so: refuse what is not a plain https board address, and
     *  for the rest show the address and ask. Only "Link" saves it. */
    private fun propose(link: String) {
        when (val r = SetupLink.parse(link)) {
            is SetupLink.Refused -> boardNote.text = r.why + " Nothing was changed."
            is SetupLink.Proposal -> {
                if (r.url == prefs.boardUrl) {
                    boardNote.text = "Already linked to ${r.host}."
                    test()
                    return
                }
                asking?.dismiss()
                asking = AlertDialog.Builder(this)
                    .setTitle(R.string.link_title)
                    .setMessage(r.words(prefs.boardUrl))
                    .setCancelable(true)
                    .setNegativeButton(R.string.link_no) { _, _ -> boardNote.text = "Not linked. Still using ${prefs.boardUrl}" }
                    .setPositiveButton(R.string.link_yes) { _, _ ->
                        prefs.boardUrl = r.url
                        url.setText(prefs.boardUrl)
                        showLinked()
                        test()
                    }
                    .setOnCancelListener { boardNote.text = "Not linked. Still using ${prefs.boardUrl}" }
                    .show()
            }
        }
    }

    private fun showLinked() {
        showSetup()
        linked.text = "Claude Control at " + boardHost()
        fit.text = ""
        showOffer(null)
    }

    /** The one update row in About: "Update to x" when a newer build is published, else (once checked) "You are on the latest version". */
    private fun showOffer(o: AppReleases.Offer?, checked: Boolean = false) {
        offer = o
        update.visibility = if (o != null) View.VISIBLE else View.GONE
        updateHow.visibility = update.visibility
        latestNote.visibility = if (o == null && checked) View.VISIBLE else View.GONE
        if (o != null) updateHow.text = UpdateRoute.explain(route())
        update.text = if (o != null) getString(R.string.update_to, o.version) else getString(R.string.get_update)
    }

    /** About > What's new: the newest entry of this app's changelog, inline (the other apps' notes sit under Details on Apps). */
    private fun toggleWhatsNew() {
        if (whatsNew.visibility == View.VISIBLE) { whatsNew.visibility = View.GONE; return }
        whatsNew.visibility = View.VISIBLE
        whatsNew.text = getString(R.string.apps_checking)
        lifecycleScope.launch {
            val e = try { AppsActivity.feedFor().notes(app.claudecontrol.update.Family.APPS.first { it.self }).firstOrNull() } catch (x: Exception) { null }
            whatsNew.text = if (e == null) getString(R.string.apps_no_notes)
            else "${e.version}${if (e.date.isNotBlank()) " · " + e.date else ""}\n${e.title}" + e.notes.joinToString("") { "\n• $it" }
        }
    }

    /** How "Get the update" will install: through UnknownAuto when it is on the phone (UpdateRoute). */
    private fun route(): UpdateRoute.Route = UpdateRoute.choose(unknownAutoPresent(this), canInstall(this))

    /**
     * Download [o], check its size and SHA-256 (Updater), then install it. When UnknownAuto is on the phone the
     * checked APK is handed to it (so Android Auto keeps listing the app); only without it does the app hand the APK
     * to Android's installer itself, which asks to confirm.
     */
    private fun getUpdate(o: AppReleases.Offer) {
        val r = route()
        if (r == UpdateRoute.Route.ASK_PERMISSION) {
            setUpdateNote("First allow Claude Control to install apps (Android asks once, on the screen that opens now), then tap Update again. " + UpdateRoute.explain(r))
            try { Installer.askPermission(this) } catch (e: Exception) { setUpdateNote("Allow Claude Control to install apps in Settings › Apps › Special app access › Install unknown apps, then tap Update again.") }
            return
        }
        update.isEnabled = false
        setUpdateNote("Downloading ${o.version} from ${o.from} …")
        val src = releasesFor()
        lifecycleScope.launch {
            try {
                val apk = src.download(o, java.io.File(cacheDir, "updates"))
                if (r == UpdateRoute.Route.THROUGH_UNKNOWN_AUTO) {
                    setUpdateNote("Downloaded ${o.version} from ${o.from} and checked its SHA-256. UnknownAuto opens with it: tap Install there. " + UpdateRoute.explain(r))
                    giveToUnknownAuto(this@SettingsActivity, apk)
                } else {
                    setUpdateNote("Downloaded ${o.version} from ${o.from} and checked its SHA-256. Android will ask you to confirm the update. " + UpdateRoute.explain(r))
                    installApk(this@SettingsActivity, apk)
                }
            } catch (e: UpdateError) {
                setUpdateNote(e.message)
            } catch (e: Exception) {
                setUpdateNote("The update could not be installed: ${e.message ?: "no reason given"}")
            } finally {
                update.isEnabled = true
            }
        }
    }

    private fun setUpdateNote(s: String?) {
        updateNote.text = s ?: ""
        updateNote.visibility = if (s.isNullOrBlank()) View.GONE else View.VISIBLE
    }

    private fun boardHost(): String = try { Uri.parse(prefs.boardUrl).host ?: prefs.boardUrl } catch (e: Exception) { prefs.boardUrl }

    /** The board itself, in this app (before, the browser). [fragment] "#companion" opens its app sheet. */
    private fun openBoard(fragment: String) {
        try {
            startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(prefs.boardUrl + fragment), this, BoardActivity::class.java)
                .addFlags(Intent.FLAG_ACTIVITY_CLEAR_TOP))
        } catch (e: Exception) {
            boardNote.text = "Could not open ${prefs.boardUrl}"
        }
    }

    private fun appVersion(): Pair<String, Int> = try {
        val p = packageManager.getPackageInfo(packageName, 0)
        (p.versionName ?: "0") to p.longVersionCode.toInt()
    } catch (e: Exception) {
        "0" to 0
    }

    override fun onResume() {
        super.onResume()
        watchTailnet()
        showLinks()
        showSignIn()
        showSetup()
        // the screen is on and someone is looking: a fresh reading, and the minute chain if that is chosen
        if (UsageSchedule.wanted(prefs, UsageWidgets.count(this))) refreshUsage()
    }

    /** A usage switch changed: ask for notifications if one needs them, fix the schedule, refresh or redraw. */
    private fun usageChanged(on: Boolean) {
        if (PermissionAsks.usageNeedsNotifications(this, prefs, on)) askNotifications()
        UsageSchedule.apply(this)
        if (on) refreshUsage() else UsageRefresh.redraw(this)
    }

    private fun askNotifications() {
        if (PermissionAsks.notifications(this, askedNotifications) { askNotify.launch(Manifest.permission.POST_NOTIFICATIONS) }) askedNotifications = true
    }

    /** The first-run card: which of the three steps are done; it goes away when all are. */
    private fun showSetup() {
        if (!::setupCard.isInitialized) return
        val a = prefs.linked
        val b = UsageNotifier.allowed(this)
        val c = prefs.needsAlerts && b
        fun mark(ok: Boolean, s: Int) = (if (ok) "✓ " else "○ ") + getString(s)
        setupSteps.text = listOf(mark(a, R.string.setup_link), mark(b, R.string.setup_notify), mark(c, R.string.setup_alerts)).joinToString("\n")
        setupCard.visibility = if (a && b && c) View.GONE else View.VISIBLE
    }

    private fun refreshUsage() {
        val api = apiFor { prefs.boardUrl }
        lifecycleScope.launch {
            try { UsageRefresh.run(this@SettingsActivity, api = api) } catch (e: Exception) { /* kept in prefs */ }
            UsageSchedule.afterRun(this@SettingsActivity, "screen")
        }
    }

    private fun saveUrl() {
        prefs.boardUrl = url.text.toString()
        url.setText(prefs.boardUrl)
    }

    private fun test() {
        status.text = "Testing ${prefs.boardUrl} …"
        // one address for the whole test: if it changes meanwhile, this test must not speak for the new one
        val asked = prefs.boardUrl
        val api = apiFor { asked }
        lifecycleScope.launch {
            val lines = mutableListOf<String>()
            var reach = "not reachable"
            try {
                val me = api.whoami()
                // the board knows this phone as its owner: that address is now the linked one, even if never saved
                if (me.allowed && !prefs.linked && asked == prefs.boardUrl) prefs.boardUrl = asked
                reach = if (me.allowed) "reachable, you are its owner" else "reachable, but it does not know you as its owner"
                lines += if (me.allowed) "Claude Control: reached, you are the owner (${me.login})."
                else "Claude Control: reached, but controls are refused (signed in as ${me.login ?: "nobody"}). Use the Tailscale account that owns the server."
                val st = api.state()
                lines += "Sessions: ${st.sessions.size} (${st.needs} need you, ${st.working} working)."
                headChip.show(AgentStatus.words(st.working, st.needs), st.working > 0)
                val sp = api.speechStatus()
                lines += if (sp.up && sp.ready) "Speech service: running, ready."
                else if (sp.up) "Speech service: starting up (models loading)."
                else "Speech service: not running. Read-aloud will use the phone's voice; dictation will not work."
            } catch (e: BoardError) {
                lines += e.message ?: "Failed."
            } catch (e: Exception) {
                lines += "Failed: ${e.message}"
            }
            if (asked != prefs.boardUrl) return@launch // the address changed while this ran: a newer test will report
            status.text = lines.joinToString("\n")
            var boardInfo: app.claudecontrol.CompanionInfo? = null
            // companion check: does this app fit this board. Said honestly when the board cannot be asked.
            val (ver, code) = appVersion()
            try {
                val info = api.companion()
                if (asked != prefs.boardUrl) return@launch
                val f = Compat.judge(info, ver, code)
                linked.text = "Claude Control" + (info?.boardVersion?.takeIf { it.isNotBlank() }?.let { " $it" } ?: "") + " at " + boardHost() + "\n" + reach
                fit.text = f.words
                boardInfo = info
            } catch (e: Exception) {
                if (asked != prefs.boardUrl) return@launch
                linked.text = "Claude Control at " + boardHost() + "\n" + reach
                fit.text = if (reach == "not reachable") "Cannot check whether this app ($ver) and Claude Control fit together until it can be reached."
                else "Claude Control would not say whether this app ($ver) fits it: " + (e.message ?: "no reason given")
            }
            // updates come from the update feed on GitHub; the board's build only when GitHub is unavailable
            val gh = try { releasesFor().check() } catch (e: Exception) { AppReleases.Check.Unavailable("GitHub could not be asked") }
            if (asked != prefs.boardUrl) return@launch
            val p = AppReleases.pick(gh, boardInfo, asked, ver, code)
            fit.text = listOf(fit.text.toString(), "Updates: " + p.words).filter { it.isNotBlank() }.joinToString("\n")
            showOffer(p.offer, checked = p.offer == null && p.words.startsWith("Up to date"))
        }
    }

    companion object {
        /** How the screen reaches the board. Tests put a fake here so nothing leaves the machine. */
        @androidx.annotation.VisibleForTesting
        var apiFor: (() -> String) -> BoardApi = { base -> HttpBoardApi(base) }

        /** Where updates are checked and downloaded (GitHub, then the board). Tests put a fake here: never GitHub. */
        @androidx.annotation.VisibleForTesting
        var releasesFor: () -> UpdateSource = { Updater(HttpBoardApi.defaultClient()) }

        /** May this app install packages yet, and the install itself (Installer); fakes in tests. */
        @androidx.annotation.VisibleForTesting
        var canInstall: (android.content.Context) -> Boolean = { Installer.canInstall(it) }
        @androidx.annotation.VisibleForTesting
        var installApk: (android.content.Context, java.io.File) -> Unit = { c, f -> Installer.install(c, f) }
        /** is UnknownAuto on the phone, and handing it the checked APK (UpdateRoute); fakes in tests. */
        @androidx.annotation.VisibleForTesting
        var unknownAutoPresent: (android.content.Context) -> Boolean = { UpdateRoute.unknownAutoInstalled(it) }
        @androidx.annotation.VisibleForTesting
        var giveToUnknownAuto: (android.content.Context, java.io.File) -> Unit = { c, f -> UpdateRoute.handToUnknownAuto(c, f) }

        fun voiceName(v: String): String {
            val who = v.substringAfter('_').replaceFirstChar { it.uppercase() }
            val accent = when (v.take(2)) {
                "af" -> "American, female"; "am" -> "American, male"
                "bf" -> "British, female"; "bm" -> "British, male"
                else -> ""
            }
            return "$who ($accent)"
        }
    }
}
