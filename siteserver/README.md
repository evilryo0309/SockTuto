# siteserver

一個用 C++ 寫的小型網站伺服器，送出一個資料夾裡的檔案和簡單的 PHP 頁面，只回答自己這台電腦。

*English: a small web server in C++23 for Linux. It serves static files and simple PHP pages from one folder, to this computer only. I wrote it from scratch in 2026, because I never saved the version I first made. [English summary](#english) below.*

![伺服器送出的首頁：左邊寫著「這一頁，是它自己送出來的。」，右邊是寫著 200 的轉盤](docs/home.png)

## 由來

我跟著一門課程做了一系列 socket 練習（在 [`../src`](../src)），後來自己把它擴充成可以放網站的版本，但那一版沒有存下來。這裡是 2026 年重新寫的，不是找回來的原始碼，也沒有搬用課程的程式碼。謝謝那門課程帶我走過這些練習。

## 執行

需要 Linux 5.6 以上和 g++ 13 以上，Ubuntu 24.04 就可以。Windows 上用 WSL 的 Ubuntu。

```
sudo apt install git g++ make php-cgi
git clone https://github.com/evilryo0309/SockTuto.git
cd SockTuto/siteserver
make run
```

打開 <http://127.0.0.1:8080/>，按 Ctrl+C 停下來。沒有裝 `php-cgi` 也能看靜態頁面，PHP 頁面會告訴你少了什麼。

要換成自己的網站：

```
./siteserver --port 9000 --root /path/to/my/site
```

資料夾裡放一個 `404.html`，它就是你的「找不到」頁面。其他狀態碼也一樣，例如 `403.html`。

**不要把它公開到網路上。** 它只聽 `127.0.0.1`，沒有 HTTPS，也沒有改掉這件事的選項。它是用來學習和展示的。

## 補好的洞

我先把舊的練習 `../src/xhttp` 跑起來，確認前三個問題真的存在，再重寫：

| 舊的練習 | 這裡 |
| --- | --- |
| 網址會被接進 shell 指令，`/index.php?;touch&INJECTED;` 真的會建立檔案 | 直接啟動 `php-cgi`，不經過 shell。網址只透過環境變數交給 PHP |
| 每次連線都漏一個 handle，60 次請求後從 5 個變成 65 個 | 每個 handle 都有主人，離開範圍就關閉。1000 次請求前後都是 5 個 |
| 找不到檔案時直接掛斷，不回 404 | 回 404，附上自己的頁面 |
| 只認得最上層的檔名，不支援子資料夾，所以網址爬不出去 | 支援子資料夾，所以要自己守門：有 `..` 就回 403，再由 Linux 的 `openat2` 擋下所有離開資料夾的路，包含指向外面的連結 |

PHP 頁面最多跑 10 秒，輸出最多 8 MB。`php.ini` 關掉了 `phpinfo` 和執行指令的函式，錯誤只寫在終端機，不會送給訪客。

## 程式怎麼分

| 檔案 | 做什麼 |
| --- | --- |
| `src/http`、`src/path`、`src/cgi` | 純計算：讀懂請求、決定路徑、整理給 PHP 的變數。不碰檔案和網路 |
| `src/site` | 在資料夾裡找檔案，決定回什麼 |
| `src/php` | 啟動 `php-cgi`，等它，必要時停掉它 |
| `src/server` | 八條執行緒輪流接線、讀請求、回覆、掛斷 |
| `www/` | 我設計的頁面 |

## 測試

```
make test
make SANITIZE=address,undefined test
```

測試會啟動真的伺服器，用 socket 送真的請求，大約 20 秒。需要 `python3`，不需要另外安裝套件。

## 還沒做的

- 一次連線只回答一個請求，沒有 keep-alive。
- 不支援 `Range`、壓縮、快取標頭和 chunked 的請求內容。
- 訪客太多時要排隊：八條執行緒就是同時回答的上限。

## 字型

`www/fonts` 裡是 Anybody、Noto Serif TC 和 Noto Sans TC 的子集，只留頁面用到的字，授權都是 SIL Open Font License，授權文字放在同一個資料夾。

## English

I followed a course to learn sockets (the exercises are in [`../src`](../src)), then extended them into a server that could host a site, and never saved it. This is a rebuild written from scratch in 2026 with no course code in it. Thanks to the course for the exercises that led here.

- **Run it:** Linux 5.6+ and g++ 13+ (Ubuntu 24.04, or WSL on Windows). `sudo apt install git g++ make php-cgi`, then `make run` here, then open <http://127.0.0.1:8080/>.
- **Test it:** `make test` starts the real server and sends it real requests.
- **Never put it on the internet.** It listens on `127.0.0.1` only, has no HTTPS, and has no option to change that.
- **What it fixes:** in the old exercise a crafted address could run a command, every connection leaked a handle, and a missing page got no reply. Here PHP starts without a shell, 1000 requests leave the handle count at 5, missing pages get a 404, and subfolders work, with the kernel refusing any path that leaves the site folder.
