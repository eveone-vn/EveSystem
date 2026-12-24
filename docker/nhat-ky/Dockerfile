FROM victoriametrics/victoria-logs:v1.56.0@sha256:66f069eca6c23ac2480e4344df62e70875834d90659d54897ab8ab46380ab673 AS goc

FROM busybox:1.38.0-musl@sha256:d08c8fa1bd2ff48a2e28bab531d5076edf66eed42730a526557206210ebe529c AS busybox

# Image gốc không có gì ngoài chương trình. Cần nftables để tự chặn đường ra, wget để Docker hỏi còn sống không.
FROM debian:trixie-slim@sha256:faa19aad47c2bab02ff384beff2e98af8a452d6a089015a639b502e123d48979
RUN apt-get update \
 && apt-get install -y --no-install-recommends nftables \
 && rm -rf /var/lib/apt/lists/* \
 && install -d -o 10001 -g 10001 /nhat-ky
COPY --from=goc /victoria-logs-prod /usr/local/bin/
COPY --from=busybox /bin/busybox /usr/local/bin/wget
COPY chi-nhan-vao.nft khoi-dong.sh /etc/nhat-ky/
ENTRYPOINT ["sh", "/etc/nhat-ky/khoi-dong.sh"]
