package app.claudecontrol.update

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.async
import kotlinx.coroutines.awaitAll
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.withContext
import okhttp3.OkHttpClient
import okhttp3.Request
import org.json.JSONObject
import app.claudecontrol.BuildConfig
import app.claudecontrol.CompanionInfo
import app.claudecontrol.Compat
import java.io.File
import java.io.IOException
import java.security.MessageDigest
import java.util.concurrent.TimeUnit

/**
 * Updates from a GitHub update feed ([BuildConfig.FEED_URL], set at build time with -PfeedUrl=; EMPTY by default, so a
 * build made from source never replaces itself with someone else's build), with the board on the server as the
 * fallback it always was. With no feed configured the GitHub check is skipped and says so. The feed is either one
 * latest.json URL, or a base URL holding <id>/latest.json (and <id>/CHANGELOG.json) for each app; its releases
 * repo is read from the github.com / raw.githubusercontent.com address:
 *
 *   GET <feed>/<id>/latest.json   (or the one latest.json URL)
 *       {app, version, tag, asset, url, sha256, size, date, notes_title, min_os?}
 *   GET <url>  (https://github.com/<owner>/<repo>/releases/download/<tag>/<asset>; GitHub redirects to its storage)
 *
 * The board is asked only when GitHub cannot be reached or has nothing published; a GitHub answer that is there but
 * wrong stops the update and says so. Whichever source, the APK is written to the app's cache while its SHA-256 is
 * worked out, and handed to Android's installer only if its size and SHA-256 match what that source promised. No
 * token anywhere: the repo is public.
 */
object AppReleases {
    /** The id this app was first published under ("CC Companion"; on GitHub). */
    const val APP_ID = "cc-companion"
    /** the ids this app may be published under, newest name first. The Android app is "Claude Control" now;
     *  the feed may rename the entry, so every one is asked and the highest version wins (see [Updater.check]). */
    val APP_IDS = listOf("claude-control-android", "claude-control", APP_ID)
    /** BuildConfig.FEED_URL; "" = no feed. A var so tests can switch one on. */
    @JvmStatic var feed: String = BuildConfig.FEED_URL.trim()
    val enabled: Boolean get() = feed.isNotEmpty()
    const val NO_FEED = "No update feed is configured for this build"
    private val single get() = feed.substringBefore('?').endsWith(".json")
    /** The folder holding <id>/latest.json and <id>/CHANGELOG.json (or the folder of the one latest.json). */
    val RAW: String get() = if (!enabled) "" else if (single) feed.substringBeforeLast('/') + "/" else feed.trimEnd('/') + "/"
    fun latestUrlFor(id: String) = if (!enabled) "" else if (single) feed else "$RAW$id/latest.json"
    val LATEST_URL: String get() = latestUrlFor(APP_ID)
    /** Where GitHub serves this feed's release assets, read from the feed's own github address ("" when it is not one). */
    val DOWNLOADS: String get() = Regex("^https://(?:github\\.com|raw\\.githubusercontent\\.com)/([^/]+)/([^/]+)").find(feed)
        ?.let { "https://github.com/${it.groupValues[1]}/${it.groupValues[2]}/releases/download/" } ?: ""
    const val MAX_SIZE = 200L * 1048576

    private val VER = Regex("^\\d{1,9}(\\.\\d{1,6}){0,3}$")
    private val SHA = Regex("^[0-9a-f]{64}$")
    private val PLAIN = Regex("^[A-Za-z0-9][A-Za-z0-9._-]{0,120}$")

    /** One build that can be installed, from either source: [from] is "GitHub" or "the board". */
    data class Offer(val version: String, val code: Int?, val url: String, val sha256: String, val size: Long, val from: String, val title: String? = null)

    /** What GitHub said. */
    sealed class Check {
        data class Found(val offer: Offer) : Check()
        /** Not reachable, or nothing published: the board is asked instead. */
        data class Unavailable(val why: String) : Check()
        /** Reachable, but the answer fails its checks: the update stops here. */
        data class Bad(val why: String) : Check()
    }

