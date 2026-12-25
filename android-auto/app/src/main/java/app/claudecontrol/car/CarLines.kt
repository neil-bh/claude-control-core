package app.claudecontrol.car

import app.claudecontrol.api.BoardSession
import app.claudecontrol.api.SessionState

/**
 * The words the car screens use. Pure functions, so the wording is tested without a car: short enough to read
 * in a glance (the driving restrictions cut long text anyway), the state first, no code or paths.
 */
internal object CarLines {
    const val GLANCE = 56
    const val SUMMARY = 200

    /** "Claude needs your permission to use Bash" -> "Bash". */
    fun tool(waitWhat: String): String? =
        Regex("use ([A-Za-z][A-Za-z0-9_ ]{0,24}?)\\s*$").find(waitWhat.trim())?.groupValues?.get(1)

    /** What Approve would say yes to: "Bash: git status", the REAL command from the permission dialog, or null
     *  when the board did not send one (never approve blind). */
    fun approvalDetail(s: BoardSession): String? {
        val cmd = s.command?.replace(Regex("\\s+"), " ")?.trim()?.takeIf { it.isNotEmpty() && !looksLikeHint(it) } ?: return null
        val tool = tool(s.waitWhat)
        return if (tool == null) cmd else "$tool: $cmd"
    }

    private val HINT = Regex(
        "^(tip:|esc to |enter to |tab to |do you want|\\d\\s*[.)]\\s*(yes|no)\\b|[\\u276F>]\\s*\\d\\s*[.)])|auto mode",
        RegexOption.IGNORE_CASE,
    )

    /** True when the "command" is really one of Claude Code's own hint or menu lines, never a command to approve. */
    fun looksLikeHint(text: String): Boolean = HINT.containsMatchIn(text.trim())

    /** The command cut to [n] characters with an ellipsis, for a screen. */
    fun shown(d: String, n: Int): String = if (d.length <= n) d else d.substring(0, n - 1).trimEnd() + "…"

    private val RISKY = Regex(
        "\\b(rm|sudo|su|dd|mkfs|chmod|chown|chgrp|ssh|scp|rsync|kill|killall|pkill|shutdown|reboot|poweroff|systemctl|mount|umount|" +
            "drop|delete|remove|wipe|erase|truncate|purge|overwrite|force|forced|reset|clean|revert|rebase|push|publish|deploy|release|" +
            "eval|exec|install|uninstall|secrets?|credentials?|passwords?|passwd|tokens?|keys?|keychain|env)\\b" +
            "|--force|-f\\b|\\.env|\\.ssh|\\.pem|id_rsa|authorized_keys|/dev/|/etc/|>\\s*/|\\|\\s*(sh|bash)|docker\\s+(rm|rmi|system|volume)|git\\s+(push|reset|clean)",
        RegexOption.IGNORE_CASE,
    )

    /** True when the words look like something that must not be approved from a car. Errs towards refusing. */
    fun looksRisky(text: String): Boolean = RISKY.containsMatchIn(text)

    /** Shell characters that chain, redirect, substitute or continue a command: any of them and the car refuses. */
    private val SHELL_META = Regex("[;&|<>`$()\\\\{}\\n\\r\u21b5*?~]|\\.\\.")

    /** A plain relative file or folder name (no dotfiles, no "..", no absolute path) or a path under /tmp/. */
    private val SAFE_PATH = Regex("^(/tmp/[A-Za-z0-9_][A-Za-z0-9_./-]*|[A-Za-z0-9_][A-Za-z0-9_/-]*(\\.[A-Za-z0-9_-]+)*)$")
    private val SECRETISH = Regex("secret|token|password|passwd|credential|\\bkey|id_rsa|netrc|\\.pem|hosts\\.yml|\\.env", RegexOption.IGNORE_CASE)

