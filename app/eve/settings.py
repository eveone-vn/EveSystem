"""Cấu hình EveSystem. Mọi giá trị bí mật lấy từ biến môi trường, không ghi ở đây."""

import os
import secrets
from datetime import timedelta
from pathlib import Path

from .env import flag, required

BASE_DIR = Path(__file__).resolve().parent.parent

# "web", "cong": trả lời trình duyệt. "nen": container chạy nền. Trống: khoi-tao, lúc kiểm thử.
# "cong" chỉ phục vụ /cong/, "web" phục vụ mọi trang còn lại.
EVE_ROLE = os.environ.get("EVE_ROLE", "")
BACKGROUND = "nen"
# Khoá này ký phiên đăng nhập, mở được khoá MFA. Container nền không dùng tới nên không được giao,
# chỉ nhận khoá của đúng loại dữ liệu nó phải mở, xem accounts/seal.py.
SECRET_KEY = secrets.token_hex(32) if EVE_ROLE == BACKGROUND else required("DJANGO_SECRET_KEY")
SEAL_KEYS = {
    use: os.environ[name]
    for name, use in {
        "KHOA_KENH_GUI": "eve.channel-key",
        "KHOA_SNMP": "eve.snmp-key",
        "KHOA_AGENT": "eve.agent-key",
        "KHOA_GREENBONE": "eve.greenbone-key",
    }.items()
    if os.environ.get(name)
}
# Khoá mở ổ riêng của cổng AI, chỉ tro-ly nhận sẵn. Trống thì sinh từ DJANGO_SECRET_KEY.
AI_KEY = os.environ.get("KHOA_CONG_AI", "")
DEBUG = flag("DJANGO_DEBUG")

EVE_HOST = required("EVE_HOST")
ALLOWED_HOSTS = [EVE_HOST]
CSRF_TRUSTED_ORIGINS = [f"https://{EVE_HOST}"]

INSTALLED_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.postgres",
    "django_otp",
    "django_otp.plugins.otp_totp",
    "django_otp.plugins.otp_static",
    "axes",
    "audit",
    "accounts",
    "core",
    "inventory",
    "ipam",
    "diagram",
    "stock",
    "work",
    "plans",
    "expiry",
    "reports",
    "monitor",
    "logs",
    "brain",
    "alerts",
    "delivery",
    "backups",
    "playbooks",
    "directory",
    "runs",
    "security",
    "scans",
    "assistant",
    "chat",
    "vault",
    "connect",
    "changes",
    "configs",
    "rescue",
    "rollback",
    "journal",
    "hardening",
    "shifts",
    "wall",
    "internet",
    "robot",
    "assess",
    "access",
]

MIDDLEWARE = [
    "core.middleware.RoleMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "core.middleware.BrowserPolicyMiddleware",
    "core.middleware.EveSessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django_otp.middleware.OTPMiddleware",
    "accounts.middleware.RequireMfaMiddleware",
    "django.contrib.auth.middleware.LoginRequiredMiddleware",
    # Sau khi biết là ai, trước mọi thứ đọc dữ liệu.
    "access.middleware.AccessMiddleware",
    "audit.middleware.AuditContextMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "core.look.LookMiddleware",
]

ROOT_URLCONF = "eve.urls"
# Bài thử của container nền chạy bằng đúng tài khoản cơ sở dữ liệu của container đó.
TEST_RUNNER = "core.tests.containers.Runner"
WSGI_APPLICATION = "eve.wsgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "access.context.can",
                "core.look.look",
            ],
        },
    },
]

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "HOST": os.environ.get("DB_HOST", "postgres"),
        "PORT": os.environ.get("DB_PORT", "5432"),
        "NAME": os.environ.get("DB_NAME", "evesystem"),
        "USER": required("DB_USER"),
        "PASSWORD": required("DB_PASSWORD"),
        "CONN_MAX_AGE": 60,
        "CONN_HEALTH_CHECKS": True,
        "OPTIONS": {"connect_timeout": 5},
    }
}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

