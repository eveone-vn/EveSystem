# Tài khoản Domain Controller cho EveSystem

> **Chưa chạy thử trên Windows Server thật.** Script đã thử cú pháp, thử giới hạn lệnh bằng PowerShell 7 với bộ lệnh Active Directory giả. Phần cần Windows Server (tài khoản ảo, WinRM, quyền trên OU) mới viết theo tài liệu Microsoft. Làm trên DC ảo trước, đủ bảng ở Bước 6 mới làm trên DC thật.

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

- Tài khoản ảo thuộc nhóm `EVE-AD-JEA` có đọc được trạng thái đồng bộ khi chưa cấp thêm quyền không. Chưa đọc được thì EveSystem ghi rõ **Chưa đọc được**, không coi là không có lỗi.
- Các lệnh `Get-AD...` nối vào đúng DC đang chạy phiên bằng quyền của tài khoản ảo. EveSystem luôn gửi kèm tên DC, script chỉ nhận đúng tên đó.
- Domain đã tắt NTLM thì EveSystem không đăng nhập được, vì bản này đăng nhập bằng NTLM bên trong kết nối HTTPS.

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
4. Mở **Properties** của từng tài khoản > tab **Account** > **Account options**, chọn **Account is sensitive and cannot be delegated**. Không thêm vào nhóm **Protected Users** vì nhóm này cấm NTLM.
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

JEA không có giao diện đồ hoạ nên EveSystem có sẵn script. Có nhiều DC thì chạy trên từng DC cần kiểm tra.

1. Trong EveSystem vào **Bảo mật** > **Active Directory** > **Khai báo** ở dòng của DC, bấm **Tải EveJEA.ps1**. Chép sang DC.
2. Mở file bằng Notepad, đọc lại. Script không hỏi mật khẩu, không tạo tài khoản, không đổi quyền trên OU.
3. Mở **Windows PowerShell** (bản 5.1, không phải PowerShell 7) bằng quyền quản trị trên DC, vào thư mục chứa file.

**WinRM khởi động lại khi chạy script.** Chỉ cần kiểm tra AD:

```powershell
Unblock-File .\EveJEA.ps1
powershell -ExecutionPolicy Bypass -File .\EveJEA.ps1
```

Cần thêm mở khoá người dùng thì thay dòng thứ hai bằng:

```powershell
powershell -ExecutionPolicy Bypass -File .\EveJEA.ps1 -MoKhoa
```

Kết quả đúng: hiện `Đã tạo điểm kết nối EveADRead`. Script tự dừng khi máy không phải DC, thiếu nhóm, hoặc nhóm `EVE-AD-JEA` không trống.

| Điểm kết nối | Lệnh được dùng |
| --- | --- |
| `EveADRead` | `Get-ADUser`, `Get-ADGroupMember`, `Get-ADDomainController`, `Get-ADReplicationPartnerMetadata`, `Get-ADReplicationFailure`, `Get-EveSession` |
| `EveADUnlock` | `Get-ADUser`, `Unlock-EveADUser`, `Get-EveSession` |

- `Get-EveSession` trả về nhóm quyền của phiên. EveSystem gọi lệnh này trước tiên, thấy quyền quản trị thì dừng.
- `Unlock-EveADUser` tự kiểm tra rồi mới gọi `Unlock-ADAccount`. Tài khoản thuộc nhóm quản trị, kể cả qua nhóm lồng nhau, bị từ chối ngay trên DC.

## Bước 4: thu hẹp đường vào

**Cấm đăng nhập tại chỗ, cấm RDP.** Mở **Group Policy Management**, tạo GPO mới, vào **Computer Configuration** > **Policies** > **Windows Settings** > **Security Settings** > **Local Policies** > **User Rights Assignment**. Thêm `EVE-AD-Read`, `EVE-AD-Unlock` vào:

- **Deny log on locally**
- **Deny log on through Remote Desktop Services**

Cảnh báo: hai mục này không cộng dồn giữa các GPO, GPO ưu tiên cao hơn ghi đè toàn bộ danh sách. Chạy `gpresult /h C:\eve-gpo.html` trên DC để xem mục nào đã được đặt sẵn. Có rồi thì thêm nhóm vào GPO đang dùng, không tạo GPO mới. Chọn nhầm nhóm rộng như Domain Users là khoá cả công ty.

