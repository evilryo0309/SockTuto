"""Starts the real server on a free port of this machine and talks to it over a socket."""
import html
import os
import re
import signal
import socket
import struct
import subprocess
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
SERVER = os.environ.get("SITESERVER", str(HERE / "siteserver"))
SECRET = "this file is outside the site"


class Reply:
    def __init__(self, raw):
        head, _, self.body = raw.partition(b"\r\n\r\n")
        first, *lines = head.decode("latin-1").split("\r\n")
        self.raw = raw
        self.status = int(first.split(" ")[1]) if first else None
        self.headers = {}
        for line in lines:
            name, _, value = line.partition(": ")
            self.headers[name.lower()] = value


class Server:
    def __init__(self, root, *options):
        self.log = tempfile.TemporaryFile("w+b")
        self.process = subprocess.Popen(
            [SERVER, "--port", "0", "--root", str(root), *options], cwd=root.parent,
            stdout=subprocess.PIPE, stderr=self.log, text=True, bufsize=1)
        line = self.process.stdout.readline()
        found = re.search(r"http://127\.0\.0\.1:(\d+)/", line)
        if not found:
            self.process.kill()
            raise AssertionError(f"the server did not say where it listens: {line!r}")
        self.port = int(found[1])

    def send(self, raw, timeout=30):
        with socket.create_connection(("127.0.0.1", self.port), timeout=timeout) as s:
            s.sendall(raw)
            parts = []
            while part := s.recv(65536):
                parts.append(part)
        return Reply(b"".join(parts))

    def get(self, target, method="GET", headers=(), body=b""):
        lines = [f"{method} {target} HTTP/1.1", "Host: localhost", *headers]
        if body:
            lines.append(f"Content-Length: {len(body)}")
        return self.send("\r\n".join(lines).encode("latin-1") + b"\r\n\r\n" + body)

    def errors(self):
        self.log.seek(0)
        return self.log.read().decode()

    def stop(self):
        self.process.send_signal(signal.SIGTERM)
        code = self.process.wait(timeout=20)
        self.process.stdout.close()
        self.log.close()
        return code


class WithASite(unittest.TestCase):
    options = ()

    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        base = Path(cls.folder.name)
        (base / "secret.txt").write_text(SECRET)
        cls.base = base
        cls.root = base / "www"
        cls.root.mkdir()
        cls.fill(cls.root)
        cls.server = Server(cls.root, *cls.options)
        cls.addClassCleanup(cls.stop)

    @classmethod
    def stop(cls):
        code = cls.server.stop()
        if code != 0:
            raise AssertionError(f"the server ended with {code}")

    @classmethod
    def fill(cls, root):
        pass


class StaticPages(WithASite):
    @classmethod
    def fill(cls, root):
        (root / "index.html").write_text("<h1>front</h1>")
        (root / "style.css").write_text("body{}")
        (root / "with space.txt").write_text("spaced")
        (root / "空.txt").write_text("empty sky")
        (root / "big.bin").write_bytes(bytes(range(256)) * 20000)
        (root / "sub").mkdir()
        (root / "sub" / "index.html").write_text("<h1>sub</h1>")
        (root / "no-index").mkdir()

    def test_the_front_page_is_served_as_html(self):
        reply = self.server.get("/")
        self.assertEqual((reply.status, reply.body), (200, b"<h1>front</h1>"))
        self.assertEqual(reply.headers["content-type"], "text/html; charset=utf-8")
        self.assertEqual(reply.headers["content-length"], "14")

    def test_a_stylesheet_has_its_own_type(self):
        self.assertEqual(self.server.get("/style.css").headers["content-type"], "text/css; charset=utf-8")

    def test_a_query_does_not_change_which_file_is_served(self):
        self.assertEqual(self.server.get("/style.css?v=2").body, b"body{}")

    def test_an_encoded_name_finds_its_file(self):
        self.assertEqual(self.server.get("/with%20space.txt").body, b"spaced")
        self.assertEqual(self.server.get("/%E7%A9%BA.txt").body, b"empty sky")

    def test_a_large_file_arrives_whole(self):
        self.assertEqual(self.server.get("/big.bin").body, bytes(range(256)) * 20000)

    def test_a_folder_serves_its_index(self):
        self.assertEqual(self.server.get("/sub/").body, b"<h1>sub</h1>")

    def test_a_folder_without_the_last_slash_redirects_to_it(self):
        reply = self.server.get("/sub?a=1")
        self.assertEqual((reply.status, reply.headers["location"]), (301, "/sub/?a=1"))

    def test_a_redirect_never_leaves_this_site(self):
        self.assertEqual(self.server.get("//sub").headers["location"], "/sub/")

    def test_a_folder_without_an_index_is_not_listed(self):
        self.assertEqual(self.server.get("/no-index/").status, 404)

    def test_head_sends_the_headers_and_no_body(self):
        reply = self.server.get("/", method="HEAD")
        self.assertEqual((reply.status, reply.headers["content-length"], reply.body), (200, "14", b""))

    def test_a_static_page_cannot_be_posted_to_or_deleted(self):
        self.assertEqual(self.server.get("/", method="POST", body=b"x").status, 405)
        self.assertEqual(self.server.get("/", method="DELETE").status, 405)

    def test_replies_do_not_say_what_runs_the_server(self):
        reply = self.server.get("/")
        self.assertNotIn("server", reply.headers)
        self.assertNotIn("x-powered-by", reply.headers)


