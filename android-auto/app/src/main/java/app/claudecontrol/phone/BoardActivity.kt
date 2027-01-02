package app.claudecontrol.phone

import androidx.lifecycle.Lifecycle
import app.claudecontrol.web.TailnetWeb
import app.claudecontrol.net.Tailnet
import kotlinx.coroutines.isActive
import kotlinx.coroutines.delay
import kotlinx.coroutines.Job
import android.webkit.HttpAuthHandler
import android.Manifest
import android.annotation.SuppressLint
import android.content.ActivityNotFoundException
import android.content.Context
import android.content.Intent
import android.content.pm.ApplicationInfo
import android.content.pm.PackageManager
import android.graphics.Bitmap
import android.graphics.Color
import android.net.ConnectivityManager
import android.net.NetworkCapabilities
import android.net.Uri
import android.net.http.SslError
import android.os.Bundle
import android.view.Gravity
import android.view.MotionEvent
import android.view.View
import android.view.ViewGroup.LayoutParams.MATCH_PARENT
import android.view.ViewGroup.LayoutParams.WRAP_CONTENT
import android.webkit.CookieManager
import android.webkit.JavascriptInterface
import android.webkit.PermissionRequest
import android.webkit.RenderProcessGoneDetail
import android.webkit.SslErrorHandler
import android.webkit.ValueCallback
import android.webkit.WebChromeClient
import android.webkit.WebResourceError
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebSettings
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.FrameLayout
import android.widget.ProgressBar
import android.os.SystemClock
import android.widget.Toast
import androidx.activity.ComponentActivity
import androidx.activity.OnBackPressedCallback
import androidx.activity.result.contract.ActivityResultContracts
import androidx.lifecycle.lifecycleScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.async
import kotlinx.coroutines.launch
import kotlinx.coroutines.withTimeoutOrNull
import kotlinx.coroutines.withContext
import okhttp3.Request
import app.claudecontrol.api.HttpBoardApi
import app.claudecontrol.auth.AuthVerdict
import app.claudecontrol.auth.BioOutcome
import androidx.core.content.ContextCompat
import androidx.core.content.pm.ShortcutInfoCompat
import androidx.core.content.pm.ShortcutManagerCompat
import androidx.core.graphics.drawable.IconCompat
import androidx.core.view.ViewCompat
import androidx.core.view.WindowCompat
import androidx.core.view.WindowInsetsCompat
import app.claudecontrol.AppSettings
import app.claudecontrol.Prefs
import app.claudecontrol.usage.UsageNotifier
import app.claudecontrol.usage.UsageRefresh
import app.claudecontrol.usage.UsageSchedule
import app.claudecontrol.R
import app.claudecontrol.auth.DeviceAuth
import app.claudecontrol.auth.SignInFlow
import app.claudecontrol.web.BoardOrigin
import app.claudecontrol.web.LinkRouter
import app.claudecontrol.web.LoadProblem
import app.claudecontrol.web.ShareLink
import app.claudecontrol.wake.Wake
import app.claudecontrol.wake.WakeEstimate
import app.claudecontrol.wake.WakeInfo
import app.claudecontrol.wake.WakeStore
import app.claudecontrol.wake.WakeTap
import app.claudecontrol.web.WebPermissions

/**
 * Claude Control itself: the linked board, full screen, in the system WebView. This replaces the board's
 * installed web app (PWA) on Android, the way Claude Control for Windows replaced it on the PC.
 *
 * Only the board's origin loads here (LinkRouter); other links open outside. The board gets what the web app had:
 * the microphone (board origin only, WebPermissions), sound without a tap, uploads, downloads, storage that lasts,
 * Back that goes back. When the board cannot be loaded, a native page says why (LoadProblem) with the one button that
 * helps, Wake the Server when the server may be asleep. The Connection screen (SettingsActivity) opens from the launcher
 * icon's long-press menu, from that page, and from the page's own menu.
 */
class BoardActivity : ComponentActivity() {
    private lateinit var prefs: Prefs
    private lateinit var root: FrameLayout
    private lateinit var web: WebView
    private lateinit var bar: ProgressBar
    /** In place of the page when it cannot be shown: the connection's state and the one thing to press. */
    private lateinit var errorBox: View
    private lateinit var status: ConnectionView
    private lateinit var wake: WakeWait
    private var problem: LoadProblem.Problem? = null
    private lateinit var back: OnBackPressedCallback
    private var lastExitHintMs = 0L
    /** Where in the web view's history the page on screen was loaded; what comes after it, the page opened over itself. */
    private var documentAt = 0
    private var newDocument = false
    private lateinit var loading: LoadingView
    private lateinit var chip: AgentChip
    private lateinit var pullDot: PullIndicator
    private val pull by lazy { PullRefresh((64 * resources.displayMetrics.density).toInt(), (110 * resources.displayMetrics.density).toInt()) { !::web.isInitialized || web.scrollY == 0 } }
    private var lastCounts: Pair<Int, Int>? = null
    private var netCallback: ConnectivityManager.NetworkCallback? = null
    /** The origin the WebView is held to: the linked board's. */
    private var origin: BoardOrigin? = null
    /** The main frame's address as last seen on the main thread, for the page bridge (which runs elsewhere). */
    @Volatile private var currentUrl: String? = null
    private var problemShown = false
    private var pendingPermission: Pair<PermissionRequest, List<String>>? = null
    private var fileCallback: ValueCallback<Array<Uri>>? = null
    private var webGone = false
    /** a random key per screen, given to the page by evaluateJavascript (main frame only); the settings setters refuse a call without it. */
    private val settingsKey: String = java.util.UUID.randomUUID().toString().replace("-", "")
    private var wantSettings = false
    private var askedNotifications = false
    private val askNotifyBridge = registerForActivityResult(ActivityResultContracts.RequestPermission()) { settingsChanged(); UsageRefresh.redraw(this) }
    private val askMicBridge = registerForActivityResult(ActivityResultContracts.RequestPermission()) { prefs.micAsked = true; settingsChanged() }

    private val askMic = registerForActivityResult(ActivityResultContracts.RequestPermission()) { ok ->
        val (req, res) = pendingPermission ?: return@registerForActivityResult
        pendingPermission = null
        prefs.micAsked = true
        settingsChanged()
        if (ok) req.grant(res.toTypedArray()) else {
            req.deny()
            Toast.makeText(this, "Claude Control needs the microphone for dictation. Allow it in Settings › Apps › Claude Control › Permissions.", Toast.LENGTH_LONG).show()
        }
    }

    // ---- the board's sign-in. The token lives in the Keystore-backed store; the WebView gets it as the board_device cookie.
    private var signInOpen = false
    /** The sign-in screen was opened because the server refused the page, so there is no page behind it. */
    private var signInRefused = false
    /** True while the board's own /signin page is deliberately shown (the first device), so it is not turned into the native screen. */
    private var allowWebSignin = false

