<#
.SYNOPSIS
  Tạo điểm kết nối giới hạn quyền (JEA) để EveSystem kiểm tra Active Directory.

.DESCRIPTION
  Chạy trên từng Domain Controller, bằng Windows PowerShell 5.1 có quyền quản trị, sau khi đã tạo
  nhóm, tài khoản theo hướng dẫn "Tài khoản Domain Controller cho EveSystem".

  Script KHÔNG tạo tài khoản, KHÔNG đổi quyền trên OU, KHÔNG hỏi mật khẩu nào.
  Dịch vụ WinRM khởi động lại, các phiên quản trị từ xa qua PowerShell trên DC này bị ngắt.

.PARAMETER MoKhoa
  Tạo thêm điểm kết nối EveADUnlock để mở khoá tài khoản người dùng.

.PARAMETER Go
  Gỡ mọi thứ script này đã tạo. Nhật ký phiên trong C:\ProgramData\EveJEA được giữ lại.

.EXAMPLE
  .\EveJEA.ps1
  .\EveJEA.ps1 -MoKhoa
  .\EveJEA.ps1 -Go
#>
[CmdletBinding()]
param([switch]$MoKhoa, [switch]$Go)

$ErrorActionPreference = 'Stop'
$dc = $env:COMPUTERNAME
$domain = $env:USERDOMAIN
$module = Join-Path $env:ProgramFiles 'WindowsPowerShell\Modules\EveJEA'
$logs = 'C:\ProgramData\EveJEA\Transcripts'

if ($Go) {
    foreach ($name in 'EveADRead', 'EveADUnlock') {
        if (Get-PSSessionConfiguration -Name $name -ErrorAction SilentlyContinue) {
            Unregister-PSSessionConfiguration -Name $name -Force
        }
    }
    if (Test-Path $module) { Remove-Item $module -Recurse }
    Write-Host 'Đã gỡ. Tài khoản, nhóm, quyền trên OU phải gỡ bằng tay theo hướng dẫn.'
    return
}

# Trên máy không phải DC, tài khoản ảo thuộc nhóm Administrators của chính máy đó.
if ((Get-CimInstance Win32_ComputerSystem).DomainRole -lt 4) {
    throw 'Máy này không phải Domain Controller.'
}
Import-Module ActiveDirectory
$groups = @('EVE-AD-Read', 'EVE-AD-JEA')
if ($MoKhoa) { $groups += 'EVE-AD-Unlock', 'EVE-AD-JEA-Unlock' }
foreach ($group in $groups) {
    # Dừng ngay nếu chưa có nhóm. Thiếu nhóm ở RunAsVirtualAccountGroups thì điểm kết nối hỏng.
    Get-ADGroup -Identity $group | Out-Null
}
foreach ($group in $groups | Where-Object { $_ -like 'EVE-AD-JEA*' }) {
    if (Get-ADGroupMember -Identity $group) { throw "Nhóm $group phải để trống." }
}

New-Item -ItemType Directory -Path "$module\RoleCapabilities", $logs -Force | Out-Null
New-Item -ItemType File -Path "$module\EveJEA.psm1" -Force | Out-Null
New-ModuleManifest -Path "$module\EveJEA.psd1" -RootModule 'EveJEA.psm1'
icacls 'C:\ProgramData\EveJEA' /inheritance:r /grant '*S-1-5-18:(OI)(CI)F' '*S-1-5-32-544:(OI)(CI)F' | Out-Null