class MissingPages(WithASite):
    @classmethod
    def fill(cls, root):
        (root / "page.html").write_text("page")

    def test_a_missing_page_gets_a_404_reply(self):
        for target in ("/nope.html", "/nope/deeper", "/page.html/", "/page.html/more", "/nope.php"):
            with self.subTest(target):
                reply = self.server.get(target)
                self.assertEqual(reply.status, 404)
                self.assertIn(b"404", reply.body)

    def test_the_site_can_bring_its_own_404_page(self):
        own = self.root / "404.html"
        own.write_text("<h1>nothing here</h1>")
        self.addCleanup(own.unlink)
        reply = self.server.get("/nope.html")
        self.assertEqual((reply.status, reply.body), (404, b"<h1>nothing here</h1>"))
        self.assertEqual(reply.headers["content-type"], "text/html; charset=utf-8")


class LeavingTheFolder(WithASite):
    @classmethod
    def fill(cls, root):
        (root / "index.html").write_text("front")
        (root / ".env").write_text(SECRET)
        (root / ".git").mkdir()
        (root / ".git" / "config").write_text(SECRET)
        (root / "way-out.txt").symlink_to("../secret.txt")
        (root / "way-out").symlink_to("..")
        (root / "absolute.txt").symlink_to(root.parent / "secret.txt")
        (root / "inside.txt").symlink_to("index.html")
        os.mkfifo(root / "pipe")

    def test_a_path_that_climbs_out_is_refused(self):
        for target in ("/../secret.txt", "/a/../../secret.txt", "/%2e%2e/secret.txt", "/..%2fsecret.txt",
                       "/%2e%2e%2fsecret.txt", "//../secret.txt", "/./../secret.txt", "/.."):
            with self.subTest(target):
                reply = self.server.get(target)
                self.assertEqual(reply.status, 403)
                self.assertNotIn(SECRET.encode(), reply.body)

    def test_a_path_is_decoded_only_once(self):
        self.assertEqual(self.server.get("/%252e%252e/secret.txt").status, 404)

    def test_a_link_that_leads_outside_is_refused(self):
        for target in ("/way-out.txt", "/way-out/secret.txt", "/absolute.txt"):
            with self.subTest(target):
                reply = self.server.get(target)
                self.assertEqual(reply.status, 403)
                self.assertNotIn(SECRET.encode(), reply.body)

    def test_a_link_that_stays_inside_works(self):
        self.assertEqual(self.server.get("/inside.txt").body, b"front")

    def test_hidden_files_look_missing(self):
        for target in ("/.env", "/.git/config", "/%2eenv"):
            with self.subTest(target):
                self.assertEqual(self.server.get(target).status, 404)

    def test_something_that_is_not_a_file_looks_missing_and_does_not_hang(self):
        self.assertEqual(self.server.get("/pipe").status, 404)


