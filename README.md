# SockTuto

用 C++ 學 socket 網路程式設計的練習：TCP、UDP、epoll，以及一個小型 HTTP 伺服器。

*English: C++ socket programming exercises: a small cross-platform socket wrapper library, TCP and UDP clients and servers, an epoll server, a minimal HTTP server with PHP support, and a syslog listener. [`siteserver/`](siteserver) is my own small web server, written from scratch in 2026.*

**[作品頁 Work page](https://evilryo0309.github.io/work/socktuto/)**

## 先看這個：`siteserver`

[`siteserver/`](siteserver) 是我自己寫的小型網站伺服器，用 C++ 送出靜態檔案和簡單的 PHP 頁面。`src/` 裡的練習跟著一門課程做，課程教的東西功勞屬於課程。我後來把練習擴充成可以放網站的版本，但那一版沒有存下來，所以 2026 年從頭重寫，沒有搬用課程的程式碼。

![siteserver 送出的首頁](siteserver/docs/home.png)

## 這是什麼

`src/` 底下每個資料夾是一個獨立的小專案，都是跟著課程做的練習。

| 專案 | 內容 |
| --- | --- |
| `xsocket` | 自己包的 socket 函式庫，原始碼有 `XTcp` 與 `XUdp` 兩個類別。用 `#if WIN32` 同時支援 Windows（DLL）與 Linux（`libxsocket.so`）。Linux 的 `makefile` 只編 `XTcp` |
| `testsocket` | 最早的 socket 測試程式 |
| `tcpserver`、`tcpclient` | 用 `XTcp` 寫的 TCP 伺服器與用戶端 |
| `epoll` | 用 Linux `epoll` 處理多個連線的 TCP 伺服器 |
| `xhttp` | 小型 HTTP 伺服器，預設埠 8080，從 `www/` 提供檔案。`.php` 檔交給 `php-cgi` 執行。**只適合在自己電腦上讀和練習**：特製的網址可以讓它執行指令。`siteserver` 沒有這個問題 |
| `udpserver`、`udpclient` | UDP 伺服器與用戶端 |
| `budpclient` | 送 UDP 廣播的用戶端（`SO_BROADCAST`） |
| `xsyslog` | 在 UDP 514 埠收 syslog，用正規表示式找出 SSH 登入失敗的訊息 |

## 我學了什麼

2022 年 6 月到 7 月，照 commit 的順序一步步往上疊：先把 socket 包成函式庫，再做 TCP 伺服器與用戶端，加上非阻塞模式與連線逾時（`SetBlock`、`Connect` 的 `timeoutms`），接著是 epoll、HTTP 伺服器與 PHP 支援，最後是 UDP、廣播與 syslog。

## 技術

- C++11
- Linux：`g++` 與 `makefile`
- Windows：Visual Studio 專案檔（`.sln`、`.vcxproj`）
- `xhttp` 的 PHP 支援需要 `php-cgi`

## 怎麼執行

以 Linux 為例。除了 `xsyslog` 只有 Visual Studio 專案檔，其他專案都有 `makefile`。`xsocket`、`tcpserver` 這類 `makefile` 的最後一步會把產物複製到 `/usr/lib` 或 `/usr/bin`，所以需要對應的權限。

```
cd src/xsocket
make -B

cd ../tcpserver
make -B
sh run
```

repo 收了先前編好的執行檔，所以要用 `make -B` 強制重編。`run` 沒有執行權限，所以用 `sh run`。它會把 `LD_LIBRARY_PATH` 指到 `../xsocket` 再啟動伺服器。

Windows 上用 Visual Studio 開資料夾內的 `.sln`。`tcpserver` 沒有自己的 `.sln`，它的專案掛在 `src/xsocket/xsocket.sln` 裡。`epoll` 用的是 Linux 才有的 `<sys/epoll.h>`，不在任何 `.sln` 裡。
