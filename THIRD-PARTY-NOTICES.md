# Thành phần của bên thứ ba

EveSystem dùng các thành phần dưới đây. Mỗi thành phần thuộc quyền của tác giả tương ứng, theo giấy phép riêng. [LICENSE](LICENSE) của EveSystem không áp dụng cho các thành phần này.

Danh sách lập cho v0.1.7. Thêm, bớt hoặc đổi phiên bản thì cập nhật file này.

## Đặt sẵn trong mã nguồn

| Thành phần | Phiên bản | Giấy phép | Nội dung giấy phép |
| --- | --- | --- | --- |
| HTMX | 2.0.11 | 0BSD | `app/static/js/htmx-LICENSE.txt` |
| Chart.js | 4.6.3 | MIT | `app/static/js/chart-LICENSE.txt` |
| GridStack | 14.1.1 | MIT | `app/static/js/gridstack-LICENSE.txt` |
| Cytoscape.js | 3.35.1 | MIT | `app/static/js/cytoscape-LICENSE.txt` |
| xterm.js, addon-fit | 6.0.0, 0.11.0 | MIT | `app/static/js/xterm-LICENSE.txt` |
| IronRDP (iron-remote-desktop, iron-remote-desktop-rdp) | 0.12.1, 0.9.0 | MIT hoặc Apache-2.0 | `app/static/js/iron-remote-desktop-LICENSE.txt` |
| EveBrain, một phần code gọi hãng AI trong `app/gateway`, trang Kết nối Model AI trong `app/assistant` | | MIT | `app/gateway/evebrain-LICENSE.txt` |
| noVNC, kèm pako | 1.7.0 | MPL-2.0, vài file BSD, pako theo MIT | `app/static/js/novnc-1.7.0/LICENSE.txt`, `app/static/js/novnc-1.7.0/vendor/pako/LICENSE` |
| Inter | 5.3.2 (Fontsource) | SIL OFL 1.1 | `app/static/fonts/inter-LICENSE.txt` |
| JetBrains Mono | 5.3.1 (Fontsource) | SIL OFL 1.1 | `app/static/fonts/jetbrains-mono-LICENSE.txt` |
| Be Vietnam Pro, dùng trong PDF | | SIL OFL 1.1 | `app/core/fonts/LICENSE.txt` |
| Lucide, nét của phần lớn icon trong `app/core/icons.py` | 1.96.0 | ISC, một phần theo MIT | `app/core/icons-LICENSE.txt` |
| Simple Icons, hình logo hãng AI trong `app/assistant/logos.py`. Logo vẫn là nhãn hiệu của từng hãng | 16.39.0, riêng OpenAI lấy ở 15.22.0 | CC0-1.0 | [simple-icons/LICENSE.md](https://github.com/simple-icons/simple-icons/blob/16.39.0/LICENSE.md) |

## Thư viện Python

Tải từ PyPI khi dựng image. Giấy phép ghi theo thông tin trên PyPI của đúng phiên bản.

| Thư viện | Phiên bản | Giấy phép |
| --- | --- | --- |
| argon2-cffi | 25.1.0 | MIT |
| argon2-cffi-bindings | 26.2.0 | MIT |
| asgiref | 3.14.0 | BSD-3-Clause |
| backports-zstd | 1.9.0 | PSF-2.0 |
| bcrypt | 5.1.0 | Apache-2.0 |
| brotli | 1.2.1 | MIT |
| cbor2 | 6.3.0 | MIT |
| certifi | 2026.11.20 | MPL-2.0 |
| cffi | 2.1.1 | MIT-0 |
| charset-normalizer | 3.5.3 | MIT |
| cryptography | 51.0.1 | Apache-2.0 OR BSD-3-Clause |
| cssselect2 | 0.10.1 | BSD |
| django | 5.2.20 | BSD-3-Clause |
| django-axes | 9.1.1 | MIT |
| django-otp | 1.8.1 | Unlicense |
| fonttools | 4.69.1 | MIT |
| gunicorn | 27.0.1 | MIT |
| idna | 3.22 | BSD-3-Clause |
| inflate64 | 1.0.4 | LGPL-2.1-or-later |
| invoke | 3.0.3 | BSD-2-Clause |
| lxml | 6.2.1 | BSD-3-Clause |
| markdown-it-py | 4.4.0 | MIT |
| mdurl | 0.1.2 | MIT |
| multivolumefile | 0.2.3 | LGPL-2.1-or-later |
| netmiko | 4.8.0 | MIT |
| nh3 | 0.3.8 | MIT |
| ntc-templates | 9.4.1 | Apache-2.0 |
| paramiko | 5.1.0 | LGPL-2.1 |
| pillow | 13.0.0 | MIT-CMU |
| psutil | 7.2.2 | BSD-3-Clause |
| psycopg | 3.3.11 | LGPL-3.0-only |
| psycopg-binary | 3.3.11 | LGPL-3.0-only |
| py7zr | 1.1.4 | LGPL-2.1-or-later |
| pyasn1 | 0.6.5 | BSD-2-Clause |
| pyasn1-modules | 0.4.2 | BSD |
| pybcj | 1.0.8 | LGPL-2.1-or-later |
| pycparser | 3.12 | BSD-3-Clause |
| pycryptodomex | 3.24.2 | BSD, Public Domain |
| pydyf | 0.13.0 | BSD |
| pygments | 2.21.1 | BSD-2-Clause |
| pynacl | 1.6.2 | Apache-2.0 |
| pyopenssl | 26.5.1 | Apache-2.0 |
| pypdf | 7.4.2 | BSD-3-Clause |
| pyphen | 0.19.0 | GPL-2.0-or-later OR LGPL-2.1-or-later OR MPL-1.1 |
| pyppmd | 1.3.3 | LGPL-2.1-or-later |
| pypsrp | 0.10.0 | MIT |
| pyserial | 3.5 | BSD |
| pyspnego | 0.13.0 | MIT |
| python-calamine | 0.11.0 | MIT |
| pyvmomi | 9.1.2.0 | Apache-2.0 |
| pyyaml | 6.0.5 | MIT |
| requests | 2.34.2 | Apache-2.0 |
| rich | 15.0.0 | MIT |
| scp | 0.16.2 | LGPL-2.1-or-later |
| segno | 1.6.6 | BSD |
| sqlparse | 0.6.1 | BSD |
| textfsm | 2.1.2 | Apache-2.0 |
| texttable | 1.7.6 | MIT |
| tinycss2 | 1.5.1 | BSD |
| tinyhtml5 | 2.1.0 | MIT |
| urllib3 | 2.8.1 | MIT |
| weasyprint | 70.0 | BSD |
| webauthn | 3.1.0 | BSD-3-Clause |
| webencodings | 0.6.1 | BSD |
| xlsxwriter | 3.3.7 | BSD-2-Clause |
| zopfli | 0.4.3 | Apache-2.0 |

Thư viện chỉ dùng để kiểm tra code nằm trong `app/requirements-dev.txt`, không có trong bản chạy thật.

## Image, chương trình chạy riêng

Tải từ nơi phát hành chính thức khi dựng hệ thống. EveSystem không phát hành lại các image này.

| Thành phần | Phiên bản | Giấy phép |
| --- | --- | --- |
| Python (image Debian) | 3.13.18 | PSF-2.0 |
| PostgreSQL (image Debian) | 18.7 | PostgreSQL License |
| Caddy | 2.11.9 | Apache-2.0 |
| Prometheus | 3.13.7 | Apache-2.0 |
| snmp_exporter | 0.31.0 | Apache-2.0 |
| blackbox_exporter | 0.30.0 | Apache-2.0 |
| OpenBao | 2.7.4 | MPL-2.0 |
| restic | 0.20.0 | BSD-2-Clause |
| rclone, dùng trong `chep-nas`, `chep-drive` | 1.76.1 | MIT |
| VictoriaLogs | 1.56.0 | Apache-2.0 |
| BusyBox, chỉ dùng làm `wget` trong image `nhat-ky` | 1.38.0 | GPL-2.0-only |
| nftables (gói của Debian), trong image `app`, `nhat-ky`, `bo-quet`, `trinh-duyet`, `do-toc-do`, `claude-code` | 1.1.3 | GPL-2.0-only |
| librespeed-cli của LibreSpeed, chỉ trong image `do-toc-do`, dùng nguyên bản | 1.0.15 | LGPL-3.0 |
| Nmap (gói của Debian), chỉ trong image `bo-quet` | 7.95 | Nmap Public Source License |
| Chromium (gói của Debian), chỉ trong image `trinh-duyet` | 156 trở lên | BSD-3-Clause, nhiều thành phần kèm theo |
| Claude Code của Anthropic, chỉ trong image `claude-code`, chỉ tải khi anh bật | 2.1.358 | Bản quyền của Anthropic, theo [điều khoản của Anthropic](https://code.claude.com/docs/en/legal-and-compliance). Không phải mã nguồn mở |
| TigerVNC (gói của Debian), chỉ trong image `trinh-duyet` | 1.15.0 | GPL-2.0-or-later |
| Openbox (gói của Debian), chỉ trong image `trinh-duyet` | 3.6.1 | GPL-2.0-or-later |
| Font DejaVu, Liberation, Droid Sans Fallback (gói của Debian) | theo Debian 13 | Bitstream Vera, SIL OFL 1.1, Apache-2.0 |
| socat (gói của Debian), chỉ trên VM Greenbone | theo Debian 13 | GPL-2.0 |

Gói hệ điều hành trong image (Debian, Alpine) theo giấy phép riêng của từng gói, ví dụ Pango theo LGPL.

## Bộ quét

Thư mục `bo-quet` là phần riêng của EveSystem, theo [Nmap Public Source License 0.95](bo-quet/LICENSE), không theo giấy phép ở thư mục gốc. EveSystem chỉ gọi nó qua mạng, hai bên không dùng chung code.

## Greenbone

Quét sâu dùng Greenbone Community Edition, cài trên VM riêng bằng file Compose, image do Greenbone phát hành. EveSystem không kèm phần mềm này, chỉ gọi qua mạng.
