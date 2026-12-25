# Gỡ agent của EveSystem khỏi máy này.
#Requires -Version 5.1
#Requires -RunAsAdministrator
$ErrorActionPreference = 'Stop'

$Keys = 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\*'
$App = Get-ItemProperty $Keys -ErrorAction SilentlyContinue | Where-Object { $_.DisplayName -eq 'windows_exporter' }
foreach ($Item in $App) {
    $Result = (Start-Process msiexec.exe -ArgumentList "/x $($Item.PSChildName) /qn /norestart" -Wait -PassThru).ExitCode
    if ($Result -notin 0, 1605, 1641, 3010) { throw "Gỡ không thành công, mã lỗi $Result" }
}
Unregister-ScheduledTask -TaskName 'EveSystem AD' -Confirm:$false -ErrorAction SilentlyContinue
Get-NetFirewallRule -DisplayName 'EveSystem agent' -ErrorAction SilentlyContinue | Remove-NetFirewallRule
Remove-Item 'C:\ProgramData\EveSystem\agent' -Recurse -Force -ErrorAction SilentlyContinue
Write-Host '[EveSystem] Đã gỡ agent, xoá chứng chỉ, đóng cổng tường lửa.' -ForegroundColor Cyan
