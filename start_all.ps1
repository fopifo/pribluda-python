Add-Type -AssemblyName System.Windows.Forms
[System.Windows.Forms.Application]::EnableVisualStyles()

$projectDir = "C:\Users\Public\MI_CODES\Qwen_coder"
$env:PBSDK_PROJECT_ROOT = $projectDir
Set-Location $projectDir

if (Test-Path ".env") {
    Get-Content ".env" -Encoding Default | ForEach-Object {
        $line = $_.Trim()
        if ($line -and -not $line.StartsWith("#") -and $line.Contains("=")) {
            $kv = $line.Split("=", 2)
            $key = $kv[0].Trim()
            $val = $kv[1].Trim().Trim('"').Trim("'")
            [Environment]::SetEnvironmentVariable($key, $val, "Process")
        }
    }
}

$chromePath = "C:\Program Files\Google\Chrome\Application\chrome.exe"
if (-not (Test-Path $chromePath)) {
    $chromePath = "C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"
}

$form = New-Object System.Windows.Forms.Form
$form.Text = "Pribluda Control Panel (Optimized)"
$form.Size = New-Object System.Drawing.Size(580, 440)
$form.StartPosition = "CenterScreen"
$form.TopMost = $true

$list = New-Object System.Windows.Forms.ListBox
$list.Location = New-Object System.Drawing.Point(10, 10)
$list.Size = New-Object System.Drawing.Size(545, 250)
$list.Font = New-Object System.Drawing.Font("Consolas", 9.5)
$form.Controls.Add($list)

$lblStats = New-Object System.Windows.Forms.Label
$lblStats.Text = "Stats: waiting for start..."
$lblStats.Location = New-Object System.Drawing.Point(10, 268)
$lblStats.Size = New-Object System.Drawing.Size(545, 36)
$lblStats.Font = New-Object System.Drawing.Font("Consolas", 9)
$lblStats.ForeColor = [System.Drawing.Color]::DarkBlue
$form.Controls.Add($lblStats)

$btnStart = New-Object System.Windows.Forms.Button
$btnStart.Text = "Start All"
$btnStart.Location = New-Object System.Drawing.Point(10, 315)
$btnStart.Size = New-Object System.Drawing.Size(130, 35)
$form.Controls.Add($btnStart)

$btnRadar = New-Object System.Windows.Forms.Button
$btnRadar.Text = "Open Radar"
$btnRadar.Location = New-Object System.Drawing.Point(148, 315)
$btnRadar.Size = New-Object System.Drawing.Size(130, 35)
$btnRadar.Add_Click({
    Start-Process pythonw -WorkingDirectory $projectDir -ArgumentList "tools\radar.py" -WindowStyle Hidden
})
$form.Controls.Add($btnRadar)
$btnChrome = New-Object System.Windows.Forms.Button
$btnChrome.Text = "Chrome Tabs"
$btnChrome.Location = New-Object System.Drawing.Point(148, 315)
$btnChrome.Size = New-Object System.Drawing.Size(130, 35)
$form.Controls.Add($btnChrome)

$btnOverlay = New-Object System.Windows.Forms.Button
$btnOverlay.Text = "Overlay: Toggle"
$btnOverlay.Location = New-Object System.Drawing.Point(286, 315)
$btnOverlay.Size = New-Object System.Drawing.Size(130, 35)
$form.Controls.Add($btnOverlay)

$btnStop = New-Object System.Windows.Forms.Button
$btnStop.Text = "STOP ALL"
$btnStop.Location = New-Object System.Drawing.Point(424, 315)
$btnStop.Size = New-Object System.Drawing.Size(131, 35)
$btnStop.BackColor = [System.Drawing.Color]::LightCoral
$form.Controls.Add($btnStop)

$status = New-Object System.Windows.Forms.Label
$status.Text = "Ready"
$status.Location = New-Object System.Drawing.Point(10, 362)
$status.Size = New-Object System.Drawing.Size(545, 25)
$status.Font = New-Object System.Drawing.Font("Segoe UI", 9)
$form.Controls.Add($status)

$services = @(
    @{ Name = "PbSdk Bridge";        Exe = "PbSdkConsole.exe" },
    @{ Name = "TW Server";           Exe = "tw_server.py" },
    @{ Name = "Snapshot Positions";  Exe = "snapshot_positions.py" },
    @{ Name = "Entities Aggregator"; Exe = "entities_aggregator.py" },
    @{ Name = "Overlay";             Exe = "overlay.py" },
    @{ Name = "MAX Bot";             Exe = "bot.py" }
)

$script:pidCache = @{}
$script:lineCache = @{}