    /** latest.json, checked as the contract says; throws IllegalArgumentException in plain words. */
    fun parse(json: String, downloads: String = DOWNLOADS, ids: Collection<String> = APP_IDS, exts: List<String> = listOf(".apk")): Offer {
        val o = try { JSONObject(json) } catch (e: Exception) { throw IllegalArgumentException("GitHub's latest.json is not JSON") }
        val ver = o.optString("version")
        val sha = o.optString("sha256").lowercase()
        val size = o.optLong("size", -1)
        val tag = o.optString("tag")
        val asset = o.optString("asset")
        val url = o.optString("url")
        require(o.optString("app") in ids) { "GitHub's latest.json is for another app" }
        require(VER.matches(ver)) { "GitHub's latest.json: the version is not numbers and dots" }
        require(SHA.matches(sha)) { "GitHub's latest.json: no SHA-256" }
        require(size in 1..MAX_SIZE) { "GitHub's latest.json: the size is not believable" }
        require(PLAIN.matches(tag) && PLAIN.matches(asset) && !(tag + asset).contains("..")) { "GitHub's latest.json: the tag or file name is not plain" }
        require(exts.any { asset.endsWith(it) }) { "GitHub's latest.json names a file that is not " + (if (exts == listOf(".apk")) "an APK" else "the kind this app expects") }
        require(url == "$downloads$tag/$asset") { "GitHub's latest.json names a download outside the update feed" }
        return Offer(ver, null, url, sha, size, FROM_GITHUB, o.optString("notes_title").ifBlank { null }?.take(200))
    }

    const val FROM_GITHUB = "GitHub"
    const val FROM_BOARD = "Claude Control"

    /** The board's own build as an offer (its APK route, its SHA-256 and size), or null when it has none to give. */
    fun boardOffer(info: CompanionInfo?, boardBase: String): Offer? {
        if (info == null || !info.available || info.latestVersion == null) return null
        val sha = info.apkSha256?.lowercase() ?: return null
        val size = info.apkSize ?: return null
        if (!SHA.matches(sha) || size !in 1..MAX_SIZE) return null
        return Offer(info.latestVersion, info.latestCode, boardBase.trimEnd('/') + "/api/control/companion/apk", sha, size, FROM_BOARD)
    }

    /** What the screen offers. [offer] null: nothing to install; [words] says why, or what is offered. */
    data class Pick(val offer: Offer?, val words: String)

    /** GitHub first; the board only when GitHub is unavailable. Pure, so it is tested. */
    fun pick(gh: Check, info: CompanionInfo?, boardBase: String, appVersion: String, appCode: Int): Pick {
        fun newer(o: Offer) = if (o.code != null) o.code > appCode else Compat.newer(o.version, appVersion)
        return when (gh) {
            is Check.Found -> if (newer(gh.offer)) Pick(gh.offer, "Update available: ${gh.offer.version} from GitHub, this is $appVersion.")
                else Pick(null, "Up to date: $appVersion is the newest on GitHub.")
            is Check.Bad -> Pick(null, "Updates from GitHub are stopped: ${gh.why}.")
            is Check.Unavailable -> {
                val b = boardOffer(info, boardBase)
                when {
                    b != null && newer(b) -> Pick(b, "Update available: ${b.version} from Claude Control (${gh.why}), this is $appVersion.")
                    b != null -> Pick(null, "Up to date: $appVersion (${gh.why}; Claude Control has ${b.version}).")
                    else -> Pick(null, "${gh.why.replaceFirstChar { it.uppercase() }}, and Claude Control has no build to offer.")
                }
            }
        }
    }

    /** Is [bytes]' SHA-256 [sha256]: used by tests; downloads hash as they stream. */
    fun sha256(bytes: ByteArray): String = MessageDigest.getInstance("SHA-256").digest(bytes).joinToString("") { "%02x".format(it) }
}

/** Raised when an update cannot go ahead; the message is for the screen. */
class UpdateError(words: String) : IOException(words)

/** Where the screen checks for updates and downloads them; [Updater] is the real one, tests use a fake. */
interface UpdateSource {
    suspend fun check(): AppReleases.Check
    suspend fun download(o: AppReleases.Offer, dir: File, progress: (Long) -> Unit = {}): File
}

