#pragma once
#include <optional>
#include <string>
#include <string_view>
#include <vector>

#include "http.hpp"
#include "reply.hpp"

// How a request is told to a CGI program, and how its output becomes a reply. Nothing here starts a program.
namespace cgi {

struct Script {
    std::string root;  // the site folder
    std::string file;  // the page, relative to it
};

// Built from nothing, so the program sees only what is written here and none of the server's own environment.
std::vector<std::string> environment(const http::Request& request, const Script& script);

std::optional<Reply> parse_output(std::string_view output);

}
