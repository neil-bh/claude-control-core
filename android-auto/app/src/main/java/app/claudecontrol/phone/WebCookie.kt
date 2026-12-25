package app.claudecontrol.phone

import android.webkit.CookieManager
import app.claudecontrol.auth.DeviceAuth

/** The board's device cookie in the WebView: one place for its attributes. */
object WebCookie {
    private const val ATTRS = "; Path=/; Max-Age=%d; Secure; HttpOnly; SameSite=Strict"

    fun set(url: String, token: String) {
        CookieManager.getInstance().setCookie(url, "${DeviceAuth.COOKIE}=$token" + ATTRS.format(31536000))
    }

    fun expire(url: String) {
        CookieManager.getInstance().setCookie(url, "${DeviceAuth.COOKIE}=" + ATTRS.format(0))
    }
}
