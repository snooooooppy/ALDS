# Changelog

## [Unreleased]

### Changed

- 临床工作台迁入与 Dev 一致的应用目录和共享组件，保留内网 HTTP 下的主数据行编辑、旧商业化 Streamlit 入口与离线升级路径。

### Added

- 新增临床差异检查与 UAT 到 Dev 的单提交同步工具，提供并行开发和独立发版操作指南。

- 新增 Ubuntu 24.04 amd64 离线安装包，支持办公电脑通过服务器内网 IP 的 8501 端口访问两个工作台，保留四个商业化测试账号。
- 本机商业化测试账号可通过 Compose 只读挂载供 Docker 登录，账号文件不纳入版本控制。
- 本地 `uv run alds` 和 Docker Compose 可同时启动临床与商业化应用，首页「商业化物流智能助手」可直达原登录页。
