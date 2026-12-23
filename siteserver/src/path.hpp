#pragma once
#include <expected>
#include <string>
#include <string_view>

#include "http.hpp"

// Turns the path in a request into a path inside the site folder, or into the status that refuses it.
namespace path {

struct Inside {
    std::string file;  // relative to the site folder, empty for the folder itself
    bool folder;       // the request ended with a slash
};

std::expected<Inside, http::Status> resolve(std::string_view requested);
std::string to_url(std::string_view file);
std::string_view content_type(std::string_view file);
bool is_php(std::string_view file);

}
