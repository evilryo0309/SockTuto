#pragma once
#include <filesystem>
#include <string>
#include <variant>

#include "handle.hpp"
#include "http.hpp"

struct File {
    Handle handle;
    std::size_t size = 0;
};

struct Reply {
    http::Status status = 200;
    http::Headers headers;
    std::variant<std::string, File> body;
};

// The folder being served. It answers a request with a file from that folder and never with one from outside it.
class Site {
public:
    explicit Site(const std::filesystem::path& root);

    Reply answer(const http::Request& request) const;
    Reply refuse(http::Status status) const;

private:
    struct Opened {
        Handle handle;
        std::size_t size;
        bool folder;
    };
    std::expected<Opened, http::Status> open(const std::string& file) const;

    Handle root_;
};
