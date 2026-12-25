package app.claudecontrol

import android.app.Application
import app.claudecontrol.auth.DeviceAuth
import app.claudecontrol.net.Tailnet

class App : Application() {
    override fun onCreate() {
        super.onCreate()
        Tailnet.init(this) // nothing starts until a call or the web view needs it
        DeviceAuth.install(this) // the sign-in token store; built only when first asked for
    }
}
