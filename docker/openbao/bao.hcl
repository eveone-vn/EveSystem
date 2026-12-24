# Kho mật khẩu thiết bị. Chỉ container trong mạng "kho" gọi được, không mở cổng ra ngoài VM.
ui           = false
api_addr     = "http://openbao:8200"
cluster_addr = "http://127.0.0.1:8201"

storage "raft" {
  path    = "/openbao/file"
  node_id = "eve"
}

listener "tcp" {
  address         = "0.0.0.0:8200"
  cluster_address = "127.0.0.1:8201"
  tls_disable     = true
  # Nạp lại bản chụp kho khi khôi phục.
  max_request_size = 268435456
}

# Khoá mở kho nằm trong .env, nhờ vậy kho tự mở sau khi khởi động lại. Khoá không có trong backup.
seal "static" {
  current_key_id = "1"
  current_key    = "env://BAO_SEAL_KEY"
}

# Mỗi lần đọc, ghi đều có nhật ký. Giá trị bí mật chỉ hiện dạng băm.
audit "file" "nhat-ky" {
  options {
    file_path = "stdout"
  }
}

# Chỉ chạy một lần khi kho còn trống. Token gốc bị huỷ ngay sau đó.
# Tạo đúng một tài khoản cấu hình, đủ quyền để app/vault/setup.py ghi lại quyền của chính nó. Quyền của các phần khác do app/vault/setup.py đặt lại mỗi lần khởi động.
initialize "tai_khoan_cau_hinh" {
  request "bat_approle" {
    operation = "update"
    path      = "sys/auth/approle"
    data      = { type = "approle" }
  }
  request "quyen" {
    operation = "update"
    path      = "sys/policies/acl/cau-hinh"
    data = {
      policy = <<-HCL
        path "sys/mounts" { capabilities = ["read"] }
        path "sys/mounts/eve" { capabilities = ["create", "update"] }
        path "eve/config" { capabilities = ["create", "update"] }
        path "eve/data/he-thong/khoa-file" { capabilities = ["create", "update"] }
        path "sys/policies/acl/*" { capabilities = ["create", "read", "update", "delete", "list"] }
        path "auth/approle/role/*" { capabilities = ["create", "read", "update", "delete", "list"] }
        path "sys/storage/raft/snapshot-force" { capabilities = ["create", "update", "sudo"] }
      HCL
    }
  }
  request "tai_khoan" {
    operation = "update"
    path      = "auth/approle/role/cau-hinh"
    data = {
      role_id        = "cau-hinh"
      token_policies = ["cau-hinh"]
      token_ttl      = "5m"
      token_max_ttl  = "5m"
    }
  }
  request "mat_khau" {
    operation = "update"
    path      = "auth/approle/role/cau-hinh/custom-secret-id"
    data = {
      secret_id = {
        eval_type   = "string"
        eval_source = "env"
        env_var     = "BAO_SETUP_SECRET"
      }
    }
  }
}
