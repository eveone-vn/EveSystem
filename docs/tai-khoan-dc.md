# Tài khoản Domain Controller cho EveSystem

> **Bản nháp cho v0.1.3, chưa chạy thử trên Windows Server.** EveSystem hiện chưa có chức năng kết nối DC. Anh chưa làm các bước này trên DC thật. Khi chức năng xong, trang này được sửa theo kết quả thử trên Windows Server ảo rồi mới bỏ dòng này.

Trang này hướng dẫn tạo tài khoản để EveSystem kiểm tra Active Directory, mở khoá tài khoản người dùng, với quyền vừa đủ. Không dùng tài khoản thuộc nhóm Domain Admins.

## Tạo những gì

| Tên | Loại | Dùng để | Quyền |
| --- | --- | --- | --- |
| `svc-eve-adread` | User | Đăng nhập khi kiểm tra AD | Domain Users, thêm nhóm `EVE-AD-Read` |
| `svc-eve-adunlock` | User | Đăng nhập khi mở khoá tài khoản | Domain Users, thêm nhóm `EVE-AD-Unlock` |
| `EVE-AD-Read` | Group | Được vào điểm kết nối `EveADRead` | Không có quyền nào khác |
| `EVE-AD-Unlock` | Group | Được vào điểm kết nối `EveADUnlock` | Không có quyền nào khác |
| `EVE-AD-JEA` | Group, để trống | Quyền của lệnh đọc | Đọc AD như người dùng thường |
| `EVE-AD-JEA-Unlock` | Group, để trống | Quyền của lệnh mở khoá | Ghi thuộc tính `lockoutTime` trên OU người dùng |

JEA (Just Enough Administration) là tính năng có sẵn của Windows Server 2016 trở lên. Tài khoản đăng nhập vào một điểm kết nối, chỉ thấy vài lệnh được phép. Lệnh chạy bằng một tài khoản ảo tạm thời.

Vì sao làm như vậy:

