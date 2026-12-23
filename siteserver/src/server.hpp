#pragma once
#include <cstdint>
#include <thread>
#include <vector>

#include "handle.hpp"
#include "site.hpp"

// Listens on this machine only. A fixed number of threads each take one connection at a time and close it after the reply.
class Server {
public:
    Server(const Site& site, std::uint16_t port);
    ~Server();

    std::uint16_t port() const { return port_; }

private:
    void work() const;
    void serve(int connection) const;

    const Site& site_;
    Handle listener_;
    std::uint16_t port_ = 0;
    std::vector<std::jthread> workers_;
};