class PhpPages(WithASite):
    @classmethod
    def fill(cls, root):
        pages = {
            "hello.php": 'Hello <?= htmlspecialchars($_GET["name"] ?? "nobody") ?>',
            "form.php": '<?= $_SERVER["REQUEST_METHOD"], " ", strrev($_POST["word"] ?? "-") ?>',
            "length.php": '<?= strlen(file_get_contents("php://input")) ?>',
            "teapot.php": '<?php http_response_code(418); header("X-Pot: short"); header("Content-Type: text/plain"); ?>stout',
            "away.php": '<?php header("Location: /hello.php");',
            "cookie.php": '<?php setcookie("a", "1"); setcookie("b", "2"); echo $_COOKIE["seen"] ?? "";',
            "where.php": '<?= json_encode([getcwd(), $_SERVER["SCRIPT_NAME"], $_SERVER["REQUEST_URI"], $_SERVER["DOCUMENT_ROOT"]]) ?>',
            "environment.php": '<?= json_encode(getenv()) ?>',
            "broken.php": '<?php echo "half a page"; this is not php',
            "throws.php": '<?php throw new Exception("the reason why");',
            "runs.php": '<?php $f = $_GET["f"]; echo function_exists($f) ? "can" : "cannot";',
            "about.php": '<?php phpinfo();',
            "large.php": '<?= str_repeat("x", 3000000) ?>',
            "SHOUT.PHP": '<?= 6 * 7 ?>',
        }
        for name, text in pages.items():
            (root / name).write_text(text)
        (root / "app").mkdir()
        (root / "app" / "index.php").write_text("app <?= 1 + 1 ?>")

    def test_a_php_page_runs_and_its_output_is_the_reply(self):
        reply = self.server.get("/hello.php?name=Ian")
        self.assertEqual((reply.status, reply.body), (200, b"Hello Ian"))
        self.assertEqual(reply.headers["content-type"], "text/html; charset=UTF-8")
        self.assertEqual(reply.headers["content-length"], "9")

    def test_a_folder_runs_its_index_page(self):
        self.assertEqual(self.server.get("/app/").body, b"app 2")

    def test_a_form_reaches_the_page(self):
        reply = self.server.get("/form.php", method="POST", body=b"word=stop",
                                headers=["Content-Type: application/x-www-form-urlencoded"])
        self.assertEqual(reply.body, b"POST pots")

    def test_a_large_form_and_a_large_page_both_arrive_whole(self):
        self.assertEqual(self.server.get("/length.php", method="POST", body=b"a" * 1000000).body, b"1000000")
        self.assertEqual(len(self.server.get("/large.php").body), 3000000)

    def test_a_page_sets_its_own_status_and_headers(self):
        reply = self.server.get("/teapot.php")
        self.assertEqual((reply.status, reply.headers["x-pot"], reply.body), (418, "short", b"stout"))
        self.assertTrue(reply.headers["content-type"].startswith("text/plain"))

    def test_a_page_can_send_the_visitor_elsewhere(self):
        reply = self.server.get("/away.php")
        self.assertEqual((reply.status, reply.headers["location"]), (302, "/hello.php"))

    def test_cookies_go_both_ways(self):
        reply = self.server.get("/cookie.php", headers=["Cookie: seen=yes"])
        self.assertEqual(reply.body, b"yes")
        self.assertEqual(reply.raw.count(b"Set-Cookie: "), 2)

    def test_a_page_knows_where_it_is(self):
        root = str(self.root).replace("/", "\\/")
        self.assertEqual(self.server.get("/where.php?a=1").body.decode(),
                         f'["{root}","\\/where.php","\\/where.php?a=1","{root}"]')

    def test_head_runs_the_page_and_sends_no_body(self):
        reply = self.server.get("/hello.php", method="HEAD")
        self.assertEqual((reply.status, reply.body), (200, b""))

    def test_the_extension_is_php_in_any_case_so_source_is_never_sent(self):
        self.assertEqual(self.server.get("/SHOUT.PHP").body, b"42")

    def test_a_broken_page_gets_a_500_that_says_nothing_about_this_machine(self):
        for target in ("/broken.php", "/throws.php"):
            with self.subTest(target):
                reply = self.server.get(target)
                self.assertEqual((reply.status, reply.body), (500, b"500 Internal Server Error\n"))
        self.assertIn("the reason why", self.server.errors())

    def test_no_reply_names_the_php_version(self):
        self.assertNotIn("x-powered-by", self.server.get("/hello.php").headers)

    def test_a_page_cannot_print_the_server_details(self):
        self.assertEqual(self.server.get("/about.php").status, 500)


