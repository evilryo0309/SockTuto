#pragma once
#include <expected>
#include <filesystem>
#include <string>

#include "handle.hpp"
#include "http.hpp"
#include "php.hpp"
#include "reply.hpp"

// The folder being served. It answers a request with a file or a PHP page from that folder, never from outside it.
class Site {
public:
    Site(const std::filesystem::path& root, Php php);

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
    Php php_;
};
