#pragma once
#include <cstddef>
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