class RunningACommand(WithASite):
    @classmethod
    def fill(cls, root):
        PhpPages.fill.__func__(cls, root)
        os.environ["SITESERVER_TEST_SECRET"] = SECRET
        cls.addClassCleanup(os.environ.pop, "SITESERVER_TEST_SECRET")

    def made(self):
        return list(self.base.rglob("*INJECTED*"))

    def test_a_command_in_the_query_is_only_text(self):
        for query in (";touch&INJECTED;", ";touch%20INJECTED;", "$(touch${IFS}INJECTED)", "`touch${IFS}INJECTED`",
                      "|touch${IFS}INJECTED", "name=;touch${IFS}INJECTED;", "name=a%0Atouch%20INJECTED",
                      "&&touch${IFS}INJECTED", ">INJECTED"):
            with self.subTest(query):
                self.assertEqual(self.server.get("/hello.php?" + query).status, 200)
                self.assertEqual(self.made(), [])

    def test_the_page_sees_the_command_as_the_text_it_is(self):
        self.assertEqual(self.server.get("/hello.php?name=;touch%20INJECTED;").body, b"Hello ;touch INJECTED;")

    def test_a_command_in_the_path_or_a_header_is_only_text(self):
        for target in ("/hello.php;touch${IFS}INJECTED", "/;touch${IFS}INJECTED;.php", "/$(touch${IFS}INJECTED).php"):
            with self.subTest(target):
                self.assertEqual(self.server.get(target).status, 404)
        self.server.get("/hello.php", headers=["User-Agent: () { :;}; touch INJECTED", "Cookie: $(touch INJECTED)"])
        self.assertEqual(self.made(), [])

    def test_a_query_is_never_read_as_options_for_php(self):
        for query in ("-s", "-i", "-v", "-d+display_errors%3d1", "--version", "-dauto_prepend_file%3d/etc/passwd"):
            with self.subTest(query):
                self.assertEqual(self.server.get("/hello.php?" + query).body, b"Hello nobody")

    def test_a_page_cannot_run_a_command_either(self):
        for name in ("exec", "shell_exec", "system", "passthru", "popen", "proc_open", "mail"):
            with self.subTest(name):
                self.assertEqual(self.server.get("/runs.php?f=" + name).body, b"cannot")

    def test_php_gets_no_secret_from_the_environment_and_no_proxy_from_a_header(self):
        body = self.server.get("/environment.php", headers=["Proxy: http://evil.example"]).body
        self.assertIn(b"QUERY_STRING", body)
        self.assertNotIn(SECRET.encode(), body)
        self.assertNotIn(b"evil.example", body)


class WithoutPhp(WithASite):
    options = ("--php", "/no/such/php-cgi")

    @classmethod
    def fill(cls, root):
        (root / "index.html").write_text("front")
        (root / "a.php").write_text("<?php secret source")

    def test_a_php_page_says_it_cannot_run_and_never_shows_its_source(self):
        reply = self.server.get("/a.php")
        self.assertEqual((reply.status, reply.body), (503, b"503 Service Unavailable\n"))

    def test_static_pages_still_work(self):
        self.assertEqual(self.server.get("/").body, b"front")


class StartingPhp(WithASite):
    """The program started for a page prints its own signal settings, because php-cgi changes them once it runs."""

    @classmethod
    def fill(cls, root):
        (root / "a.php").write_text("")
        program = root.parent / "prints-its-signals"
        program.write_text("#!/bin/sh\nprintf 'Content-Type: text/plain\\r\\n\\r\\n'\nexec grep SigIgn /proc/self/status\n")
        program.chmod(0o755)
        cls.options = ("--php", str(program))

    def test_a_broken_pipe_still_ends_a_program_the_server_starts(self):
        ignored = int(self.server.get("/a.php").body.split()[1], 16)
        self.assertFalse(ignored & 1 << signal.SIGPIPE - 1)