AUTH_USER_MODEL = "accounts.User"
LOGIN_URL = "dang-nhap"
LOGIN_REDIRECT_URL = "home"
AUTHENTICATION_BACKENDS = [
    "axes.backends.AxesStandaloneBackend",
    "django.contrib.auth.backends.ModelBackend",
]
PASSWORD_HASHERS = ["django.contrib.auth.hashers.Argon2PasswordHasher"]
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "accounts.validators.NotSimilar"},
    {"NAME": "accounts.validators.MinLength", "OPTIONS": {"min_length": 12}},
    {"NAME": "accounts.validators.NotCommon"},
    {"NAME": "accounts.validators.NotNumeric"},
]

# Sai mật khẩu hoặc mã MFA 5 lần thì khoá 15 phút, tính theo cặp tài khoản, địa chỉ IP.
# Nhờ vậy một máy khác trong mạng không khoá được tài khoản của người dùng thật.
AXES_FAILURE_LIMIT = 5
AXES_COOLOFF_TIME = timedelta(minutes=15)
AXES_RESET_COOL_OFF_ON_FAILURE_DURING_LOCKOUT = False
AXES_LOCKOUT_PARAMETERS = [["username", "ip_address"]]
AXES_RESET_ON_SUCCESS = True
AXES_CLIENT_IP_CALLABLE = "core.net.client_ip"
AXES_SENSITIVE_PARAMETERS = ["username", "password", "code"]
AXES_DISABLE_ACCESS_LOG = True
AXES_ENABLE_ADMIN = False
AXES_VERBOSE = False
OTP_TOTP_ISSUER = "EveSystem"

LANGUAGE_CODE = "vi"
TIME_ZONE = "Asia/Ho_Chi_Minh"
USE_I18N = True
USE_TZ = True