/** Talks to GitHub (and downloads from the board). The URLs are fields so tests point it at a local server. */
class Updater(
    private val http: OkHttpClient,
    private val latestUrl: String = AppReleases.LATEST_URL,
    private val downloads: String = AppReleases.DOWNLOADS,
    /** Other places the same app may be published: by default, its current ids. Tests pass none. */
    private val alsoTry: List<String> = if (latestUrl == AppReleases.LATEST_URL) AppReleases.APP_IDS.map { AppReleases.latestUrlFor(it) }.filter { it != latestUrl } else emptyList(),
) : UpdateSource {
    private val quick = http.newBuilder().callTimeout(3, TimeUnit.SECONDS).build()
    // GitHub redirects the download to its storage, over HTTPS: never follow one that drops to plain HTTP
    private val slow = http.newBuilder().callTimeout(10, TimeUnit.MINUTES).readTimeout(60, TimeUnit.SECONDS).followSslRedirects(false).build()

    /** Every place this app may be published, the highest version winning; a bad answer only matters when there is no good one. */
    override suspend fun check(): AppReleases.Check {
        if (latestUrl.isEmpty()) return AppReleases.Check.Unavailable(AppReleases.NO_FEED)
        // in parallel: each has its own 3 s call timeout, so the whole check is still 3 s, not 3 s per id
        val all = coroutineScope { (listOf(latestUrl) + alsoTry).map { async { checkOne(it) } }.awaitAll() }
        val found = all.filterIsInstance<AppReleases.Check.Found>()
        if (found.isNotEmpty()) return found.reduce { a, b -> if (Compat.newer(b.offer.version, a.offer.version)) b else a }
        return all.firstOrNull { it is AppReleases.Check.Bad } ?: all.first()
    }

    private suspend fun checkOne(url: String): AppReleases.Check = withContext(Dispatchers.IO) {
        try {
            quick.newCall(Request.Builder().url(url).header("Cache-Control", "no-cache").build()).execute().use { r ->
                when {
                    r.code == 404 -> AppReleases.Check.Unavailable("GitHub has nothing published for this app yet")
                    r.code >= 500 || r.code == 429 -> AppReleases.Check.Unavailable("GitHub answered ${r.code}")
                    !r.isSuccessful -> AppReleases.Check.Bad("GitHub answered ${r.code}")
                    else -> {
                        val body = r.body?.source()?.let { s -> s.request(64 * 1024 + 1); if (s.buffer.size > 64 * 1024) null else s.readUtf8() }
                        if (body == null) AppReleases.Check.Bad("GitHub's latest.json is too large")
                        else try { AppReleases.Check.Found(AppReleases.parse(body, downloads)) } catch (e: IllegalArgumentException) {
                            AppReleases.Check.Bad(e.message ?: "GitHub's latest.json is not right")
                        }
                    }
                }
            }
        } catch (e: IOException) {
            AppReleases.Check.Unavailable("GitHub could not be reached")
        }
    }

    /** Downloads [o] into [dir] (one file, replaced each time) and returns it only if its size and SHA-256 match. */
    override suspend fun download(o: AppReleases.Offer, dir: File, progress: (Long) -> Unit): File = withContext(Dispatchers.IO) {
        if (o.from == AppReleases.FROM_GITHUB && !o.url.startsWith(downloads)) throw UpdateError("That download is not from the update feed.")
        dir.mkdirs()
        val out = File(dir, "update.apk")
        out.delete()
        val md = MessageDigest.getInstance("SHA-256")
        var n = 0L
        try {
            slow.newCall(Request.Builder().url(o.url).build()).execute().use { r ->
                if (!r.isSuccessful) throw UpdateError("The download from ${o.from} failed (${r.code}).")
                val src = r.body?.byteStream() ?: throw UpdateError("The download from ${o.from} was empty.")
                out.outputStream().use { w ->
                    val buf = ByteArray(64 * 1024)
                    while (true) {
                        val k = src.read(buf)
                        if (k < 0) break
                        n += k
                        if (n > o.size) throw UpdateError("The download from ${o.from} is larger than it said.")
                        md.update(buf, 0, k)
                        w.write(buf, 0, k)
                        progress(n)
                    }
                }
            }
            if (n != o.size) throw UpdateError("The download is $n bytes, ${o.from} said ${o.size}.")
            val got = md.digest().joinToString("") { "%02x".format(it) }
            if (got != o.sha256) throw UpdateError("The download does not match the SHA-256 ${o.from} gave, so it was not installed.")
            out
        } catch (e: UpdateError) {
            out.delete(); throw e
        } catch (e: IOException) {
            out.delete(); throw UpdateError("The download from ${o.from} failed: ${e.message ?: "no reason given"}.")
        }
    }
}
