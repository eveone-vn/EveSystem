# Cài agent của EveSystem trên @@TEN_MAY@@. Chạy lại nhiều lần cũng không sao.
# Agent là windows_exporter, chỉ đọc số liệu, chỉ trả lời EveSystem (@@EVE_IP@@).
#Requires -Version 5.1
#Requires -RunAsAdministrator
$ErrorActionPreference = 'Stop'

$EveIP = '@@EVE_IP@@'
$Version = '0.32.1'
$Port = 9182
$MsiName = "windows_exporter-$Version-amd64.msi"
$MsiHash = '8e1ade6a2fbcdeb4774c300b598667cd7888246be8fcc4b586d11b3680433981'
$Url = "https://github.com/prometheus-community/windows_exporter/releases/download/v$Version/$MsiName"
$Folder = 'C:\ProgramData\EveSystem\agent'
$Rule = 'EveSystem agent'
$AdTask = 'EveSystem AD'
$AdScript = Join-Path $Folder 'kiem-tra-ad.ps1'
$AdFolder = Join-Path $Folder 'so-lieu'
$Msi = Join-Path $PSScriptRoot $MsiName
$Log = Join-Path $env:TEMP 'evesystem-agent-msi.log'

function Say($Text) { Write-Host "[EveSystem] $Text" -ForegroundColor Cyan }

foreach ($Name in 'web-config.yml', 'agent.crt', 'ca.crt', 'kiem-tra-ad.ps1') {
    if (-not (Test-Path (Join-Path $PSScriptRoot $Name))) { throw "Thiếu file $Name. Giải nén đủ file zip rồi chạy lại." }
}

if (-not (Test-Path $Msi)) {
    Say "Đang tải $MsiName từ GitHub"
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    $ProgressPreference = 'SilentlyContinue'
    try { Invoke-WebRequest -Uri $Url -OutFile $Msi -UseBasicParsing }
    catch { throw "Không tải được. Tải file này bằng máy khác, chép vào cùng thư mục với script rồi chạy lại: $Url" }
}
if ((Get-FileHash $Msi -Algorithm SHA256).Hash -ne $MsiHash) {
    Remove-Item $Msi
    throw "File $MsiName không đúng bản gốc nên đã xoá. Chạy lại để tải bản mới."
}

Say 'Đang chép chứng chỉ'
New-Item -ItemType Directory -Force -Path $Folder | Out-Null
# Chỉ SYSTEM, nhóm Administrators mở được. Dùng mã SID để chạy được trên Windows mọi ngôn ngữ.
# Người dùng thường tạo sẵn được thư mục trong ProgramData, nên lấy lại quyền sở hữu, bỏ quyền cũ trước.
foreach ($Path in (Split-Path $Folder), $Folder) {
    foreach ($Change in @('/setowner', '*S-1-5-32-544'), @('/reset'), @('/inheritance:r', '/grant:r', '*S-1-5-18:(OI)(CI)F', '*S-1-5-32-544:(OI)(CI)F')) {
        & icacls.exe $Path @Change | Out-Null
        if ($LASTEXITCODE -ne 0) { throw "Không đặt được quyền cho $Path" }
    }
}
# File cũ bên trong giữ quyền riêng của nó, đưa về theo thư mục.
if (Get-ChildItem $Folder -Force) {
    & icacls.exe "$Folder\*" /setowner '*S-1-5-32-544' /T /L | Out-Null
    & icacls.exe "$Folder\*" /reset /T /L | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "Không đặt được quyền cho các file trong $Folder" }
}
foreach ($Name in 'web-config.yml', 'agent.crt', 'agent.key', 'ca.crt') {
    $Source = Join-Path $PSScriptRoot $Name
    if (Test-Path $Source) { Copy-Item $Source $Folder -Force }
}
if (-not (Test-Path (Join-Path $Folder 'agent.key'))) { throw 'Thiếu file agent.key. Tải lại bộ cài trong EveSystem.' }