- Lộ mật khẩu của hai tài khoản `svc-eve` thì người lấy được cũng không quản trị được DC, vì quyền mở khoá nằm ở nhóm của tài khoản ảo.
- Trên DC, tài khoản ảo mặc định thuộc **Domain Admins** ([Microsoft](https://learn.microsoft.com/en-us/powershell/scripting/security/remoting/jea/security-considerations?view=powershell-7.4)). Phải khai báo `RunAsVirtualAccountGroups` để đổi sang nhóm quyền thấp. Đây là dòng quan trọng nhất của trang này.
- Không thêm ai vào hai nhóm `EVE-AD-JEA`, `EVE-AD-JEA-Unlock`.

## Còn phải thử trên Windows Server ảo

- Tài khoản ảo thuộc nhóm `EVE-AD-JEA` có đọc được trạng thái đồng bộ khi chưa cấp thêm quyền không.
- Các lệnh `Get-AD...`, `Unlock-ADAccount` có luôn nối vào chính DC đang chạy phiên không. Theo Microsoft, khi phiên JEA đi ra mạng thì dùng quyền của tài khoản máy, không phải tài khoản ảo.
- EveSystem chạy trên Linux vào điểm kết nối JEA bằng Kerberos hay HTTPS, cổng 5985 hay 5986.

## Trước khi làm

1. Kiểm tra DC chạy Windows Server 2016 trở lên. Mở PowerShell trên DC, chạy `$PSVersionTable.PSVersion`, cần 5.1.
2. Backup System State của DC. Không coi snapshot VM là bản backup của DC.
3. Chọn giờ ít người dùng. Bước 3 khởi động lại dịch vụ WinRM, mọi phiên quản trị từ xa qua PowerShell trên DC đó bị ngắt.
4. Giữ sẵn một phiên đăng nhập thẳng vào DC (màn hình vSphere) để không mất đường vào khi sửa firewall hoặc GPO.

Trong các lệnh dưới đây, thay `TENMIEN` bằng tên NetBIOS của domain, `DC01` bằng tên DC, đường dẫn OU bằng OU người dùng của công ty.

## Bước 1: tạo nhóm, tài khoản

Mở **Server Manager** > **Tools** > **Active Directory Users and Computers**.

1. Chọn OU dành cho tài khoản dịch vụ, bấm chuột phải > **New** > **Group**. Tạo 4 nhóm trong bảng trên, chọn **Global**, **Security**.
2. Bấm chuột phải > **New** > **User**, tạo `svc-eve-adread`, `svc-eve-adunlock`. Mật khẩu ngẫu nhiên từ 20 ký tự, mỗi tài khoản một mật khẩu, cất trong trình quản lý mật khẩu.
3. Bỏ chọn **User must change password at next logon**. Không chọn **Password never expires**.
4. Mở **Properties** của từng tài khoản > tab **Account** > **Account options**, chọn **Account is sensitive and cannot be delegated**.
5. Tab **Member Of**: thêm `EVE-AD-Read` cho `svc-eve-adread`, thêm `EVE-AD-Unlock` cho `svc-eve-adunlock`.

Kiểm tra: tab **Member Of** của mỗi tài khoản chỉ có Domain Users với đúng một nhóm `EVE-AD`.

## Bước 2: cấp quyền mở khoá trên OU người dùng

Bỏ qua bước này nếu chỉ cần kiểm tra AD.

Bước này dùng lệnh vì **Delegation of Control Wizard** ẩn sẵn thuộc tính `lockoutTime`, muốn hiện phải sửa file `dssec.dat` trong System32.

Mở **Command Prompt** bằng quyền quản trị trên DC. Lưu quyền hiện có trước khi sửa:

```bat
dsacls "OU=NguoiDung,DC=tenmien,DC=local" > C:\eve-quyen-truoc.txt
```

Cấp quyền đọc, ghi đúng một thuộc tính, chỉ trên tài khoản người dùng nằm trong OU:

```bat
dsacls "OU=NguoiDung,DC=tenmien,DC=local" /I:S /G "TENMIEN\EVE-AD-JEA-Unlock:RPWP;lockoutTime;user"
```

Kiểm tra: chạy lại lệnh đầu tiên không kèm phần `> C:\...`, thấy `EVE-AD-JEA-Unlock` với `lockoutTime`, không có quyền nào khác.

Tài khoản quản trị (Domain Admins, Administrators, Account Operators...) không nhận quyền này vì Windows tắt kế thừa quyền trên các tài khoản được bảo vệ ([Microsoft](https://learn.microsoft.com/en-us/windows-server/identity/ad-ds/plan/security-best-practices/appendix-c--protected-accounts-and-groups-in-active-directory)). Nhờ vậy EveSystem không mở khoá được tài khoản quản trị.

## Bước 3: tạo điểm kết nối JEA

JEA không có giao diện đồ hoạ, phải dùng PowerShell. Mở **Windows PowerShell** (bản 5.1, không phải PowerShell 7) bằng quyền quản trị trên DC. Có nhiều DC thì làm trên từng DC cần kiểm tra.

Tạo module chứa danh sách lệnh được phép, thư mục ghi lại phiên:

```powershell
$dc  = $env:COMPUTERNAME
$mod = Join-Path $env:ProgramFiles 'WindowsPowerShell\Modules\EveJEA'
$log = 'C:\ProgramData\EveJEA\Transcripts'

New-Item -ItemType Directory -Path "$mod\RoleCapabilities", $log -Force | Out-Null
New-Item -ItemType File -Path "$mod\EveJEA.psm1" -Force | Out-Null
New-ModuleManifest -Path "$mod\EveJEA.psd1" -RootModule 'EveJEA.psm1'
icacls 'C:\ProgramData\EveJEA' /inheritance:r /grant '*S-1-5-18:(OI)(CI)F' '*S-1-5-32-544:(OI)(CI)F'
```

Khai báo lệnh đọc, lệnh mở khoá. Tham số `-Server` cố ý không cho dùng, `-Target` chỉ nhận đúng DC này, để lệnh không chạy sang DC khác bằng quyền của tài khoản máy:

```powershell
$doc = @{
    Path            = "$mod\RoleCapabilities\EveADRead.psrc"
    ModulesToImport = 'ActiveDirectory'
    VisibleCmdlets  = @(
        @{ Name = 'Get-ADUser'; Parameters = @{ Name = 'Identity' }, @{ Name = 'Filter' }, @{ Name = 'Properties' } }
        @{ Name = 'Get-ADGroupMember'; Parameters = @{ Name = 'Identity' }, @{ Name = 'Recursive' } }
        @{ Name = 'Get-ADDomainController'; Parameters = @{ Name = 'Identity' }, @{ Name = 'Filter' } }
        @{ Name = 'Get-ADReplicationPartnerMetadata'; Parameters = @{ Name = 'Target'; ValidateSet = $dc }, @{ Name = 'Partition' } }
        @{ Name = 'Get-ADReplicationFailure'; Parameters = @{ Name = 'Target'; ValidateSet = $dc } }
    )
}
New-PSRoleCapabilityFile @doc

$moKhoa = @{
    Path            = "$mod\RoleCapabilities\EveADUnlock.psrc"
    ModulesToImport = 'ActiveDirectory'
    VisibleCmdlets  = @(
        @{ Name = 'Get-ADUser'; Parameters = @{ Name = 'Identity' }, @{ Name = 'Properties' } }
        @{ Name = 'Unlock-ADAccount'; Parameters = @{ Name = 'Identity' } }
    )
}
New-PSRoleCapabilityFile @moKhoa
```

Khai báo ai được vào, tài khoản ảo thuộc nhóm nào:

```powershell
$mien = $env:USERDOMAIN

$phienDoc = @{
    Path                      = "$mod\EveADRead.pssc"
    SessionType               = 'RestrictedRemoteServer'
    RunAsVirtualAccount       = $true
    RunAsVirtualAccountGroups = "$mien\EVE-AD-JEA"
    TranscriptDirectory       = $log
    RoleDefinitions           = @{ "$mien\EVE-AD-Read" = @{ RoleCapabilities = 'EveADRead' } }
}
New-PSSessionConfigurationFile @phienDoc

$phienMoKhoa = @{
    Path                      = "$mod\EveADUnlock.pssc"
    SessionType               = 'RestrictedRemoteServer'
    RunAsVirtualAccount       = $true
    RunAsVirtualAccountGroups = "$mien\EVE-AD-JEA-Unlock"
    TranscriptDirectory       = $log
    RoleDefinitions           = @{ "$mien\EVE-AD-Unlock" = @{ RoleCapabilities = 'EveADUnlock' } }
}
New-PSSessionConfigurationFile @phienMoKhoa

Test-PSSessionConfigurationFile -Path "$mod\EveADRead.pssc"
Test-PSSessionConfigurationFile -Path "$mod\EveADUnlock.pssc"
Select-String -Path "$mod\*.pssc" -Pattern '^RunAsVirtualAccountGroups'
```

Chỉ đi tiếp khi hai dòng `Test-` đều ra `True`, lệnh cuối hiện đủ hai dòng `RunAsVirtualAccountGroups`.

Đăng ký điểm kết nối. **WinRM khởi động lại ở lệnh này.** Bỏ dòng thứ hai nếu không cần mở khoá tài khoản:

```powershell
Register-PSSessionConfiguration -Path "$mod\EveADRead.pssc" -Name 'EveADRead' -Force
Register-PSSessionConfiguration -Path "$mod\EveADUnlock.pssc" -Name 'EveADUnlock' -Force
```

Kiểm tra danh sách lệnh mà tài khoản được dùng:

```powershell
Get-PSSessionCapability -ConfigurationName 'EveADRead' -Username "$mien\svc-eve-adread"
```

Kết quả chỉ gồm 5 lệnh `Get-AD...` với vài lệnh cơ bản của phiên (`Get-Command`, `Get-Help`, `Exit-PSSession`, `Select-Object`...).

## Bước 4: thu hẹp đường vào

**Cấm đăng nhập tại chỗ, cấm RDP.** Mở **Group Policy Management**, tạo GPO mới, vào **Computer Configuration** > **Policies** > **Windows Settings** > **Security Settings** > **Local Policies** > **User Rights Assignment**. Thêm `EVE-AD-Read`, `EVE-AD-Unlock` vào:

- **Deny log on locally**
- **Deny log on through Remote Desktop Services**

Cảnh báo: hai mục này không cộng dồn giữa các GPO, GPO ưu tiên cao hơn ghi đè toàn bộ danh sách. Chạy `gpresult /h C:\eve-gpo.html` trên DC để xem mục nào đã được đặt sẵn. Có rồi thì thêm nhóm vào GPO đang dùng, không tạo GPO mới. Chọn nhầm nhóm rộng như Domain Users là khoá cả công ty.

**Giới hạn WinRM.** Trên DC mở **Windows Defender Firewall with Advanced Security** > **Inbound Rules** > **Windows Remote Management (HTTP-In)** > **Properties** > tab **Scope** > **Remote IP address** > **These IP addresses**. Thêm IP của EveSystem, IP các máy đang quản trị DC này.

Cảnh báo: Server Manager trên máy khác cũng đi qua WinRM. Thiếu IP của máy quản trị thì máy đó mất kết nối tới DC. Ghi lại giá trị cũ trước khi sửa.

## Bước 5: thử quyền

Làm từ một máy có IP nằm trong danh sách ở Bước 4, không phải từ DC.

| Thử | Lệnh | Kết quả đúng |
| --- | --- | --- |
| Vào điểm kết nối đọc | `Enter-PSSession -ComputerName DC01 -ConfigurationName EveADRead -Credential TENMIEN\svc-eve-adread` | Vào được |
| Đọc một tài khoản | `Get-ADUser -Identity nguyenvana -Properties LockedOut, PasswordLastSet` | Hiện thông tin |
| Đọc trạng thái đồng bộ | `Get-ADReplicationPartnerMetadata -Target DC01` | Hiện thông tin. Báo thiếu quyền thì xem phần dưới |
| Chạy lệnh ngoài danh sách | `Get-Process` | Báo không có lệnh này |
| Vào điểm kết nối mặc định | `Enter-PSSession -ComputerName DC01 -Credential TENMIEN\svc-eve-adread` | Bị từ chối |
| Vào nhầm điểm mở khoá | `Enter-PSSession -ComputerName DC01 -ConfigurationName EveADUnlock -Credential TENMIEN\svc-eve-adread` | Bị từ chối |
| Mở khoá người dùng trong OU | `Unlock-ADAccount -Identity nguyenvana` trong `EveADUnlock` | Mở được |
| Mở khoá tài khoản ngoài OU, tài khoản quản trị thử | `Unlock-ADAccount -Identity admin-thu` trong `EveADUnlock` | Bị từ chối |

Dòng cuối là phép thử quan trọng nhất. Mở khoá được nghĩa là tài khoản ảo vẫn thuộc Domain Admins: gỡ ngay theo phần Quay về như cũ, kiểm tra lại dòng `RunAsVirtualAccountGroups`.

Mỗi phiên được ghi lại trong `C:\ProgramData\EveJEA\Transcripts`.

### Khi đọc trạng thái đồng bộ báo thiếu quyền

Quyền cần thêm là **Monitor Active Directory Replication**, chỉ cho đọc số liệu đồng bộ ([Microsoft](https://learn.microsoft.com/en-ca/windows/win32/adschema/r-ds-replication-monitor-topology)). Không cấp **Replicating Directory Changes All** vì quyền đó lấy được mã băm mật khẩu của cả domain.

1. Mở **Active Directory Users and Computers**, bật **View** > **Advanced Features**.
2. Bấm chuột phải vào tên domain > **Properties** > tab **Security** > **Add**, chọn `EVE-AD-JEA`.
3. Chỉ chọn **Allow** ở dòng **Monitor Active Directory Replication**, bấm **OK**.
4. Muốn xem cả vùng Configuration, Schema thì làm tương tự bằng **ADSI Edit** trên từng vùng.

## Khai báo trong EveSystem

Phần này dành cho v0.1.3, tên trường có thể đổi khi viết code. Vào **Thiết bị** > chọn DC > **Kết nối thiết bị**:

| Trường | Giá trị |
| --- | --- |
| Loại kết nối | Domain Controller, PowerShell JEA |
| Điểm kết nối đọc | `EveADRead` |
| Tài khoản đọc | `svc-eve-adread` |
| Điểm kết nối mở khoá | `EveADUnlock`, để trống nếu không dùng |
| Tài khoản mở khoá | `svc-eve-adunlock`, để trống nếu không dùng |

Không có ô lưu mật khẩu. EveSystem hỏi mật khẩu mỗi lần kiểm tra, xoá khỏi bộ nhớ khi phiên kết thúc, không gửi cho AI.

## Quay về như cũ

Gỡ điểm kết nối trên từng DC, WinRM khởi động lại:

```powershell
Unregister-PSSessionConfiguration -Name 'EveADRead' -Force
Unregister-PSSessionConfiguration -Name 'EveADUnlock' -Force
Remove-Item "$env:ProgramFiles\WindowsPowerShell\Modules\EveJEA" -Recurse
```

Gỡ quyền trên OU:

```bat
dsacls "OU=NguoiDung,DC=tenmien,DC=local" /R "TENMIEN\EVE-AD-JEA-Unlock"
```

Sau đó làm theo thứ tự: gỡ `EVE-AD-JEA` khỏi tab **Security** của domain nếu đã thêm, trả **Scope** của firewall về giá trị cũ, gỡ hai nhóm khỏi GPO, cuối cùng **Disable Account** hai tài khoản `svc-eve`. Giữ thư mục Transcripts theo thời hạn lưu nhật ký của công ty.

Nghi lộ mật khẩu thì **Disable Account** trước, gỡ các phần khác sau.

## Bảo trì

- Đổi mật khẩu hai tài khoản theo chính sách của domain hoặc ngay khi có người biết mật khẩu nghỉ việc.
- Mỗi quý kiểm tra: `EVE-AD-JEA`, `EVE-AD-JEA-Unlock` vẫn trống, hai tài khoản không thuộc thêm nhóm nào.
- Thêm DC mới thì làm lại Bước 3, Bước 4 trên DC đó.
