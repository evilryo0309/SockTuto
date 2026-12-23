CXX ?= g++
CXXFLAGS ?= -O2 -g
FLAGS = -std=c++23 -Wall -Wextra -Wpedantic -Wshadow -Wconversion -Werror -pthread $(SANITIZE:%=-fsanitize=%)
BUILD = build$(SANITIZE:%=-%)
PROGRAM = $(if $(SANITIZE),$(BUILD)/siteserver,siteserver)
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
	rm -rf build build-* siteserver

-include $(OBJECTS:.o=.d)