    /** The exact flags each command may carry; any other flag refuses (options are where harm hides: --output, --pre, -o). */
    private val FLAGS: Map<String, Set<String>> = mapOf(
        "ls" to setOf("-l", "-a", "-la", "-al", "-lh", "-lah", "-h", "-1", "-t", "-lt"),
        "cat" to setOf("-n"), "head" to setOf("-n"), "tail" to setOf("-n"), "wc" to setOf("-l", "-w", "-c"),
        "pwd" to emptySet(), "date" to emptySet(), "whoami" to emptySet(), "uname" to setOf("-a"), "hostname" to emptySet(), "id" to emptySet(),
        "git status" to setOf("--short", "-s", "-sb", "--porcelain", "-b"),
        "git log" to setOf("--oneline", "--stat", "-n", "--graph", "--decorate"),
        "git diff" to setOf("--stat", "--name-only", "--name-status", "--shortstat"),
        "git show" to setOf("--stat", "--name-only", "--oneline", "-s"),
        "git branch" to setOf("--show-current"),
        "git remote" to setOf("-v"),
    )

    /**
     * The ONLY commands the car may approve: one short line, no shell characters, a command on a short read-only
     * list with only its listed flags and plain relative paths (or `touch` of one file under /tmp). Everything else,
     * and anything cut short, multi-line or unknown, is approved on the phone: what is not listed is refused.
     * Running tests, find, grep, rg, tree, echo and absolute paths are deliberately not on the list.
     */
    fun isHarmlessCommand(cmd: String): Boolean {
        val c = cmd.trim()
        if (c.isEmpty() || c.length > 120 || c.endsWith("\u2026") || SHELL_META.containsMatchIn(c) || SECRETISH.containsMatchIn(c)) return false
        val w = c.split(Regex("\\s+"))
        val name = if (w[0] == "git" && w.size >= 2) "git ${w[1]}" else w[0]
        if (w[0] == "touch") return w.size == 2 && w[1].startsWith("/tmp/") && SAFE_PATH.matches(w[1])
        val flags = FLAGS[name] ?: return false
        val args = w.drop(if (w[0] == "git") 2 else 1)
        val numeric = Regex("^-?[0-9]{1,4}$")
        return args.all { a ->
            when {
                a.startsWith("-") && numeric.matches(a) -> name == "git log" || name == "head" || name == "tail"
                a.startsWith("-") -> a in flags
                numeric.matches(a) -> name in setOf("git log", "head", "tail")
                else -> SAFE_PATH.matches(a) && name !in setOf("git branch", "git remote", "git status", "pwd", "date", "whoami", "hostname", "id", "uname")
            }
        }
    }

    /** The car's verdict on a permission prompt: [detail] to show, [ok] only when there is detail and it looks harmless. */
    data class Approval(val ok: Boolean, val detail: String?, val why: String)

    fun approval(s: BoardSession): Approval {
        val d = approvalDetail(s)
        val tool = tool(s.waitWhat)
        val cmd = s.command?.replace(Regex("\\s+"), " ")?.trim().orEmpty()
        return when {
            d == null -> Approval(false, null, "Approve this on the phone: Claude Control did not send the command.")
            tool != null && !tool.equals("Bash", ignoreCase = true) -> Approval(false, d, "Approve this on the phone: only simple commands can be approved from the car.")
            looksRisky(d) || looksRisky(s.waitWhat) || looksRisky(s.doingWhat) -> Approval(false, d, "Approve this on the phone: it could change or delete things.")
            !isHarmlessCommand(cmd) -> Approval(false, d, "Approve this on the phone: the car only approves simple read-only commands.")
            else -> Approval(true, d, "")
        }
    }

    /** What Read aloud says on a permission prompt: the question with its detail. */
    fun approvalSpeech(s: BoardSession): String {
        val a = approval(s)
        return "Needs permission. " + (a.detail?.let { "It wants to run: ${shown(it, 160)}. " } ?: "") + (if (a.ok) "Say approve with the button." else a.why)
    }

    /** Why the car must not type free text into this session, or null when it may. A permission menu takes Enter/digits. */
    fun typingBlocked(s: BoardSession?): String? =
        if (s != null && s.isPermission) "Answer permission prompts with Approve, or on the phone." else null

