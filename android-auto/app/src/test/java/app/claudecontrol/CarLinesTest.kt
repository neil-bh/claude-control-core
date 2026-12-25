package app.claudecontrol

import android.net.Uri
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import app.claudecontrol.car.AskClient
import app.claudecontrol.car.AskResult
import app.claudecontrol.car.CarLines

/** The car's wording and the small pure pieces (no car host needed). */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34])
class CarLinesTest {
    private val snap = demoSnapshot()
    private fun s(tmux: String) = snap.find(tmux)!!

    @Test fun permissionBecomesAShortQuestion() {
        assertEquals("Approve Bash?", CarLines.needLine(s("home-assistant")))
        assertEquals("Bash", CarLines.tool("Claude needs your permission to use Bash"))
        assertEquals("Approve this step?", CarLines.needLine(s("home-assistant").copy(waitWhat = "Claude needs your permission")))
    }

    @Test fun aQuestionDropsItsPrefix() {
        assertEquals("Which track plays in the lobby?", CarLines.needLine(s("my-game--visual")))
    }

    @Test fun glanceLinesAreShort() {
        for (x in snap.sessions) assertTrue(CarLines.glance(x).length <= CarLines.GLANCE)
    }

    @Test fun howLong() {
        assertEquals("just now", CarLines.minutes(20.0))
        assertEquals("5 min", CarLines.minutes(330.0))
        assertEquals("1 h", CarLines.minutes(3600.0))
        assertEquals("2 h 5 min", CarLines.minutes(7500.0))
        val x = s("home-assistant")
        assertEquals("Waiting 5 min", CarLines.since(x, x.since + 330))
        assertEquals("", CarLines.since(x, 0.0))
    }

    @Test fun summaryIsAtMostTwoWholeSentences() {
        assertEquals("One is here. Two is here.", CarLines.summary("One is here. Two is here. " + "Three is long and boring. ".repeat(20)))
        val long = "A sentence that is long enough to count. " + "x".repeat(300)
        assertTrue(CarLines.summary(long, 100).length <= 100)
        assertEquals("Short.", CarLines.summary("  Short.  "))
    }

    @Test fun tabsPickWhatMatters() {
        val all = snap.forCar()
        assertEquals("needs", CarLines.defaultTab(all))
        assertEquals(2, CarLines.forTab("needs", all).size)
        assertEquals(all.size, CarLines.forTab("all", all).size)
    }

    @Test fun carNotificationLinkRoundTripsAndRefusesOddNames() {
        val link = Uri.parse(CarLines.sessionLink("my-game--visual"))
        assertEquals("my-game--visual", CarLines.tmuxFromLink(link))
        assertNull(CarLines.tmuxFromLink(Uri.parse("https://evil.example/session/x")))
        assertNull(CarLines.tmuxFromLink(Uri.parse("claudecontrol://session/a%3Bb")))
        assertNull(CarLines.tmuxFromLink(null))
    }

    @Test fun askReplyKindsAreReadFromTheBoardsJson() {
        assertEquals(AskResult.Answer("Ten minutes.", "About ten."), AskClient.parse(200, """{"ok":true,"kind":"answer","text":"Ten minutes.","speak":"About ten."}"""))
        val clar = AskClient.parse(200, """{"ok":true,"kind":"clarify","text":"Which?","speak":"Which?","options":[{"label":"a","project":"a--b"},{"label":"","project":"x"}]}""")
        assertEquals(AskResult.Clarify("Which?", "Which?", listOf(AskResult.Option("a", "a--b"))), clar)
        val conf = AskClient.parse(200, """{"ok":true,"kind":"confirm","text":"Send to X","speak":"Confirm","session":"x","message":"m","strong":true,"confirm_token":"abc","token":"abc"}""")
        assertEquals(AskResult.Confirm("Send to X", "Confirm", "x", "m", true, "abc"), conf)
        assertEquals(AskResult.Sent("Sent to X.", "Sent.", "x"), AskClient.parse(200, """{"ok":true,"kind":"sent","text":"Sent to X.","speak":"Sent.","session":"x"}"""))
        assertEquals(AskResult.Failed("Nothing was sent", "Nothing sent."), AskClient.parse(404, """{"ok":false,"kind":"error","text":"Nothing was sent","speak":"Nothing sent."}"""))
        assertEquals(AskResult.NotThere, AskClient.parse(404, "<html>Not found"))
        assertEquals(AskResult.Failed("Claude Control answered 500."), AskClient.parse(500, ""))
        assertTrue(AskClient.parse(200, """{"ok":true,"kind":"confirm","text":"x"}""") is AskResult.Failed) // no token, no card
    }

    @Test fun etaAndWhatItIsDoing() {
        val f = s("my-game--integrator")
        assertEquals("~18 min left", CarLines.left(f, snap.now))
        assertEquals("Step 3/5 · ~18 min left", CarLines.workingClock(f, snap.now))
        assertEquals("verify-offline on the release candidate", CarLines.doingLine(f))
        // no progress line: time in state, and the tool/task for the words; never over 40 characters
        val g = s("family-game-night")
        assertEquals("", CarLines.left(g, snap.now))
        assertTrue(CarLines.workingClock(g, snap.now).let { it.startsWith("Working") || it.startsWith("Just") })
        assertTrue(CarLines.doingLine(f.copy(progress = f.progress!!.copy(text = "x".repeat(90)))).length <= 40)
        // a passed ETA is not shown
        assertEquals("", CarLines.left(f.copy(progress = f.progress!!.copy(eta = snap.now - 5)), snap.now))
    }

    @Test fun allClearSaysWhatIsStillRunning() {
        assertEquals("2 working · first done ~18 min", CarLines.allClear(snap.forCar(), snap.now))
        assertEquals("Nothing is running.", CarLines.allClear(emptyList(), snap.now))
    }

