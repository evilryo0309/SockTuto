"""Starts the real server on a free port of this machine and talks to it over a socket."""
import os
import re
import signal
import socket
import subprocess
import tempfile
import unittest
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
            [SERVER, "--port", "0", "--root", str(root), *options],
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

    def test_a_body_that_is_too_large_is_refused_before_it_is_read(self):
        head = b"POST / HTTP/1.1\r\nHost: a\r\nContent-Length: 99999999\r\n\r\n"
        self.assertEqual(self.server.send(head).status, 413)

    def test_a_chunked_body_is_refused(self):
        head = b"POST / HTTP/1.1\r\nHost: a\r\nTransfer-Encoding: chunked\r\n\r\n0\r\n\r\n"
        self.assertEqual(self.server.send(head).status, 501)


if __name__ == "__main__":
    unittest.main()
