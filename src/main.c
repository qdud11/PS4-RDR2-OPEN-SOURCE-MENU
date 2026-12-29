#include <GoldHEN/Common.h>   // orbis libkernel, goldhen (proc_info), detour api
#include <GoldHEN/HDE64.h>
#include <stdarg.h>
#include "offsets.h"
#include "natives.h"
#include "ui.h"
#include "features.h"
#include "config.h"

#ifndef attr_public
#define attr_public __attribute__((visibility("default")))
#endif

attr_public const char *g_pluginName    = "NEWYORKGOONER";
attr_public const char *g_pluginDesc    = "RDR2 NEWYORKGOONER";
attr_public const char *g_pluginAuth    = "ricardoofnl";
attr_public uint32_t    g_pluginVersion = 0x00000100;

uint64_t g_base = 0;   // running eboot base, referenced by ui.c and features.c

#define HOOK_PAGE_SIZE   0x4000u
#define HOOK_MIN_PATCH   14u   // ff 25 00 00 00 00 + abs64
#define HOOK_SAVE_MAX    32u

typedef struct {
    uint64_t       target;
    void          *stub;
    void          *stub_map;      // mmap pointer to unmap, null when using static buffer
    size_t         stub_map_size;
    unsigned char  saved[HOOK_SAVE_MAX];
    size_t         patch_len;
    int            installed;
} InlineHook;

static InlineHook g_hook;
static int        g_hooked = 0;
static unsigned   g_lastFrame = 0;
static int        s_tickLogged = 0;
static volatile int s_inHook = 0;
static unsigned   s_tickCalls = 0;
static unsigned   s_frameTicks = 0;
static unsigned   s_nextLogFrame = 0;

typedef void (*SysUtilNotifyTextFn)(int, const char *);
static SysUtilNotifyTextFn s_notifyText = 0;
static int s_sysUtilResolved = 0;

static void notify_system(const char *msg) {
    if (!msg) return;
    if (!s_sysUtilResolved) {
        int handle = 0;
        s_sysUtilResolved = 1;
        if (sys_dynlib_load_prx("libSceSysUtil.sprx", &handle) < 0 || !handle) return;
        if (sys_dynlib_dlsym(handle, "sceSysUtilSendSystemNotificationWithText",
                             (void *)&s_notifyText) < 0 || !s_notifyText) return;
    }
    if (s_notifyText) s_notifyText(222, msg);
}

typedef void (*get_player_ped_t)(NativeCtx *);

static void plugin_log(const char *message) {
    char line[192];
    snprintf(line, sizeof line, "[NEWYORKGOONER] %s", message ? message : "(null)");
    sys_sdk_cmd(GOLDHEN_SDK_CMD_KLOG, line);
    printf("%s\n", line);
}

static void plugin_logf(const char *fmt, ...) {
    char msg[160];
    va_list ap;
    va_start(ap, fmt);
    vsnprintf(msg, sizeof msg, fmt, ap);
    va_end(ap);
    plugin_log(msg);
}

static void log_bytes(const char *label, const unsigned char *p, size_t n) {
    char msg[160];
    int used = snprintf(msg, sizeof msg, "%s", label);
    for (size_t i = 0; i < n && used > 0 && used + 3 < (int)sizeof msg; i++)
        used += snprintf(msg + used, sizeof msg - used, " %02x", p[i]);
    plugin_log(msg);
}

static size_t measure_patch_len(uint64_t addr) {
    size_t len = 0;
    for (int guard = 0; len < HOOK_MIN_PATCH && guard < 16; guard++) {
        hde64s hs;
        memset(&hs, 0, sizeof hs);
        unsigned int n = hde64_disasm((const void *)(addr + len), &hs);
        if (hs.flags & (F_ERROR | F_ERROR_OPCODE | F_ERROR_LENGTH | F_ERROR_LOCK | F_ERROR_OPERAND) || n == 0) {
            plugin_logf("hde64 failed at +%u flags=0x%x n=%u",
                        (unsigned)len, (unsigned)hs.flags, n);
            return 0;
        }
        len += n;
        if (len > HOOK_SAVE_MAX) {
            plugin_log("patch length exceeds saved buffer");
            return 0;
        }
    }
    return len >= HOOK_MIN_PATCH ? len : 0;
}