## Bước 5: mở WinRM có HTTPS

EveSystem chỉ vào qua HTTPS cổng 5986, không dùng cổng 5985. Trong PowerShell quyền quản trị trên DC, kiểm tra đã có listener HTTPS chưa:

```powershell
Get-ChildItem WSMan:\localhost\Listener
```

Chưa có dòng `Transport=HTTPS` thì tạo chứng chỉ, listener. Công ty có AD CS thì dùng chứng chỉ của AD CS thay cho dòng đầu:

```powershell
$cert = New-SelfSignedCertificate -DnsName "$env:COMPUTERNAME.$env:USERDNSDOMAIN" -CertStoreLocation Cert:\LocalMachine\My -NotAfter (Get-Date).AddYears(2)
New-Item -Path WSMan:\localhost\Listener -Transport HTTPS -Address * -CertificateThumbPrint $cert.Thumbprint -Force
```

Mở firewall cho riêng EveSystem. Thay `IP_EVESYSTEM` bằng IP thật rồi mới chạy:

```powershell
New-NetFirewallRule -DisplayName 'EveSystem WinRM HTTPS' -Direction Inbound -Protocol TCP -LocalPort 5986 -RemoteAddress IP_EVESYSTEM -Action Allow
```

Lấy vân tay chứng chỉ để dán vào EveSystem:

```powershell
$dang = Get-ChildItem WSMan:\localhost\Listener | Where-Object Keys -contains 'Transport=HTTPS'
$ma = (Get-ChildItem "WSMan:\localhost\Listener\$($dang.Name)" | Where-Object Name -eq 'CertificateThumbprint').Value
$cert = Get-Item "Cert:\LocalMachine\My\$ma"
[BitConverter]::ToString([Security.Cryptography.SHA256]::Create().ComputeHash($cert.RawData))
```

Chứng chỉ hết hạn, đổi chứng chỉ thì vân tay đổi theo, phải khai báo lại trong EveSystem.

## Bước 6: thử quyền

EveSystem tự thử phần lớn bảng này khi anh bấm **Thử kết nối rồi lưu**. Làm tay ít nhất hai dòng cuối, từ một máy quản trị trong domain, không phải từ DC.

| Thử | Lệnh | Kết quả đúng |
| --- | --- | --- |
| Vào điểm kết nối đọc | `Enter-PSSession -ComputerName DC01 -ConfigurationName EveADRead -Credential TENMIEN\svc-eve-adread` | Vào được |
| Đọc một tài khoản | `Get-ADUser -Identity nguyenvana -Properties LockedOut, PasswordLastSet` | Hiện thông tin |
| Đọc trạng thái đồng bộ | `Get-ADReplicationPartnerMetadata -Target DC01` | Hiện thông tin. Báo thiếu quyền thì xem phần dưới |
| Chạy lệnh ngoài danh sách | `Get-Process` | Báo không có lệnh này |
| Vào điểm kết nối mặc định | `Enter-PSSession -ComputerName DC01 -Credential TENMIEN\svc-eve-adread` | Bị từ chối |
| Vào nhầm điểm mở khoá | `Enter-PSSession -ComputerName DC01 -ConfigurationName EveADUnlock -Credential TENMIEN\svc-eve-adread` | Bị từ chối |
| Mở khoá người dùng trong OU | `Unlock-EveADUser -Identity nguyenvana` trong `EveADUnlock` | Mở được |
| Mở khoá tài khoản ngoài OU, tài khoản quản trị thử | `Unlock-EveADUser -Identity admin-thu` trong `EveADUnlock` | Bị từ chối |

Dòng cuối là phép thử quan trọng nhất. Mở khoá được tài khoản ngoài OU nghĩa là tài khoản ảo có quyền rộng hơn dự định: gỡ ngay theo phần Quay về như cũ, chạy `Get-EveSession` để xem phiên thuộc nhóm nào.

Mỗi phiên được ghi lại trong `C:\ProgramData\EveJEA\Transcripts`.

### Khi đọc trạng thái đồng bộ báo thiếu quyền

