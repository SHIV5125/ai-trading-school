# Starts the worker and dashboard whenever you log in to Windows. Needs an administrator window.
#   Turn on:  powershell -ExecutionPolicy RemoteSigned -File D:\Claude\scripts\autostart.ps1
#   Turn off: powershell -ExecutionPolicy RemoteSigned -File D:\Claude\scripts\autostart.ps1 -Remove
param([switch]$Remove, [string]$User = "$env:USERDOMAIN\$env:USERNAME")
$ErrorActionPreference = 'Stop'
$backend = Join-Path (Split-Path $PSScriptRoot) 'backend'
$result = Join-Path (Split-Path $PSScriptRoot) 'data\autostart-result.txt'
try {
  foreach ($part in 'worker', 'dashboard') {
    $name = "AI Trading School - $part"
    if ($Remove) { Unregister-ScheduledTask -TaskName $name -Confirm:$false; continue }
    $action = New-ScheduledTaskAction -Execute "$backend\.venv\Scripts\pythonw.exe" -Argument "-m app.service $part" -WorkingDirectory $backend
    $trigger = New-ScheduledTaskTrigger -AtLogOn -User $User
    # Normal user rights, not administrator. No time limit, and restarted if it stops with an error.
    $principal = New-ScheduledTaskPrincipal -UserId $User -LogonType Interactive -RunLevel Limited
    $settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 100 -RestartInterval (New-TimeSpan -Minutes 1) -MultipleInstances IgnoreNew
    Register-ScheduledTask -TaskName $name -Action $action -Trigger $trigger -Principal $principal -Settings $settings -Force | Out-Null
  }
  $message = if ($Remove) { 'removed' } else { 'registered' }
} catch { $message = "failed: $($_.Exception.Message)" }
Set-Content $result $message -Encoding utf8
Write-Host $message
