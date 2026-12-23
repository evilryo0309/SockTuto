#include "site.hpp"

#include <fcntl.h>
#include <linux/openat2.h>
#include <sys/stat.h>
#include <sys/syscall.h>

#include <cerrno>
#include <system_error>
#include <utility>

#include "path.hpp"

namespace {

// The kernel resolves the path and refuses any step that leaves the folder, a symbolic link included. Checking the
// path first and opening it afterwards would leave a moment in which a link could change.
Handle open_beneath(int folder, const std::string& file) {
    open_how how{};
    how.flags = O_RDONLY | O_CLOEXEC | O_NONBLOCK | O_NOCTTY;
    how.resolve = RESOLVE_BENEATH | RESOLVE_NO_MAGICLINKS;
    return Handle(static_cast<int>(syscall(SYS_openat2, folder, file.empty() ? "." : file.c_str(), &how, sizeof how)));
}

// PHP opens the page by name, so it gets the name of the file that was really opened, with every link resolved.
cgi::Script script_of(const Handle& root, const Handle& page) {
    const auto name = [](const Handle& handle) {
        return std::filesystem::read_symlink("/proc/self/fd/" + std::to_string(handle.get()));
    };
    const auto folder = name(root);
    return {folder.string(), name(page).lexically_relative(folder).string()};
}

http::Status status_of(int error) {
    switch (error) {
        case EXDEV:
        case EACCES:
        case EPERM: return 403;
        case ENOENT:
        case ENOTDIR:
        case ELOOP:
        case ENXIO:
        case ENAMETOOLONG: return 404;
        default: return 500;
    }
}

}

Site::Site(const std::filesystem::path& root, Php php)
    : root_(::open(root.c_str(), O_RDONLY | O_DIRECTORY | O_CLOEXEC)), php_(std::move(php)) {
    if (!root_) throw std::system_error(errno, std::generic_category(), "cannot open the site folder " + root.string());
    if (!open_beneath(root_.get(), "")) throw std::system_error(errno, std::generic_category(), "this needs Linux 5.6 or later");
}

std::expected<Site::Opened, http::Status> Site::open(const std::string& file) const {
    Handle handle = open_beneath(root_.get(), file);
    if (!handle) return std::unexpected(status_of(errno));
    struct stat info{};
    if (fstat(handle.get(), &info) != 0) return std::unexpected(500);
    if (!S_ISREG(info.st_mode) && !S_ISDIR(info.st_mode)) return std::unexpected(404);
    return Opened{std::move(handle), static_cast<std::size_t>(info.st_size), S_ISDIR(info.st_mode)};
}

Reply Site::answer(const http::Request& request) const {
    const auto inside = path::resolve(request.path);
    if (!inside) return refuse(inside.error());

    std::string file = inside->file;
    auto opened = open(file);
    if (opened && opened->folder) {
        if (!inside->folder) {
            const auto query = request.query.empty() ? "" : "?" + request.query;
            return {301, {{"Location", path::to_url(file) + "/" + query}}, {}};
        }
        const auto folder = file.empty() ? "" : file + "/";
        for (const auto* const index : {"index.html", "index.php"}) {
            file = folder + index;
            opened = open(file);
            if (opened || opened.error() != 404) break;
        }
        if (opened && opened->folder) return refuse(404);
    } else if (opened && inside->folder) {
        return refuse(404);
    }
    if (!opened) return refuse(opened.error());

    const bool php = path::is_php(file);
    if (request.method != "GET" && request.method != "HEAD" && !(php && request.method == "POST")) {
        auto reply = refuse(405);
        reply.headers.push_back({"Allow", php ? "GET, HEAD, POST" : "GET, HEAD"});
        return reply;
    }
    if (php) {
        auto reply = php_.run(request, script_of(root_, opened->handle));
        return reply ? std::move(*reply) : refuse(reply.error());
    }
    return {200, {{"Content-Type", std::string(path::content_type(file))}}, File{std::move(opened->handle), opened->size}};
}

Reply Site::refuse(http::Status status) const {
    auto own = open(std::to_string(status) + ".html");
    if (own && !own->folder) {
        return {status, {{"Content-Type", "text/html; charset=utf-8"}}, File{std::move(own->handle), own->size}};
    }
    return {status, {{"Content-Type", "text/plain; charset=utf-8"}},
            std::to_string(status) + " " + std::string(http::reason(status)) + "\n"};
}
