# Bản LTS, được vá lỗi tới 31/07/2027.
FROM prom/prometheus:v3.13.7@sha256:51c6c8c4b7866c76507995b1a16559e32ea8e96a75f77aba60d681ff40a973b9
COPY prometheus.yml rules.yml /etc/prometheus/
USER root
# Cùng tài khoản với canh-bao để đọc được danh sách thiết bị, chứng chỉ mà không mở quyền cho người khác.
RUN install -d -o 10001 -g 10001 /muc-tieu && chown -R 10001:10001 /prometheus
USER 10001:10001
