#include "php.hpp"

#include <fcntl.h>
#include <poll.h>
#include <signal.h>
#include <spawn.h>
#include <sys/mman.h>
#include <sys/syscall.h>
#include <sys/wait.h>
#include <unistd.h>

#include <algorithm>
#include <array>
#include <cerrno>
#include <chrono>
#include <cstdio>
#include <cstring>
#include <utility>
#include <vector>

namespace {

using Clock = std::chrono::steady_clock;
using namespace std::chrono_literals;

constexpr auto time_to_run = 10s;
constexpr std::size_t max_output = 8 * 1024 * 1024;

bool ready(int fd, Clock::time_point deadline) {
    const auto left = std::chrono::ceil<std::chrono::milliseconds>(deadline - Clock::now());
    pollfd wait{.fd = fd, .events = POLLIN, .revents = 0};
    return left.count() > 0 && poll(&wait, 1, static_cast<int>(left.count())) > 0;
}

// A started program and everything it starts. Whatever happens, none of it outlives this object.
class Child {
public:
    explicit Child(pid_t pid) : pid_(pid), watch_(static_cast<int>(syscall(SYS_pidfd_open, pid, 0))) {}
    Child(const Child&) = delete;
    Child& operator=(const Child&) = delete;
    ~Child() {
        kill(-pid_, SIGKILL);
        while (waitpid(pid_, nullptr, 0) < 0 && errno == EINTR) {}
    }
    bool ends_by(Clock::time_point deadline) const { return ready(watch_.get(), deadline); }

private:
    pid_t pid_;
    Handle watch_;
};

// The body goes into memory first. Writing it into a pipe while also reading the answer could leave both sides waiting.
Handle in_memory(std::string_view text) {
    Handle file(memfd_create("request body", MFD_CLOEXEC));
    while (file && !text.empty()) {
        const auto written = write(file.get(), text.data(), text.size());
        if (written <= 0) return {};
        text.remove_prefix(static_cast<std::size_t>(written));
    }
    if (file && lseek(file.get(), 0, SEEK_SET) != 0) return {};
    return file;
}

std::pair<Handle, Handle> make_pipe() {
    std::array<int, 2> ends{-1, -1};
    if (pipe2(ends.data(), O_CLOEXEC) != 0) return {};
    return {Handle(ends[0]), Handle(ends[1])};
}

int start(pid_t& pid, const std::string& program, std::vector<std::string>& environment, int input, int output) {
    posix_spawn_file_actions_t files;
    posix_spawn_file_actions_init(&files);
    posix_spawn_file_actions_adddup2(&files, input, STDIN_FILENO);
    posix_spawn_file_actions_adddup2(&files, output, STDOUT_FILENO);

    posix_spawnattr_t how;
    posix_spawnattr_init(&how);
    posix_spawnattr_setflags(&how, POSIX_SPAWN_SETPGROUP | POSIX_SPAWN_SETSIGMASK);
    posix_spawnattr_setpgroup(&how, 0);
    sigset_t none;
    sigemptyset(&none);
    posix_spawnattr_setsigmask(&how, &none);

    std::string name = program;
    std::array<char*, 2> words{name.data(), nullptr};
    std::vector<char*> variables;
    for (auto& variable : environment) variables.push_back(variable.data());
    variables.push_back(nullptr);
    const int error = posix_spawnp(&pid, program.c_str(), &files, &how, words.data(), variables.data());

    posix_spawnattr_destroy(&how);
    posix_spawn_file_actions_destroy(&files);
    return error;
}

}

Php::Php(std::string program, std::string settings_folder) : program_(std::move(program)), settings_folder_(std::move(settings_folder)) {}

std::expected<Reply, http::Status> Php::run(const http::Request& request, const cgi::Script& script) const {
    auto environment = cgi::environment(request, script);
    environment.push_back("PHPRC=" + settings_folder_);

    const auto input = in_memory(request.body);
    auto [output, output_end] = make_pipe();
    if (!input || !output) return std::unexpected(500);

    const auto deadline = Clock::now() + time_to_run;
    pid_t pid = 0;
    if (const int error = start(pid, program_, environment, input.get(), output_end.get()); error != 0) {
        std::fprintf(stderr, "cannot start %s: %s\n", program_.c_str(), std::strerror(error));
        return std::unexpected(503);
    }
    const Child child(pid);
    output_end.reset();

    std::string text;
    std::array<char, 65536> part;
    for (;;) {
        if (!ready(output.get(), deadline)) return std::unexpected(504);
        const auto size = read(output.get(), part.data(), part.size());
        if (size < 0) return std::unexpected(500);
        if (size == 0) break;
        text.append(part.data(), static_cast<std::size_t>(size));
        if (text.size() > max_output) return std::unexpected(500);
    }
    if (!child.ends_by(deadline)) return std::unexpected(504);

    auto reply = cgi::parse_output(text);
    if (!reply) return std::unexpected(502);
    if (reply->status >= 400 && std::get<std::string>(reply->body).empty()) return std::unexpected(reply->status);
    return std::move(*reply);
}