function Get-FastLineCount($path) {
    if (-not (Test-Path $path)) { return 0 }
    $fi = Get-Item $path
    $len = $fi.Length
    if ($len -eq 0) { return 0 }
    $cached = $script:lineCache[$path]
    if ($cached -and $cached.Len -eq $len) { return $cached.Cnt }
    $cnt = 0
    $sr = [System.IO.File]::OpenText($path)
    try {
        while ($null -ne $sr.ReadLine()) { $cnt++ }
    } finally {
        $sr.Dispose()
    }
    $script:lineCache[$path] = @{ Len = $len; Cnt = $cnt }
    return $cnt
}

function Open-ChromeTabs([bool]$openAll) {
    if (-not (Test-Path $chromePath)) {
        Start-Process "http://127.0.0.1:8765/bridge.html"
        return
    }
    $chromeRunning = @(Get-Process -Name "chrome" -ErrorAction SilentlyContinue).Count -gt 0
    if (-not $chromeRunning -or $openAll) {
        Start-Process $chromePath -ArgumentList "--disable-background-timer-throttling", "http://127.0.0.1:8765/bridge.html", ("https://" + "status.tbank.ru/?mirror=hidden"), "https://aniscan.ru"
    } else {
        $bridgeOpen = Get-Process chrome -ErrorAction SilentlyContinue | Where-Object { $_.MainWindowTitle -match "bridge" -or $_.MainWindowTitle -match "127.0.0.1:8765" }`r`n        if (-not $bridgeOpen) {`r`n            $chk = Get-CimInstance Win32_Process -Filter "Name='chrome.exe'" | Where-Object { $_.CommandLine -match '127.0.0.1:8765' }; if (-not $chk) { Start-Process $chromePath -ArgumentList "http://127.0.0.1:8765/bridge.html" }`r`n        }
    }
}

function Update-Status {
    $today = Get-Date -Format "yyyy-MM-dd"
    $trFile = Join-Path $projectDir "data\pbsdk_trades_$today.jsonl"
    $obFile = Join-Path $projectDir "data\orderbook_$today.jsonl"
    $twFile = Join-Path $projectDir "data\tw_robots_$today.jsonl"
    $anFile = Join-Path $projectDir "data\aniscan_robots_$today.jsonl"
    $lvFile = Join-Path $projectDir "data\entities_live.json"

    $trKb = if (Test-Path $trFile) { [math]::Round((Get-Item $trFile).Length / 1KB, 1) } else { 0 }
    $obKb = if (Test-Path $obFile) { [math]::Round((Get-Item $obFile).Length / 1KB, 1) } else { 0 }
    $twCnt = Get-FastLineCount $twFile
    $anCnt = Get-FastLineCount $anFile
    $snapCount = @(Get-ChildItem -Path (Join-Path $projectDir "data\positions_$($today)_*.json") -ErrorAction SilentlyContinue).Count

    $liveClusters = 0
    if (Test-Path $lvFile) {
        try {
            $raw = Get-Content $lvFile -Raw
            if ($raw -match '"clusters":\[(.+)\]') {
                $liveClusters = ([regex]::Matches($raw, '"cluster_id"')).Count
            }
        } catch {}
    }

    $chromeCnt = @(Get-Process -Name "chrome" -ErrorAction SilentlyContinue).Count

    $list.BeginUpdate()
    $list.Items.Clear()
    foreach ($p in $services) {
        $procId = $script:pidCache[$p.Name]
        $found = $false
        if ($procId -and (Get-Process -Id $procId -ErrorAction SilentlyContinue)) {
            $found = $true
        }
        $icon = if ($found) { "[OK]" } else { "[--]" }
        $extra = ""
        switch ($p.Name) {
            "PbSdk Bridge"        { $extra = "(Trades: ${trKb}KB | Book: ${obKb}KB)" }
            "TW Server"           { $extra = "(TW: $twCnt | Ani: $anCnt)" }
            "Entities Aggregator" { $extra = "(Active clusters: $liveClusters)" }
            "Snapshot Positions"  { $extra = "(Saved today: $snapCount)" }
        }
        $list.Items.Add(("{0} {1,-21} {2}" -f $icon, $p.Name, $extra))
    }
    $chIcon = if ($chromeCnt -gt 0) { "[OK]" } else { "[--]" }
    $list.Items.Add(("{0} {1,-21} (Processes: {2})" -f $chIcon, "Google Chrome", $chromeCnt))
    $list.EndUpdate()

    $lblStats.Text = "Data ($today): Trades ${trKb} KB | Book ${obKb} KB`r`nRobots: TW=$twCnt, Aniscan=$anCnt | Live clusters=$liveClusters"
    $status.Text = "Updated: $(Get-Date -Format 'HH:mm:ss') (Low-CPU mode)"
}

