# Image gốc không có shell, thêm busybox để Docker hỏi được container còn sống hay không.
FROM busybox:1.38.0-musl@sha256:d08c8fa1bd2ff48a2e28bab531d5076edf66eed42730a526557206210ebe529c AS busybox
RUN mkdir -p /nhat-ky && chown 10001:10001 /nhat-ky

FROM victoriametrics/victoria-logs:v1.56.0@sha256:66f069eca6c23ac2480e4344df62e70875834d90659d54897ab8ab46380ab673
COPY --from=busybox /bin/busybox /bin/wget
COPY --from=busybox --chown=10001:10001 /nhat-ky /nhat-ky
USER 10001:10001
