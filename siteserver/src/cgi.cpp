#include "cgi.hpp"

#include <algorithm>
#include <array>
#include <charconv>
#include <utility>

#include "path.hpp"

namespace cgi {
namespace {

using Row = std::pair<std::string_view, std::string_view>;

// A list of what may pass. Passing every header on would let "Proxy: ..." set HTTP_PROXY for the page.
constexpr std::array passed_on{
    Row{"Host", "HTTP_HOST"},
    Row{"User-Agent", "HTTP_USER_AGENT"},
    Row{"Accept", "HTTP_ACCEPT"},
    Row{"Accept-Language", "HTTP_ACCEPT_LANGUAGE"},
    Row{"Referer", "HTTP_REFERER"},
    Row{"Cookie", "HTTP_COOKIE"},
    Row{"Content-Type", "CONTENT_TYPE"},
};

// The server writes these itself, or they would name the PHP version.
constexpr std::array<std::string_view, 6> kept_back{"Status", "X-Powered-By", "Content-Length", "Transfer-Encoding", "Connection", "Server"};

std::string_view take_line(std::string_view& rest) {
    const auto end = rest.find('\n');
    auto line = rest.substr(0, end);
    rest.remove_prefix(end == std::string_view::npos ? rest.size() : end + 1);
    if (line.ends_with('\r')) line.remove_suffix(1);
    return line;
}

std::optional<http::Status> parse_status(std::string_view text) {
    http::Status status = 0;
    const auto [end, error] = std::from_chars(text.data(), text.data() + text.size(), status);
    if (error != std::errc{} || status < 200 || status > 599) return std::nullopt;
    return status;
}

}

std::vector<std::string> environment(const http::Request& request, const Script& script) {
    std::vector<std::string> out{
        "GATEWAY_INTERFACE=CGI/1.1",
        "REDIRECT_STATUS=200",
        "SERVER_PROTOCOL=HTTP/1.1",
        "SERVER_NAME=localhost",
        "REMOTE_ADDR=127.0.0.1",
        "REQUEST_METHOD=" + request.method,
        "REQUEST_URI=" + request.target,
        "QUERY_STRING=" + request.query,
        "CONTENT_LENGTH=" + std::to_string(request.body.size()),
        "DOCUMENT_ROOT=" + script.root,
        "SCRIPT_NAME=" + path::to_url(script.file),
        "SCRIPT_FILENAME=" + script.root + "/" + script.file,
    };
    for (const auto& [header, name] : passed_on) {
        if (const auto value = request.header(header)) out.push_back(std::string(name) + "=" + std::string(*value));
    }
    return out;
}

std::optional<Reply> parse_output(std::string_view output) {
    Reply reply;
    std::optional<http::Status> status;
    bool elsewhere = false;
    for (;;) {
        if (output.empty()) return std::nullopt;
        const auto line = take_line(output);
        if (line.empty()) break;
        const auto colon = line.find(':');
        if (colon == std::string_view::npos) return std::nullopt;
        const auto name = line.substr(0, colon);
        const auto value = http::trim(line.substr(colon + 1));
        if (http::same_name(name, "Status")) {
            status = parse_status(value);
            if (!status) return std::nullopt;
        }
        elsewhere |= http::same_name(name, "Location");
        if (std::ranges::none_of(kept_back, [&](std::string_view held) { return http::same_name(name, held); })) {
            reply.headers.push_back({std::string(name), std::string(value)});
        }
    }
    reply.status = status.value_or(elsewhere ? 302 : 200);
    reply.body = std::string(output);
    return reply;
}

}
