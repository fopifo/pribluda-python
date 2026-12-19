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

$settingsPath = Join-Path $projectDir "detector_settings.json"

function Get-ChallengerEnabled {
    if (Test-Path $settingsPath) {
        try {
            $j = Get-Content $settingsPath -Raw -Encoding UTF8 | ConvertFrom-Json
            if ($null -ne $j.challenger_enabled) { return [bool]$j.challenger_enabled }
        } catch {}
    }
    return $false
}

function Set-ChallengerEnabled([bool]$val) {
    $obj = @{ challenger_enabled = $val }
    $obj | ConvertTo-Json | Set-Content -Path $settingsPath -Encoding UTF8
}

$form = New-Object System.Windows.Forms.Form
$form.Text = "Pribluda Control Panel"
$form.Size = New-Object System.Drawing.Size(700, 500)
$form.StartPosition = "CenterScreen"
$form.TopMost = $true

$list = New-Object System.Windows.Forms.ListBox
$list.Location = New-Object System.Drawing.Point(10, 10)
$list.Size = New-Object System.Drawing.Size(665, 250)
$list.Font = New-Object System.Drawing.Font("Consolas", 9.5)
$form.Controls.Add($list)

$lblStats = New-Object System.Windows.Forms.Label
$lblStats.Text = "Stats: waiting for start..."
$lblStats.Location = New-Object System.Drawing.Point(10, 268)
$lblStats.Size = New-Object System.Drawing.Size(665, 36)
$lblStats.Font = New-Object System.Drawing.Font("Consolas", 9)
$lblStats.ForeColor = [System.Drawing.Color]::DarkBlue
$form.Controls.Add($lblStats)

$btnStart = New-Object System.Windows.Forms.Button
$btnStart.Text = "Start All"
$btnStart.Location = New-Object System.Drawing.Point(10, 315)
$btnStart.Size = New-Object System.Drawing.Size(125, 35)
$form.Controls.Add($btnStart)

$btnStop = New-Object System.Windows.Forms.Button
$btnStop.Text = "STOP Scripts"
$btnStop.Location = New-Object System.Drawing.Point(142, 315)
$btnStop.Size = New-Object System.Drawing.Size(125, 35)
$btnStop.BackColor = [System.Drawing.Color]::LightCoral
$form.Controls.Add($btnStop)

$btnBridgeStart = New-Object System.Windows.Forms.Button
$btnBridgeStart.Text = "Bridge: Start"
$btnBridgeStart.Location = New-Object System.Drawing.Point(274, 315)
$btnBridgeStart.Size = New-Object System.Drawing.Size(125, 35)
$btnBridgeStart.BackColor = [System.Drawing.Color]::LightGreen
$form.Controls.Add($btnBridgeStart)

$btnBridgeStop = New-Object System.Windows.Forms.Button
$btnBridgeStop.Text = "Bridge: Stop"
$btnBridgeStop.Location = New-Object System.Drawing.Point(406, 315)
$btnBridgeStop.Size = New-Object System.Drawing.Size(125, 35)
$btnBridgeStop.BackColor = [System.Drawing.Color]::Khaki
$form.Controls.Add($btnBridgeStop)

$btnRadar = New-Object System.Windows.Forms.Button
$btnRadar.Text = "Radar"
$btnRadar.Location = New-Object System.Drawing.Point(538, 315)
$btnRadar.Size = New-Object System.Drawing.Size(125, 35)
$btnRadar.Add_Click({
    Start-Process pythonw -WorkingDirectory $projectDir -ArgumentList "tools\radar.py" -WindowStyle Hidden
})
$form.Controls.Add($btnRadar)

$btnOverlay = New-Object System.Windows.Forms.Button
$btnOverlay.Text = "Overlay: Toggle"
$btnOverlay.Location = New-Object System.Drawing.Point(10, 355)
$btnOverlay.Size = New-Object System.Drawing.Size(125, 35)
$form.Controls.Add($btnOverlay)

$btnChallenger = New-Object System.Windows.Forms.Button
$btnChallenger.Text = "Challenger: OFF"
$btnChallenger.Location = New-Object System.Drawing.Point(142, 355)
$btnChallenger.Size = New-Object System.Drawing.Size(250, 35)
$form.Controls.Add($btnChallenger)