class BadRequests(WithASite):
    @classmethod
    def fill(cls, root):
        (root / "index.html").write_text("front")

    def test_a_request_that_is_not_http_gets_a_400(self):
        for raw in (b"hello\r\n\r\n", b"GET /\r\n\r\n", b"GET index.html HTTP/1.1\r\nHost: a\r\n\r\n",
                    b"GET / HTTP/1.1\r\nHost : a\r\n\r\n", b"GET / HTTP/1.1\r\n\r\n",
                    b"GET /%zz HTTP/1.1\r\nHost: a\r\n\r\n", b"GET /a%00.html HTTP/1.1\r\nHost: a\r\n\r\n",
                    b"GET /\x01 HTTP/1.1\r\nHost: a\r\n\r\n",
                    b"POST / HTTP/1.1\r\nHost: a\r\nContent-Length: -1\r\n\r\n",
                    b"POST / HTTP/1.1\r\nHost: a\r\nContent-Length: 1\r\nContent-Length: 2\r\n\r\nab"):
            with self.subTest(raw):
                self.assertEqual(self.server.send(raw).status, 400)

    def test_an_old_client_without_a_host_is_answered(self):
        self.assertEqual(self.server.send(b"GET / HTTP/1.0\r\n\r\n").body, b"front")

    def test_an_unknown_http_version_is_refused(self):
        self.assertEqual(self.server.send(b"GET / HTTP/3.0\r\nHost: a\r\n\r\n").status, 505)

    def test_endless_headers_are_cut_off(self):
        self.assertEqual(self.server.get("/", headers=["X-Long: " + "a" * 20000]).status, 431)

    def test_a_header_that_never_ends_is_cut_off_long_before_the_time_is_up(self):
        started = time.monotonic()
        self.assertEqual(self.server.send(b"GET / HTTP/1.1\r\nX: " + b"a" * 100000).status, 431)
        self.assertLess(time.monotonic() - started, 4)

    def test_a_body_that_is_too_large_is_refused_before_it_is_read(self):
        head = b"POST / HTTP/1.1\r\nHost: a\r\nContent-Length: 99999999\r\n\r\n"
        self.assertEqual(self.server.send(head).status, 413)

    def test_a_visitor_still_sending_a_refused_body_gets_to_read_why(self):
        body = b"a" * 5000000
        head = f"POST / HTTP/1.1\r\nHost: a\r\nContent-Length: {len(body)}\r\n\r\n".encode()
        self.assertEqual(self.server.send(head + body).status, 413)

    def test_a_chunked_body_is_refused(self):
        head = b"POST / HTTP/1.1\r\nHost: a\r\nTransfer-Encoding: chunked\r\n\r\n0\r\n\r\n"
        self.assertEqual(self.server.send(head).status, 501)


class ManyRequests(WithASite):
    @classmethod
    def fill(cls, root):
        (root / "index.html").write_text("front")
        (root / "big.bin").write_bytes(bytes(5_000_000))
        (root / "count.php").write_text("<?= $_GET['n'] * 2 ?>")
        (root / "endless.php").write_text("<?php ignore_user_abort(true); set_time_limit(0); while (true) usleep(1000);")

    def handles(self):
        return len(os.listdir(f"/proc/{self.server.process.pid}/fd"))

    def children(self):
        return Path(f"/proc/{self.server.process.pid}/task").glob("*/children")

    def running(self):
        return "".join(p.read_text() for p in self.children()).split()

    def settles_at(self, read, wanted, seconds=5):
        end = time.monotonic() + seconds
        while (value := read()) != wanted and time.monotonic() < end:
            time.sleep(0.02)
        return value

    def test_a_thousand_requests_leave_the_handle_count_where_it_was(self):
        self.server.get("/")
        time.sleep(0.2)
        before = self.handles()
        for n in range(250):
            self.assertEqual(self.server.get("/").status, 200)
            self.assertEqual(self.server.get("/nope.html").status, 404)
            self.assertEqual(self.server.get("/../secret.txt").status, 403)
            self.assertEqual(self.server.get(f"/count.php?n={n}").body, str(n * 2).encode())
        after = self.settles_at(self.handles, before)
        print(f"\nopen handles: {before} before 1000 requests, {after} after")
        self.assertEqual(after, before)
        self.assertEqual(self.running(), [])

    def test_visitors_at_the_same_time_all_get_their_own_answer(self):
        with ThreadPoolExecutor(40) as pool:
            bodies = list(pool.map(lambda n: self.server.get(f"/count.php?n={n}").body, range(200)))
        self.assertEqual(bodies, [str(n * 2).encode() for n in range(200)])

    def test_a_visitor_who_leaves_early_costs_nothing(self):
        before = self.settles_at(self.handles, -1, seconds=0.3)
        for raw in (b"", b"GET / HT", b"GET / HTTP/1.1\r\nHost: a\r\n\r\n", b"GET /count.php?n=1 HTTP/1.1\r\nHost: a\r\n\r\n"):
            for _ in range(20):
                with socket.create_connection(("127.0.0.1", self.server.port)) as s:
                    s.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
                    s.sendall(raw)
        self.assertEqual(self.settles_at(self.handles, before), before)
        self.assertEqual(self.server.get("/").body, b"front")

    def test_a_visitor_who_leaves_partway_through_a_large_file_does_not_stop_the_server(self):
        before = self.settles_at(self.handles, -1, seconds=0.3)
        for _ in range(20):
            with socket.create_connection(("127.0.0.1", self.server.port), timeout=5) as s:
                s.sendall(b"GET /big.bin HTTP/1.1\r\nHost: a\r\n\r\n")
                self.assertTrue(s.recv(10).startswith(b"HTTP/1.1 2"))
        self.assertEqual(self.settles_at(self.handles, before), before)
        self.assertEqual(self.server.get("/").body, b"front")

    def test_a_visitor_who_sends_one_letter_at_a_time_is_cut_off(self):
        started = time.monotonic()
        with socket.create_connection(("127.0.0.1", self.server.port), timeout=0.5) as s:
            reply = b""
            while not reply and time.monotonic() - started < 20:
                s.sendall(b"G")
                try:
                    reply = s.recv(4096)
                except TimeoutError:
                    pass
        self.assertEqual(Reply(reply).status, 408)
        self.assertLess(time.monotonic() - started, 8)

    def test_a_page_that_never_ends_is_stopped_while_others_are_served(self):
        with ThreadPoolExecutor(1) as pool:
            endless = pool.submit(self.server.get, "/endless.php")
            time.sleep(0.5)
            self.assertEqual(self.server.get("/count.php?n=4").body, b"8")
            self.assertEqual(endless.result().status, 504)
        self.assertEqual(self.settles_at(self.running, []), [])


