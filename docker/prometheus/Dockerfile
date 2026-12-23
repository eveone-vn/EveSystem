# Bản LTS, được vá lỗi tới 31/07/2027.
FROM prom/prometheus:v3.13.7@sha256:51c6c8c4b7866c76507995b1a16559e32ea8e96a75f77aba60d681ff40a973b9
COPY prometheus.yml /etc/prometheus/prometheus.yml
USER root
# Thư mục dùng chung với canh-bao: tạo sẵn đúng chủ để container nào chạy trước cũng ghi được.
RUN install -d -o 10001 -g 10001 /muc-tieu
USER nobody
