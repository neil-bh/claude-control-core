package app.claudecontrol.web

/**
 * What to do when a page in the WebView asks for a device resource (WebChromeClient.onPermissionRequest).
 * The board needs the microphone (dictation, Conversation Flow) and nothing else, so only audio capture is ever
 * granted, and only to the board's own origin. Pure, so it is tested without a device.
 */
object WebPermissions {
    /** android.webkit.PermissionRequest.RESOURCE_AUDIO_CAPTURE, repeated so this stays plain Kotlin. */
    const val AUDIO = "android.webkit.resource.AUDIO_CAPTURE"

    sealed class Decision {
        /** Grant exactly these now. */
        data class Grant(val resources: List<String>) : Decision()
        /** The app itself lacks RECORD_AUDIO: ask Android first, then grant [resources] if allowed. */
        data class AskAndroidFirst(val resources: List<String>) : Decision()
        data class Deny(val why: String) : Decision()
    }

    fun decide(origin: String?, resources: List<String>, board: BoardOrigin?, appHasMic: Boolean): Decision {
        if (board == null || !board.owns(origin)) return Decision.Deny("only Claude Control may use the microphone")
        val wanted = resources.filter { it == AUDIO }
        if (wanted.isEmpty()) return Decision.Deny("only the microphone is ever granted")
        // a request for audio and the camera together gets audio only (grant() takes a subset)
        return if (appHasMic) Decision.Grant(wanted) else Decision.AskAndroidFirst(wanted)
    }
}
