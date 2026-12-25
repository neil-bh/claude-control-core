package app.claudecontrol.update

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.async
import kotlinx.coroutines.awaitAll
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.withContext
import okhttp3.OkHttpClient
import okhttp3.Request
import org.json.JSONObject
import app.claudecontrol.Compat
import java.io.IOException
import java.util.concurrent.TimeUnit

/**
 * The Claude Control family as app-releases lists it, for the Apps screen: which apps there are, which of them
 * can run on THIS platform (the others are "N/A here", never offered), and their latest published versions, read from
 * each app's raw latest.json. The platform is a parameter, so the table is tested for Android and Windows alike.
 */
object Family {
    enum class Platform { ANDROID, WINDOWS }

    /** [ids]: the app-releases ids it may be published under, first one preferred (the Android app is renamed from
     *  cc-companion, so more than one is tried and the highest version wins). [exts]: the file kinds it ships as. */
    data class App(val key: String, val name: String, val about: String, val ids: List<String>, val platform: Platform, val exts: List<String>, val self: Boolean = false)

    val APPS = listOf(
        App("claude_control", "Claude Control", "This app: Claude Control, alerts, usage and the car.", AppReleases.APP_IDS, Platform.ANDROID, listOf(".apk"), self = true),
        App("windows", "Claude Control for Windows", "Claude Control in its own window, usage in the tray.", listOf("claude-control-windows"), Platform.WINDOWS, listOf(".exe")),
        App("tunnel", "Tunnel Control", "SSH forwards for Rojo, Studio and MCP.", listOf("tunnel-control"), Platform.WINDOWS, listOf(".exe")),
        App("rbv", "RBV Control", "Remote Browser View: lets Claude see your browser.", listOf("rbv-control"), Platform.WINDOWS, listOf(".exe")),
    )

    /** Apps that run on [here] first, the rest (N/A here) after; order inside each kept. */
    fun ordered(here: Platform): List<App> = APPS.filter { it.platform == here } + APPS.filter { it.platform != here }

    fun runsHere(a: App, here: Platform) = a.platform == here

    enum class State { NOT_HERE, UNKNOWN, NOT_PUBLISHED, UP_TO_DATE, UPDATE, INSTALL }

    /** What to show for [a]: [latest] the newest published version (null: none), [installed] the version on this
     *  device (null: not installed or not known), [asked] whether app-releases has been asked yet. */
    fun state(a: App, here: Platform, asked: Boolean, latest: String?, installed: String?): State = when {
        !runsHere(a, here) -> State.NOT_HERE
        !asked -> State.UNKNOWN
        latest == null -> State.NOT_PUBLISHED
        installed == null -> State.INSTALL
        Compat.newer(latest, installed) -> State.UPDATE
        else -> State.UP_TO_DATE
    }

    /** One app's answer: the newest checked offer, or why there is none. */
    data class Latest(val offer: AppReleases.Offer?, val why: String?, /** true: no answer at all from GitHub (as opposed to "nothing published") */ val unreachable: Boolean = false)

    /** The newest version published for [a] under any of its ids; [fetch] gets a URL's text (null: not there). */
    fun latest(a: App, fetch: (String) -> String?): Latest {
        var best: AppReleases.Offer? = null
        var problem: String? = null
        for (id in a.ids) {
            val body = fetch(AppReleases.latestUrlFor(id)) ?: continue
            try {
                val o = AppReleases.parse(body, AppReleases.DOWNLOADS, a.ids, a.exts)
                if (best == null || Compat.newer(o.version, best.version)) best = o
            } catch (e: IllegalArgumentException) {
                problem = e.message
            }
        }
        return if (best != null) Latest(best, null) else Latest(null, problem)
    }

    /** One entry of an app's CHANGELOG.json (newest first), for the "What's new" view. */
    data class Entry(val version: String, val date: String, val title: String, val notes: List<String>)

    fun changelog(json: String, max: Int = 5): List<Entry> = try {
        val a = JSONObject(json).optJSONArray("entries")
        (0 until (a?.length() ?: 0)).mapNotNull { i ->
            val e = a!!.optJSONObject(i) ?: return@mapNotNull null
            val n = e.optJSONArray("notes")
            Entry(e.optString("version"), e.optString("date"), e.optString("title"), (0 until (n?.length() ?: 0)).map { n!!.optString(it) })
        }.filter { it.version.isNotBlank() }.take(max)
    } catch (e: Exception) { emptyList() }

    fun changelogUrl(id: String) = "${AppReleases.RAW}$id/CHANGELOG.json"
}

/** What the Apps screen asks for: every app's newest release and its notes. A fake in tests: nothing reaches GitHub. */
interface FamilyFeed {
    suspend fun all(apps: List<Family.App> = Family.APPS): Map<String, Family.Latest>
    suspend fun notes(a: Family.App): List<Family.Entry>
}

/** Reads app-releases' small text files (3 s each, in parallel). */
class FamilySource(http: OkHttpClient) : FamilyFeed {
    private val quick = http.newBuilder().callTimeout(3, TimeUnit.SECONDS).build()

    /** (did GitHub answer at all, the text or null). A 404 is an answer: nothing published. */
    private fun probe(url: String): Pair<Boolean, String?> = try {
        quick.newCall(Request.Builder().url(url).header("Cache-Control", "no-cache").build()).execute().use { r ->
            true to (if (!r.isSuccessful) null else r.body?.source()?.let { s -> s.request(256 * 1024 + 1); if (s.buffer.size > 256 * 1024) null else s.readUtf8() })
        }
    } catch (e: IOException) { false to null }

    fun get(url: String): String? = probe(url).second

    override suspend fun all(apps: List<Family.App>): Map<String, Family.Latest> = coroutineScope {
        apps.map { a ->
            async(Dispatchers.IO) {
                var reached = false
                val l = Family.latest(a) { u -> probe(u).let { (ok, body) -> if (ok) reached = true; body } }
                a.key to (if (reached) l else l.copy(unreachable = true))
            }
        }.awaitAll().toMap()
    }

    override suspend fun notes(a: Family.App): List<Family.Entry> = withContext(Dispatchers.IO) {
        for (id in a.ids) get(Family.changelogUrl(id))?.let { j -> Family.changelog(j).takeIf { it.isNotEmpty() }?.let { return@withContext it } }
        emptyList()
    }
}