$status = New-Object System.Windows.Forms.Label
$status.Text = "Ready"
$status.Location = New-Object System.Drawing.Point(10, 400)
$status.Size = New-Object System.Drawing.Size(665, 25)
$status.Font = New-Object System.Drawing.Font("Segoe UI", 9)
$form.Controls.Add($status)

$services = @(
    @{ Name = "PbSdk Bridge";        Exe = "PbSdkConsole.exe" },
    @{ Name = "Snapshot Positions";  Exe = "snapshot_positions.py" },
    @{ Name = "Entities Aggregator"; Exe = "entities_aggregator.py" },
    @{ Name = "Overlay";             Exe = "overlay.py" },
    @{ Name = "MAX Bot";             Exe = "bot.py" },
    @{ Name = "Challenger";          Exe = "detector_interval.py" }
)

$script:pidCache = @{}

function Update-ChallengerButton {
    $en = Get-ChallengerEnabled
    if ($en) {
        $btnChallenger.Text = "Challenger: ON (click to stop)"
        $btnChallenger.BackColor = [System.Drawing.Color]::LightGreen
    } else {
        $btnChallenger.Text = "Challenger: OFF (click to start)"
        $btnChallenger.BackColor = [System.Drawing.Color]::LightGray
    }
}

function Update-Status {
    $today = Get-Date -Format "yyyy-MM-dd"
    $trFile = Join-Path $projectDir "data\pbsdk_trades_$today.jsonl"
    $obFile = Join-Path $projectDir "data\orderbook_$today.jsonl"
    $lvFile = Join-Path $projectDir "data\entities_live.json"

    $trKb = if (Test-Path $trFile) { [math]::Round((Get-Item $trFile).Length / 1KB, 1) } else { 0 }
    $obKb = if (Test-Path $obFile) { [math]::Round((Get-Item $obFile).Length / 1KB, 1) } else { 0 }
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
            "Entities Aggregator" { $extra = "(Active clusters: $liveClusters)" }
            "Snapshot Positions"  { $extra = "(Saved today: $snapCount)" }
            "Challenger"          { $extra = if (Get-ChallengerEnabled) { "(enabled)" } else { "(disabled)" } }
        }
        $list.Items.Add(("{0} {1,-21} {2}" -f $icon, $p.Name, $extra))
    }
    $list.EndUpdate()

    $lblStats.Text = "Data ($today): Trades ${trKb} KB | Book ${obKb} KB`r`nLive clusters=$liveClusters"
    $status.Text = "Updated: $(Get-Date -Format 'HH:mm:ss')"
    Update-ChallengerButton
}