    /** Dictation may go straight in only when nothing is waiting on the session. */
    fun autoSendAllowed(s: BoardSession?): Boolean = s != null && s.state != SessionState.NEEDS_INPUT

    /** What it wants from you, as the shortest question: "Approve Bash?" or the question itself. */
    fun needLine(s: BoardSession): String = when {
        s.isPermission -> "Approve " + (tool(s.waitWhat) ?: "this step") + "?"
        else -> clip(
            s.waitWhat.substringAfter(": ", s.waitWhat).ifBlank { "Waiting for your answer" }.replaceFirstChar { it.uppercase() },
            GLANCE,
        )
    }

    /** The one line under a session's name. */
    fun glance(s: BoardSession): String = when (s.state) {
        SessionState.NEEDS_INPUT -> needLine(s)
        SessionState.WORKING -> clip(s.task.ifBlank { s.doing }, GLANCE)
        else -> clip(s.sayText.ifBlank { s.task }, GLANCE)
    }

    fun minutes(seconds: Double): String {
        val m = (seconds / 60).toLong().coerceAtLeast(0)
        return when {
            m < 1 -> "just now"
            m < 60 -> "$m min"
            else -> (m / 60).toString() + " h" + (if (m % 60 > 0) " ${m % 60} min" else "")
        }
    }

    /** "~18 min left" from the progress line's ETA; "" when there is none or it has passed. */
    fun left(s: BoardSession, now: Double): String {
        val eta = s.progress?.eta ?: return ""
        if (s.state != SessionState.WORKING || now <= 0.0 || eta <= now) return ""
        val m = Math.ceil((eta - now) / 60).toLong()
        return if (m < 60) "~$m min left" else "~${m / 60} h" + (if (m % 60 > 0) " ${m % 60} min" else "") + " left"
    }

    /** A progress line that only says it finished ("done", "all done"): not what the session is doing now. */
    private val FINISHED = Regex("^(all )?(done|finished|complete)\\b", RegexOption.IGNORE_CASE)

    /** What a working session is doing, at most [n] (40) characters: its progress words, else the tool, else the task. */
    fun doingLine(s: BoardSession, n: Int = 40): String =
        clip(listOf(s.progress?.text.orEmpty(), s.task, s.doing).firstOrNull { it.isNotBlank() && !FINISHED.containsMatchIn(it.trim()) } ?: "Working", n)

    /** The line under a WORKING row: "Step 3/5 · ~18 min left" (what the progress tool reports), else time in state. */
    fun workingClock(s: BoardSession, now: Double): String {
        val p = s.progress
        val parts = listOfNotNull(
            p?.step?.takeIf { it.isNotBlank() }?.let { "Step $it" },
            left(s, now).takeIf { it.isNotEmpty() },
        )
        return if (parts.isEmpty()) since(s, now) else clip(parts.joinToString(" · "), GLANCE)
    }

    /** The calm detail under "All clear": "3 working · first done ~6 min". */
    fun allClear(all: List<BoardSession>, now: Double): String {
        val w = all.filter { it.state == SessionState.WORKING }
        if (w.isEmpty()) return "Nothing is running."
        val soon = w.mapNotNull { s -> s.progress?.eta?.takeIf { it > now }?.let { (it - now) } }.minOrNull()
        val tail = soon?.let { " · first done ~" + Math.ceil(it / 60).toLong() + " min" } ?: ""
        return "${w.size} working$tail"
    }

    /** "3 working · 2 idle": the quiet count under All clear. */
    fun counts(all: List<BoardSession>): String {
        val w = all.count { it.state == SessionState.WORKING }
        val i = all.count { it.state == SessionState.IDLE }
        return listOfNotNull(w.takeIf { it > 0 }?.let { "$it working" }, i.takeIf { it > 0 }?.let { "$it idle" }).joinToString(" · ").ifEmpty { "Nothing running" }
    }

