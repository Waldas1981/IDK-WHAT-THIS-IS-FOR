CC ?= gcc
CFLAGS ?= -Wall -Wextra -Werror -std=c11

build/app: src/main.c | build
	$(CC) $(CFLAGS) -o $@ $<

build:
	mkdir -p build

.PHONY: test
test: build/app
	./build/app --test