// 14-byte absolute indirect jump; clobbers no registers or flags
static void write_indirect_jmp(unsigned char *dst, uint64_t addr) {
    dst[0] = 0xFF; dst[1] = 0x25;
    dst[2] = dst[3] = dst[4] = dst[5] = 0x00;
    memcpy(dst + 6, &addr, sizeof addr);
}

static void *alloc_exec_memory(const char *tag) {
    void *p = 0;
    int rc = sceKernelMmap(0, HOOK_PAGE_SIZE, VM_PROT_ALL, 0x1000 | 0x2, -1, 0, &p);
    plugin_logf("mmap %s rc=0x%x ptr=%p", tag, (unsigned)rc, p);
    if (rc == 0 && p) {
        g_hook.stub_map = p;
        g_hook.stub_map_size = HOOK_PAGE_SIZE;
        return p;
    }

    // second try: anon without private
    p = 0;
    rc = sceKernelMmap(0, HOOK_PAGE_SIZE, VM_PROT_ALL, 0x1000, -1, 0, &p);
    plugin_logf("mmap %s-alt rc=0x%x ptr=%p", tag, (unsigned)rc, p);
    if (rc == 0 && p) {
        g_hook.stub_map = p;
        g_hook.stub_map_size = HOOK_PAGE_SIZE;
        return p;
    }

    return 0;
}

static int install_hook(uint64_t target, void *hook) {
    memset(&g_hook, 0, sizeof g_hook);
    g_hook.target = target;

    const unsigned char *code = (const unsigned char *)(uintptr_t)target;
    log_bytes("target bytes", code, 16);
    plugin_logf("target=%p hook=%p", (void *)(uintptr_t)target, hook);

    size_t len = measure_patch_len(target);
    plugin_logf("instruction patch len=%u", (unsigned)len);
    if (!len) return 0;

    void *stub = alloc_exec_memory("stub");
    if (!stub) {
        plugin_log("no executable memory for stub");
        return 0;
    }

    memcpy(g_hook.saved, code, len);
    memcpy(stub, g_hook.saved, len);
    write_indirect_jmp((unsigned char *)stub + len, target + len);
    g_hook.stub = stub;
    g_hook.patch_len = len;

    uint64_t page = target & ~(uint64_t)(HOOK_PAGE_SIZE - 1);
    int rc = sceKernelMprotect((void *)(uintptr_t)page, HOOK_PAGE_SIZE, VM_PROT_ALL);
    plugin_logf("mprotect target rc=0x%x page=%p", (unsigned)rc, (void *)(uintptr_t)page);
    if (rc != 0) {
        rc = sceKernelMprotect((void *)(uintptr_t)target, len, VM_PROT_ALL);
        plugin_logf("mprotect raw rc=0x%x", (unsigned)rc);
        if (rc != 0) return 0;
    }

    unsigned char patch[HOOK_SAVE_MAX];
    memcpy(patch, g_hook.saved, len);
    write_indirect_jmp(patch, (uint64_t)(uintptr_t)hook);
    for (size_t i = HOOK_MIN_PATCH; i < len; i++) patch[i] = 0x90;
    memcpy((void *)(uintptr_t)target, patch, len);

    g_hook.installed = 1;
    g_hooked = 1;
    plugin_logf("hook installed stub=%p len=%u", stub, (unsigned)len);
    return 1;
}

static void uninstall_hook(void) {
    if (!g_hook.installed) return;
    uint64_t page = g_hook.target & ~(uint64_t)(HOOK_PAGE_SIZE - 1);
    if (sceKernelMprotect((void *)(uintptr_t)page, HOOK_PAGE_SIZE, VM_PROT_ALL) == 0)
        memcpy((void *)(uintptr_t)g_hook.target, g_hook.saved, g_hook.patch_len);
    if (g_hook.stub_map)
        sceKernelMunmap(g_hook.stub_map, g_hook.stub_map_size);
    g_hook.installed = 0;
    g_hooked = 0;
}

static uint64_t s_fpsStart;
static unsigned s_fpsFrames;
static unsigned s_fps;

static unsigned update_fps(void) {
    uint64_t now = (uint32_t)nat_call(g_base, OFF_GET_GAME_TIMER, 0, 0);
    if (!s_fpsStart) {
        s_fpsStart = now;
        return s_fps;
    }
    s_fpsFrames++;
    uint64_t elapsed = now - s_fpsStart;
    if (elapsed >= 1000) {
        s_fps = (unsigned)(((uint64_t)s_fpsFrames * 1000) / elapsed);
        s_fpsFrames = 0;
        s_fpsStart = now;
    }
    return s_fps;
}