    private val signIn = registerForActivityResult(ActivityResultContracts.StartActivityForResult()) { r ->
        signInOpen = false
        val signInRefused = signInRefused.also { signInRefused = false }
        when (r.resultCode) {
            RESULT_OK -> load(home())
            android.app.Activity.RESULT_CANCELED -> if (signInRefused && !DeviceAuth.signedIn()) showProblem(LoadProblem.signInNeeded()) // closed without signing in: say so, not an empty page
            SignInActivity.RESULT_WEB -> { allowWebSignin = true; load(prefs.boardUrl.trimEnd('/') + "/signin" + (wanted?.let { "?next=" + Uri.encode(Uri.parse(it).path) } ?: "")) }
        }
    }

    private fun openSignIn() {
        if (signInOpen || webGone) return
        signInOpen = true
        signIn.launch(Intent(this, SignInActivity::class.java))
    }

    /** Hands the stored token to the WebView as the board's cookie (same attributes the board sets). No token: leaves the cookies alone. */
    private fun applyCookie() {
        val s = DeviceAuth.store() ?: return
        val token = s.token() ?: return
        val o = origin ?: return
        if (s.host() != o.host) return
        WebCookie.set(prefs.boardUrl, token)
    }

    /** A token the board's own page just set (the first-device sign-in, or a web approval): keep it for the app's other calls. */
    private fun captureCookie(url: String?) {
        val o = origin ?: return
        if (!o.owns(url)) return
        val tok = SignInFlow.cookieToken(CookieManager.getInstance().getCookie(url)) ?: return
        val s = DeviceAuth.store() ?: return
        if (tok != s.token()) s.save(tok, o.host, null)
    }

    /**
     * The board refused the page with a 401 (the WebView cannot read the body, so ask the board the same thing with the
     * app's own client). Only device_invalid forgets the token; an old board's device_required shows sign-in once and keeps
     * it; not_owner (the owner check failed, often transiently) shows a calm try-again and keeps it.
     */
    private fun deviceRefused() {
        refused = true
        signInRefused = true
        if (!DeviceAuth.signedIn()) { openSignIn(); return }
        val url = prefs.boardUrl.trimEnd('/') + "/api/state"
        lifecycleScope.launch {
            val verdict = withContext(Dispatchers.IO) {
                try {
                    HttpBoardApi.defaultClient().newCall(Request.Builder().url(url).build()).execute().use { r ->
                        AuthVerdict.classify(r.code, r.body?.string().orEmpty())
                    }
                } catch (e: Exception) { AuthVerdict.CANT_CONFIRM }
            }
            when (verdict) {
                AuthVerdict.INVALID -> { // the client's interceptor has already forgotten the token
                    DeviceAuth.signOut()
                    WebCookie.expire(prefs.boardUrl)
                    openSignIn()
                }
                AuthVerdict.REQUIRED -> openSignIn()
                else -> showProblem(LoadProblem.cantConfirm(host()))
            }
        }
    }

    private val pickFiles =registerForActivityResult(ActivityResultContracts.StartActivityForResult()) { r ->
        val cb = fileCallback ?: return@registerForActivityResult
        fileCallback = null
        val d = r.data
        val uris = mutableListOf<Uri>()
        if (r.resultCode == RESULT_OK && d != null) {
            d.clipData?.let { c -> for (i in 0 until c.itemCount) c.getItemAt(i).uri?.let(uris::add) }
            if (uris.isEmpty()) d.data?.let(uris::add)
        }
        cb.onReceiveValue(if (uris.isEmpty()) null else uris.toTypedArray())
    }

    @SuppressLint("SetJavaScriptEnabled")
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        prefs = Prefs(this)
        origin = BoardOrigin.of(prefs.boardUrl)
        WindowCompat.setDecorFitsSystemWindows(window, false)
        if ((applicationInfo.flags and ApplicationInfo.FLAG_DEBUGGABLE) != 0) WebView.setWebContentsDebuggingEnabled(true)

        // open on the colour the board last had (its light or dark theme), so there is no flash of the wrong one
        val first = prefs.lastBg.takeIf { it != 0 } ?: ContextCompat.getColor(this, R.color.board_bg)
        window.setBackgroundDrawable(android.graphics.drawable.ColorDrawable(first))
        root = FrameLayout(this).apply { setBackgroundColor(first) }
        web = WebView(this)
        root.addView(web, FrameLayout.LayoutParams(MATCH_PARENT, MATCH_PARENT))
        bar = ProgressBar(this, null, android.R.attr.progressBarStyleHorizontal).apply { max = 100; visibility = View.GONE }
        root.addView(bar, FrameLayout.LayoutParams(MATCH_PARENT, (3 * resources.displayMetrics.density).toInt()).apply { gravity = Gravity.TOP })
        loading = LoadingView(this).apply { setBackgroundColor(first); onSlow = ::checkSlowLoad }
        root.addView(loading, FrameLayout.LayoutParams(MATCH_PARENT, MATCH_PARENT))
        root.addView(buildErrorBox(), FrameLayout.LayoutParams(MATCH_PARENT, MATCH_PARENT))
        // the agents chip (bottom centre) and the pull-to-reload ring (top centre), both over the page
        chip = AgentChip(this)
        root.addView(chip, FrameLayout.LayoutParams(WRAP_CONTENT, WRAP_CONTENT).apply { gravity = Gravity.BOTTOM or Gravity.CENTER_HORIZONTAL; bottomMargin = (20 * resources.displayMetrics.density).toInt() })
        val ring = (40 * resources.displayMetrics.density).toInt()
        pullDot = PullIndicator(this)
        root.addView(pullDot, FrameLayout.LayoutParams(ring, ring).apply { gravity = Gravity.TOP or Gravity.CENTER_HORIZONTAL })
        // edge to edge: bars, the display cutout and the keyboard become padding, so nothing hides under them
        ViewCompat.setOnApplyWindowInsetsListener(root) { v, insets ->
            val i = insets.getInsets(WindowInsetsCompat.Type.systemBars() or WindowInsetsCompat.Type.displayCutout() or WindowInsetsCompat.Type.ime())
            v.setPadding(i.left, i.top, i.right, i.bottom)
            WindowInsetsCompat.CONSUMED
        }
        setContentView(root)
        paintBars(first)

        setUpWebView()
        // Back first closes whatever is on top (the page keeps a history entry for each), then goes to the page before; at the
        // Overview it asks twice ("Swipe back again to exit") so one stray swipe never leaves the app. Menu > Close app leaves at once.
        back = object : OnBackPressedCallback(true) {
            override fun handleOnBackPressed() {
                val h = web.copyBackForwardList()
                val d = BackPolicy.decide(List(h.size) { h.getItemAtIndex(it).url.orEmpty() }, h.currentIndex, documentAt, prefs.boardUrl,
                    problemShown || wake.active || checking, lastExitHintMs, SystemClock.elapsedRealtime())
                when (d.action) {
                    BackPolicy.Action.GO_BACK -> web.goBackOrForward(d.steps)
                    BackPolicy.Action.WARN -> {
                        lastExitHintMs = SystemClock.elapsedRealtime()
                        Toast.makeText(this@BoardActivity, "Swipe back again to exit", Toast.LENGTH_LONG).show()
                    }
                    BackPolicy.Action.EXIT -> finishAffinity() // with a Connection screen left under it; the process (and its notifications and widgets) lives on
                }
            }
        }
        onBackPressedDispatcher.addCallback(this, back)
        publishShortcuts()

