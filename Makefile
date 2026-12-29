# GoldHEN plugin build. Windows users can run build.bat.
TARGET    := NEWYORKGOONER_CUSA15698_0114.prx
LOCAL_NAME := NEWYORKGOONER_CUSA15698_0114
TOOLCHAIN := $(if $(OO_PS4_TOOLCHAIN),$(OO_PS4_TOOLCHAIN),toolchain/OpenOrbis-PS4Toolchain)
PROJDIR   := src
INTDIR    := build

LIBS   := -lSceLibcInternal -lkernel -lSceSysmodule -lGoldHEN_Hook
CFILES := $(wildcard $(PROJDIR)/*.c)
OBJS   := $(patsubst $(PROJDIR)/%.c,$(INTDIR)/%.o,$(CFILES))

CFLAGS  := --target=x86_64-pc-freebsd12-elf -fPIC -funwind-tables -c -O2 -mstackrealign \
           -isysroot $(TOOLCHAIN) -isystem $(TOOLCHAIN)/include -I$(PROJDIR)
LDFLAGS := -m elf_x86_64 -pie --script $(TOOLCHAIN)/link.x -e _init --eh-frame-hdr \
           -L$(TOOLCHAIN)/lib $(LIBS)
CRTPRX  := $(TOOLCHAIN)/lib/crtprx.o
HOST_CC ?= cc

UNAME_S := $(shell uname -s)
ifeq ($(UNAME_S),Linux)
  CC   := clang
  LD   := ld.lld
  CDIR := linux
endif
ifeq ($(UNAME_S),Darwin)
  CC   := clang
  LD   := ld.lld
  CDIR := macos
endif

all: $(TARGET)

$(INTDIR):
	@mkdir -p $(INTDIR)

$(INTDIR)/%.o: $(PROJDIR)/%.c | $(INTDIR)
	$(CC) $(CFLAGS) -o $@ $<

$(TARGET): $(OBJS)
	$(LD) $(OBJS) $(CRTPRX) -o $(INTDIR)/$(LOCAL_NAME).elf $(LDFLAGS)
	$(TOOLCHAIN)/bin/$(CDIR)/create-fself -in=$(INTDIR)/$(LOCAL_NAME).elf -out=$(INTDIR)/$(LOCAL_NAME).oelf --lib=$(TARGET) --paid 0x3800000000000011

test: | $(INTDIR)
	$(HOST_CC) -std=c11 -Wall -Wextra -Werror tests/protection.c -o $(INTDIR)/protection_test
	./$(INTDIR)/protection_test
	$(HOST_CC) -std=c11 -Wall -Wextra -Werror tests/ui_selectors.c -o $(INTDIR)/ui_selectors_test
	./$(INTDIR)/ui_selectors_test
	$(HOST_CC) -std=c11 -Wall -Wextra -Werror tests/config.c -o $(INTDIR)/config_test
	./$(INTDIR)/config_test
	$(HOST_CC) -std=c11 -Wall -Wextra -Werror tests/honor.c -o $(INTDIR)/honor_test
	./$(INTDIR)/honor_test

clean:
	rm -rf $(INTDIR) $(TARGET)

.PHONY: all clean test