function Build-PidCache {
    $script:pidCache = @{}
    $procs = Get-CimInstance Win32_Process -ErrorAction SilentlyContinue | Where-Object {
        $_.Name -eq "PbSdkConsole.exe" -or $_.Name -eq "python.exe" -or $_.Name -eq "pythonw.exe"
    }
    foreach ($pr in $procs) {
        if (-not $pr.CommandLine) { continue }
        foreach ($p in $services) {
            if ($pr.CommandLine -like "*$($p.Exe)*" -and $pr.CommandLine -like "*$projectDir*") {
                if (-not $script:pidCache.ContainsKey($p.Name)) {
                    $script:pidCache[$p.Name] = $pr.ProcessId
                }
            }
        }
    }
}

$btnStart.Add_Click({
    $btnStart.Enabled = $false
    $status.Text = "Starting services..."
    $form.Refresh()
    Build-PidCache

    if (-not $script:pidCache["PbSdk Bridge"]) {
        $bridgeExe = Join-Path $projectDir "bridge_src\bin\Release\net7.0-windows\win-x64\PbSdkConsole.exe"
        if (Test-Path $bridgeExe) {
            $p1 = Start-Process -FilePath $bridgeExe -WorkingDirectory $projectDir -WindowStyle Hidden -PassThru
            $script:pidCache["PbSdk Bridge"] = $p1.Id
        }
        Start-Sleep -Milliseconds 400
    }
    if (-not $script:pidCache["TW Server"]) {
        $p2 = Start-Process pythonw -WorkingDirectory $projectDir -ArgumentList "tools\tw_server.py" -WindowStyle Hidden -PassThru
        $script:pidCache["TW Server"] = $p2.Id
        Start-Sleep -Milliseconds 250
    }
    if (-not $script:pidCache["Snapshot Positions"]) {
        $p3 = Start-Process pythonw -WorkingDirectory $projectDir -ArgumentList "tools\snapshot_positions.py", "--loop" -WindowStyle Hidden -PassThru
        $script:pidCache["Snapshot Positions"] = $p3.Id
        Start-Sleep -Milliseconds 250
    }
    if (-not $script:pidCache["Entities Aggregator"]) {
        $p4 = Start-Process pythonw -WorkingDirectory $projectDir -ArgumentList "tools\entities_aggregator.py" -WindowStyle Hidden -PassThru
        $script:pidCache["Entities Aggregator"] = $p4.Id
        Start-Sleep -Milliseconds 250
    }
    if (-not $script:pidCache["Overlay"]) {
        $p5 = Start-Process pythonw -WorkingDirectory $projectDir -ArgumentList "tools\overlay.py" -WindowStyle Hidden -PassThru
        $script:pidCache["Overlay"] = $p5.Id
    }
    if (-not $script:pidCache["MAX Bot"]) {
        $p6 = Start-Process pythonw -WorkingDirectory $projectDir -ArgumentList "bot.py" -WindowStyle Hidden -PassThru
        $script:pidCache["MAX Bot"] = $p6.Id
    }

    Open-ChromeTabs $false
    Start-Sleep -Milliseconds 800
    Update-Status
    $btnStart.Enabled = $true
    $status.Text = "All services running"
})

$btnChrome.Add_Click({
    Open-ChromeTabs $true
    $status.Text = "Chrome tabs opened"
    Update-Status
})

$btnOverlay.Add_Click({
    $ovPid = $script:pidCache["Overlay"]
    if ($ovPid -and (Get-Process -Id $ovPid -ErrorAction SilentlyContinue)) {
        Stop-Process -Id $ovPid -Force -ErrorAction SilentlyContinue
        $script:pidCache.Remove("Overlay")
        $status.Text = "Overlay stopped"
    } else {
        $p = Start-Process pythonw -WorkingDirectory $projectDir -ArgumentList "tools\overlay.py" -WindowStyle Hidden -PassThru
        $script:pidCache["Overlay"] = $p.Id
        $status.Text = "Overlay started"
    }
    Update-Status
})

$btnStop.Add_Click({
    foreach ($key in @($script:pidCache.Keys)) {
        $idToStop = $script:pidCache[$key]
        if ($idToStop) { Stop-Process -Id $idToStop -Force -ErrorAction SilentlyContinue }
    }
Get-CimInstance Win32_Process -Filter "Name='PbSdkConsole.exe' OR Name='python.exe' OR Name='pythonw.exe'" -ErrorAction SilentlyContinue | Where-Object { $.CommandLine -like "$projectDir" } | ForEach-Object { Stop-Process -Id $.ProcessId -Force -ErrorAction SilentlyContinue }
$script:pidCache.Clear()
$status.Text = "All Pribluda services stopped (Chrome kept open)"
Update-Status
})
$timer = New-Object System.Windows.Forms.Timer
$timer.Interval = 5000
$timer.Add_Tick({ Update-Status })
$timer.Start()
$form.Add_FormClosed({ $timer.Stop() })
Build-PidCache
Update-Status
[void]$form.ShowDialog()


