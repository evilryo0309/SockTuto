#pragma once
#include <poll.h>

#include <chrono>

using Clock = std::chrono::steady_clock;

// True once `fd` has something to read, false when the deadline passes first.
inline bool ready_by(int fd, Clock::time_point deadline) {
    const auto left = std::chrono::ceil<std::chrono::milliseconds>(deadline - Clock::now());
    pollfd wait{.fd = fd, .events = POLLIN, .revents = 0};
    return left.count() > 0 && poll(&wait, 1, static_cast<int>(left.count())) > 0;
}
