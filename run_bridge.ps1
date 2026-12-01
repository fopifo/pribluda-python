Set-Location "C:\Users\Public\MI_CODES\Qwen_coder"
Get-Content ".env" -Encoding Default | ForEach-Object { $line = $_.Trim(); if ($line -and -not $line.StartsWith("#") -and $line.Contains("=")) { $kv = $line.Split("=", 2); [Environment]::SetEnvironmentVariable($kv[0].Trim(), $kv[1].Trim().Trim("""").Trim("'"), "Process") } }
& ".\bridge_src\bin\Release\net7.0-windows\win-x64\PbSdkConsole.exe"