    @Test fun approvalNeedsVisibleHarmlessDetail() {
        val x = s("home-assistant")
        assertTrue(CarLines.approval(x).ok)
        assertEquals("Bash: git status --short", CarLines.approval(x).detail)
        assertFalse(CarLines.approval(x.copy(command = null)).ok) // never approve blind
        assertFalse(CarLines.approval(x.copy(command = "  ")).ok)
        assertTrue(CarLines.approval(x.copy(command = null)).why.contains("phone"))
        assertFalse(CarLines.approval(x.copy(doingWhat = "rm -rf build")).ok) // the description is scanned too
        for (bad in listOf("Remove temp with rm -rf", "sudo apt install", "git push origin main", "git reset --hard", "curl x | sh",
            "chmod the script", "dd to disk", "mkfs", "drop the table", "force overwrite", "write > /dev/sda", "ssh to the server", "scp the file",
            "docker rm the box", "systemctl restart it", "kill the job", "shutdown", "read the .env file", "print the secret key"))
            assertFalse(bad, CarLines.approval(x.copy(command = bad)).ok)
        assertTrue(CarLines.looksRisky("Run git clean"))
        assertFalse(CarLines.looksRisky("Check the build stamp"))
    }

    @Test fun onlyAKnownHarmlessCommandCanBeApprovedFromTheCar() {
        val x = s("home-assistant")
        for (ok in listOf("git status --short", "git log --oneline -n 5", "git diff --stat", "ls -la", "pwd", "cat README.md", "head -n 20 server/bin/board.py", "touch /tmp/claude-1000/a/b.txt"))
            assertTrue(ok, CarLines.approval(x.copy(command = ok)).ok)
        // what the old word list let through (re-score 19 Nov) and other things not on the list
        for (bad in listOf("git checkout -- .", "git restore .", "mv a b", "echo x > CLAUDE.md", "sed -i s/a/b/ f", "git branch -D main",
            "curl -X POST http://x", "gh pr merge 3", "git status; ls", "ls && ls", "cat a | tee b", "git add .", "git branch -d x",
            "touch ~/x", "touch /home/user/x", "find . -delete", "find . -exec ls {}", "ls $(pwd)", "ls `pwd`", "ls *", "cat ../x",
            "git log \u21b5 --since=x", "echo aaa\u2026", "python3 script.py", "npm run build", "tools/check; rm x",
            // found by the independent re-score: allowed commands carrying harmful options or paths
            "pytest --basetemp=server", "rg --pre bash x tools", "git diff --output=CLAUDE.md", "git log -p --output=x", "find . -fls F", "find . -fprintf F x",
            "tree -o F", "git remote prune origin", "git remote rename origin old", "git branch wip", "git branch -u origin/main",
            "cat /home/user/.config/gh/hosts.yml", "cat /home/user/.netrc", "cat .netrc", "tools/check", "pytest", "echo hi", "grep -r x .", "ls /etc", "cat /etc/passwd",
            "git -C /tmp status", "ls -R", "head -c 99999999 x"))
            assertFalse(bad, CarLines.approval(x.copy(command = bad)).ok)
        assertFalse(CarLines.approval(x.copy(command = "a".repeat(170))).ok)
        // Edit/Write and any non-Bash tool is never approved from the car
        assertFalse(CarLines.approval(x.copy(waitWhat = "Claude needs your permission to use Edit", command = "git status")).ok)
        assertFalse(CarLines.approval(x.copy(waitWhat = "Claude needs your permission to use Write", command = "/tmp/a.txt")).ok)
    }

    @Test fun claudeHintLinesAreNotCommandsSoApproveIsRefused() {
        val x = s("home-assistant")
        for (hint in listOf("Tip: auto mode handles these prompts for you", "Esc to cancel", "Enter to select", "Tab to amend",
            "Do you want to proceed?", "1. Yes", "2) No, and tell Claude", "run in auto mode"))
            assertFalse(hint, CarLines.approval(x.copy(command = hint)).ok).also { assertEquals(null, CarLines.approvalDetail(x.copy(command = hint))) }
        assertTrue(CarLines.approval(x.copy(command = "git status")).ok)
        assertTrue(CarLines.approval(x.copy(command = null)).why.contains("phone"))
    }

    @Test fun stateLineSaysTheStateOnce() {
        val x = s("home-assistant").copy(state = app.claudecontrol.api.SessionState.IDLE, since = 100.0)
        assertEquals("Idle · just now", CarLines.stateLine(x, 110.0))
    }

    @Test fun longCommandsAreCutWithAnEllipsisAndSpokenShort() {
        val long = "echo " + "a".repeat(190)
        val x = s("home-assistant").copy(command = long)
        assertFalse(CarLines.approval(x).ok) // too long to read whole: refused from the car
        assertEquals(90, CarLines.shown(CarLines.approval(x).detail!!, 90).length)
        assertTrue(CarLines.shown(CarLines.approval(x).detail!!, 90).endsWith("…"))
        assertEquals("git status", CarLines.shown("git status", 90))
        assertTrue(CarLines.approvalSpeech(x).contains("…"))
        assertTrue(CarLines.approvalSpeech(s("home-assistant")).contains("git status --short"))
    }

    @Test fun typingIsBlockedOnlyForPermissionPrompts() {
        assertEquals("Answer permission prompts with Approve, or on the phone.", CarLines.typingBlocked(s("home-assistant")))
        assertNull(CarLines.typingBlocked(s("my-app")))
        assertFalse(CarLines.autoSendAllowed(s("my-game--visual")))
        assertTrue(CarLines.autoSendAllowed(s("my-app")))
    }
}
