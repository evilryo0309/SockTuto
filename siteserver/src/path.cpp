#include "path.hpp"

#include <algorithm>
#include <array>
#include <ranges>
#include <utility>

namespace path {
namespace {

constexpr std::string_view hex = "0123456789ABCDEF";

int hex_value(char c) {
    if (c >= 'a' && c <= 'f') c = static_cast<char>(c - ('a' - 'A'));
    const auto at = hex.find(c);
    return at == std::string_view::npos ? -1 : static_cast<int>(at);
}

std::expected<std::string, http::Status> decode(std::string_view text) {
    std::string out;
    for (std::size_t i = 0; i < text.size(); ++i) {
        char c = text[i];
        if (c == '%') {
            const int high = i + 2 < text.size() ? hex_value(text[i + 1]) : -1;
            const int low = i + 2 < text.size() ? hex_value(text[i + 2]) : -1;
            if (high < 0 || low < 0) return std::unexpected(400);
            c = static_cast<char>(high * 16 + low);
            i += 2;
        }
        const auto byte = static_cast<unsigned char>(c);
        if (byte < 0x20 || byte == 0x7f) return std::unexpected(400);
        out += c;
    }
    return out;
}

std::string extension(std::string_view file) {
    const auto dot = file.rfind('.');
    if (dot == std::string_view::npos || file.find('/', dot) != std::string_view::npos) return {};
    std::string out(file.substr(dot));
    std::ranges::transform(out, out.begin(), [](char c) { return c >= 'A' && c <= 'Z' ? static_cast<char>(c + 32) : c; });
    return out;
}

}

std::expected<Inside, http::Status> resolve(std::string_view requested) {
    const auto decoded = decode(requested);
    if (!decoded) return std::unexpected(decoded.error());

    Inside inside{.file = {}, .folder = decoded->ends_with('/')};
    bool hidden = false;
    for (const auto part : std::views::split(*decoded, '/')) {
        const std::string_view name(part);
        if (name.empty() || name == ".") continue;
        if (name == "..") return std::unexpected(403);
        hidden |= name.starts_with('.');
        if (!inside.file.empty()) inside.file += '/';
        inside.file += name;
    }
    if (hidden) return std::unexpected(404);
    return inside;
}

std::string to_url(std::string_view file) {
    constexpr std::string_view plain = "/-._~";
    std::string out = "/";
    for (const char c : file) {
        const auto byte = static_cast<unsigned char>(c);
        if ((c >= '0' && c <= '9') || (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') || plain.contains(c)) {
            out += c;
        } else {
            out += '%';
            out += hex[byte >> 4];
            out += hex[byte & 15];
        }
    }
    return out;
}

std::string_view content_type(std::string_view file) {
    using Row = std::pair<std::string_view, std::string_view>;
    static constexpr std::array types{
        Row{".html", "text/html; charset=utf-8"},
        Row{".css", "text/css; charset=utf-8"},
        Row{".js", "text/javascript; charset=utf-8"},
        Row{".json", "application/json"},
        Row{".txt", "text/plain; charset=utf-8"},
        Row{".svg", "image/svg+xml"},
        Row{".png", "image/png"},
        Row{".jpg", "image/jpeg"},
        Row{".jpeg", "image/jpeg"},
        Row{".gif", "image/gif"},
        Row{".webp", "image/webp"},
        Row{".ico", "image/x-icon"},
        Row{".woff2", "font/woff2"},
        Row{".pdf", "application/pdf"},
    };
    const auto kind = extension(file);
    const auto found = std::ranges::find(types, kind, &Row::first);
    return found == types.end() ? "application/octet-stream" : found->second;
}

bool is_php(std::string_view file) { return extension(file) == ".php"; }

}