# EveSystem gọi lệnh này trước tiên. Phiên hoặc người đăng nhập có quyền quản trị thì nó dừng lại.
$session = @{
    Name        = 'Get-EveSession'
    ScriptBlock = {
        $me = [Security.Principal.WindowsIdentity]::GetCurrent()
        $caller = $PSSenderInfo.UserInfo.WindowsIdentity
        "may = $env:COMPUTERNAME"
        "mien = $($caller.User.AccountDomainSid)"
        "nguoi = $($caller.Name)"
        foreach ($group in $me.Groups) { "nhom-phien = $($group.Value)" }
        foreach ($group in $caller.Groups) { "nhom-nguoi = $($group.Value)" }
    }
}
# Chỉ cho dùng lệnh này, không cho dùng thẳng Unlock-ADAccount của Microsoft. Nó nhận đúng một
# tên, từ chối mọi tài khoản quản trị. Đặt tên khác vì trùng tên thì JEA không nhận ra lệnh nào.
$unlock = @{
    Name        = 'Unlock-EveADUser'
    ScriptBlock = {
        param(
            [Parameter(Mandatory = $true)]
            [ValidatePattern('^[A-Za-z0-9][A-Za-z0-9._-]{0,19}$')]
            [string]$Identity
        )
        $ErrorActionPreference = 'Stop'
        $here = @{ Identity = $Identity; Server = $env:COMPUTERNAME }
        $user = ActiveDirectory\Get-ADUser @here -Properties adminCount, tokenGroups
        $sids = @("$($user.SID)") + @($user.tokenGroups | ForEach-Object { "$_" })
        $strong = '-(500|502|512|516|517|518|519|520|521|526|527)$|^S-1-5-32-(544|548|549|550|551|552)$'
        if ($user.adminCount -eq 1 -or @($sids -match $strong).Count) {
            throw 'Tai khoan quan tri, khong mo khoa'
        }
        ActiveDirectory\Unlock-ADAccount @here
    }
}

$here = @{ Name = 'Server'; ValidateSet = $dc }
$target = @{ Name = 'Target'; ValidateSet = $dc }
$read = @{
    Path                = "$module\RoleCapabilities\EveADRead.psrc"
    ModulesToImport     = 'ActiveDirectory'
    VisibleFunctions    = 'Get-EveSession'
    FunctionDefinitions = $session
    VisibleCmdlets      = @(
        @{ Name = 'Get-ADUser'; Parameters = @{ Name = 'Identity' }, @{ Name = 'Filter' }, @{ Name = 'Properties' }, $here }
        @{ Name = 'Get-ADGroupMember'; Parameters = @{ Name = 'Identity' }, @{ Name = 'Recursive' }, $here }
        @{ Name = 'Get-ADDomainController'; Parameters = @{ Name = 'Identity' }, @{ Name = 'Filter' }, $here }
        @{ Name = 'Get-ADReplicationPartnerMetadata'; Parameters = $target, @{ Name = 'Partition' } }
        @{ Name = 'Get-ADReplicationFailure'; Parameters = $target }
    )
}
New-PSRoleCapabilityFile @read
$write = @{
    Path                = "$module\RoleCapabilities\EveADUnlock.psrc"
    ModulesToImport     = 'ActiveDirectory'
    VisibleFunctions    = 'Get-EveSession', 'Unlock-EveADUser'
    FunctionDefinitions = $session, $unlock
    VisibleCmdlets      = @{ Name = 'Get-ADUser'; Parameters = @{ Name = 'Identity' }, @{ Name = 'Properties' }, $here }
}
if ($MoKhoa) { New-PSRoleCapabilityFile @write }

$points = @(@{ Name = 'EveADRead'; Who = 'EVE-AD-Read'; As = 'EVE-AD-JEA' })
if ($MoKhoa) { $points += @{ Name = 'EveADUnlock'; Who = 'EVE-AD-Unlock'; As = 'EVE-AD-JEA-Unlock' } }
foreach ($point in $points) {
    $file = "$module\$($point.Name).pssc"
    $options = @{
        Path                      = $file
        SessionType               = 'RestrictedRemoteServer'
        RunAsVirtualAccount       = $true
        # Bỏ dòng dưới thì trên DC tài khoản ảo thuộc Domain Admins.
        RunAsVirtualAccountGroups = "$domain\$($point.As)"
        TranscriptDirectory       = $logs
        RoleDefinitions           = @{ "$domain\$($point.Who)" = @{ RoleCapabilities = $point.Name } }
    }
    New-PSSessionConfigurationFile @options
    if (-not (Test-PSSessionConfigurationFile -Path $file)) { throw "File $file không hợp lệ." }
    if (-not (Select-String -Path $file -Pattern '^RunAsVirtualAccountGroups' -Quiet)) {
        throw "File $file thiếu RunAsVirtualAccountGroups."
    }
}
foreach ($point in $points) {
    Register-PSSessionConfiguration -Path "$module\$($point.Name).pssc" -Name $point.Name -Force | Out-Null
    Write-Host "Đã tạo điểm kết nối $($point.Name) trên $dc."
}
