# syntax=docker/dockerfile:1
# Chương trình Claude Code do Anthropic phát hành, giữ nguyên bản, tải lúc dựng image. Chỉ chạy khi anh bật.
FROM python:3.13.18-slim-trixie@sha256:608ead88b4be5e5f73e861b3fc7cc07076c9565a907051140a252e4d7be36534 AS tai
ADD --checksum=sha256:2da49c7c61ec87f27789f9f2e0cbd40b39a1dffa156f10df74c3e674cd83368a https://registry.npmjs.org/@anthropic-ai/claude-code-linux-x64/-/claude-code-linux-x64-2.1.358.tgz /claude.tgz
RUN tar -xzf /claude.tgz -C /usr/local/bin --strip-components=1 --no-same-owner package/claude

FROM python:3.13.18-slim-trixie@sha256:608ead88b4be5e5f73e861b3fc7cc07076c9565a907051140a252e4d7be36534
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN apt-get update \
 && apt-get install -y --no-install-recommends nftables \
 && rm -rf /var/lib/apt/lists/* /usr/local/bin/pip* /usr/local/lib/python3.13/site-packages/pip* /usr/local/lib/python3.13/ensurepip \
 && useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin eve
COPY --from=tai /usr/local/bin/claude /usr/local/bin/claude
COPY fence.py gateway/claude_box.py /srv/
WORKDIR /srv
USER eve
CMD ["python", "fence.py", "python", "claude_box.py"]
