CXX ?= g++
CXXFLAGS ?= -O2 -g
FLAGS = -std=c++23 -Wall -Wextra -Wpedantic -Wshadow -Wconversion -Werror -pthread $(SANITIZE:%=-fsanitize=% -fno-sanitize-recover=all)
BUILD = build$(SANITIZE:%=-%)
PROGRAM = siteserver$(SANITIZE:%=-%)
OBJECTS = $(patsubst src/%.cpp,$(BUILD)/%.o,$(wildcard src/*.cpp))

.PHONY: all run test clean
all: $(PROGRAM)

$(PROGRAM): $(OBJECTS)
	$(CXX) $(FLAGS) $(CXXFLAGS) -o $@ $^

$(BUILD)/%.o: src/%.cpp | $(BUILD)
	$(CXX) $(FLAGS) $(CXXFLAGS) -MMD -MP -c -o $@ $<

$(BUILD):
	mkdir -p $@

run: all
	./$(PROGRAM)

test: all
	SITESERVER=$(CURDIR)/$(PROGRAM) python3 -B -m unittest discover -s tests

clean:
	rm -rf build build-* siteserver siteserver-*

-include $(OBJECTS:.o=.d)
