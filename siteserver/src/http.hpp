#pragma once
#include <cstddef>
#include <expected>
#include <optional>
#include <string>
#include <string_view>
#include <vector>

// What a request says and how a reply is written. Nothing here reads a file or a socket.
namespace http {

inline constexpr std::size_t max_head = 16 * 1024;
inline constexpr std::size_t max_body = 1024 * 1024;

struct Header {
    std::string name;
    std::string value;
};
using Headers = std::vector<Header>;

struct Request {
    std::string method;
    std::string target;
    std::string path;
    std::string query;
    Headers headers;
    std::size_t body_size = 0;
    std::string body;

    std::optional<std::string_view> header(std::string_view name) const;
};

using Status = int;

// `head` is everything before the empty line. The error is the status to answer with.
std::expected<Request, Status> parse_head(std::string_view head);

std::string_view reason(Status status);
std::string write_head(Status status, const Headers& headers, std::size_t body_size);

bool same_name(std::string_view a, std::string_view b);
std::string_view trim(std::string_view text);

}
