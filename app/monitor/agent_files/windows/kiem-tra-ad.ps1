# Đếm tài khoản Active Directory đang bị khoá, xem Domain Controller này còn đồng bộ được không.
# Chỉ đọc. Chỉ ghi ra con số, tên domain, tên máy chủ, không ghi tên tài khoản nào.
# Không cần module ActiveDirectory. Agent của EveSystem đọc file kết quả.
#Requires -Version 5.1
$ErrorActionPreference = 'Stop'
$Target = Join-Path $PSScriptRoot 'so-lieu\eve-ad.prom'
$Epoch = [DateTime]::new(1970, 1, 1, 0, 0, 0, [DateTimeKind]::Utc)

function Clean($Text) { $Text -replace '[\\"\r\n]', '' }
function Seconds($Moment) {
    # Chưa đồng bộ lần nào thì Windows trả về năm 1601.
    [Math]::Max([long]0, [long]($Moment.ToUniversalTime() - $Epoch).TotalSeconds)
}

try {
    # Hỏi chính DC này, không hỏi DC khác.
    $Root = [ADSI]"LDAP://localhost/RootDSE"
    $Base = [string]$Root.defaultNamingContext
    $Domain = (Clean (($Base -replace '^DC=', '') -replace ',DC=', '.')).ToLowerInvariant()

    # lockoutTime khác 0 chỉ cho biết từng bị khoá. Thuộc tính tính sẵn bên dưới mới cho biết còn khoá hay không.
    $Search = [System.DirectoryServices.DirectorySearcher]::new([ADSI]"LDAP://localhost/$Base")
    $Search.Filter = '(&(objectCategory=person)(objectClass=user)(lockoutTime>=1))'
    $Search.PageSize = 500
    [void]$Search.PropertiesToLoad.Add('msDS-User-Account-Control-Computed')
    $Rows = $Search.FindAll()
    $Locked = 0
    foreach ($Row in $Rows) {
        $Flags = $Row.Properties['msds-user-account-control-computed']
        if ($Flags.Count -and ([int]$Flags[0] -band 0x10)) { $Locked++ }
    }
    $Rows.Dispose()

    # Mỗi máy chủ lấy vùng dữ liệu bị lỗi nhiều nhất.
    $Context = [System.DirectoryServices.ActiveDirectory.DirectoryContext]::new('DirectoryServer', [System.Net.Dns]::GetHostEntry('localhost').HostName)
    $Self = [System.DirectoryServices.ActiveDirectory.DomainController]::GetDomainController($Context)
    $Partners = @{}
    foreach ($Link in $Self.GetAllReplicationNeighbors()) {
        $Short = ([string]$Link.SourceServer).Split('.')[0]
        $Name = Clean $Short
        if (-not $Name) { $Name = 'khong-ro' }
        $Now = @{ Failures = [int]$Link.ConsecutiveFailureCount; Last = Seconds $Link.LastSuccessfulSync }
        $Old = $Partners[$Name]
        if (-not $Old -or $Now.Failures -gt $Old.Failures -or ($Now.Failures -eq $Old.Failures -and $Now.Last -lt $Old.Last)) {
            $Partners[$Name] = $Now
        }
    }

    $Lines = @(
        "eve_ad_locked_accounts{domain=`"$Domain`"} $Locked"
        "eve_ad_checked_timestamp_seconds $(Seconds ([DateTime]::UtcNow))"
    )
    foreach ($Name in $Partners.Keys | Sort-Object) {
        $Lines += "eve_ad_replication_failures{partner=`"$Name`"} $($Partners[$Name].Failures)"
        $Lines += "eve_ad_replication_last_success_timestamp_seconds{partner=`"$Name`"} $($Partners[$Name].Last)"
    }
    # Ghi ra file khác rồi đổi tên, để agent không đọc phải file mới ghi một nửa.
    $Draft = "$Target.tam"
    [IO.File]::WriteAllText($Draft, (($Lines -join "`n") + "`n"), [Text.UTF8Encoding]::new($false))
    Move-Item $Draft $Target -Force
}
catch {
    # File cũ giữ nguyên. EveSystem thấy giờ kiểm tra không đổi thì báo tác vụ đã ngừng.
    Write-Host "Không đọc được Active Directory: $($_.Exception.Message)"
    exit 1
}
