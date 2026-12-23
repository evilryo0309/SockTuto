#include "server.hpp"

#include <arpa/inet.h>
#include <netinet/in.h>
#include <poll.h>
#include <sys/sendfile.h>
#include <sys/socket.h>
#include <sys/time.h>

#include <array>
#include <cerrno>
#include <chrono>
#include <cstdio>
#include <expected>
#include <string>
#include <system_error>

namespace {

using Clock = std::chrono::steady_clock;
using namespace std::chrono_literals;

constexpr int worker_count = 8;
constexpr auto time_to_ask = 5s;
constexpr auto time_to_send = 10s;
constexpr auto time_to_hang_up = 1s;

bool ready_to_read(int fd, Clock::time_point deadline) {
    const auto left = std::chrono::ceil<std::chrono::milliseconds>(deadline - Clock::now());
    pollfd wait{.fd = fd, .events = POLLIN, .revents = 0};
    return left.count() > 0 && poll(&wait, 1, static_cast<int>(left.count())) > 0;
}

enum class Heard { some, end, late };

Heard hear(int fd, std::string& into, Clock::time_point deadline) {
    std::array<char, 16384> part;
    if (!ready_to_read(fd, deadline)) return Heard::late;
    const auto size = recv(fd, part.data(), part.size(), 0);
    if (size <= 0) return Heard::end;
    into.append(part.data(), static_cast<std::size_t>(size));
    return Heard::some;
}

// Error 0 means the visitor left before asking for anything, so there is nobody to answer.
std::expected<http::Request, http::Status> read_request(int fd) {
    const auto deadline = Clock::now() + time_to_ask;
    std::string text;
    std::size_t end;
    while ((end = text.find("\r\n\r\n")) == std::string::npos) {
        if (text.size() > http::max_head) return std::unexpected(431);
        const auto heard = hear(fd, text, deadline);
        if (heard == Heard::late) return std::unexpected(text.empty() ? 0 : 408);
        if (heard == Heard::end) return std::unexpected(0);
    }
    if (end > http::max_head) return std::unexpected(431);

    auto request = http::parse_head(std::string_view(text).substr(0, end));
    if (!request) return request;
    request->body = text.substr(end + 4);
    while (request->body.size() < request->body_size) {
        const auto heard = hear(fd, request->body, deadline);
        if (heard == Heard::late) return std::unexpected(408);
        if (heard == Heard::end) return std::unexpected(0);
    }
    request->body.resize(request->body_size);
    return request;
}

bool send_text(int fd, std::string_view text, int flags = 0) {
    while (!text.empty()) {
        const auto sent = send(fd, text.data(), text.size(), MSG_NOSIGNAL | flags);
        if (sent <= 0) return false;
        text.remove_prefix(static_cast<std::size_t>(sent));
    }
    return true;
}

void send_file(int fd, const File& file) {
    off_t at = 0;
    while (static_cast<std::size_t>(at) < file.size) {
        if (sendfile(fd, file.handle.get(), &at, file.size - static_cast<std::size_t>(at)) <= 0) return;
    }
}

void send_reply(int fd, const Reply& reply, bool with_body) {
    const auto* text = std::get_if<std::string>(&reply.body);
    const auto* file = std::get_if<File>(&reply.body);
    const auto size = text ? text->size() : file->size;
    if (!send_text(fd, http::write_head(reply.status, reply.headers, size), with_body && size ? MSG_MORE : 0) || !with_body) return;
    if (text) send_text(fd, *text);
    else send_file(fd, *file);
}

// Closing while the visitor still sends would reset the connection and could throw away the reply it has not read yet.
void hang_up(int fd) {
    shutdown(fd, SHUT_WR);
    const auto deadline = Clock::now() + time_to_hang_up;
    std::string rest;
    while (hear(fd, rest, deadline) == Heard::some) rest.clear();
}

}

Server::Server(const Site& site, std::uint16_t port) : site_(site), listener_(socket(AF_INET, SOCK_STREAM | SOCK_CLOEXEC, 0)) {
    const int yes = 1;
    setsockopt(listener_.get(), SOL_SOCKET, SO_REUSEADDR, &yes, sizeof yes);
    sockaddr_in address{};
    address.sin_family = AF_INET;
    address.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    address.sin_port = htons(port);
    socklen_t size = sizeof address;
    auto* const generic = reinterpret_cast<sockaddr*>(&address);
    if (bind(listener_.get(), generic, size) != 0 || listen(listener_.get(), SOMAXCONN) != 0 ||
        getsockname(listener_.get(), generic, &size) != 0) {
        throw std::system_error(errno, std::generic_category(), "cannot listen on port " + std::to_string(port));
    }
    port_ = ntohs(address.sin_port);
    for (int i = 0; i < worker_count; ++i) workers_.emplace_back([this] { work(); });
}

Server::~Server() { shutdown(listener_.get(), SHUT_RDWR); }

void Server::work() const {
    for (;;) {
        const Handle connection(accept4(listener_.get(), nullptr, nullptr, SOCK_CLOEXEC));
        if (connection) {
            serve(connection.get());
        } else if (errno == EINVAL) {
            return;
        } else if (errno != EINTR && errno != ECONNABORTED) {
            std::this_thread::sleep_for(50ms);
        }
    }
}

void Server::serve(int connection) const {
    const timeval limit{.tv_sec = time_to_send.count(), .tv_usec = 0};
    setsockopt(connection, SOL_SOCKET, SO_SNDTIMEO, &limit, sizeof limit);

    const auto request = read_request(connection);
    if (!request && request.error() == 0) return;
    const auto reply = request ? site_.answer(*request) : site_.refuse(request.error());
    std::printf("%d %s %s\n", reply.status, request ? request->method.c_str() : "-", request ? request->target.c_str() : "-");
    send_reply(connection, reply, !request || request->method != "HEAD");
    hang_up(connection);
}