# Đã cài rồi thì gỡ trước: cài đè cùng phiên bản không đổi được danh sách số liệu cần đọc.
$Keys = 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\*'
foreach ($Item in Get-ItemProperty $Keys -ErrorAction SilentlyContinue | Where-Object { $_.DisplayName -eq 'windows_exporter' }) {
    Say 'Đang gỡ bản đã cài'
    $Result = (Start-Process msiexec.exe -ArgumentList "/x $($Item.PSChildName) /qn /norestart" -Wait -PassThru).ExitCode
    if ($Result -notin 0, 1605, 1641, 3010) { throw "Gỡ bản cũ không thành công, mã lỗi $Result" }
}

Say 'Đang cài windows_exporter'
$Collectors = 'cpu,memory,logical_disk,net,os,service,system'
$More = ''
if (Get-Service DHCPServer -ErrorAction SilentlyContinue) {
    Say 'Máy này là DHCP Server, đọc thêm số địa chỉ đã cấp'
    $Collectors += ',dhcp'
}
# ProductType 2 là Domain Controller.
$IsDC = (Get-CimInstance Win32_OperatingSystem).ProductType -eq 2
if ($IsDC) {
    Say 'Máy này là Domain Controller, đọc thêm số tài khoản bị khoá, tình trạng đồng bộ'
    New-Item -ItemType Directory -Force -Path $AdFolder | Out-Null
    Copy-Item (Join-Path $PSScriptRoot 'kiem-tra-ad.ps1') $AdScript -Force
    # Chạy thử ngay để biết có lỗi hay không, rồi hẹn chạy 5 phút một lần bằng tài khoản SYSTEM của DC.
    & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $AdScript
    if ($LASTEXITCODE -ne 0) { throw 'Chưa đọc được Active Directory. Gửi lỗi ở trên cho người quản lý EveSystem.' }
    $Action = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument "-NoProfile -NonInteractive -ExecutionPolicy Bypass -File `"$AdScript`""
    $Every = New-ScheduledTaskTrigger -Once -At (Get-Date) -RepetitionInterval (New-TimeSpan -Minutes 5) -RepetitionDuration (New-TimeSpan -Days 3650)
    $Who = New-ScheduledTaskPrincipal -UserId 'S-1-5-18' -LogonType ServiceAccount -RunLevel Highest
    $How = New-ScheduledTaskSettingsSet -ExecutionTimeLimit (New-TimeSpan -Minutes 4) -MultipleInstances IgnoreNew -StartWhenAvailable
    Register-ScheduledTask -TaskName $AdTask -Action $Action -Trigger $Every -Principal $Who -Settings $How -Description 'Đếm tài khoản AD bị khoá, lỗi đồng bộ cho EveSystem. Chỉ đọc, không ghi tên tài khoản.' -Force | Out-Null
    $Collectors += ',textfile'
    $More = " TEXTFILE_DIRS=`"$AdFolder`""
}
$Install = "/i `"$Msi`" /qn /norestart /l* `"$Log`" ENABLED_COLLECTORS=$Collectors LISTEN_PORT=$Port$More EXTRA_FLAGS=`"--web.config.file=$Folder\web-config.yml`""
$Result = (Start-Process msiexec.exe -ArgumentList $Install -Wait -PassThru).ExitCode
if ($Result -notin 0, 1641, 3010) { throw "Cài không thành công, mã lỗi $Result. Xem nhật ký: $Log" }

Say "Đang mở cổng $Port, chỉ cho $EveIP"
Get-NetFirewallRule -DisplayName $Rule -ErrorAction SilentlyContinue | Remove-NetFirewallRule
New-NetFirewallRule -DisplayName $Rule -Direction Inbound -Action Allow -Protocol TCP -LocalPort $Port -RemoteAddress $EveIP -Profile Any | Out-Null

Restart-Service windows_exporter
$Ready = $false
foreach ($Try in 1..15) {
    Start-Sleep -Seconds 1
    if (Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue) { $Ready = $true; break }
}
if (-not $Ready) { throw 'Agent chưa chạy. Mở Event Viewer, Windows Logs, Application, tìm nguồn windows_exporter.' }

# Khoá riêng đã nằm trong thư mục có phân quyền, không để lại bản ở thư mục giải nén.
Remove-Item (Join-Path $PSScriptRoot 'agent.key') -ErrorAction SilentlyContinue
Say 'Xong. Xoá file zip vừa tải, quay lại EveSystem bấm Thử kết nối.'
