# Claude Control Tray __TRAY_VERSION__: the board's usage reading in the Windows notification area.
#
# A ring icon with the 5-hour % (optionally a second one with the weekly %), coloured like the board's rings
# (blue under 70%, amber from 70%, red from 90%, grey when the board cannot be reached or the reading is old),
# a tooltip, a menu with the numbers (resets, burn rate, when the limit is reached at that rate, sessions waiting
# on you, the busiest session's context), and a notification when a limit crosses 70% or 90%.
# Click: opens Claude Control. It reads one owner-only endpoint of the board, over Tailscale:
#   __BOARD__/api/usage
# and nothing else; it holds no secret (Tailscale says who is asking). It updates itself from the board.
# Installed by:  the old one-line installer, retired in 0.54.0 (Claude Control for Windows replaces this tray)
# Source: claude-control server/tray/ (served by server/bin/board_usage.py). Windows PowerShell 5.1.

$ErrorActionPreference = 'Stop'
$Board = '__BOARD__'
$Version = '__TRAY_VERSION__'
$Here = Split-Path -Parent $MyInvocation.MyCommand.Path
$Data = Join-Path $env:LOCALAPPDATA 'Claude Control Tray'
$SettingsFile = Join-Path $Data 'settings.json'
$LogFile = Join-Path $Data 'tray.log'

Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
Add-Type -AssemblyName System.Net.Http
[Windows.Forms.Application]::EnableVisualStyles()
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
Add-Type -Namespace CCT -Name Native -MemberDefinition '[DllImport("user32.dll")] public static extern bool DestroyIcon(System.IntPtr h);'

New-Item -ItemType Directory -Force -Path $Data | Out-Null
function Log([string]$m) {
    try {
        if ((Test-Path $LogFile) -and (Get-Item $LogFile).Length -gt 200KB) { Remove-Item $LogFile -Force }
        Add-Content -Path $LogFile -Value ((Get-Date -Format 'yyyy-MM-dd HH:mm:ss') + "  $m")
    } catch {}
}

# one copy at a time
$created = $false
$mutex = New-Object System.Threading.Mutex($true, 'Local\ClaudeControlTray', [ref]$created)
if (-not $created) { exit 0 }

# ---------------------------------------------------------------------------------------------- settings
$Settings = @{ weekly = $false; alerts = $true }
try {
    if (Test-Path $SettingsFile) {
        $j = Get-Content -Raw $SettingsFile | ConvertFrom-Json
        if ($null -ne $j.weekly) { $Settings.weekly = [bool]$j.weekly }
        if ($null -ne $j.alerts) { $Settings.alerts = [bool]$j.alerts }
    }
} catch {}
function Save-Settings { try { $Settings | ConvertTo-Json | Set-Content -Path $SettingsFile -Encoding UTF8 } catch {} }