static int target_version(const char *version) {
    return version && (strcmp(version, "01.14") == 0 || strcmp(version, "1.14") == 0);
}

// per-frame tick on the script thread: the game calls GET_PLAYER_PED constantly, we gate it
// down to once per rendered frame with GET_FRAME_COUNT, then run input, menu and the toggles.
static void hk_tick(NativeCtx *ctx) {
    ((get_player_ped_t)g_hook.stub)(ctx);   // let the original fill ctx->ret first
    if (__sync_lock_test_and_set(&s_inHook, 1)) return;
    s_tickCalls++;

    unsigned f = (unsigned)nat_call(g_base, OFF_GET_FRAME_COUNT, 0, 0);
    if (f != g_lastFrame) {
        g_lastFrame = f;
        s_frameTicks++;
        if (!s_tickLogged) {
            s_tickLogged = 1;
            plugin_log("first GET_PLAYER_PED hook frame reached; auto-opening menu");
            notify_system("NEWYORKGOONER active - R1+Circle");
            ui_force_open();
        } else {
            ui_toggle_open_with_r1_o();
        }
        ui_draw_fps_counter(update_fps());
        if (ui_is_open()) ui_tick();
        features_apply_all(g_base);

        if (s_frameTicks == 2 || s_frameTicks == 30 || s_frameTicks >= s_nextLogFrame) {
            if (s_frameTicks == 2) s_nextLogFrame = 120;
            else if (s_frameTicks == 30) s_nextLogFrame = 300;
            else s_nextLogFrame += 300;
            plugin_logf("tick calls=%u frames=%u f=%u open=%d ped=%u",
                        s_tickCalls, s_frameTicks, f, ui_is_open(),
                        ctx->ret ? *(unsigned *)ctx->ret : 0);
        }
    }
    __sync_lock_release(&s_inHook);
}

int32_t module_start(size_t argc, const void *args) {
    struct proc_info pi;
    char detail[160];
    int rc;
    (void)argc;
    (void)args;
    memset(&pi, 0, sizeof pi);
    plugin_log("module_start entered");

    rc = sys_sdk_proc_info(&pi);
    if (rc != 0) {
        snprintf(detail, sizeof detail, "proc_info failed rc=%d", rc);
        plugin_log(detail);
        return 0;
    }
    snprintf(detail, sizeof detail, "proc title=%.15s version=%.5s base=0x%llx",
             pi.titleid, pi.version, (unsigned long long)pi.base_address);
    plugin_log(detail);

    if (strcmp(pi.titleid, GAME_TITLEID) != 0) {
        plugin_log("title mismatch");
        return 0;
    }
    if (!target_version(pi.version)) {
        plugin_log("version mismatch");
        return 0;
    }
    if (pi.base_address == 0) {
        plugin_log("zero process base address");
        return 0;
    }
    if (!OFF_GET_PLAYER_PED || !OFF_GET_FRAME_COUNT || !OFF_GET_GAME_TIMER || !OFF_DRAW_RECT ||
        !OFF_VAR_STRING || !OFF__BG_DISPLAY_TEXT || !OFF_IS_CONTROL_PRESSED ||
        !OFF_IS_DISABLED_CONTROL_PRESSED || !OFF_IS_DISABLED_CONTROL_JUST_PRESSED ||
        !OFF_DISABLE_CONTROL_ACTION || !OFF_SET_INPUT_EXCLUSIVE) {
        plugin_log("required menu native offset missing");
        return 0;
    }

    g_base = pi.base_address;
    ui_set_root(features_build_root);
    config_load();
    plugin_log("native offsets accepted; installing frame hook");

    if (!install_hook(g_base + OFF_GET_PLAYER_PED, (void *)hk_tick)) {
        plugin_log("hook installation failed");
        return 0;
    }
    plugin_log("hook installed; menu toggle is R1+Circle");
    notify_system("RDR2 NEWYORKGOONER loaded");
    return 0;
}

int32_t module_stop(size_t argc, const void *args) {
    (void)argc;
    (void)args;
    if (g_hooked) uninstall_hook();
    return 0;
}