Quyền cần thêm là **Monitor Active Directory Replication**, chỉ cho đọc số liệu đồng bộ ([Microsoft](https://learn.microsoft.com/en-ca/windows/win32/adschema/r-ds-replication-monitor-topology)). Không cấp **Replicating Directory Changes All** vì quyền đó lấy được mã băm mật khẩu của cả domain.

1. Mở **Active Directory Users and Computers**, bật **View** > **Advanced Features**.
2. Bấm chuột phải vào tên domain > **Properties** > tab **Security** > **Add**, chọn `EVE-AD-JEA`.
3. Chỉ chọn **Allow** ở dòng **Monitor Active Directory Replication**, bấm **OK**.
4. Muốn xem cả vùng Configuration, Schema thì làm tương tự bằng **ADSI Edit** trên từng vùng.

## Khai báo trong EveSystem

Chỉ Super Admin làm được. Vào **Bảo mật** > **Active Directory** > **Khai báo** ở dòng của DC. DC chưa có trong danh sách thì thêm vào **Thiết bị**, loại **Máy chủ** hoặc **Máy ảo**, ghi IP quản trị.

| Trường | Giá trị |
| --- | --- |
| Cổng WinRM có HTTPS | 5986 |
| Vân tay chứng chỉ của DC | Dán kết quả ở Bước 5 |
| Điểm kết nối JEA để kiểm tra | `EveADRead` |
| Tài khoản kiểm tra | `TENMIEN\svc-eve-adread` |
| Điểm kết nối JEA để mở khoá | `EveADUnlock` |
| Tài khoản mở khoá | `TENMIEN\svc-eve-adunlock`, để trống nếu không dùng |
| Hai ô mật khẩu | Dùng để thử ngay, không lưu |

Bấm **Thử kết nối rồi lưu**. Không đạt thì không lưu, trang ghi lý do. Những trường hợp luôn bị từ chối:

- Tài khoản hoặc phiên thuộc nhóm quản trị.
- Điểm kết nối cho chạy lệnh ngoài danh sách, hoặc tài khoản vào được cả PowerShell thường.
- Điểm kết nối mở khoá nhận cả tài khoản `krbtgt`. EveSystem cố ý thử tên này vì tài khoản đó luôn bị khoá sẵn, thử không ảnh hưởng gì.
- Vân tay chứng chỉ khác với vân tay đã dán.

EveSystem hỏi mật khẩu mỗi lần kiểm tra, mỗi lần mở khoá. Mật khẩu nằm trong ngăn tạm của kho OpenBao tối đa 5 phút, lấy ra một lần là mất. Không ghi vào cơ sở dữ liệu, nhật ký, bản backup, không gửi cho AI.

## Quay về như cũ

Trong EveSystem, mở trang của DC, bấm **Gỡ khai báo**. Sau đó gỡ điểm kết nối trên từng DC, WinRM khởi động lại:

```powershell
powershell -ExecutionPolicy Bypass -File .\EveJEA.ps1 -Go
```

Đóng cổng 5986 nếu không dùng cho việc khác:

```powershell
Remove-NetFirewallRule -DisplayName 'EveSystem WinRM HTTPS'
```

Gỡ quyền trên OU:

```bat
dsacls "OU=NguoiDung,DC=tenmien,DC=local" /R "TENMIEN\EVE-AD-JEA-Unlock"
```

Sau đó làm theo thứ tự: gỡ `EVE-AD-JEA` khỏi tab **Security** của domain nếu đã thêm, gỡ hai nhóm khỏi GPO, cuối cùng **Disable Account** hai tài khoản `svc-eve`. Giữ thư mục Transcripts theo thời hạn lưu nhật ký của công ty.

Nghi lộ mật khẩu thì **Disable Account** trước, gỡ các phần khác sau.

## Bảo trì

- Đổi mật khẩu hai tài khoản theo chính sách của domain hoặc ngay khi có người biết mật khẩu nghỉ việc.
- Mỗi quý kiểm tra: `EVE-AD-JEA`, `EVE-AD-JEA-Unlock` vẫn trống, hai tài khoản không thuộc thêm nhóm nào.
- Thêm DC mới thì làm lại Bước 3, Bước 5 trên DC đó.
- Có bản EveSystem mới thì xem CHANGELOG có nhắc `EveJEA.ps1` không. Có thì tải lại, chạy lại trên từng DC.
