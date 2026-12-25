package app.claudecontrol.car

import android.content.Intent
import android.content.pm.ApplicationInfo
import androidx.car.app.CarAppService
import androidx.car.app.Screen
import androidx.car.app.Session
import androidx.car.app.validation.HostValidator
import androidx.car.app.versioning.CarAppApiLevels
import androidx.lifecycle.DefaultLifecycleObserver
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleOwner
import androidx.lifecycle.lifecycleScope
import androidx.lifecycle.repeatOnLifecycle
import kotlinx.coroutines.launch
import app.claudecontrol.Prefs
import androidx.car.app.ScreenManager
import app.claudecontrol.api.HttpBoardApi
import app.claudecontrol.audio.BoardReplyReader
import app.claudecontrol.audio.CarVoiceRecorder

/** Android Auto's entry point. Category IOT ("control things"), templates only. */
class ClaudeCarAppService : CarAppService() {
    override fun createHostValidator(): HostValidator =
        if (applicationInfo.flags and ApplicationInfo.FLAG_DEBUGGABLE != 0) {
            HostValidator.ALLOW_ALL_HOSTS_VALIDATOR // a sideloaded debug build, run under Android Auto's developer mode
        } else {
            HostValidator.Builder(applicationContext)
                .addAllowedHosts(app.claudecontrol.R.array.car_hosts_allowlist)
                .build()
        }

    override fun onCreateSession(): Session = ClaudeSession()
}

class ClaudeSession : Session() {
    private var reader: BoardReplyReader? = null
    private var deps: CarDeps? = null

    override fun onCreateScreen(intent: Intent): Screen {
        val prefs = Prefs(carContext)
        val authApi = app.claudecontrol.auth.AuthApi({ prefs.boardUrl })
        // a 403 stepup_required: the phone gets a "Confirm it's you" notice (the car never asks for a code), and the call goes again once it is confirmed
        val stepUp: suspend () -> Boolean = {
            app.claudecontrol.auth.StepUpWait(
                notify = { app.claudecontrol.auth.StepUpNotice.post(carContext) },
                stepupDone = { authApi.status().stepup },
            ).await()
        }
        val api = HttpBoardApi({ prefs.boardUrl }, stepUp = stepUp)
        val store = SessionStore(api, onNewNeed = { app.claudecontrol.usage.UsageSchedule.now(carContext.applicationContext) })
        val r = BoardReplyReader(carContext, api, prefs, lifecycleScope) { msg -> carContext.toast(msg) }
        reader = r
        val deps = CarDeps(
            api = api, prefs = prefs, store = store, reader = r,
            recorder = { if (carContext.carAppApiLevel >= CarAppApiLevels.LEVEL_5) CarVoiceRecorder(carContext) else null },
            hasMicPermission = { carContext.hasMic() },
            ask = HttpAskClient({ prefs.boardUrl }, stepUp = stepUp),
        )
        // poll the board only while the car screen is showing
        lifecycleScope.launch { repeatOnLifecycle(Lifecycle.State.STARTED) { store.pollWhileVisible() } }
        lifecycle.addObserver(object : DefaultLifecycleObserver {
            override fun onDestroy(owner: LifecycleOwner) {
                reader?.shutdown()
            }
        })
        this.deps = deps
        return entryScreen(carContext, deps, CarLines.tmuxFromLink(intent.data), carContext.getCarService(ScreenManager::class.java))
    }

    /** A tap on a "needs you" car notification while the car app is already open. */
    override fun onNewIntent(intent: Intent) {
        val d = deps ?: return
        val tmux = CarLines.tmuxFromLink(intent.data) ?: return
        val sm = carContext.getCarService(ScreenManager::class.java)
        sm.popToRoot() // keep the stack at list -> session, whatever was open
        sm.push(SessionScreen(carContext, d, tmux))
    }
}

/** The screen a session starts on. A notification tap (a [tmux]) opens that session with the list UNDER it, so Back
 *  goes to the list: the list is pushed, the session is returned. */
internal fun entryScreen(ctx: androidx.car.app.CarContext, deps: CarDeps, tmux: String?, sm: ScreenManager): Screen {
    val root = SessionsScreen(ctx, deps)
    if (tmux == null) return root
    sm.push(root)
    return SessionScreen(ctx, deps, tmux)
}
