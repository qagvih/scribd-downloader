<div align="center">

<img src="assets/icon.png" alt="Scribd Downloader Logo" width="120" height="120"/>

# 📚 Scribd Downloader

### Công cụ tải tài liệu Scribd mạnh mẽ, thông minh và hoàn toàn tự động

[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://python.org)
[![Playwright](https://img.shields.io/badge/Playwright-1.44%2B-2EAD33?style=for-the-badge&logo=playwright&logoColor=white)](https://playwright.dev)
[![License](https://img.shields.io/badge/License-MIT-yellow?style=for-the-badge)](LICENSE)
[![Status](https://img.shields.io/badge/Status-Active-success?style=for-the-badge)]()
[![PRs Welcome](https://img.shields.io/badge/PRs-Welcome-brightgreen?style=for-the-badge)](CONTRIBUTING.md)

[![GitHub Stars](https://img.shields.io/github/stars/YOUR_USERNAME/scribd-downloader?style=social)](https://github.com/YOUR_USERNAME/scribd-downloader/stargazers)
[![GitHub Forks](https://img.shields.io/github/forks/YOUR_USERNAME/scribd-downloader?style=social)](https://github.com/YOUR_USERNAME/scribd-downloader/network)
[![GitHub Issues](https://img.shields.io/github/issues/YOUR_USERNAME/scribd-downloader)](https://github.com/YOUR_USERNAME/scribd-downloader/issues)

<br/>

[🚀 Bắt đầu ngay](#-cài-đặt) •
[📖 Tài liệu](#-hướng-dẫn-sử-dụng) •
[🛠️ Kiến trúc](#️-kiến-trúc-hệ-thống) •
[🗺️ Roadmap](#️-roadmap) •
[🤝 Đóng góp](#-đóng-góp)

<br/>

<img src="https://raw.githubusercontent.com/YOUR_USERNAME/scribd-downloader/main/assets/demo.gif" alt="Demo" width="700"/>

</div>

---

## ⚠️ Tuyên bố miễn trách nhiệm

> **Dự án này được tạo ra với mục đích nghiên cứu kỹ thuật, học thuật và giáo dục.**
> Reverse Engineering, Web Scraping là các kỹ thuật hợp pháp trong nghiên cứu bảo mật và khoa học máy tính.
>
> - ✅ **Được phép:** Nghiên cứu kỹ thuật, tài liệu public domain, nội dung bạn đã mua/có quyền truy cập.
> - ❌ **Không được phép:** Phân phối lại tài liệu có bản quyền, sử dụng thương mại trái phép.
>
> **Người dùng hoàn toàn chịu trách nhiệm về cách sử dụng công cụ này.**
> Tác giả không chịu trách nhiệm cho bất kỳ hành vi vi phạm nào.

---

## 📋 Mục lục

- [✨ Tính năng nổi bật](#-tính-năng-nổi-bật)
- [🛠️ Kiến trúc hệ thống](#️-kiến-trúc-hệ-thống)
- [📦 Cài đặt](#-cài-đặt)
- [🚀 Hướng dẫn sử dụng](#-hướng-dẫn-sử-dụng)
- [⚙️ Cấu hình](#️-cấu-hình)
- [🔧 Troubleshooting](#-troubleshooting)
- [🗺️ Roadmap](#️-roadmap)
- [🤝 Đóng góp](#-đóng-góp)
- [📄 License](#-license)

---

## ✨ Tính năng nổi bật

<table>
<tr>
<td width="50%">

### 🤖 Tự động hóa thông minh
- **Playwright-powered**: Điều khiển Chromium thật để render JavaScript hoàn toàn
- **4 chiến lược trích xuất**: JSON parsing → JS State → DOM Analysis → Screenshot fallback
- **Auto lazy-load**: Giả lập cuộn trang để trigger tải ảnh tự động
- **Smart retry**: Tự thử lại 3 lần với exponential backoff khi gặp lỗi

</td>
<td width="50%">

### 🛡️ Chống phát hiện bot
- **Stealth mode**: Vô hiệu hóa các fingerprint của Playwright (`webdriver` flag)
- **Random User-Agent**: Xoay vòng hàng trăm UA thật từ `fake-useragent`
- **Human-like behavior**: Delay ngẫu nhiên, cuộn trang tự nhiên
- **Proxy support**: Hỗ trợ HTTP/SOCKS5 proxy rotation

</td>
</tr>
<tr>
<td width="50%">

### 📥 Tải xuống hiệu quả
- **Async concurrent**: Tải nhiều trang cùng lúc với `asyncio` + `httpx`
- **Magic bytes detection**: Phát hiện format thật (JPEG/WebP/AVIF/PNG)
- **Auto format convert**: Tự động convert WebP/AVIF → JPEG tương thích
- **Resume support**: Bỏ qua file đã tải, không tải lại từ đầu

</td>
<td width="50%">

### 📄 Xuất PDF chất lượng cao
- **Lossless merge**: Gộp ảnh → PDF không làm giảm chất lượng
- **Metadata injection**: Tự động thêm tiêu đề, tác giả vào PDF
- **EXIF rotation fix**: Tự động sửa ảnh bị xoay sai chiều
- **Multi-format input**: Xử lý JPEG, PNG, WebP, AVIF, GIF

</td>
</tr>
</table>

---

## 🛠️ Kiến trúc hệ thống