# ---------------------------------------------------------------------------------------------- formatting (pure)
$London = $null
try { $London = [TimeZoneInfo]::FindSystemTimeZoneById('GMT Standard Time') } catch {}
function To-Local([double]$epoch) {
    $u = [DateTimeOffset]::FromUnixTimeSeconds([long][math]::Floor($epoch)).UtcDateTime
    if ($London) { return [TimeZoneInfo]::ConvertTimeFromUtc($u, $London) } else { return $u.ToLocalTime() }
}
function Fmt-Dur([double]$s) {
    $s = [math]::Max(0, [math]::Floor($s))
    if ($s -lt 3600) { return ('{0}m' -f [math]::Floor($s / 60)) }
    if ($s -lt 86400) { return ('{0}h {1:00}m' -f [math]::Floor($s / 3600), [math]::Floor(($s % 3600) / 60)) }
    return ('{0}d {1}h' -f [math]::Floor($s / 86400), [math]::Floor(($s % 86400) / 3600))
}
function Fmt-At([double]$epoch, [bool]$far) {
    $d = To-Local $epoch
    if ($far) { return $d.ToString('ddd HH:mm', [Globalization.CultureInfo]::GetCultureInfo('en-GB')) }
    return $d.ToString('HH:mm')
}
function Fmt-Tok([double]$n) {
    if ($n -ge 1000000) { return ('{0:0.0}M' -f ($n / 1000000)) }
    if ($n -ge 1000) { return ('{0:0}k' -f ($n / 1000)) }
    return [string][int]$n
}
function Band($pct, [bool]$stale) {
    if ($null -eq $pct -or $stale) { return 'idle' }
    if ($pct -ge 90) { return 'need' }
    if ($pct -ge 70) { return 'warn' }
    return 'accent'
}
function Window-Line($w, [string]$name, [bool]$far, [double]$now) {
    if ($null -eq $w) { return "${name}: no reading" }
    $t = "${name}: {0}%" -f [math]::Round($w.pct)
    if ($w.reset) { $t += ' · resets ' + (Fmt-At $w.reset $far) + ' (in ' + (Fmt-Dur ($w.reset - $now)) + ')' }
    return $t
}
function Rate-Line($w, [bool]$far, [double]$now) {
    if ($null -eq $w -or $null -eq $w.rate_h) { return $null }
    $r = if ($far) { '{0:0.#}%/day' -f ($w.rate_h * 24) } else { '{0:0.#}%/h' -f $w.rate_h }
    if ($w.eta) { return "  $r · limit at " + (Fmt-At $w.eta $far) + ' (in ' + (Fmt-Dur ($w.eta - $now)) + ')' }
    if ($null -ne $w.at_reset) { return "  $r · about {0}% at reset" -f [math]::Round($w.at_reset) }
    return "  $r"
}
function Tooltip($u) {
    # a notification-area tooltip is cut at 63 characters (.NET Framework): the essentials only
    $fh = $u.fh; $sd = $u.sd; $now = [double]$u.now
    $a = if ($fh) { '5h {0}%' -f [math]::Round($fh.pct) } else { '5h –' }
    if ($fh -and $fh.reset) { $a += ' ' + (Fmt-Dur ($fh.reset - $now)) }
    $b = if ($sd) { 'wk {0}%' -f [math]::Round($sd.pct) } else { 'wk –' }
    $t = "Claude $a · $b"
    if ($u.sessions -and $u.sessions.needs -gt 0) { $t += " · $($u.sessions.needs) need you" }
    if ($u.stale) { $t += ' (old)' }
    if ($t.Length -gt 63) { $t = $t.Substring(0, 63) }
    return $t
}

# ---------------------------------------------------------------------------------------------- the icon
$Colours = @{
    accent = [Drawing.Color]::FromArgb(107, 164, 255); warn = [Drawing.Color]::FromArgb(242, 180, 65)
    need = [Drawing.Color]::FromArgb(255, 100, 113); idle = [Drawing.Color]::FromArgb(138, 146, 168)
}
function New-RingIcon($pct, [string]$band, [string]$mark, [bool]$dot) {
    $size = [Windows.Forms.SystemInformation]::SmallIconSize.Width
    if ($size -lt 16) { $size = 16 }
    $bmp = New-Object Drawing.Bitmap $size, $size
    $g = [Drawing.Graphics]::FromImage($bmp)
    $g.SmoothingMode = 'AntiAlias'; $g.TextRenderingHint = 'AntiAliasGridFit'
    $w = [math]::Max(2, [math]::Round($size / 8))
    $r = New-Object Drawing.RectangleF ($w / 2 + 0.5), ($w / 2 + 0.5), ($size - $w - 1), ($size - $w - 1)
    $bg = New-Object Drawing.SolidBrush ([Drawing.Color]::FromArgb(235, 16, 20, 31))
    $g.FillEllipse($bg, 0, 0, $size - 1, $size - 1)
    $track = New-Object Drawing.Pen ([Drawing.Color]::FromArgb(70, 255, 255, 255)), $w
    $g.DrawEllipse($track, $r)
    if ($null -ne $pct) {
        $pen = New-Object Drawing.Pen $Colours[$band], $w
        $sweep = [math]::Max(4, [math]::Min(360, 360 * $pct / 100))
        $g.DrawArc($pen, $r, -90, $sweep)
        $pen.Dispose()
    }
    $text = if ($null -eq $pct) { '?' } elseif ($pct -ge 100) { '!' } else { [string][math]::Round($pct) }
    if ($mark) { $text = $mark }
    $em = if ($text.Length -ge 2) { $size * 0.42 } else { $size * 0.52 }
    $font = New-Object Drawing.Font 'Segoe UI', $em, ([Drawing.FontStyle]::Bold), ([Drawing.GraphicsUnit]::Pixel)
    $fmt = New-Object Drawing.StringFormat
    $fmt.Alignment = 'Center'; $fmt.LineAlignment = 'Center'
    $g.DrawString($text, $font, [Drawing.Brushes]::White, (New-Object Drawing.RectangleF 0, 0.5, $size, $size), $fmt)
    if ($dot) {
        $red = New-Object Drawing.SolidBrush $Colours.need
        $d = [math]::Round($size * 0.38)
        $g.FillEllipse($red, $size - $d, 0, $d, $d); $red.Dispose()
    }
    $g.Dispose(); $font.Dispose(); $track.Dispose(); $bg.Dispose()
    $h = $bmp.GetHicon()
    $icon = [Drawing.Icon]::FromHandle($h).Clone()
    [CCT.Native]::DestroyIcon($h) | Out-Null
    $bmp.Dispose()
    return $icon
}

