BLOOD ?= .build/toolchain/blood
BLOOD_JOBS ?= 3
export BLOOD_JOBS
export BLOOD_TOOLCHAIN := local
export BLOOD_TOOLCHAIN_AUTO := 0
BIN := .build/forel
# Tests are not part of the app, so changing one does not rebuild it.
SOURCES := $(shell find apps/forel packages -type f -name '*.blood' ! -name '*_tests.blood') workspace.blood
.PHONY: all fetch bootstrap prepare build dev check test test-native test-pty test-live snapshots demo run bench
all: build

# The only step that downloads: the Blood sources and its compiler.
fetch:
	@sh tools/fetch.sh

bootstrap:
	sh tools/bootstrap.sh

prepare:
	sh tools/prepare.sh
	@if [ "$(BLOOD)" = .build/toolchain/blood ] && ! cmp -s pkg/.revision .build/toolchain/.revision; then sh tools/bootstrap.sh; fi

# Which compiler and libraries made the binaries. Checked every time, but the
# file only changes when they do.
# Blood leaves an output alone that would not change, hence the touch below.
TOOLS := .build/.tools
$(TOOLS): prepare
	@mkdir -p .build
	@sh tools/stamp.sh "$(BLOOD)" $@

$(BIN): $(SOURCES) $(TOOLS) Makefile
	$(BLOOD) build forel.main -o $@
	@touch $@

# What the app looks for beside itself.
HELPERS := forel-finder
ifeq ($(shell uname -s),Darwin)
HELPERS += forel-spell forel-guard
.build/forel-spell: packages/terminal/macos/spell.m
	mkdir -p .build
	$(CC) -Os -Wall -Wextra -fobjc-arc -framework AppKit -framework NaturalLanguage $< -o $@

# Stops voice when the screen locks.
.build/forel-guard: packages/terminal/macos/guard.c
	mkdir -p .build
	$(CC) -Os -Wall -Wextra -framework CoreGraphics -framework CoreFoundation $< -o $@
endif

# Developer terms that spelling accepts. The app reads them beside itself.
WORDS := words
.PHONY: words
words:
	@sh tools/stage.sh packages/terminal/words .build/forel-words

.PHONY: pets
pets:
	@sh tools/stage.sh assets/pets .build/forel-pets

.build/forel-finder: $(TOOLS) workspace.blood Makefile
	$(BLOOD) build bfd.main -o $@
	@touch $@

BESIDE := $(HELPERS:%=.build/%) $(WORDS) pets
build: $(BIN) $(BESIDE)

# What an installation consists of, all in one folder. docs/development.md names the same
# files, and tests/regress_voice.py runs a copy that has nothing else.
SHIPPED := forel $(HELPERS) forel-words forel-pets
.PHONY: shipped install uninstall clean distclean
shipped:
	@printf '%s\n' $(SHIPPED)

# Those files go to PREFIX/lib/forel, and PREFIX/bin/forel links to the app.
# Nothing else is written. DESTDIR stages a package.
PREFIX ?= $(HOME)/.local
# The shell takes both from the environment, so no character in them is read as code.
export PREFIX DESTDIR
install: build
	@sh tools/install.sh "$$DESTDIR$$PREFIX" $(SHIPPED)

uninstall:
	@FOREL_PREFIX="$$DESTDIR$$PREFIX" sh install.sh --uninstall

# What a build makes. The compiler and anything else in .build stay.
clean:
	rm -rf $(BIN) .build/forel-dev $(HELPERS:%=.build/%) .build/forel-words .build/forel-pets
	rm -rf $(TOOLS) .build/replaced .build/lint.log .build/bootstrap.* .build/libs.*

# All of .build and the libraries from Blood. A std-store may be read-only.
distclean:
	@if [ -d .build ]; then chmod -R u+rwX .build; fi
	rm -rf .build
	@if [ -f pkg/.revision ]; then rm -rf pkg; fi

dev: prepare $(BESIDE)
	$(BLOOD) build --dev forel.main -o .build/forel-dev

check: prepare
	$(BLOOD) --all-errors check packages apps/forel apps/web

test-native: prepare
	$(BLOOD) test packages/workspace packages/codex packages/transcript packages/ui packages/critters packages/terminal apps/forel

.PHONY: test-behavior
test-behavior: build
	python3 tests/behavior.py $(BIN)

# Scripted app-servers in a pseudo-terminal, in this order.
PTY := composer reading preview panes side workspace feedback media painting gifs spelling voice parity usage
define line


endef
test-pty: build test-behavior
	$(foreach t,$(PTY),python3 tests/$(t).py $(BIN)$(line))
	@for t in tests/regress_*.py; do python3 $$t $(BIN) || exit 1; done

test-live: build
	python3 tests/handshake.py $(BIN)

# Each needs the installed Codex CLI. The target is test- and the first word.
LIVE := agents_live turns_live parity_live approvals_live side_live questions_live review_interrupt
LIVE_TARGETS := $(foreach t,$(LIVE),test-$(firstword $(subst _, ,$(t))))
.PHONY: $(LIVE_TARGETS) test-appkit
$(LIVE_TARGETS): test-%: build
	python3 tests/$(filter $*_%,$(LIVE)).py $(BIN)

test-appkit: build
	python3 tests/spelling.py $(BIN) --native

test: lint check test-native test-pty

snapshots: build
	python3 tests/workspace.py $(BIN) --update

run: build
	$(BIN)

demo: build
	$(BIN) --demo

bench: build
	python3 tests/bench.py $(BIN)

# The website runs the workspace itself, built for WebAssembly. Linking needs
# wasm-ld, which comes with `brew install lld`, or name one in BLOOD_WASM_LD.
# Visitors download it, so size counts. wasm-opt comes with `brew install binaryen`.
WASM_OPT ?= wasm-opt
WASM_FLAGS := -Oz --enable-simd --enable-bulk-memory --enable-sign-ext --enable-nontrapping-float-to-int --enable-mutable-globals
.PHONY: site serve-site test-site
site: prepare
	$(BLOOD) build web --cdylib --target wasm32-unknown-unknown --opt=z -o site/forel.wasm
	@if command -v $(WASM_OPT) >/dev/null; then $(WASM_OPT) $(WASM_FLAGS) site/forel.wasm -o site/forel.wasm; \
	else echo "Install binaryen for a smaller and faster site/forel.wasm"; fi
	@chmod 644 site/forel.wasm

# The bundle and the page together, in Node.
test-site: site
	node tests/site_bridge.mjs

serve-site:
	python3 tools/serve_site.py

.PHONY: audit lint lint-blood lint-python format
RUFF := uvx ruff@0.17.8
audit: $(BIN) test-behavior
	python3 tools/audit.py

lint: lint-blood lint-python

# Advice alone exits 0, so look for the line that says there is none as well.
lint-blood: prepare
	@mkdir -p .build
	@$(BLOOD) lint packages apps/forel apps/web >.build/lint.log 2>&1; code=$$?; cat .build/lint.log; \
		[ $$code = 0 ] || exit $$code; grep -q '^ok: 0 lint findings' .build/lint.log

lint-python:
	$(RUFF) check tests tools
	$(RUFF) format --check tests tools

format:
	$(RUFF) check --select I --fix tests tools
	$(RUFF) format tests tools