    /** The one line under a grid tile's name, short enough for a tile: the need, the clock or the last thing said. */
    fun tileLine(s: BoardSession, now: Double): String = when (s.state) {
        SessionState.NEEDS_INPUT -> clip(needLine(s), 26)
        SessionState.WORKING -> clip(workingClock(s, now), 26)
        else -> since(s, now).ifBlank { "Idle" }
    }

    /** How long it has been in this state: "Waiting 6 min", "Working 12 min", "Idle 19 min". */
    fun since(s: BoardSession, now: Double): String {
        if (s.since <= 0.0 || now <= 0.0) return ""
        val t = minutes(now - s.since)
        val fresh = t == "just now"
        return when (s.state) {
            SessionState.NEEDS_INPUT -> if (fresh) "Waiting: just now" else "Waiting $t"
            SessionState.WORKING -> if (fresh) "Just started" else "Working $t"
            else -> if (fresh) "Idle: just now" else "Idle $t"
        }
    }

    /** A reply cut to its first sentences, for a screen you only glance at. */
    /** Row one of a session: "Idle · just now", "Needs you · 6 min": the state word once, then how long. */
    fun stateLine(s: BoardSession, now: Double): String =
        if (s.since <= 0.0 || now <= 0.0) s.state.words else s.state.words + " · " + minutes(now - s.since)

    /** The second line of a Needs-you row: the command (cut to [n]) for a permission wait, "Question" otherwise. */
    fun needDetail(s: BoardSession, n: Int = 40): String =
        if (s.isPermission) approvalDetail(s)?.let { shown(it, n) } ?: "Approve on the phone" else "Question"

    /** How many sessions a grid of [max] tiles shows: all of them, or one tile fewer so the last can say "+N more". */
    fun gridShown(total: Int, max: Int): Int = if (total <= max) total else (max - 1).coerceAtLeast(0)

    fun summary(text: String, n: Int = SUMMARY): String {
        val t = text.replace(Regex("\\s+"), " ").trim()
        if (t.length <= n) return t
        val ends = Regex("[.!?](?=\\s|$)").findAll(t).map { it.range.last + 1 }.filter { it in 8..n }.toList()
        // at most two whole sentences: a glance, not a paragraph
        return if (ends.isNotEmpty()) t.substring(0, ends.getOrElse(1) { ends[0] }) else clip(t, n)
    }

    // ---- the root screen's tabs
    const val TAB_NEEDS = "needs"
    const val TAB_WORKING = "working"
    const val TAB_ALL = "all"
    const val TAB_ASK = "ask"

    fun forTab(id: String, all: List<BoardSession>): List<BoardSession> = when (id) {
        TAB_NEEDS -> all.filter { it.state == SessionState.NEEDS_INPUT }
        TAB_WORKING -> all.filter { it.state == SessionState.WORKING }
        else -> all
    }

    /** Open on what matters: needs-you if any, else working, else everything. */
    fun defaultTab(all: List<BoardSession>): String = when {
        all.any { it.state == SessionState.NEEDS_INPUT } -> TAB_NEEDS
        all.any { it.state == SessionState.WORKING } -> TAB_WORKING
        else -> TAB_ALL
    }

    fun emptyMessage(tab: String): String = when (tab) {
        TAB_NEEDS -> "Nothing needs you."
        TAB_WORKING -> "Nothing is running."
        else -> "No Claude sessions are running on the server."
    }

    /** "claudecontrol://session/<tmux>": what a car notification opens. */
    fun sessionLink(tmux: String): String = "claudecontrol://session/" + android.net.Uri.encode(tmux)

    private val TMUX = Regex("^[A-Za-z0-9._-]{1,80}$")

    /** [t] if it is a usable tmux session name, else null. */
    fun validTmux(t: String?): String? = t?.takeIf { TMUX.matches(it) }

    fun tmuxFromLink(uri: android.net.Uri?): String? =
        if (uri?.scheme == "claudecontrol" && uri.host == "session") validTmux(uri.lastPathSegment) else null
}