STATIC_URL = "/static/"
STATIC_ROOT = Path(os.environ.get("STATIC_ROOT", BASE_DIR / "staticfiles"))
STATICFILES_DIRS = [BASE_DIR / "static"]
MEDIA_ROOT = Path(os.environ.get("MEDIA_ROOT", BASE_DIR / "media"))
# Bản ghi phiên kết nối, đã mã hoá. Chỉ container cong ghi, đọc.
RECORDING_ROOT = Path(os.environ.get("RECORDING_ROOT", BASE_DIR / "phien"))
CONFIG_ROOT = Path(os.environ.get("CONFIG_ROOT", BASE_DIR / "cau-hinh"))
# Hai ổ dùng chung với container backup: một để đọc trạng thái, một để gửi yêu cầu.
RESCUE_ROOT = Path(os.environ.get("RESCUE_ROOT", BASE_DIR / "cuu-ho"))
# File .backup của một lần khôi phục, mã hoá bằng khoá chỉ dùng một lần.
RESTORE_ROOT = Path(os.environ.get("RESTORE_ROOT", BASE_DIR / "khoi-phuc"))
# Kho restic, chỉ gắn vào hai container chép ra ngoài.
REPO_ROOT = Path(os.environ.get("REPO_ROOT", "/kho"))
BACKUP_STATE_DIR = Path(os.environ.get("BACKUP_STATE_DIR", "/trang-thai"))
BACKUP_REQUEST_DIR = Path(os.environ.get("BACKUP_REQUEST_DIR", "/srv/yeu-cau"))
# Nơi ghi danh sách thiết bị, mật khẩu SNMP, địa chỉ hỏi số liệu trong mạng nội bộ của Docker.
TARGET_DIR = Path(os.environ.get("TARGET_DIR", "/srv/muc-tieu"))
SNMP_SECRET_DIR = Path(os.environ.get("SNMP_SECRET_DIR", "/srv/mat-khau-snmp"))
AGENT_CERT_DIR = Path(os.environ.get("AGENT_CERT_DIR", "/srv/chung-chi"))
SNMP_EXPORTER_URL = "http://snmp_exporter:9116"
BLACKBOX_URL = "http://blackbox_exporter:9115"
# Kho mật khẩu thiết bị. Mỗi container có tài khoản riêng, container không cần thì để trống.
VAULT_URL = os.environ.get("VAULT_URL", "http://openbao:8200")
VAULT_ROLE = os.environ.get("VAULT_ROLE", "")
VAULT_SECRET = os.environ.get("VAULT_SECRET", "")
# Khoá mã hoá nội dung trò chuyện, chỉ web, tro-ly, khoi-tao có.
CHAT_SECRET = os.environ.get("CHAT_SECRET", "")
PROMETHEUS_URL = os.environ.get("PROMETHEUS_URL", "http://prometheus:9090")
# Chỉ container gui-tin ra được Internet để gọi các địa chỉ này. Biến môi trường dành cho chạy thử.
# Cổng AI nằm trong mạng Docker nội bộ, chỉ nó gọi ra hãng AI.
AI_GATEWAY_URL = os.environ.get("AI_GATEWAY_URL", "http://cong-ai:8090")
LOGS_URL = os.environ.get("LOGS_URL", "http://nhat-ky:9428")
# Container đo tốc độ Internet, chỉ canh-bao gọi được.
SPEED_URL = os.environ.get("SPEED_URL", "http://do-toc-do:8094")
SCANNER_URL = os.environ.get("SCANNER_URL", "http://bo-quet:8091")
ZALO_URL = os.environ.get("ZALO_URL", "https://bot-api.zaloplatforms.com")
TELEGRAM_URL = os.environ.get("TELEGRAM_URL", "https://api.telegram.org")
MAIL_URL = os.environ.get("MAIL_URL", "smtps://smtp.gmail.com:465")
PING_URL = os.environ.get("PING_URL", "https://hc-ping.com")
PING_API_URL = os.environ.get("PING_API_URL", "https://healthchecks.io/api/v3")
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.ManifestStaticFilesStorage"},
}

# Chỉ Caddy kết nối được tới ứng dụng. Caddy luôn ghi đè tiêu đề này nên tin được.
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_SSL_REDIRECT = True
SECURE_HSTS_SECONDS = 30 * 24 * 3600
SECURE_REFERRER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"
SESSION_COOKIE_NAME = "__Host-eve_session"
SESSION_COOKIE_SECURE = True
SESSION_COOKIE_HTTPONLY = True
# Tự đăng xuất sau 30 phút không thao tác.
SESSION_COOKIE_AGE = 30 * 60
SESSION_SAVE_EVERY_REQUEST = True
# Dù thao tác liên tục, sau 12 giờ vẫn phải đăng nhập lại.
SESSION_LIFETIME = timedelta(hours=12)
CSRF_COOKIE_NAME = "__Host-eve_csrf"
CSRF_COOKIE_SECURE = True
CSRF_COOKIE_HTTPONLY = True

# W005, W021: chỉ dùng một miền nội bộ, không bắt mọi miền con phải dùng HTTPS.
# axes.W002: màn hình đăng nhập tự kiểm tra lúc bị khoá, không cần middleware của axes.
SILENCED_SYSTEM_CHECKS = ["security.W005", "security.W021", "axes.W002"]

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {"plain": {"format": "%(asctime)s %(levelname)s %(name)s: %(message)s"}},
    "handlers": {"console": {"class": "logging.StreamHandler", "formatter": "plain"}},
    "root": {"handlers": ["console"], "level": "INFO"},
    # Hai thư viện tạo PDF ghi từng bước nhỏ, chỉ giữ lại cảnh báo.
    "loggers": {
        "fontTools": {"level": "WARNING"},
        "weasyprint.progress": {"level": "WARNING"},
    },
}