# ---------------------------------------------------------------------------------------------- tray and menu
$tray = New-Object Windows.Forms.NotifyIcon
$tray.Text = 'Claude Control: reading…'
$tray.Icon = New-RingIcon $null 'idle' '…' $false
$tray.Visible = $true
$tray2 = New-Object Windows.Forms.NotifyIcon
$tray2.Visible = $false

$menu = New-Object Windows.Forms.ContextMenuStrip
function Item([string]$text, $onClick) {
    $i = New-Object Windows.Forms.ToolStripMenuItem $text
    if ($onClick) { $i.add_Click($onClick) }
    [void]$menu.Items.Add($i)
    return $i
}
function Open-Board([string]$hash) { try { Start-Process ($Board + '/' + $hash) } catch { Log "open: $_" } }
$miFh = Item '5-hour: reading…' { Open-Board '#usage' }
$miFhRate = Item '' { Open-Board '#usage' }
$miSd = Item 'Weekly: reading…' { Open-Board '#usage' }
$miSdRate = Item '' { Open-Board '#usage' }
$miNeeds = Item '' { Open-Board '' }
$miCtx = Item '' { Open-Board '#usage' }
$miAge = Item '' $null
$miAge.Enabled = $false
[void]$menu.Items.Add((New-Object Windows.Forms.ToolStripSeparator))
$miOpen = Item 'Open Claude Control' { Open-Board '' }
$miOpen.Font = New-Object Drawing.Font $miOpen.Font, ([Drawing.FontStyle]::Bold)
[void](Item 'Usage details' { Open-Board '#usage' })
[void](Item 'Refresh now' { Start-Fetch })
[void]$menu.Items.Add((New-Object Windows.Forms.ToolStripSeparator))
$miWeekly = Item 'Show the weekly % as a second icon' { $Settings.weekly = -not $Settings.weekly; Save-Settings; Apply }
$miAlerts = Item 'Alerts at 70% and 90%' { $Settings.alerts = -not $Settings.alerts; Save-Settings; Apply }
$Startup = Join-Path ([Environment]::GetFolderPath('Startup')) 'Claude Control Tray.lnk'
$miStart = Item 'Start with Windows' {
    if (Test-Path $Startup) { Remove-Item $Startup -Force }
    else {
        $s = (New-Object -ComObject WScript.Shell).CreateShortcut($Startup)
        $s.TargetPath = Join-Path $env:WINDIR 'System32\wscript.exe'
        $s.Arguments = '"' + (Join-Path $Here 'ClaudeControlTray.vbs') + '"'
        $s.WorkingDirectory = $Here; $s.Save()
    }
    Apply
}
[void](Item 'Remove from this PC…' {
    $a = [Windows.Forms.MessageBox]::Show('Remove Claude Control Tray from this PC? (Its shortcuts and its folder go; Claude Control itself is not touched.)', 'Claude Control Tray', 'YesNo', 'Question')
    if ($a -ne 'Yes') { return }
    foreach ($p in @($Startup, (Join-Path ([Environment]::GetFolderPath('Programs')) 'Claude Control Tray.lnk'))) { if (Test-Path $p) { Remove-Item $p -Force } }
    Start-Process -WindowStyle Hidden -FilePath 'cmd.exe' -ArgumentList ('/c ping -n 3 127.0.0.1 >nul & rmdir /s /q "' + $Here + '" & rmdir /s /q "' + $Data + '"')
    Quit
})
[void](Item 'Exit' { Quit })
$tray.ContextMenuStrip = $menu
$tray2.ContextMenuStrip = $menu
$click = { param($s, $e) if ($e.Button -eq [Windows.Forms.MouseButtons]::Left) { Open-Board '' } }
$tray.add_MouseClick($click)
$tray2.add_MouseClick($click)
$menu.add_Opening({ if (((Get-Date) - $script:LastOk).TotalSeconds -gt 20) { Start-Fetch } })