function Build-PidCache {
    $script:pidCache = @{}
    $procs = Get-CimInstance Win32_Process -ErrorAction SilentlyContinue | Where-Object {
        $_.Name -eq "PbSdkConsole.exe" -or $_.Name -eq "python.exe" -or $_.Name -eq "pythonw.exe"
    }
    foreach ($pr in $procs) {
        foreach ($p in $services) {
            if ($p.Name -eq "PbSdk Bridge") {
                if ($pr.Name -eq "PbSdkConsole.exe") {
                    if (-not $script:pidCache.ContainsKey($p.Name)) {
                        $script:pidCache[$p.Name] = $pr.ProcessId
                    }
                }
            } elseif ($p.Name -eq "Challenger") {
                if ($pr.CommandLine -and $pr.CommandLine -like "*detector_interval.py*") {
                    if (-not $script:pidCache.ContainsKey($p.Name)) {
                        $script:pidCache[$p.Name] = $pr.ProcessId
                    }
                }
            } else {
                if ($pr.CommandLine -and $pr.CommandLine -like "*$($p.Exe)*" -and $pr.CommandLine -like "*$projectDir*") {
                    if (-not $script:pidCache.ContainsKey($p.Name)) {
                        $script:pidCache[$p.Name] = $pr.ProcessId
                    }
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
    if ((Get-ChallengerEnabled) -and (Test-Path (Join-Path $projectDir "tools\detector_interval.py")) -and (-not $script:pidCache["Challenger"])) {
        $p7 = Start-Process pythonw -WorkingDirectory $projectDir -ArgumentList "tools\detector_interval.py" -WindowStyle Hidden -PassThru
        $script:pidCache["Challenger"] = $p7.Id
    }

    Start-Sleep -Milliseconds 800
    Update-Status
    $btnStart.Enabled = $true
    $status.Text = "All services running"
})

$btnStop.Add_Click({
    foreach ($key in @($script:pidCache.Keys)) {
        if ($key -eq "PbSdk Bridge") { continue }
        $idToStop = $script:pidCache[$key]
        if ($idToStop) { Stop-Process -Id $idToStop -Force -ErrorAction SilentlyContinue }
    }
    Get-CimInstance Win32_Process -Filter "Name='python.exe' OR Name='pythonw.exe'" -ErrorAction SilentlyContinue | Where-Object { $_.CommandLine -like "*$projectDir*" } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
    Get-CimInstance Win32_Process -Filter "Name='python.exe' OR Name='pythonw.exe'" -ErrorAction SilentlyContinue | Where-Object { $_.CommandLine -like "*detector_interval.py*" } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
    foreach ($key in @($script:pidCache.Keys)) {
        if ($key -ne "PbSdk Bridge") { $script:pidCache.Remove($key) }
    }
    $status.Text = "All python scripts stopped (bridge kept running)"
    Update-Status
})

$btnBridgeStart.Add_Click({
    Build-PidCache
    if ($script:pidCache["PbSdk Bridge"]) {
        $status.Text = "Bridge already running"
        Update-Status
        return
    }
    $bridgeExe = Join-Path $projectDir "bridge_src\bin\Release\net7.0-windows\win-x64\PbSdkConsole.exe"
    if (-not (Test-Path $bridgeExe)) {
        $status.Text = "Bridge exe not found"
        return
    }
    $p = Start-Process -FilePath $bridgeExe -WorkingDirectory $projectDir -WindowStyle Hidden -PassThru
    $script:pidCache["PbSdk Bridge"] = $p.Id
    Start-Sleep -Milliseconds 400
    $status.Text = "Bridge started"
    Update-Status
})

$btnBridgeStop.Add_Click({
    $bridgePid = $script:pidCache["PbSdk Bridge"]
    if (-not $bridgePid) {
        $procs = Get-CimInstance Win32_Process -Filter "Name='PbSdkConsole.exe'" -ErrorAction SilentlyContinue
        if ($procs) { $bridgePid = $procs[0].ProcessId }
    }
    if (-not $bridgePid) {
        $status.Text = "Bridge not running"
        return
    }
    $ans = [System.Windows.Forms.MessageBox]::Show(
        "Stop PbSdk Bridge (pid=$bridgePid)?`nLive data flow will stop.",
        "Bridge: Stop",
        [System.Windows.Forms.MessageBoxButtons]::YesNo,
        [System.Windows.Forms.MessageBoxIcon]::Warning
    )
    if ($ans -eq [System.Windows.Forms.DialogResult]::Yes) {
        Stop-Process -Id $bridgePid -Force -ErrorAction SilentlyContinue
        $script:pidCache.Remove("PbSdk Bridge")
        $status.Text = "Bridge stopped"
        Update-Status
    }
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

$btnChallenger.Add_Click({
    $en = Get-ChallengerEnabled
    $scriptPath = Join-Path $projectDir "tools\detector_interval.py"
    if ($en) {
        Get-CimInstance Win32_Process -Filter "Name='python.exe' OR Name='pythonw.exe'" -ErrorAction SilentlyContinue | Where-Object { $_.CommandLine -like "*detector_interval.py*" } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
        $script:pidCache.Remove("Challenger")
        Set-ChallengerEnabled $false
        $status.Text = "Challenger stopped"
    } else {
        if (Test-Path $scriptPath) {
            $p = Start-Process pythonw -WorkingDirectory $projectDir -ArgumentList "tools\detector_interval.py" -WindowStyle Hidden -PassThru
            $script:pidCache["Challenger"] = $p.Id
            Set-ChallengerEnabled $true
            $status.Text = "Challenger started"
        } else {
            $status.Text = "Challenger not installed (tools\detector_interval.py missing)"
        }
    }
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