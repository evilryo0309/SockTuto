#include "http.hpp"

#include <algorithm>
#include <charconv>

namespace http {
namespace {

char lower(char c) { return c >= 'A' && c <= 'Z' ? static_cast<char>(c + ('a' - 'A')) : c; }

bool is_token(std::string_view text) {
    constexpr std::string_view marks = "!#$%&'*+-.^_`|~";
    return !text.empty() && std::ranges::all_of(text, [&](char c) {
        return (c >= '0' && c <= '9') || (lower(c) >= 'a' && lower(c) <= 'z') || marks.contains(c);
    });
}

bool is_target(std::string_view text) {
    return text.starts_with('/') && std::ranges::all_of(text, [](char c) { return c > 0x20 && c < 0x7f; });
}

bool is_value(std::string_view text) {
    return std::ranges::none_of(text, [](char c) { return (c >= 0 && c < 0x20 && c != '\t') || c == 0x7f; });
}

std::string_view take_line(std::string_view& rest) {
    const auto end = rest.find("\r\n");
    const auto line = rest.substr(0, end);
    rest.remove_prefix(end == std::string_view::npos ? rest.size() : end + 2);
    return line;
}

std::expected<std::size_t, Status> body_size(const Request& request) {
    if (request.header("Transfer-Encoding")) return std::unexpected(501);
    const auto times = std::ranges::count_if(request.headers, [](const Header& h) { return same_name(h.name, "Content-Length"); });
    if (times > 1) return std::unexpected(400);
    if (times == 0) {
        if (request.method == "POST") return std::unexpected(411);
        return 0;
    }
    const auto text = *request.header("Content-Length");
    const auto last = text.data() + text.size();
    std::size_t size = 0;
    const auto [end, error] = std::from_chars(text.data(), last, size);
    if (error == std::errc::result_out_of_range) return std::unexpected(413);
    if (error != std::errc{} || end != last) return std::unexpected(400);
    if (size > max_body) return std::unexpected(413);
    return size;
}

}

bool same_name(std::string_view a, std::string_view b) { return std::ranges::equal(a, b, {}, lower, lower); }

std::string_view trim(std::string_view text) {
    const auto first = text.find_first_not_of(" \t");
    if (first == std::string_view::npos) return {};
    return text.substr(first, text.find_last_not_of(" \t") - first + 1);
}

std::optional<std::string_view> Request::header(std::string_view name) const {
    const auto found = std::ranges::find_if(headers, [&](const Header& h) { return same_name(h.name, name); });
    if (found == headers.end()) return std::nullopt;
    return found->value;
}

std::expected<Request, Status> parse_head(std::string_view head) {
    const auto first = take_line(head);
    const auto space = first.find(' ');
    const auto last_space = first.rfind(' ');
    if (space == last_space) return std::unexpected(400);
    const auto method = first.substr(0, space);
    const auto target = first.substr(space + 1, last_space - space - 1);
    const auto version = first.substr(last_space + 1);
    if (!is_token(method) || !is_target(target) || !version.starts_with("HTTP/")) return std::unexpected(400);
    if (version != "HTTP/1.1" && version != "HTTP/1.0") return std::unexpected(505);

    Request request;
    request.method = method;
    request.target = target;
    const auto mark = target.find('?');
    request.path = target.substr(0, mark);
    if (mark != std::string_view::npos) request.query = target.substr(mark + 1);

    while (!head.empty()) {
        const auto line = take_line(head);
        const auto colon = line.find(':');
        if (colon == std::string_view::npos || !is_token(line.substr(0, colon)) || !is_value(line)) return std::unexpected(400);
        request.headers.push_back({std::string(line.substr(0, colon)), std::string(trim(line.substr(colon + 1)))});
    }
    if (version == "HTTP/1.1" && !request.header("Host")) return std::unexpected(400);

    const auto size = body_size(request);
    if (!size) return std::unexpected(size.error());
    request.body_size = *size;
    return request;
}

std::string_view reason(Status status) {
    switch (status) {
        case 200: return "OK";
        case 301: return "Moved Permanently";
        case 302: return "Found";
        case 303: return "See Other";
        case 400: return "Bad Request";
        case 403: return "Forbidden";
        case 404: return "Not Found";
        case 405: return "Method Not Allowed";
        case 408: return "Request Timeout";
        case 411: return "Length Required";
        case 413: return "Content Too Large";
        case 431: return "Request Header Fields Too Large";
        case 500: return "Internal Server Error";
        case 501: return "Not Implemented";
        case 502: return "Bad Gateway";
        case 503: return "Service Unavailable";
        case 504: return "Gateway Timeout";
        case 505: return "HTTP Version Not Supported";
        default: return "";
    }
}

std::string write_head(Status status, const Headers& headers, std::size_t body_size) {
    std::string head = "HTTP/1.1 " + std::to_string(status) + " " + std::string(reason(status)) + "\r\n";
    for (const auto& [name, value] : headers) head += name + ": " + value + "\r\n";
    head += "Content-Length: " + std::to_string(body_size) + "\r\n";
    head += "X-Content-Type-Options: nosniff\r\nConnection: close\r\n\r\n";
    return head;
}

}
