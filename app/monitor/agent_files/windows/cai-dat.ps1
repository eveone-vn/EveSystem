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
$Msi = Join-Path $PSScriptRoot $MsiName
$Log = Join-Path $env:TEMP 'evesystem-agent-msi.log'

function Say($Text) { Write-Host "[EveSystem] $Text" -ForegroundColor Cyan }

foreach ($Name in 'web-config.yml', 'agent.crt', 'ca.crt') {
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
& icacls.exe $Folder /inheritance:r /grant:r '*S-1-5-18:(OI)(CI)F' '*S-1-5-32-544:(OI)(CI)F' | Out-Null
if ($LASTEXITCODE -ne 0) { throw "Không đặt được quyền cho $Folder" }
foreach ($Name in 'web-config.yml', 'agent.crt', 'agent.key', 'ca.crt') {
    $Source = Join-Path $PSScriptRoot $Name
    if (Test-Path $Source) { Copy-Item $Source $Folder -Force }
}
if (-not (Test-Path (Join-Path $Folder 'agent.key'))) { throw 'Thiếu file agent.key. Tải lại bộ cài trong EveSystem.' }

Say 'Đang cài windows_exporter'
$Collectors = 'cpu,memory,logical_disk,net,os,service,system'
$Install = "/i `"$Msi`" /qn /norestart /l* `"$Log`" ENABLED_COLLECTORS=$Collectors LISTEN_PORT=$Port EXTRA_FLAGS=`"--web.config.file=$Folder\web-config.yml`""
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