class ThePagesInThisRepo(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = Server(HERE / "www")
        cls.addClassCleanup(cls.server.stop)

    def text(self, target):
        return self.server.get(target).body.decode()

    def test_every_door_on_the_front_page_opens_with_the_number_painted_on_it(self):
        doors = re.findall(r'<a class="door"[^>]* href="([^"]+)"[^>]* data-code="(\d+)"', self.text("/"))
        self.assertEqual(len(doors), 4)
        for target, code in doors:
            with self.subTest(target):
                self.assertEqual(self.server.get(html.unescape(target)).status, int(code))

    def test_every_file_the_pages_ask_for_is_there(self):
        pages = "".join(self.text(p) for p in ("/", "/hello.php", "/404.html", "/403.html", "/503.html", "/style.css"))
        wanted = set(re.findall(r'(?:src|href)="(/[^"?]*\.\w+)"', pages)) | set(re.findall(r"url\((/[^)]+)\)", pages))
        self.assertGreater(len(wanted), 5)
        for target in wanted:
            with self.subTest(target):
                self.assertEqual(self.server.get(target).status, 200)

    def test_nothing_on_the_pages_comes_from_another_machine(self):
        for target in ("/", "/hello.php", "/404.html", "/403.html", "/503.html", "/style.css", "/dial.js"):
            with self.subTest(target):
                self.assertNotRegex(self.text(target), r'(?:src=|url\(|@import |<link [^>]*href=)["\']?(?:https?:)?//')

    def test_the_greeting_shows_a_name_as_text_and_never_as_markup(self):
        page = self.text("/hello.php?name=%3Cscript%3Ealert(1)%3C/script%3E%22%27")
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;&quot;&#039;", page)
        self.assertNotIn("<script>alert", page)

    def test_the_greeting_survives_a_name_that_is_not_a_plain_string(self):
        for query in ("name[]=a", "name=%FF%FE", "name=", "name=" + "a" * 5000):
            with self.subTest(query[:20]):
                self.assertEqual(self.server.get("/hello.php?" + query).status, 200)
        self.assertEqual(self.server.errors().count("PHP "), 0)


class Listening(WithASite):
    def test_only_this_machine_can_reach_it(self):
        port = f"{self.server.port:04X}"
        rows = [line.split()[1] for name in ("tcp", "tcp6") for line in Path(f"/proc/net/{name}").read_text().splitlines()[1:]
                if line.split()[3] == "0A"]
        self.assertEqual([row for row in rows if row.endswith(":" + port)], ["0100007F:" + port])

    def test_a_port_in_use_is_an_error_and_not_a_second_server(self):
        done = subprocess.run([SERVER, "--port", str(self.server.port), "--root", str(self.root)], capture_output=True, text=True, timeout=10)
        self.assertEqual(done.returncode, 1)
        self.assertIn(f"cannot listen on port {self.server.port}", done.stderr)

    def test_an_unknown_option_prints_how_to_use_it(self):
        for words in (["--host", "0.0.0.0"], ["--port", "http"], ["--port"], ["--port", "70000"]):
            with self.subTest(words):
                done = subprocess.run([SERVER, *words], capture_output=True, text=True, timeout=10)
                self.assertEqual(done.returncode, 2)
                self.assertIn("usage: siteserver", done.stderr)


if __name__ == "__main__":
    unittest.main()