# ---------------------------------------------------------------------------------------------- state
$script:Usage = $null
$script:Problem = 'reading…'
$script:LastOk = [datetime]::MinValue
$script:Alerted = @{}
$script:Task = $null
$script:Updating = $false
$client = New-Object Net.Http.HttpClient
$client.Timeout = [TimeSpan]::FromSeconds(10)
$client.DefaultRequestHeaders.UserAgent.ParseAdd("ClaudeControlTray/$Version")

function Set-Icon($ni, $icon) { $old = $ni.Icon; $ni.Icon = $icon; if ($old) { $old.Dispose() } }

function Apply {
    $u = $script:Usage
    $miWeekly.Checked = $Settings.weekly
    $miAlerts.Checked = $Settings.alerts
    $miStart.Checked = Test-Path $Startup
    if ($null -eq $u) {
        Set-Icon $tray (New-RingIcon $null 'idle' '?' $false)
        $tray.Text = ('Claude Control: ' + $script:Problem).Substring(0, [math]::Min(63, ('Claude Control: ' + $script:Problem).Length))
        $miFh.Text = $script:Problem; $miFhRate.Visible = $false; $miSd.Visible = $false; $miSdRate.Visible = $false
        $miNeeds.Visible = $false; $miCtx.Visible = $false; $miAge.Visible = $false
        $tray2.Visible = $false
        return
    }
    $now = [double]$u.now + ((Get-Date).ToUniversalTime() - $script:LastOk.ToUniversalTime()).TotalSeconds
    $stale = [bool]$u.stale -or ((Get-Date) - $script:LastOk).TotalMinutes -gt 5
    $fh = $u.fh; $sd = $u.sd
    $needs = if ($u.sessions) { [int]$u.sessions.needs } else { 0 }
    Set-Icon $tray (New-RingIcon ($(if ($fh) { $fh.pct } else { $null })) (Band ($(if ($fh) { $fh.pct } else { $null })) $stale) $null ($needs -gt 0))
    $tray.Text = Tooltip $u
    if ($Settings.weekly) {
        Set-Icon $tray2 (New-RingIcon ($(if ($sd) { $sd.pct } else { $null })) (Band ($(if ($sd) { $sd.pct } else { $null })) $stale) $null $false)
        $tray2.Text = $tray.Text
        $tray2.Visible = $true
    } else { $tray2.Visible = $false }
    $miFh.Text = Window-Line $fh '5-hour' $false $now
    $r = Rate-Line $fh $false $now; $miFhRate.Text = "$r"; $miFhRate.Visible = [bool]$r
    $miSd.Visible = $true; $miSd.Text = Window-Line $sd 'Weekly' $true $now
    $r = Rate-Line $sd $true $now; $miSdRate.Text = "$r"; $miSdRate.Visible = [bool]$r
    if ($needs -gt 0) {
        $who = @($u.needs | ForEach-Object { if ($_.who -and $_.who -ne $_.project) { "$($_.project) ($($_.who))" } else { $_.project } })
        $miNeeds.Text = "Waiting on you: $needs · " + (($who | Select-Object -First 2) -join ', ')
        $miNeeds.Visible = $true
    } else { $miNeeds.Text = 'Nobody is waiting on you'; $miNeeds.Visible = $true }
    if ($u.busiest) {
        $b = $u.busiest
        $miCtx.Text = 'Fullest context: ' + $b.project + ' ' + (Fmt-Tok $b.ctx) + ' of ' + (Fmt-Tok $b.window)
        $miCtx.Visible = $true
    } else { $miCtx.Visible = $false }
    $miAge.Visible = $true
    $miAge.Text = if ($stale) { 'The reading is old: no session has drawn a status line lately' } else { 'Read ' + $script:LastOk.ToString('HH:mm') + ' · tray ' + $Version }
    if ($Settings.alerts -and -not $stale) { Check-Alerts $fh '5-hour' $false $now; Check-Alerts $sd 'Weekly' $true $now }
}

