FROM postgres:18.7-trixie@sha256:5bf055c7e002b432aea71501b03b09c53097f68e4456a87529efb48637fae579
# gosu chỉ cần khi container chạy bằng root rồi hạ quyền. EveSystem chạy thẳng bằng tài khoản thường.
RUN rm /usr/local/bin/gosu
COPY --chmod=755 10-tai-khoan.sh /docker-entrypoint-initdb.d/