        wantSettings = intent?.action == ACTION_SETTINGS
        // a restored page would load before the built-in Tailscale's proxy was in place, so that case starts afresh
        if (savedInstanceState != null && !Tailnet.routes(origin?.host) && web.restoreState(savedInstanceState) != null) return
        // coming back after Android ended the app: where it was, not the link that once started it
        val at = savedInstanceState?.getString(STATE_AT)?.takeIf { origin?.owns(it) == true && !SignInFlow.isSignInPath(it) }
        if (savedInstanceState != null) load(at ?: prefs.boardUrl)
        else if (wakeAsked(intent)) checkThenWake()
        else { wanted = linkIn(intent); load(home()) }
    }

    @SuppressLint("SetJavaScriptEnabled", "JavascriptInterface")
    private fun setUpWebView() {
        with(web.settings) {
            javaScriptEnabled = true
            domStorageEnabled = true
            mediaPlaybackRequiresUserGesture = false
            setSupportMultipleWindows(false) // target=_blank and window.open load here, through the router
            javaScriptCanOpenWindowsAutomatically = true
            allowFileAccess = false
            allowContentAccess = false
            mixedContentMode = WebSettings.MIXED_CONTENT_NEVER_ALLOW
            builtInZoomControls = false
            userAgentString = userAgentString + " " + userAgentToken(this@BoardActivity)
        }
        CookieManager.getInstance().apply { setAcceptCookie(true); setAcceptThirdPartyCookies(web, false) }
        web.addJavascriptInterface(BoardBridge(bridgeHost), BRIDGE)
        web.addJavascriptInterface(BoardBioBridge(bridgeHost), BIO_BRIDGE)
        web.webViewClient = Client()
        web.webChromeClient = Chrome()
        web.setDownloadListener { url, ua, disposition, mime, _ -> if (!arrived) { wanted = null; loading.end() } /* the address was a file, not a page */; download(url, ua, disposition, mime) }
    }

    /** An address this app was handed (a notification, a widget, a tapped link) and has not shown yet: kept through sign-in, a
     *  connection that needs attention, and Retry, until its page is on the screen. */
    private var wanted: String? = null
    /** The board just answered 401, so the page that finishes loading is not the one asked for. */
    private var refused = false
    /** The page's process died: start again at the board's home, not on the page that did it. */
    private var crashed = false

    private fun home(): String = wanted ?: prefs.boardUrl

    /** Where an Intent wants to go: the launcher's Files and Usage shortcuts (always on the server set now), or a link. */
    private fun linkIn(i: Intent?): String? = when (i?.action) {
        ACTION_FILES -> origin?.let { it.text + "/files/" }
        ACTION_USAGE -> origin?.let { it.text + "/#usage" }
        else -> ShareLink.target(i?.dataString, origin, AppLinks.host)
    }

    private fun load(url: String) {
        stopAsking()
        hideProblem()
        pageSeen = false
        arrived = false
        loading.begin(name())
        currentUrl = url
        if (SignInFlow.isSignInPath(url)) allowWebSignin = true // asked for on purpose (the first device)
        applyCookie()
        connected { web.loadUrl(url) }
    }

    private var connecting: Job? = null

    /**
     * Runs [then] once the way to the board is ready. With the built-in Tailscale off that is at once. With it on:
     * start the node, show its sign-in page when it asks for one, and point the web view at its proxy.
     */
    private fun connected(then: () -> Unit) {
        connecting?.cancel()
        val main = ContextCompat.getMainExecutor(this)
        val o = origin
        if (o == null || !Tailnet.routes(o.host)) {
            routedByTailnet = false
            if (TailnetWeb.routed == null) return then()
            connecting = lifecycleScope.launch {
                withContext(Dispatchers.IO) { Tailnet.stop() }
                TailnetWeb.clear(main) { if (!webGone) then() }
            }
            return
        }
        routedByTailnet = true
        if (!TailnetWeb.supported()) return showProblem(LoadProblem.builtInFailed("This phone's Android System WebView is too old. Update it from the Play Store."))
        connecting = lifecycleScope.launch {
            if (!withContext(Dispatchers.IO) { Tailnet.ensureStarted() }) {
                showProblem(LoadProblem.builtInFailed("It could not be started."))
                return@launch
            }
            var waited = 0
            var shown: String? = null
            while (isActive) {
                // nothing is asked while the screen is away (signing in happens in the browser)
                if (!lifecycle.currentState.isAtLeast(Lifecycle.State.STARTED)) { delay(1000); continue }
                val s = withContext(Dispatchers.IO) { Tailnet.status() }
                // the time limit counts only while nobody has anything to do
                if (s.needsSignIn || s.state == "NeedsMachineAuth") waited = 0
                when {
                    s.running -> break
                    s.state == "NeedsMachineAuth" -> showProblem(LoadProblem.needsApproval())
                    s.needsSignIn -> if (shown != s.authUrl) { shown = s.authUrl; showProblem(LoadProblem.signIn(s.authUrl!!)) }
                    // signed out with no page yet: ask for one
                    s.state == "NeedsLogin" && waited % 10 == 5 -> withContext(Dispatchers.IO) { runCatching { Tailnet.login() } }
                    waited >= 45 -> { showProblem(LoadProblem.unreachableBuiltIn(host())); return@launch }
                }
                waited++
                delay(1000)
            }
            val port = Tailnet.proxyAddress()?.first ?: return@launch showProblem(LoadProblem.builtInFailed("Its proxy is not running."))
            TailnetWeb.route(o.host, port, main) {
                if (webGone) return@route
                hideProblem()
                loading.begin(name())
                then()
            }
        }
    }

    private var routedByTailnet = false

    /** Another server from here on: nothing remembered about the old one's pages or its wake details applies. */
    private fun originChanged(now: BoardOrigin?) {
        origin = now
        wanted = null
        wakeFetched = false
        web.clearHistory()
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        val now = BoardOrigin.of(prefs.boardUrl) // changed in Settings since: a link opens on the new board
        if (now != origin) { originChanged(now); if (linkIn(intent) == null) load(prefs.boardUrl) }
        when {
            intent.action == ACTION_SETTINGS -> { wantSettings = true; if (!problemShown && origin?.owns(currentUrl) == true) openSettings() }
            intent.action == ACTION_RELOAD -> reload()
            intent.action == ACTION_WAKE -> if (wakeAsked(intent)) checkThenWake()
            else -> linkIn(intent)?.let { wanted = it; load(it) }
        }
    }

    override fun onResume() {
        super.onResume()
        web.onResume()
        settingsChanged() // a permission changed in Android's own settings shows at once
        // the board address may have been changed in Settings: follow it
        val now = BoardOrigin.of(prefs.boardUrl)
        if (now != origin) {
            originChanged(now)
            load(prefs.boardUrl)
        } else if (origin != null && connecting?.isActive != true && (routedByTailnet != Tailnet.routes(origin?.host) ||
                (routedByTailnet && TailnetWeb.routed != TailnetWeb.key(origin!!.host, Tailnet.proxyAddress()?.first)))) {
            load(home()) // switched on or off in Settings, or the node was restarted on a new port
        }
    }

    override fun onPause() {
        CookieManager.getInstance().flush()
        web.onPause()
        super.onPause()
    }

    override fun onSaveInstanceState(outState: Bundle) {
        super.onSaveInstanceState(outState)
        if (!crashed) (wanted ?: currentUrl)?.let { outState.putString(STATE_AT, it) }
        web.saveState(outState)
    }

    override fun onDestroy() {
        pendingPermission?.first?.deny()
        pendingPermission = null
        fileCallback?.onReceiveValue(null)
        fileCallback = null
        dropWebView()
        super.onDestroy()
    }

    private fun dropWebView() {
        if (webGone) return
        webGone = true
        (web.parent as? FrameLayout)?.removeView(web)
        web.destroy()
    }

    private fun reload() {
        if (webGone) return
        stopAsking()
        hideProblem()
        pageSeen = false
        arrived = false
        if (wanted != null || web.url.isNullOrEmpty() || web.url == "about:blank") load(home()) else { loading.begin(name()); connected { web.reload() } }
    }

    /** Settings is the board's own page (the one Settings area). The native screen is only the fallback when the board cannot be reached. */
    private fun openSettings() {
        if (problemShown || webGone || origin?.owns(currentUrl) != true) { openFallback(); return }
        web.evaluateJavascript(OPEN_SETTINGS_JS, null)
    }

    /** The native Connection screen: the server's address, how the phone reaches it, sign-in, updates. It works without the server. */
    private fun openFallback() = startActivity(Intent(this, SettingsActivity::class.java))

    private fun openApps() = startActivity(Intent(this, AppsActivity::class.java))

    // ---- pull down from the top to reload

    override fun dispatchTouchEvent(e: MotionEvent): Boolean {
        if (::pullDot.isInitialized && !problemShown) {
            val top = root.paddingTop
            pull.onTouch(e, top, { pullDot.set(it, top.toFloat()) }) { reload() }
        }
        return super.dispatchTouchEvent(e)
    }

    // ---- when the phone gets its network back, the offline page tries again by itself

    override fun onStart() {
        super.onStart()
        Tailnet.hold(true) // built-in Tailscale stays up while the board is on screen
        val cm = getSystemService(ConnectivityManager::class.java)
        if (cm != null) {
            val cb = object : ConnectivityManager.NetworkCallback() {
                override fun onAvailable(network: android.net.Network) { runOnUiThread { if (problemShown && !webGone && !wake.active) reload() /* a wake under way goes on: coming back to the app must not end it */ } }
            }
            try { cm.registerDefaultNetworkCallback(cb); netCallback = cb } catch (e: Exception) { /* no callback: Retry is still there */ }
        }
        startAgentStatus()
    }

    override fun onStop() {
        Tailnet.hold(false)
        netCallback?.let { try { getSystemService(ConnectivityManager::class.java)?.unregisterNetworkCallback(it) } catch (e: Exception) {} }
        netCallback = null
        statusJob?.cancel()
        statusJob = null
        super.onStop()
    }

    // ---- how many agents are working, shown as a chip, and a buzz when that changes in a way that matters

    private var statusJob: kotlinx.coroutines.Job? = null

    private fun startAgentStatus() {
        statusJob?.cancel()
        // the board's own header already says how many agents are at work, so no second pill floats over the page
        // (it covered the bottom tabs). The buzz stays.
        chip.show(null, false)
        if (!prefs.agentHaptics) return
        val api = apiFor { prefs.boardUrl }
        statusJob = lifecycleScope.launch {
            while (true) {
                if (!problemShown) try {
                    val base = prefs.boardUrl
                    val st = api.state()
                    if (base == prefs.boardUrl) sawServer(base)
                    chip.buzz(AgentStatus.buzz(lastCounts, st.working, st.needs))
                    lastCounts = st.working to st.needs
                } catch (e: Exception) {
                    if (e is kotlinx.coroutines.CancellationException) throw e
                }
                kotlinx.coroutines.delay(STATUS_EVERY_MS)
            }
        }
    }

    // ---- links

    private inner class Client : WebViewClient() {
        override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest): Boolean {
            if (!request.isForMainFrame) return false
            val u = request.url.toString()
            if (origin?.owns(u) == true && SignInFlow.isSignInPath(u) && !allowWebSignin && !DeviceAuth.signedIn()) { if (!arrived && loading.visibility == View.VISIBLE) { signInRefused = true; loading.end() }; openSignIn(); return true } // the native screen answers /signin for a phone that is not signed in; a signed-in one goes on to the web page (the authenticator step)
            val elsewhere = follow(u)
            // sent elsewhere before any page came: nothing will arrive, so stop waiting for it. A link tapped on a page is a new load.
            if (elsewhere) { if (!arrived) { wanted = null; loading.end() } } else if (loading.visibility != View.VISIBLE) arrived = false
            return elsewhere
        }

        override fun shouldInterceptRequest(view: WebView, request: WebResourceRequest): WebResourceResponse? {
            // with our proxy password on offer, nothing on the page may call a server on the phone itself and ask for it
            val h = request.url.host?.lowercase()
            if (routedByTailnet && h != null && (h == "localhost" || h.startsWith("127.") || h == "[::1]" || h == "::1" || h == "0.0.0.0")) {
                return WebResourceResponse("text/plain", "utf-8", 403, "Forbidden", emptyMap(), ByteArray(0).inputStream())
            }
            return null
        }

        override fun onPageStarted(view: WebView, url: String?, favicon: Bitmap?) {
            currentUrl = url
            newDocument = true
            if (!SignInFlow.isSignInPath(url)) allowWebSignin = false
        }

        override fun onPageCommitVisible(view: WebView, url: String?) { pageSeen = true; arrived = true }

        override fun doUpdateVisitedHistory(view: WebView, url: String?, isReload: Boolean) {
            currentUrl = url
            arrived = true
            val at = view.copyBackForwardList().currentIndex
            if (!newDocument) { documentAt = minOf(documentAt, at); return }
            newDocument = false
            documentAt = at
            // the Overview is the last stop, so nothing behind it is wanted again (and the web view keeps only 50 entries)
            if (at > 0 && url != null && BackPolicy.isHome(url, prefs.boardUrl)) { view.clearHistory(); documentAt = 0 }
        }

        override fun onPageFinished(view: WebView, url: String?) {
            if (!arrived) return // stopped or replaced, not finished: the server has not answered
            currentUrl = url
            captureCookie(url)
            if (refused) refused = false
            else if (!problemShown && wanted != null && url?.substringBefore('?') == wanted?.substringBefore('?')) wanted = null
            if (origin?.owns(url) == true) {
                if (!problemShown) { fetchWakeInfo(); wakeStore?.sawServer(host()) }
                // the page's setters need this key; it is handed to the MAIN frame only, so a foreign or sandboxed frame cannot have it
                if (!ShareLink.isRawFile(url)) view.evaluateJavascript("window.__ccSettingsKey='$settingsKey'", null)
                if (wantSettings && !problemShown && !SignInFlow.isSignInPath(url)) { wantSettings = false; view.evaluateJavascript(OPEN_SETTINGS_JS, null) }
            }
            if (!problemShown) {
                loading.end()
                view.evaluateJavascript(BG_JS) { v -> parseCssColour(v)?.let { paintBars(it); prefs.lastBg = it } }
            }
        }

        override fun onReceivedError(view: WebView, request: WebResourceRequest, error: WebResourceError) {
            if (!request.isForMainFrame || wake.active) return // a page that was still loading must not end a wake
            val (online, vpn) = network()
            showProblem(LoadProblem.network(error.errorCode, error.description?.toString(), host(), online, vpn, routedByTailnet))
        }

        override fun onReceivedHttpAuthRequest(view: WebView, handler: HttpAuthHandler, host: String?, realm: String?) {
            val proxy = Tailnet.proxyAddress()
            // only our own loopback proxy gets its password; a web server asking is refused as before
            if (proxy != null && host != null && (host == "127.0.0.1:${proxy.first}" || host == "127.0.0.1") && realm == "claude-control") {
                handler.proceed(Tailnet.PROXY_USER, proxy.second)
            } else {
                handler.cancel()
            }
        }

        override fun onReceivedHttpError(view: WebView, request: WebResourceRequest, response: WebResourceResponse) {
            if (!request.isForMainFrame) return
            if (response.statusCode == 401 && origin?.owns(request.url.toString()) == true) { deviceRefused(); return }
            LoadProblem.http(response.statusCode, host())?.let(::showProblem)
        }

        @SuppressLint("WebViewClientOnReceivedSslError")
        override fun onReceivedSslError(view: WebView, handler: SslErrorHandler, error: SslError) {
            handler.cancel() // never past a bad certificate
            if (origin?.owns(error.url) == true) showProblem(LoadProblem.insecure(host()))
        }

        override fun onRenderProcessGone(view: WebView, detail: RenderProcessGoneDetail): Boolean {
            // the page's process died (memory, a crash): start again rather than take the app down with it
            crashed = true
            dropWebView()
            recreate()
            return true
        }
    }

    /** A top-level navigation: true when it was handled outside the WebView (or refused). */
    private fun follow(url: String): Boolean = when (val r = LinkRouter.route(url, origin)) {
        LinkRouter.Route.InApp -> false
        is LinkRouter.Route.Outside -> { openOutside(Uri.parse(r.url)); true }
        is LinkRouter.Route.Setup -> { startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(r.link), this, SettingsActivity::class.java)); true }
        is LinkRouter.Route.AndroidIntent -> { openIntentLink(r.url); true }
        is LinkRouter.Route.Refused -> true
    }

    private fun openOutside(uri: Uri) {
        try {
            startActivity(Intent(Intent.ACTION_VIEW, uri).addCategory(Intent.CATEGORY_BROWSABLE).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
        } catch (e: ActivityNotFoundException) {
            Toast.makeText(this, "Nothing on this phone can open $uri", Toast.LENGTH_LONG).show()
        }
    }

    /** intent: links (an app's own deep link): opened only as a browsable intent to another app, never this one;
     *  when nothing handles it, its http(s) fallback opens in the browser. */
    private fun openIntentLink(url: String) {
        val i = try { Intent.parseUri(url, Intent.URI_INTENT_SCHEME) } catch (e: Exception) { return }
        i.addCategory(Intent.CATEGORY_BROWSABLE)
        i.component = null
        i.selector = null
        if (i.`package` == packageName) return
        try {
            startActivity(i)
        } catch (e: ActivityNotFoundException) {
            val fb = i.getStringExtra("browser_fallback_url")
            if (fb != null && (fb.startsWith("https://") || fb.startsWith("http://"))) follow(fb)
        }
    }

    // ---- microphone, files, progress

    private inner class Chrome : WebChromeClient() {
        override fun onPermissionRequest(request: PermissionRequest) {
            val hasMic = ContextCompat.checkSelfPermission(this@BoardActivity, Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED
            when (val d = WebPermissions.decide(request.origin?.toString(), request.resources.toList(), origin, hasMic)) {
                is WebPermissions.Decision.Grant -> request.grant(d.resources.toTypedArray())
                is WebPermissions.Decision.AskAndroidFirst -> {
                    pendingPermission?.first?.deny()
                    pendingPermission = request to d.resources
                    askMic.launch(Manifest.permission.RECORD_AUDIO)
                }
                is WebPermissions.Decision.Deny -> request.deny()
            }
        }

        override fun onPermissionRequestCanceled(request: PermissionRequest) {
            if (pendingPermission?.first == request) pendingPermission = null
        }

        override fun onShowFileChooser(view: WebView, callback: ValueCallback<Array<Uri>>, params: FileChooserParams): Boolean {
            fileCallback?.onReceiveValue(null)
            fileCallback = callback
            val i = try { params.createIntent() } catch (e: Exception) { Intent(Intent.ACTION_GET_CONTENT).setType("*/*").addCategory(Intent.CATEGORY_OPENABLE) }
            if (params.mode == FileChooserParams.MODE_OPEN_MULTIPLE) i.putExtra(Intent.EXTRA_ALLOW_MULTIPLE, true)
            return try {
                pickFiles.launch(i)
                true
            } catch (e: ActivityNotFoundException) {
                fileCallback = null
                Toast.makeText(this@BoardActivity, "No app on this phone can pick a file.", Toast.LENGTH_LONG).show()
                false
            }
        }

        override fun onProgressChanged(view: WebView, newProgress: Int) {
            bar.progress = newProgress
            bar.visibility = if (newProgress in 1..99) View.VISIBLE else View.GONE
        }
    }

    // ---- downloads

    private fun download(url: String, ua: String?, disposition: String?, mime: String?) {
        val name = BoardDownloads.fileName(url, disposition)
        if (BoardDownloads.isPageMade(url)) {
            web.evaluateJavascript(BoardDownloads.pageReadScript(url, name, mime, BRIDGE, settingsKey), null)
            return
        }
        val agent = ua ?: web.settings.userAgentString
        // DownloadManager runs outside the app, so it cannot use the built-in Tailscale: the app fetches those itself
        if (Tailnet.routes(BoardOrigin.of(url)?.host)) BoardDownloads.fetch(this, url, name, mime, agent)
        else BoardDownloads.enqueue(this, url, name, mime, agent)
    }

    private fun deliverBio(cb: String, out: BioOutcome) {
        try { web.evaluateJavascript("window.boardBio&&window.boardBio._done('$cb','${out.word}')", null) } catch (e: Exception) { /* the page is gone */ }
    }

    /** What the page bridges (BoardBridges.kt) ask of this screen. */
    private val bridgeHost = object : BoardBridgeHost {
        override val activity get() = this@BoardActivity
        override val prefs get() = this@BoardActivity.prefs
        override val settingsKey get() = this@BoardActivity.settingsKey
        override fun isBoard() = origin?.owns(currentUrl) == true
        override fun host() = this@BoardActivity.host()
        override fun buzz(kind: AgentStatus.Buzz) = chip.buzz(kind)
        override fun openApps() = this@BoardActivity.openApps()
        override fun openSettings() = this@BoardActivity.openSettings()
        override fun openConnection() = this@BoardActivity.openFallback()
        override fun reload() = this@BoardActivity.reload()
        override fun facts() = this@BoardActivity.facts()
        override fun usageChanged(on: Boolean) = this@BoardActivity.usageChanged(on)
        override fun settingsChanged() = this@BoardActivity.settingsChanged()
        override fun confirmSignOut() = this@BoardActivity.confirmSignOut()
        override fun confirmBoardUrl(url: String) = this@BoardActivity.confirmBoardUrl(url)
        override fun askNotifications() = this@BoardActivity.askNotifications()
        override fun askMicOrSettings() = this@BoardActivity.askMicOrSettings()
        override fun refreshUsageNow() = this@BoardActivity.refreshUsageNow()
        override fun deliverBio(cb: String, out: BioOutcome) = this@BoardActivity.deliverBio(cb, out)
    }

    // ---- settings helpers

    private fun facts(): AppSettings.Facts {
        val st = DeviceAuth.store()
        return AppSettings.Facts(
            version = appVersion(this),
            notificationsAllowed = UsageNotifier.allowed(this),
            micGranted = ContextCompat.checkSelfPermission(this, Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED,
            micAsked = prefs.micAsked,
            signedIn = st?.signedIn == true,
            deviceName = st?.name(),
        )
    }

    /** ask for the microphone; once Android will no longer show its dialog (refused before, no rationale), open the app's own permission page instead. */
    private fun askMicOrSettings() {
        val denied = prefs.micAsked && !shouldShowRequestPermissionRationale(Manifest.permission.RECORD_AUDIO)
        if (!denied) { askMicBridge.launch(Manifest.permission.RECORD_AUDIO); return }
        try { startActivity(Intent(android.provider.Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.parse("package:$packageName"))) }
        catch (e: Exception) { askMicBridge.launch(Manifest.permission.RECORD_AUDIO) }
    }

    /** Tell the page something changed here (a permission answer, a confirmed address, a sign-out), so it re-reads getSettings(). */
    private fun settingsChanged() {
        if (webGone) return
        try { web.evaluateJavascript(CHANGED_JS, null) } catch (e: Exception) { /* the page is gone */ }
    }

    private fun usageChanged(on: Boolean) {
        if (PermissionAsks.usageNeedsNotifications(this, prefs, on)) askNotifications()
        UsageSchedule.apply(this)
        if (on) refreshUsageNow() else UsageRefresh.redraw(this)
    }

    private fun refreshUsageNow() {
        val api = SettingsActivity.apiFor { prefs.boardUrl }
        lifecycleScope.launch {
            try { UsageRefresh.run(this@BoardActivity, api = api) } catch (e: Exception) { /* the status is kept in prefs */ }
            UsageSchedule.afterRun(this@BoardActivity, "screen")
            settingsChanged()
        }
    }

    private fun askNotifications() {
        if (PermissionAsks.notifications(this, askedNotifications) { askNotifyBridge.launch(Manifest.permission.POST_NOTIFICATIONS) }) askedNotifications = true
    }

    private fun confirmSignOut() {
        android.app.AlertDialog.Builder(this)
            .setTitle(R.string.settings_signout_title)
            .setMessage(R.string.settings_signout_msg)
            .setPositiveButton(R.string.signin_out) { _, _ ->
                DeviceAuth.signOut()
                WebCookie.expire(prefs.boardUrl)
                Toast.makeText(this, R.string.signin_out_done, Toast.LENGTH_LONG).show()
                load(prefs.boardUrl) // the board answers /signin with the native sign-in screen
            }
            .setNegativeButton(android.R.string.cancel, null)
            .show()
    }

    private fun confirmBoardUrl(url: String) {
        android.app.AlertDialog.Builder(this)
            .setTitle(R.string.settings_url_title)
            .setMessage(getString(R.string.settings_url_msg, host(), url))
            .setPositiveButton(R.string.link_yes) { _, _ ->
                prefs.boardUrl = url
                originChanged(BoardOrigin.of(prefs.boardUrl))
                load(prefs.boardUrl)
            }
            .setNegativeButton(R.string.link_no) { _, _ -> settingsChanged() }
            .show()
    }

    // ---- the error page

    private fun buildErrorBox(): View {
        val pad = Ui.dp(this, 24)
        status = ConnectionView(this, dark = true).apply { setPadding(pad, pad, pad, pad); onDetails = ::openFallback }
        wake = WakeWait(this, status, ::host, ::ask, lan = { i -> wakeLan(i, ::bindToLan) }, relay = { wakeRelay(it) },
            onBack = { reload() }, onStop = { showProblem(LoadProblem.notAnswering(host())) }, onTry = { reload() }, onAgain = { wakeTapped() },
            onGaveUp = { askAgain(null) })
        errorBox = android.widget.ScrollView(this).apply {
            isFillViewport = true // centred, and it scrolls when large text does not fit
            setBackgroundColor(ContextCompat.getColor(this@BoardActivity, R.color.board_bg))
            visibility = View.GONE
            isClickable = true
            addView(status, FrameLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT))
        }
        return errorBox
    }

    private fun tailscaleApp(): Intent? = ConnectionView.tailscaleApp(this)

    private fun showProblem(found: LoadProblem.Problem) {
        val p = known(found)
        stopAsking()
        wake.cancel()
        problemShown = true
        problem = p
        status.show(p, tailscaleApp() != null, canBuiltIn = !prefs.builtInTailscale && origin?.scheme == "https", act = ::act)
        loading.end()
        val fresh = errorBox.visibility != View.VISIBLE
        errorBox.visibility = View.VISIBLE
        if (fresh && Ui.motionOk(this)) { errorBox.alpha = 0f; errorBox.animate().alpha(1f).setDuration(200).start() } else { errorBox.animate().cancel(); errorBox.alpha = 1f }
        paintBars(ContextCompat.getColor(this, R.color.board_bg))
        if (p.offerWake || p.kind == LoadProblem.Kind.BOARD_DOWN) askAgain(p) // a server still starting answers 502 first
    }

    private fun act(a: LoadProblem.Act) {
        when (a) {
            LoadProblem.Act.TRY -> reload()
            LoadProblem.Act.WAKE -> wakeTapped()
            LoadProblem.Act.SET_ADDRESS -> openFallback()
            LoadProblem.Act.OPEN_TAILSCALE -> tailscaleApp()?.let { startActivity(it) }
            LoadProblem.Act.USE_BUILT_IN -> { prefs.builtInTailscale = true; load(home()) }
            LoadProblem.Act.SIGN_IN_TAILSCALE -> problem?.signInUrl?.let { openOutside(Uri.parse(it)) }
            LoadProblem.Act.SIGN_IN -> { signInRefused = true; openSignIn() }
        }
    }

    // ---- is it there now? Asked with the app's own client, so the screen stays as it is meanwhile

    private var asking: Job? = null
    /** The page now loading has drawn something, so the server is there. */
    private var pageSeen = false
    /** The load under way reached its page. Until then an onPageFinished is WebView's word for a load that was stopped or
     *  replaced. Set from the visited history, which also hears about moves within a page (/#usage) and needs nothing drawn. */
    private var arrived = false

    private fun stopAsking() { asking?.cancel(); asking = null; checking = false }
    /** Wake the Server is asking whether the server is already up, with the loading picture over the page. */
    private var checking = false

    /** Asks the server once: what is wrong, or null when all is well. */
    private suspend fun ask(): LoadProblem.Problem? = try {
        val base = prefs.boardUrl
        apiFor { base }.state()
        sawServer(base)
        null
    } catch (e: Exception) {
        if (e is kotlinx.coroutines.CancellationException) throw e
        val (online, vpn) = network()
        LoadProblem.of(e, host(), online, vpn, Tailnet.routes(origin?.host))?.let(::known)
    }

    /** The server at [base] just answered: an app left open all day still knows it was there a moment ago. */
    private fun sawServer(base: String) { BoardOrigin.of(base)?.host?.let { wakeStore?.sawServer(it) } }

    /** Before any server has been set or has ever answered there is nothing to wake: ask for its address instead. */
    private fun known(p: LoadProblem.Problem): LoadProblem.Problem =
        if (p.offerWake && !prefs.linked && wakeStore?.everSaw(host()) != true) LoadProblem.noServer(p.technical, LoadProblem.Act.SET_ADDRESS) else p

    /** While the server is not answering, or is up but still starting, ask again every so often and open it once it does. [p]: count down under its words. */
    private fun askAgain(p: LoadProblem.Problem?) {
        stopAsking()
        asking = lifecycleScope.launch {
            while (true) {
                for (n in ASK_EVERY_S downTo 1) {
                    if (p != null) status.say(p.title, p.detail + "\n" + getString(R.string.trying_again, n))
                    delay(1000)
                }
                if (!lifecycle.currentState.isAtLeast(Lifecycle.State.STARTED)) continue
                if (p != null) status.say(p.title, p.detail + "\n" + getString(R.string.trying_now))
                val now = ask()
                if (now != null && now.kind == problem?.kind) continue
                asking = null
                if (WakeWait.awake(now)) reload() else showProblem(now!!)
                return@launch
            }
        }
    }

    /** The page has been loading for a while. A web view can wait minutes for a server that is asleep: ask, and say so sooner. */
    private fun checkSlowLoad() {
        if (pageSeen || problemShown || connecting?.isActive == true || asking != null || webGone) return
        asking = lifecycleScope.launch {
            val now = ask()
            asking = null
            if (now == null || WakeWait.awake(now) || pageSeen || problemShown || webGone) return@launch
            web.stopLoading()
            showProblem(now)
        }
    }

    // ---- Wake-on-LAN: only ever on a tap. The answer is fetched and kept while the server is awake (onPageFinished).

    private val wakeStore: WakeStore? by lazy { WakeStore.open(this) }
    private var wakeFetched = false

    /** Keeps what the board says about waking it. Once per screen, quietly; a failure changes nothing already kept. */
    private fun fetchWakeInfo() {
        if (wakeFetched) return
        wakeFetched = true
        val base = prefs.boardUrl // one address for the whole question: its answer is kept under that address
        val host = host()
        val api = apiFor { base }
        lifecycleScope.launch {
            try {
                val json = api.wakeJson()
                if (host != host()) return@launch
                WakeInfo.parse(json)?.let { info -> withContext(Dispatchers.IO) { wakeStore?.run { save(info, host); sawServer(host); saveTold(WakeEstimate.told(json)) } } }
            } catch (e: Exception) {
                if (e is kotlinx.coroutines.CancellationException) throw e
                wakeFetched = false // try again at the next page load
            }
        }
    }

    /** The LAN broadcast must leave by Wi-Fi or Ethernet: with the Tailscale app's VPN up the default route is the tunnel. */
    private fun bindToLan(s: java.net.DatagramSocket) {
        val cm = getSystemService(ConnectivityManager::class.java) ?: return
        @Suppress("DEPRECATION")
        val lan = cm.allNetworks.firstOrNull { n ->
            cm.getNetworkCapabilities(n)?.let {
                !it.hasTransport(NetworkCapabilities.TRANSPORT_VPN) &&
                    (it.hasTransport(NetworkCapabilities.TRANSPORT_WIFI) || it.hasTransport(NetworkCapabilities.TRANSPORT_ETHERNET))
            } == true
        } ?: return
        lan.bindSocket(s)
    }

    /** Was this Intent made by a tap on Wake the Server just now? Anything else with that action wakes nothing. */
    private fun wakeAsked(i: Intent?): Boolean =
        i?.action == ACTION_WAKE && WakeTap.take(i.getStringExtra(EXTRA_TAP), SystemClock.elapsedRealtime())

    /** The shortcut: a server that answers is opened, and told apart from one that is asleep, which is woken at once. */
    private fun checkThenWake() {
        if (wake.active) return
        val open = !problemShown && pageSeen && loading.visibility != View.VISIBLE
        val tapped = SystemClock.elapsedRealtime()
        stopAsking()
        if (!open) { arrived = false; web.stopLoading() } // what becomes of it must not end this check
        hideProblem()
        loading.begin(name(), getString(R.string.wake_checking, name()))
        checking = true
        connected {
            asking = lifecycleScope.launch {
                val question = lifecycleScope.async { ask() }
                val answer = withTimeoutOrNull(CHECK_MS) { listOf(question.await()) }
                if (answer == null) question.cancel()
                val (online, vpn) = network()
                val p = if (answer != null) answer[0] else known(LoadProblem.network(LoadProblem.ERROR_TIMEOUT, null, host(), online, vpn, Tailnet.routes(origin?.host)))
                asking = null
                checking = false
                when {
                    p == null || WakeWait.awake(p) -> {
                        Toast.makeText(this@BoardActivity, getString(R.string.wake_already, name()), Toast.LENGTH_SHORT).show()
                        if (open) loading.end() else load(home())
                    }
                    // a tap from a while ago (the built-in Tailscale wanted its sign-in first) does not wake anything now
                    p.offerWake && SystemClock.elapsedRealtime() - tapped < TAP_GOOD_MS -> { showProblem(p); wakeTapped() }
                    else -> showProblem(p)
                }
            }
        }
    }

    /** Wake the Server: send the signal, count down to when it should answer, and open Claude Control when it does. */
    private fun wakeTapped() {
        if (wake.active) return
        val store = wakeStore
        val info = store?.takeIf { it.isFor(host()) }?.load()
        if (info == null) {
            status.say(status.title.text.toString(), getString(R.string.wake_connect_first, name()))
            askAgain(null)
            return
        }
        stopAsking()
        wake.start(store, info)
    }

    private fun hideProblem() {
        wake.cancel()
        problemShown = false
        problem = null
        errorBox.visibility = View.GONE
    }

    private fun host(): String = origin?.host ?: prefs.boardUrl
    private fun name(): String = LoadProblem.nameOf(host())

    /** Does the phone have a network, and is a VPN (Tailscale) up. */
    private fun network(): Pair<Boolean, Boolean> = ConnectionView.network(this)

    /** The system bars take the board's own background, with icons that can be read on it. */
    private fun paintBars(colour: Int) {
        root.setBackgroundColor(colour)
        val light = (Color.red(colour) * 299 + Color.green(colour) * 587 + Color.blue(colour) * 114) / 1000 > 140
        Ui.barIcons(window, root, light)
    }

    /** Long-press the launcher icon. Shortcuts pinned from older versions (Settings, Reload) still work. */
    private fun publishShortcuts() {
        try { ShortcutManagerCompat.setDynamicShortcuts(this, shortcuts(this)) } catch (e: Exception) {
            // a launcher without shortcuts: all of it is in the app too
        }
    }

    companion object {
        private const val STATE_AT = "at"
        const val ACTION_RELOAD = "app.claudecontrol.RELOAD"
        /** open the board on its Settings page. */
        const val ACTION_SETTINGS = "app.claudecontrol.SETTINGS"
        const val ACTION_FILES = "app.claudecontrol.FILES"
        const val ACTION_USAGE = "app.claudecontrol.USAGE"
        /** Wake the Server. Ignored without the key of a tap just made ([wakeIntent]). */
        const val ACTION_WAKE = "app.claudecontrol.WAKE"
        const val EXTRA_TAP = "tap"
        private const val ASK_EVERY_S = 15
        private const val CHECK_MS = 5_000L
        private const val TAP_GOOD_MS = 120_000L

        /** For a tap on Wake the Server elsewhere in this app, and only then: good once, and for a few seconds. */
        fun wakeIntent(c: Context): Intent = Intent(ACTION_WAKE, null, c, BoardActivity::class.java)
            .putExtra(EXTRA_TAP, WakeTap.make(SystemClock.elapsedRealtime())).addFlags(Intent.FLAG_ACTIVITY_CLEAR_TOP)

        /** The launcher icon's long-press menu, nearest the icon first. */
        fun shortcuts(c: Context): List<ShortcutInfoCompat> {
            fun one(id: String, label: Int, icon: Int, rank: Int, go: Intent) = ShortcutInfoCompat.Builder(c, id).setShortLabel(c.getString(label))
                .setIcon(IconCompat.createWithResource(c, icon)).setRank(rank).setIntent(go).build()
            return listOf(
                one("wake", R.string.wake_button, R.drawable.ic_shortcut_wake, 0, Intent(Intent.ACTION_MAIN, null, c, WakeActivity::class.java)),
                one("files", R.string.shortcut_files, R.drawable.ic_shortcut_files, 1, Intent(ACTION_FILES, null, c, BoardActivity::class.java)),
                one("usage", R.string.shortcut_usage, R.drawable.ic_shortcut_usage, 2, Intent(ACTION_USAGE, null, c, BoardActivity::class.java)),
                one("connection", R.string.connection, R.drawable.ic_shortcut_connection, 3, Intent(Intent.ACTION_MAIN, null, c, SettingsActivity::class.java)),
            )
        }

        /** Sending the wake signal. Tests put fakes here: no test ever sends one. */
        @androidx.annotation.VisibleForTesting
        var wakeLan: (WakeInfo, (java.net.DatagramSocket) -> Unit) -> Int = { i, bind -> Wake.sendLan(i, bind = bind) }
        @androidx.annotation.VisibleForTesting
        var wakeRelay: (String) -> Boolean = { Wake.relay(it) }

        private const val OPEN_SETTINGS_JS = "window.boardMenu&&window.boardMenu.open&&window.boardMenu.open('settings')"
        private const val CHANGED_JS = "window.dispatchEvent(new CustomEvent('cc-android-settings'))"

        /** Where "Settings" goes: the board's Settings page once a board is linked, else the thin native screen that links one. */
        fun settingsIntent(ctx: Context, prefs: Prefs): Intent =
            if (prefs.linked) Intent(ACTION_SETTINGS, null, ctx, BoardActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_CLEAR_TOP or Intent.FLAG_ACTIVITY_SINGLE_TOP)
            else Intent(Intent.ACTION_MAIN, null, ctx, SettingsActivity::class.java)
        const val BRIDGE = "ClaudeControlAndroid"
        const val BIO_BRIDGE = "CCBio"
        const val TAILSCALE = "com.tailscale.ipn"
        private const val STATUS_EVERY_MS = 15_000L

        /** How the chip reaches the board. Tests put a fake here so nothing leaves the machine. */
        @androidx.annotation.VisibleForTesting
        var apiFor: (() -> String) -> app.claudecontrol.api.BoardApi = { base -> app.claudecontrol.api.HttpBoardApi(base) }
        private const val BG_JS = "(function(){var b=getComputedStyle(document.body).backgroundColor;" +
            "if(!b||b==='rgba(0, 0, 0, 0)'||b==='transparent')b=getComputedStyle(document.documentElement).backgroundColor;return b})()"

        @Volatile private var versionCache: String? = null

        fun appVersion(c: Context): String = versionCache ?: (try { c.packageManager.getPackageInfo(c.packageName, 0).versionName ?: "0" } catch (e: Exception) { "0" }).also { versionCache = it }

        /** Added to the WebView's user agent, like Claude Control for Windows' ClaudeControlWindows/<version>. */
        fun userAgentToken(c: Context): String = "ClaudeControlAndroid/" + appVersion(c).substringBefore('-')

        /** "rgb(11, 14, 23)" (as evaluateJavascript returns it, quoted) -> a colour; null for transparent or unreadable. */
        fun parseCssColour(js: String?): Int? {
            val m = Regex("rgba?\\((\\d+),\\s*(\\d+),\\s*(\\d+)(?:,\\s*([0-9.]+))?\\)").find(js ?: return null) ?: return null
            val a = m.groupValues[4].takeIf { it.isNotEmpty() }?.toFloatOrNull() ?: 1f
            if (a < 0.5f) return null
            return Color.rgb(m.groupValues[1].toInt().coerceIn(0, 255), m.groupValues[2].toInt().coerceIn(0, 255), m.groupValues[3].toInt().coerceIn(0, 255))
        }

        /** A file name for Downloads: no folders, no control characters. */
        fun safeName(name: String): String = BoardDownloads.safeName(name)
    }
}