function Check-Alerts($w, [string]$name, [bool]$far, [double]$now) {
    if ($null -eq $w -or $null -eq $w.reset) { return }
    foreach ($level in 90, 70) {
        $key = "$name|$level|$([math]::Round($w.reset / 600))"
        if ($w.pct -ge $level) {
            if (-not $script:Alerted.ContainsKey($key)) {
                $script:Alerted[$key] = $true
                foreach ($lower in 70) { $script:Alerted["$name|$lower|$([math]::Round($w.reset / 600))"] = $true }
                $tip = "${name} limit at {0}%" -f [math]::Round($w.pct)
                $body = 'Resets ' + (Fmt-At $w.reset $far) + ' (in ' + (Fmt-Dur ($w.reset - $now)) + ').'
                if ($w.eta) { $body += ' At this rate the limit is reached at ' + (Fmt-At $w.eta $far) + '.' }
                $tray.ShowBalloonTip(8000, $tip, $body, $(if ($level -ge 90) { 'Warning' } else { 'Info' }))
            }
            break
        }
    }
}

function Start-Fetch {
    if ($script:Task -and -not $script:Task.IsCompleted) { return }
    try { $script:Task = $client.GetAsync($Board + '/api/usage') } catch { $script:Problem = "cannot ask Claude Control ($($_.Exception.Message))" }
}

function Finish-Fetch {
    $t = $script:Task
    if (-not $t -or -not $t.IsCompleted) { return }
    $script:Task = $null
    try {
        if ($t.IsFaulted -or $t.IsCanceled) { throw 'Claude Control did not answer (is the server asleep, or Tailscale off?)' }
        $res = $t.Result
        $body = $res.Content.ReadAsStringAsync().Result
        if ([int]$res.StatusCode -eq 403) { throw 'Claude Control says this computer is not signed in as its owner' }
        if (-not $res.IsSuccessStatusCode) { throw "Claude Control answered $([int]$res.StatusCode)" }
        $script:Usage = $body | ConvertFrom-Json
        $script:LastOk = Get-Date
        $script:Problem = ''
        Maybe-Update $script:Usage.tray
    } catch {
        $script:Problem = "$($_.Exception.Message)" -replace '^Exception calling .*?: ', ''
        if ($script:Problem -eq '') { $script:Problem = "$_" }
        Log "fetch: $($script:Problem)"
        if (((Get-Date) - $script:LastOk).TotalMinutes -gt 5) { $script:Usage = $null }
    }
    Apply
}

function Maybe-Update($info) {
    # the board offers a newer tray: fetch it, check its SHA-256 against what the board said, swap it in, restart
    if ($script:Updating -or -not $info -or -not $info.version -or -not $info.sha256) { return }
    try { if ([version]$info.version -le [version]$Version) { return } } catch { return }
    $script:Updating = $true
    try {
        $bytes = $client.GetByteArrayAsync($Board + '/api/usage/tray.ps1').Result
        $sha = [BitConverter]::ToString([Security.Cryptography.SHA256]::Create().ComputeHash($bytes)).Replace('-', '').ToLower()
        if ($sha -ne $info.sha256) { throw "the download does not match Claude Control's checksum" }
        $me = Join-Path $Here 'ClaudeControlTray.ps1'
        [IO.File]::WriteAllBytes("$me.new", $bytes)
        Move-Item -Force "$me.new" $me
        Log "updated $Version -> $($info.version)"
        $tray.Visible = $false; $tray2.Visible = $false
        $mutex.ReleaseMutex()
        Start-Process -FilePath (Join-Path $env:WINDIR 'System32\wscript.exe') -ArgumentList ('"' + (Join-Path $Here 'ClaudeControlTray.vbs') + '"')
        [Windows.Forms.Application]::Exit()
    } catch { Log "update: $_" }
}

function Quit {
    $tray.Visible = $false; $tray2.Visible = $false
    try { $mutex.ReleaseMutex() } catch {}
    [Windows.Forms.Application]::Exit()
}

# ---------------------------------------------------------------------------------------------- run
$tick = New-Object Windows.Forms.Timer
$tick.Interval = 1000
$script:n = 0
$tick.add_Tick({
    try {
        Finish-Fetch
        $script:n++
        if ($script:n % 60 -eq 0) { Start-Fetch }
        elseif ($script:n % 20 -eq 0 -and $script:Usage) { Apply }  # countdowns in the menu move on between reads
    } catch { Log "tick: $_" }
})
$tick.Start()
Apply
Start-Fetch
Log "started $Version for $Board"
$ErrorActionPreference = 'Continue'  # from here on a bad reading is logged, never the end of the tray
[Windows.Forms.Application]::Run()
$tray.Dispose(); $tray2.Dispose()
