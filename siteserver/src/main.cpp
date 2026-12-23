#include <charconv>
#include <csignal>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <filesystem>
#include <string>
#include <string_view>

#include "server.hpp"
#include "site.hpp"

namespace {

struct Options {
    std::filesystem::path root;
    std::string php = "php-cgi";
    std::uint16_t port = 8080;
};

bool parse(int count, char** words, Options& options) {
    for (int i = 1; i < count; i += 2) {
        const std::string_view name = words[i];
        if (i + 1 == count) return false;
        const std::string_view value = words[i + 1];
        if (name == "--port") {
            const auto [end, error] = std::from_chars(value.data(), value.data() + value.size(), options.port);
            if (error != std::errc{} || end != value.data() + value.size()) return false;
        } else if (name == "--root") {
            options.root = value;
        } else if (name == "--php") {
            options.php = value;
        } else {
            return false;
        }
    }
    return true;
}

}

int main(int count, char** words) {
    std::setvbuf(stdout, nullptr, _IOLBF, BUFSIZ);
    try {
        const auto home = std::filesystem::read_symlink("/proc/self/exe").parent_path();
        Options options{.root = home / "www"};
        if (!parse(count, words, options)) {
            std::fputs("usage: siteserver [--port 8080] [--root www] [--php php-cgi]\n", stderr);
            return 2;
        }

        // Blocked before the threads start, so they inherit it and only sigwait below sees these signals.
        sigset_t stop;
        sigemptyset(&stop);
        sigaddset(&stop, SIGINT);
        sigaddset(&stop, SIGTERM);
        pthread_sigmask(SIG_BLOCK, &stop, nullptr);

        // sendfile has no MSG_NOSIGNAL, so a visitor who leaves partway through a file would end the server.
        std::signal(SIGPIPE, SIG_IGN);

        const Site site(options.root, Php(options.php, home.string()));
        const Server server(site, options.port);
        std::printf("http://127.0.0.1:%d/  (this machine only, Ctrl+C stops it)\n", server.port());
        int signal = 0;
        sigwait(&stop, &signal);
        return 0;
    } catch (const std::exception& error) {
        std::fprintf(stderr, "siteserver: %s\n", error.what());
        return 1;
    }
}
