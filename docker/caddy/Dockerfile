FROM caddy:2.11.9@sha256:ba5419d52b77fc3e52d78418342ed27f009d9d36dbae790d12a5dfbbde1b4ab7
# Lấy bản vá của Alpine ra sau ngày Caddy phát hành image.
RUN apk upgrade --no-cache
COPY Caddyfile /etc/caddy/Caddyfile
