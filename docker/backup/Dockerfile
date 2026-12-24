# syntax=docker/dockerfile:1
FROM restic/restic:0.20.0@sha256:93999df80d4ac6cb148e82d2ef1fe6a81996f17ff535e772723538211b31555a AS restic

# Dùng đúng bản PostgreSQL đang chạy để pg_dump luôn khớp phiên bản.
FROM postgres:18.7-trixie@sha256:5bf055c7e002b432aea71501b03b09c53097f68e4456a87529efb48637fae579
COPY --from=restic /usr/bin/restic /usr/local/bin/restic
COPY --chmod=755 backup.sh /usr/local/bin/eve-backup
# gosu là chương trình có sẵn của PostgreSQL, ở đây không dùng.
# curl để lấy bản chụp kho mật khẩu.
RUN apt-get update && apt-get install -y --no-install-recommends curl && rm -rf /var/lib/apt/lists/*
RUN rm /usr/local/bin/gosu && install -d -m 1777 /trang-thai
ENTRYPOINT ["/usr/local/bin/eve-backup"]
CMD ["lich"]
