package app.claudecontrol.phone

import android.app.DownloadManager
import android.content.ContentValues
import android.content.Context
import android.net.Uri
import android.os.Handler
import android.os.Looper
import android.os.Environment
import android.provider.MediaStore
import android.webkit.CookieManager
import android.webkit.URLUtil
import android.widget.Toast
import okhttp3.Request
import org.json.JSONObject
import app.claudecontrol.api.HttpBoardApi
import java.io.InputStream
import java.util.concurrent.TimeUnit

/** Files the board's page asks to download: DownloadManager for http(s), the page itself for blob:/data:, MediaStore for the bytes it hands back. */
internal object BoardDownloads {
    /** A download made in the page travels as a data: URL string; above this it is refused rather than run out of memory. */
    const val MAX_DATA_URL = 64 * 1024 * 1024

    /** A file name for Downloads: no folders, no control characters. */
    fun safeName(name: String): String =
        name.substringAfterLast('/').substringAfterLast('\\').filter { !it.isISOControl() }.trim().trimStart('.').take(120).ifBlank { "download" }

    /**
     * The board sends downloads as application/octet-stream with the real name in Content-Disposition. URLUtil.guessFileName
     * swaps the extension of a name for the mime type's when the two disagree, and octet-stream's extension is ".bin": a
     * photo.mp4 saved as photo.bin. Asking it without the mime type keeps the real extension.
     */
    fun fileName(url: String, disposition: String?): String = URLUtil.guessFileName(url, disposition, null)

    fun isPageMade(url: String) = url.startsWith("blob:") || url.startsWith("data:")

    /** Made in the page: only the page can read it, so it reads it and hands the bytes over (Bridge.saveDownload). */
    fun pageReadScript(url: String, name: String, mime: String?, bridge: String, key: String): String {
        val q = JSONObject::quote
        return "(function(){fetch(${q(url)}).then(function(r){return r.blob()}).then(function(b){var f=new FileReader();" +
            "f.onloadend=function(){$bridge.saveDownload(f.result,${q(name)},b.type||${q(mime ?: "")},'$key')};f.readAsDataURL(b)})" +
            ".catch(function(e){$bridge.saveDownload('',${q(name)},'','$key')})})()"
    }

    /** Queue an http(s) download with the board's cookie; a toast says what happened. */
    fun enqueue(ctx: Context, url: String, name: String, mime: String?, userAgent: String) {
        if (!url.startsWith("https://") && !url.startsWith("http://")) return
        try {
            val req = DownloadManager.Request(Uri.parse(url))
                .setTitle(name)
                .setMimeType(mime)
                .setNotificationVisibility(DownloadManager.Request.VISIBILITY_VISIBLE_NOTIFY_COMPLETED)
                .setDestinationInExternalPublicDir(Environment.DIRECTORY_DOWNLOADS, name)
            CookieManager.getInstance().getCookie(url)?.let { req.addRequestHeader("Cookie", it) }
            // No X-Board-Device here: DownloadManager re-sends its headers on a redirect, which could carry the token to
            // another host. The board's own cookie (HttpOnly, host-scoped, in the Cookie header above) carries the sign-in.
            req.addRequestHeader("User-Agent", userAgent)
            ctx.getSystemService(DownloadManager::class.java).enqueue(req)
            Toast.makeText(ctx, "Downloading $name", Toast.LENGTH_SHORT).show()
        } catch (e: Exception) {
            Toast.makeText(ctx, "Could not download $name: ${e.message}", Toast.LENGTH_LONG).show()
        }
    }

    /** The same download made by the app itself, for a board reached through the built-in Tailscale. Streams into Downloads. */
    fun fetch(ctx: Context, url: String, name: String, mime: String?, userAgent: String) {
        val app = ctx.applicationContext
        val cookie = CookieManager.getInstance().getCookie(url)
        Toast.makeText(app, "Downloading $name", Toast.LENGTH_SHORT).show()
        Thread {
            val ok = try {
                val client = HttpBoardApi.defaultClient().newBuilder()
                    .callTimeout(0, TimeUnit.MILLISECONDS).readTimeout(60, TimeUnit.SECONDS)
                    .followRedirects(false) // the cookie never travels to another address
                    .build()
                val req = Request.Builder().url(url).apply { cookie?.let { header("Cookie", it) } }.build()
                client.newCall(req).execute().use { r ->
                    val body = r.body
                    r.isSuccessful && body != null && save(app, body.byteStream(), name, mime.orEmpty())
                }
            } catch (e: Exception) {
                false
            }
            Handler(Looper.getMainLooper()).post {
                Toast.makeText(app, if (ok) "Saved $name to Downloads" else "Could not download $name", Toast.LENGTH_LONG).show()
            }
        }.start()
    }

    fun saveBytes(ctx: Context, bytes: ByteArray, name: String, mime: String): Boolean = save(ctx, bytes.inputStream(), name, mime)

    private fun save(ctx: Context, from: InputStream, name: String, mime: String): Boolean {
        val resolver = ctx.contentResolver
        val values = ContentValues().apply {
            put(MediaStore.Downloads.DISPLAY_NAME, name)
            put(MediaStore.Downloads.MIME_TYPE, mime.ifBlank { "application/octet-stream" })
            put(MediaStore.Downloads.IS_PENDING, 1)
        }
        val uri = resolver.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, values) ?: return false
        return try {
            resolver.openOutputStream(uri)?.use { from.copyTo(it) } ?: throw java.io.IOException("no stream")
            values.clear()
            values.put(MediaStore.Downloads.IS_PENDING, 0)
            resolver.update(uri, values, null, null)
            true
        } catch (e: Exception) {
            resolver.delete(uri, null, null)
            false
        }
    }
}
