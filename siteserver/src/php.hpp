#pragma once
#include <expected>
#include <string>

#include "cgi.hpp"
#include "http.hpp"
#include "reply.hpp"

// Runs a page with php-cgi. The program is started directly, never through a shell, so no part of a request can become
// a command. The request reaches PHP only as environment variables and as its input.
class Php {
public:
    Php(std::string program, std::string settings_folder);

    std::expected<Reply, http::Status> run(const http::Request& request, const cgi::Script& script) const;

private:
    std::string program_;
    std::string settings_folder_;
};
