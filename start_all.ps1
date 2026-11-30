Add-Type -AssemblyName System.Windows.Forms
[System.Windows.Forms.Application]::EnableVisualStyles()

$projectDir = "C:\Users\Public\MI_CODES\Qwen_coder"
$env:PBSDK_PROJECT_ROOT = $projectDir

Get-Content (Join-Path $projectDir ".env") -ErrorAction SilentlyContinue | ForEach-Object {
    if ($_ -match '^\s*([A-Z_]+)\s*=\s*(.*)$') {
        [Environment]::SetEnvironmentVariable($matches[1], $matches[2].Trim('"'), 'Process')
    }
}

$form = New-Object System.Windows.Forms.Form
$form.Text = "Pribluda Control Panel"
$form.Size = New-Object System.Drawing.Size(520, 480)
$form.StartPosition = "CenterScreen"
$form.TopMost = $true

$list = New-Object System.Windows.Forms.ListBox
$list.Location = New-Object System.Drawing.Point(10, 10)
$list.Size = New-Object System.Drawing.Size(485, 320)
$list.Font = New-Object System.Drawing.Font("Consolas", 10)
$form.Controls.Add($list)

$btnStart = New-Object System.Windows.Forms.Button
$btnStart.Text = "Start All"
$btnStart.Location = New-Object System.Drawing.Point(10, 340)
$btnStart.Size = New-Object System.Drawing.Size(150, 35)
$form.Controls.Add($btnStart)

$btnOverlay = New-Object System.Windows.Forms.Button
$btnOverlay.Text = "Overlay: ON"
$btnOverlay.Location = New-Object System.Drawing.Point(170, 340)
$btnOverlay.Size = New-Object System.Drawing.Size(150, 35)
$form.Controls.Add($btnOverlay)

$btnStop = New-Object System.Windows.Forms.Button
$btnStop.Text = "STOP ALL"
$btnStop.Location = New-Object System.Drawing.Point(330, 340)
$btnStop.Size = New-Object System.Drawing.Size(165, 35)
$btnStop.BackColor = [System.Drawing.Color]::LightCoral
$form.Controls.Add($btnStop)

$status = New-Object System.Windows.Forms.Label
$status.Text = "Ready"
$status.Location = New-Object System.Drawing.Point(10, 390)
$status.Size = New-Object System.Drawing.Size(485, 25)
$status.Font = New-Object System.Drawing.Font("Segoe UI", 9)
$form.Controls.Add($status)

$services = @(
    @{ Name = "PbSdk Bridge";        Exe = "PbSdkConsole.exe" },
    @{ Name = "TW Server";           Exe = "tw_server.py" },
    @{ Name = "Snapshot Positions";  Exe = "snapshot_positions.py" },
    @{ Name = "Entities Aggregator"; Exe = "entities_aggregator.py" },
    @{ Name = "Overlay";             Exe = "overlay.py" }
)

$script:pidCache = @{}
$script:launcherJob = $null

function Update-Status {
    $list.Items.Clear()
    foreach ($p in $services) {
        $pid = $script:pidCache[$p.Name]
        $found = $false
        if ($pid -and (Get-Process -Id $pid -ErrorAction SilentlyContinue)) {
            $found = $true
        }
        $icon = if ($found) { "[OK]" } else { "[--]" }
        $list.Items.Add("$icon $($p.Name)")
    }
    $status.Text = "Updated: $(Get-Date -Format 'HH:mm:ss')"
}

function Build-PidCache {
    $script:pidCache = @{}
    $procs = Get-CimInstance Win32_Process -ErrorAction SilentlyContinue | Where-Object {
        $_.Name -eq 'PbSdkConsole.exe' -or $_.Name -eq 'python.exe' -or $_.Name -eq 'pythonw.exe'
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

function Check-LauncherJob {
    if ($script:launcherJob -and $script:launcherJob.State -eq 'Completed') {
        Build-PidCache
        Update-Status
        $status.Text = "All started"
        $btnStart.Enabled = $true
        Remove-Job $script:launcherJob -Force -ErrorAction SilentlyContinue
        $script:launcherJob = $null
    }
}

$btnStart.Add_Click({
    if ($script:launcherJob -and $script:launcherJob.State -eq 'Running') {
        $status.Text = "Already starting..."
        return
    }
    $status.Text = "Starting..."
    $btnStart.Enabled = $false
    $form.Refresh()

    $script:launcherJob = Start-Job -ScriptBlock {
        param($projectDir)
        $env:PBSDK_PROJECT_ROOT = $projectDir
        Start-Process -FilePath (Join-Path $projectDir "bridge_src\bin\Release\net7.0-windows\win-x64\PbSdkConsole.exe") -WindowStyle Minimized
        Start-Sleep -Seconds 3
        Start-Process pythonw -ArgumentList (Join-Path $projectDir "tools\tw_server.py") -WindowStyle Hidden
        Start-Sleep -Seconds 1
        Start-Process pythonw -ArgumentList (Join-Path $projectDir "tools\snapshot_positions.py"), "--loop" -WindowStyle Hidden
        Start-Sleep -Seconds 1
        Start-Process pythonw -ArgumentList (Join-Path $projectDir "tools\entities_aggregator.py") -WindowStyle Hidden
        Start-Sleep -Seconds 1
        Start-Process pythonw -ArgumentList (Join-Path $projectDir "tools\overlay.py") -WindowStyle Hidden
    } -ArgumentList $projectDir
})

$btnOverlay.Add_Click({
    $ovPid = $script:pidCache["Overlay"]
    if ($ovPid -and (Get-Process -Id $ovPid -ErrorAction SilentlyContinue)) {
        Stop-Process -Id $ovPid -Force -ErrorAction SilentlyContinue
        $script:pidCache.Remove("Overlay")
        $btnOverlay.Text = "Overlay: ON"
        $status.Text = "Overlay stopped"
    } else {
        Get-CimInstance Win32_Process -Filter "Name='pythonw.exe'" -ErrorAction SilentlyContinue | Where-Object { $_.CommandLine -like "*overlay*" } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
        $p = Start-Process pythonw -ArgumentList (Join-Path $projectDir "tools\overlay.py") -WindowStyle Hidden -PassThru
        $script:pidCache["Overlay"] = $p.Id
        $btnOverlay.Text = "Overlay: OFF"
        $status.Text = "Overlay started"
    }
    Update-Status
})

$btnStop.Add_Click({
    Get-CimInstance Win32_Process -Filter "Name='PbSdkConsole.exe' OR Name='python.exe' OR Name='pythonw.exe'" -ErrorAction SilentlyContinue | Where-Object { $_.CommandLine -like "*$projectDir*" } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
    $script:pidCache.Clear()
    if ($script:launcherJob) { Remove-Job $script:launcherJob -Force -ErrorAction SilentlyContinue; $script:launcherJob = $null }
    $btnOverlay.Text = "Overlay: ON"
    $status.Text = "All stopped"
    Update-Status
})

$timer = New-Object System.Windows.Forms.Timer
$timer.Interval = 2000
$timer.Add_Tick({
    Update-Status
    Check-LauncherJob
})
$timer.Start()

$form.Add_FormClosed({
    $timer.Stop()
    if ($script:launcherJob) { Remove-Job $script:launcherJob -Force -ErrorAction SilentlyContinue }
})

Update-Status
[void]$form.ShowDialog()