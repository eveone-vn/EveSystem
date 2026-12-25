# syntax=docker/dockerfile:1
# librespeed-cli của LibreSpeed (LGPL-3.0), giữ nguyên bản, tải lúc dựng image, chạy như chương trình riêng.
FROM python:3.13.18-slim-trixie@sha256:608ead88b4be5e5f73e861b3fc7cc07076c9565a907051140a252e4d7be36534 AS tai
ADD --checksum=sha256:78c94e6e9cdd69bc4c3fb393ef12a132363a0e9b3f725c5cfd193de5b66e11de https://github.com/librespeed/speedtest-cli/releases/download/v1.0.15/librespeed-cli_1.0.15_linux_amd64.tar.gz /do.tgz
RUN mkdir /do && tar -xzf /do.tgz -C /do --no-same-owner librespeed-cli LICENSE

FROM python:3.13.18-slim-trixie@sha256:608ead88b4be5e5f73e861b3fc7cc07076c9565a907051140a252e4d7be36534
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN apt-get update \
 && apt-get install -y --no-install-recommends ca-certificates nftables \
 && rm -rf /var/lib/apt/lists/* /usr/local/bin/pip* /usr/local/lib/python3.13/site-packages/pip* /usr/local/lib/python3.13/ensurepip \
 && useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin eve
COPY --from=tai /do/librespeed-cli /usr/local/bin/librespeed-cli
COPY --from=tai /do/LICENSE /usr/local/share/doc/librespeed-cli/LICENSE
COPY fence.py internet/box.py /srv/
WORKDIR /srv
USER eve
CMD ["python", "fence.py", "python", "box.py"]
