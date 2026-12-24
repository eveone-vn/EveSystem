FROM openbao/openbao:2.7.4@sha256:6e7c059d654591ae0bc342e9d86d7f8e8c63ecc3353d1b7ea9087da302969908
# Lấy bản vá của Alpine ra sau ngày OpenBao phát hành image.
USER root
RUN apk upgrade --no-cache
USER openbao
COPY bao.hcl /openbao/config/bao.hcl
# Bỏ script khởi động có sẵn: không chạy bằng root, không cần sửa quyền thư mục lúc khởi động.
ENTRYPOINT ["bao"]
CMD ["server", "-config=/openbao/config/bao.hcl"]
