UUID      := macshot@fineanmol
EXT_DIR   := $(HOME)/.local/share/gnome-shell/extensions/$(UUID)
BINDIR    := $(HOME)/.local/bin
DBUS_DIR  := $(HOME)/.local/share/dbus-1/services
APP_ID    := io.github.fineanmol.Macshot
ROOT      := $(abspath .)

.PHONY: all schemas check test install uninstall nested-shell logs try

all: schemas

schemas:
	glib-compile-schemas --strict extension/schemas

check:
	sh tests/extension/syntax.sh
	find app -name '*.py' -print0 | xargs -0 python3 -m py_compile
	python3 -m py_compile app/macshot-app

test: schemas
	gjs -m tests/extension/run.js
	cd app && GSETTINGS_SCHEMA_DIR=$(ROOT)/extension/schemas python3 -m unittest discover -s ../tests/app -t .. -v

install: schemas
	mkdir -p $(dir $(EXT_DIR)) $(BINDIR) $(DBUS_DIR)
	ln -sfn $(ROOT)/extension $(EXT_DIR)
	ln -sf $(ROOT)/app/macshot-app $(BINDIR)/macshot-app
	sed 's|@BINDIR@|$(BINDIR)|' app/data/$(APP_ID).service.in > $(DBUS_DIR)/$(APP_ID).service
	@echo "Installed. Log out/in (Wayland) then: gnome-extensions enable $(UUID)"

uninstall:
	-gnome-extensions disable $(UUID)
	rm -f $(EXT_DIR) $(BINDIR)/macshot-app $(DBUS_DIR)/$(APP_ID).service

nested-shell: try

logs:
	journalctl --user -f -o cat /usr/bin/gnome-shell

try:
	bash tests/try-nested.sh
