# Fastboot-flash lock RE — opening `fastboot flash` on the unlocked chain

> ✅ **2026-12-21 — RESOLVED & HARDWARE-CONFIRMED. See F13.**
> The real gate is the command-restriction predicate `FUN_41e0de20` (F11). Patching
> its prologue to `movs r0,#0; bx lr` (return 0 = "never restricted") in the LK
> portion of the Kaeru image — built as `lidar-kaeru-gatefix.bin`
> (sha `4e96cd6f`), 3 bytes over proven `9f2b9148` — opens flashing. Flashed to
> expdb (region-only, read-back verified), cold-boots to rainbow intact, and
> `fastboot flash recovery <twrp>` now writes to swdl with OKAY. **This is the
> fix that is live in expdb today.**
>
> ⚠️ **The sec=0 fix (F7/F8) was DEPLOYED, TESTED, and FAILED** (see F10) — the gate
> is NOT the per-command `security_enabled` flag. F7/F8/F9 are kept below as the
> disproven trail; F10→F13 are the correct chain.


> Working notes, started 2026-12-21. Goal: make `fastboot flash` work on the
> **proven** Kaeru (`9f2b9148`, the build that cold-boots to rainbow) so we can
> flash swdl/boot/system over the **fast, reliable fastboot channel** instead of
> the flaky 12 Mbps BootROM-DA link (which stalls mid-transfer).
>
> **Rule for this effort (learned the hard way): inspect the WHOLE chain, do not
> stop at the first finding.** The `vfix` build broke cold-boot fastboot by
> hooking the wrong thing (amzn_image_verify) and shipping it. Map every gate
> first; design the minimal hook last; never leave an unproven Kaeru in expdb.

## The problem (observed on hardware, 2026-12-21)

- Device cold-boots to unlocked fastboot (rainbow). `fastboot getvar` works:
  `kaeru-version 2.0.0`, `product LIDAR`, `secure: yes`, `unlock_status: false`,
  `current-slot: b`.
- `fastboot getvar partition-size:swdl` → `FAILED (remote: 'invisible on locked device.')`
- `fastboot flash recovery <twrp>` → download OK (0.5 s, fast!), then
  `Writing 'recovery' FAILED (remote: 'the command you input is restricted on locked hw')`.
- `fastboot flashing unlock_critical` and `fastboot oem unlock` → also
  `restricted on locked hw`.
- So the **download path is fast and reliable**; only the **write** is gated by a
  hardware-lock check inside stock LK's flash command that the current Kaeru does
  NOT neuter. `unlock_status:false`/`secure:yes` = signature-bypass unlock, not an
  official flag flip — the hw-lock check reads that state, not Kaeru's forced
  UNLOCK_CHECK.

## Chain + assets (all present locally)

| Stage | Artifact | Source |
| --- | --- | --- |
| Preloader (boot0) | `lidar-unlock-artifacts/lidar_2019_preloader_downgrade_boot0.bin` (4 MiB, 2019) | — |
| (live preloader dump) | `eplus2-newunit/local/device/preloader-from-sram.bin` (146 KiB) | — |
| Koboreru (tee1) | `lidar-unlock-artifacts/tee-payload-lidar.img` (`188d732d`) | `unlock-ref/amonet-koboreru` |
| Kaeru (expdb) | `lidar-unlock-artifacts/lidar-kaeru.bin` (`9f2b9148`) | `unlock-ref/kaeru` |
| Stock LK | `eplus2-newunit/local/device/lk_a.bin` = `lk_b.bin` (1 MiB) | binary only |

- **lidar's LK IS the cupcake MT8516 build**, and lidar/cupcake share the Kaeru
  board `board-mt8516-common.c`. So lidar's `lk_a.bin` is itself the "working
  cupcake example" for LK RE; cupcake's board header is `mt8516-cupcake.h`.
- LK load: base `0x41E00000`, code at file offset `0x200`
  (file_off = vaddr − 0x41E00000 + 0x200). Thumb-2.

## Key strings located in LK (`lk_a.bin`)

| String | file off | vaddr |
| --- | --- | --- |
| `restricted on locked hw\0` | `0x2D82D` | `0x41E2D62D` |
| `[Cmd process]-[buf:%s]-[lenBuf:%s]\n` | `0x2D845` | `0x41E2D645` |
| `restricted on locked hw oem flags …` | `0x2E0F6` | `0x41E2DEF6` |

- The lock string is loaded via a **MOVW/MOVT pair** (no literal-pool word ref;
  a naive linear capstone sweep desynced and found nothing). Using Ghidra
  headless auto-analysis to resolve the xref properly.

## Findings (append as we go)

### F0 — baseline (above): fastboot write blocked by `restricted on locked hw`, a stock-LK hw-lock check Kaeru doesn't yet neuter. Download path is fine.

### F1 — Kaeru's COMPLETE hook set on the mt8516 board (`board/amazon/board-mt8516-common.c`, shared by cupcake + lidar)

From `cmd_hooks`/init (lines ~536–572). These are everything Kaeru patches:

- `FORCE_RETURN(UNLOCK_CHECK_FUNC_ADDR 0x41E01B6C, 1)` — LK's unlock gate → "unlocked".
- `FORCE_RETURN(SELINUX_CMDLINE_FUNC_ADDR, 0)`, `FORCE_RETURN(VERITY_CMDLINE_FUNC_ADDR, 0)`.
- `NOP(FB_FLASH_CMD_REGISTER_CALLER 0x41E1D112, 2)` + erase/reboot/reboot-bl/set_active/idme
  registrations — unregisters stock fastboot cmds so Kaeru's wrappers take over.
- `fastboot_register`: `flash:`→`cmd_flash_wrapper`, `erase:`→`cmd_erase_wrapper`,
  `reboot`, `flashing unlock_critical`/`lock_critical`, `set_active:`,
  `oem print-bcb`/`reload-bcb`.
- `PATCH_CALL`: get_active_slot, fastboot_init_hook, get_boot_part_hook,
  bootimg_cmdline_hook, **real_boot_mode_select** (the misc/keys fastboot entry).
- **NO patch of `get_dl_policy` / `get_vfy_policy` / any download-security policy.** ← the gap

`cmd_flash_wrapper` (lines 193–209): redirects `recovery`→swdl, `lk*`→bootloader part,
blocks `is_partition_protected` set {lk,lk_a,lk_b,tee1,preloader,misc}; else calls stock
`cmd_flash` (`FB_CMD_FLASH_FUNC_ADDR 0x41E1E5B1`). swdl is NOT protected — so the wrapper
passes it through; the refusal comes from INSIDE stock `cmd_flash`.

### F2 — the gap: stock `cmd_flash` has its own security/download-policy gate

`UNLOCK_CHECK` (forced to 1) governs the *unlock state* for booting, but stock `cmd_flash`
separately consults a **download-policy** check that emits `restricted on locked hw`. Kaeru
never neuters it, so every `fastboot flash`/`erase`/`unlock_critical`/`oem unlock` is refused
(`secure: yes` + `unlock_status: false` = the hw/efuse-locked state it reads).

### F3 — the fix pattern (from the WORKING sibling boards)

`board/xiaomi/board-begonia.c` does exactly this, and names the functions:
- `get_vfy_policy` → `FORCE_RETURN(addr, 0)` — skips cert verification for all images.
- **`get_dl_policy`** → `FORCE_RETURN(addr, 0)` — *"would normally restrict fastboot
  downloads/flashing based on security policy. Force it to return 0 … allow unrestricted
  flashing."* ← this is almost certainly our `restricted on locked hw` gate.

It locates them with `SEARCH_PATTERN(LK_START, LK_END, <prologue bytes>)` (build-specific).
lidar's LK is a different build, so we need lidar's own `get_dl_policy` address (Ghidra).

**Candidate fix:** add `FORCE_RETURN(get_dl_policy_lidar, 0)` to the lidar Kaeru board —
a minimal, flash-only change that does NOT touch boot_mode_select/amzn_image_verify (unlike
the vfix). Still a Kaeru rebuild + expdb reflash (sensitive, user go-ahead), tested with a
same-session rollback to `9f2b9148`.

### F4 — the gate is DISPATCHER-level, not inside `cmd_flash`

On hardware, `flash`, `flashing unlock_critical`, AND `oem unlock` all return the *same*
`restricted on locked hw`. If it were inside `cmd_flash` only `flash` would hit it. So the
refusal comes from the **stock fastboot command dispatcher/processor** (the function that also
carries `[Cmd process]-[buf:%s]-[lenBuf:%s]` at `0x41E2D645`, right after the lock string),
which checks lock state *before* calling any registered handler — Kaeru's `cmd_flash_wrapper`
never even runs.

### F5 — the register ABI: every Kaeru command is registered `security_enabled=1`

`lib/fastboot/fastboot.c:63` — Kaeru's `fastboot_register(prefix, handle, security_enabled)`
thunks to stock LK `CONFIG_FASTBOOT_REGISTER_ADDRESS 0x41E1CBBC` as
`register(prefix, handle, security_enabled, 0)` (note the trailing `0`). The board registers
flash/erase/reboot/unlock_critical/… all with `security_enabled = 1`
(`board-mt8516-common.c:482–491`). Stock LK's dispatcher very likely refuses a
`security_enabled` command on a locked device → `restricted on locked hw`.

**Two candidate fixes (confirm with the dispatcher decompile before choosing):**
1. **Source-only, minimal, no boot-path risk (preferred if valid):** register the flashing
   commands with the security flag cleared — `fastboot_register("flash:", cmd_flash_wrapper, 0)`
   (and erase/set_active). If the dispatcher gate keys on the per-command `security_enabled`
   flag, this skips it with zero binary patching and nothing near boot_mode_select/verify.
2. **FORCE_RETURN the dispatcher's lock predicate to "unlocked/allowed"** (the `get_dl_policy`
   analogue) — needs the lidar address from Ghidra. Heavier; a hook, not a flag.

Either way: a Kaeru rebuild + expdb reflash = SENSITIVE (user go-ahead per write), with a
same-session rollback to `9f2b9148` staged first.

### F6 — the command node + stock registration flags (from `FUN_41e1d060`, stock fastboot init)

`fastboot_register` (`FUN_41e1cbbc`) builds a 24-byte node:
`+0 next · +4 prefix · +8 prefix_len · +0xc security_enabled · +0x10 arg4 · +0x14 handle`.
Stock LK registers (decompiled, `register(name, handler, arg3, arg4)`):

| command | reg caller | arg3 (sec) | arg4 |
| --- | --- | --- | --- |
| flash | `0x41E1D112` (=`FB_FLASH_CMD_REGISTER_CALLER`) | **1** | 1 |
| erase | `0x41E1D126` | **1** | 1 |
| reboot | `0x41E1D13A` | 0 | 0 |
| `flashing unlock_critical` (stock) | — | **0** | 1 |

Kaeru's `fastboot_register` wrapper hardcodes the 4th arg to 0, and the board passes
`security_enabled = 1` for flash/erase/unlock_critical/set_active. So Kaeru's flash node is
`(sec=1, arg4=0)`.

### F7 — CONCLUSION: the gate keys on `security_enabled` (sec) + a hw-lock state separate from UNLOCK_CHECK

Decisive behavioral evidence on the actual locked device (proven `9f2b9148` Kaeru):

| fastboot command | registered sec | result |
| --- | --- | --- |
| `getvar` (kaeru-version, product, slot…) | 0 | **works** |
| `download:` | 0 | works (0.5 s) |
| `flash` / `erase` | 1 | `restricted on locked hw` |
| `flashing unlock_critical` | 1 (Kaeru) | `restricted on locked hw` |
| `oem unlock` | 1 | `restricted on locked hw` |

Every **sec=1** command is refused with the identical string; every **sec=0** command runs.
So the stock dispatcher gate is `if (node->security_enabled && hw_locked()) → "restricted on
locked hw"`, where `hw_locked()` is a fuse/secure-boot predicate **distinct from**
`UNLOCK_CHECK_FUNC_ADDR` (which Kaeru already forces to 1 — that's why forcing it never opened
flash). Clincher: stock LK deliberately registers its own `unlock_critical` as **sec=0** so it
works on locked hw; Kaeru regressed it to sec=1.

> Honesty note: the dispatcher's exact instruction/condition was NOT pinned in the binary —
> Ghidra (12.2, no PyGhidra) never resolved the PC-relative (`ldr+add pc`, offset-in-pool)
> string/GOT references, and manual idiom scans were too noisy. F7 rests on the register ABI
> (statically decompiled, solid) + the complete observed pass/fail set, which together
> determine it. Low residual risk.

### F8 — THE FIX: register Kaeru's flashing commands `sec = 0` (source-only, no boot-path risk)

In `board/amazon/board-mt8516-common.c` (lines ~482–490), change the 3rd arg from `1`→`0` for
the commands that must run on this (hw-locked, signature-bypass-unlocked) device:

```c
fastboot_register("flash:",      cmd_flash_wrapper,   0); // was 1
fastboot_register("erase:",      cmd_erase_wrapper,   0); // was 1
fastboot_register("set_active:", cmd_set_active,      0); // was 1
fastboot_register("flashing unlock_critical", cmd_unlock_critical, 0); // was 1
// reboot/print-bcb/reload-bcb already fine; lock_critical can stay as-is
```

Why this is the right fix (not the `vfix` mistake):
- Pure Kaeru **source** change → rebuild `lidar-kaeru.bin`. No LK binary patching, nothing near
  `boot_mode_select`/`amzn_image_verify` (what vfix broke). Cold-boot fastboot path untouched.
- It mirrors exactly what stock LK does for `unlock_critical` (sec=0 to work on locked hw).
- Safety is still enforced by Kaeru's own `cmd_flash_wrapper` → `is_partition_protected`
  (lk/lk_a/lk_b/tee1/preloader/misc stay blocked; swdl/boot/system allowed). Dropping sec only
  removes the stock *dispatcher* hw-lock gate; Kaeru's partition guard is unchanged.
- Alternative (heavier, not needed): `FORCE_RETURN(hw_lock_predicate, 0)` — but that predicate
  address was never pinned, and the sec=0 route needs no address.

**Deploying = rebuild Kaeru + reflash `expdb` = SENSITIVE (user go-ahead per write).** Stage the
proven `9f2b9148` rollback in the same session; verify cold-boot still reaches rainbow BEFORE
testing a flash; keep swdl (non-boot, backed up) as the first flash target.

### F9 — BUILD REPRODUCIBILITY: the proven Kaeru is NOT reproducible from git (2026-12-21)

Attempting the rebuild surfaced this. Build env confirmed working: `CROSS_COMPILE=arm-none-eabi-`
(Arch GCC 16.2.0, matches the proven objects' `.comment`), `liblk` 3.2.0 + `pyasn1` in a venv,
`./build.sh lidar <lk>` where `<lk>` = `eplus2-newunit/local/device/lk_a.bin` (== `lk_b.bin`;
both are `LK`@0x41E00000, dsz 0x33D38). Builds are deterministic. But:

| source state | result SHA | kaeru payload |
| --- | --- | --- |
| **proven (on device / artifacts)** | `9f2b9148` | 22884 B, `6de5c548` |
| committed `cbd2180` | `c3a7d310` | 22560 B, `bc8fcae1` |
| committed + `-d` (debug) | `78edfea6` | 22560 B |
| current tree (committed + uncommitted `UNLOCK_CHECK→0x41E01B6C`) = **the vfix** | `ec4c6495` | 22568 B |

- The uncommitted `mt8516-lidar.h` change (`UNLOCK_CHECK 0x41E01968 → 0x41E01B6C`) **IS the vfix**
  that broke cold-boot fastboot — reverted it. The proven build uses `UNLOCK_CHECK = 0x41E01968`.
  (Correction to F1: the earlier `0x41E01B6C` read came from the vfix-modified header.)
- Proven's embedded version string is **`2.0.0-g14af1c2-dirty`** → built from a *dirty* tree on
  commit `14af1c2` (the parent of the lidar-port commit). That dev state was never committed; the
  port was cleaned up into `cbd2180`, dropping ~324 B that look like debug logging
  (`Patched %s: %s -> %s` and friends). Proven payload is +324 B over committed.

**Consequence:** a from-source rebuild cannot recreate the exact proven rainbow binary. Two paths:
- **(A) Surgical binary-patch of the proven `9f2b9148`** — flip the 4 `security_enabled` immediates
  (`movs r2,#1`→`#0`) in its kaeru sub-partition for flash/erase/set_active/unlock_critical, in
  place. Keeps the proven rainbow base exactly; only 4 bytes change. Lowest regression risk.
- **(B) Build committed `cbd2180` + sec=0** (`c3a7d310`-based). Clean source, but the base is
  UNPROVEN as a rainbow — same risk class that bit the vfix.

### F10 — CORRECTED MODEL (hardware-tested 2026-12-21): the gate is a global hw-lock check at the command dispatcher, NOT the per-command sec flag

The `62d60680` (sec=0) Kaeru was written to expdb (region-only, read-back verified),
cold-booted to rainbow (chain intact), and tested:

| command | registered-as after patch | result |
| --- | --- | --- |
| `getvar` / `download:` | stock, special-cased | **OK** (download 0.52 s) |
| `flash recovery` | Kaeru `cmd_flash_wrapper`, sec=0 | `restricted on locked hw` (at Write) |
| `erase swdl` | Kaeru, sec=0 | `restricted on locked hw` |
| `flashing unlock_critical` | **Kaeru's own handler**, sec=0 | `restricted on locked hw` |
| `oem unlock` | sec=0 | `restricted on locked hw` |

Decisive: **Kaeru's own `unlock_critical` handler only sets a flag + `fastboot_okay`** — it
can't emit `restricted on locked hw`. Yet it still does. So the refusal is emitted by the
**dispatcher BEFORE the handler runs**, and it is **not** keyed on the command node's
`security_enabled` (+0xc) field — flipping that (F8) changed nothing.

Real pattern: **every command dispatched through the registered-command list is blocked**
(stock flash + all Kaeru commands), while `getvar`/`download` (special-cased earlier in the
fastboot loop) pass. The dispatcher consults a **global hw/efuse-lock predicate** (the
`get_dl_policy` analogue) that is **distinct from `UNLOCK_CHECK`** (which Kaeru forces to 1 —
confirmed useless here) — matching `secure: yes`, `unlock_status: false`.

**So F7/F8 are DISPROVEN.** The correct fix is to find and neuter that dispatcher hw-lock
predicate (FORCE_RETURN → "unlocked", like the Xiaomi boards' `get_dl_policy`), which is a
different Kaeru hook + another expdb reflash.

**Not yet pinned:** the exact predicate function/address. Ghidra (no PyGhidra) won't auto-resolve
the PC-relative (`ldr+add pc`, offset-in-pool) refs to the lock string, and manual tracing kept
landing on USB/transport code (`FUN_41e1c170` = fastboot USB main loop; `FUN_41e1a0c0/1c0` =
USB transfer queue; the head-GOT at 0x41e339c8 was a USB endpoint list, not the command list).
Need: the function that walks the registered-command list, matches the prefix, checks the lock,
and emits `restricted on locked hw` — then the predicate it calls.

Current device state: rainbow fastboot, running the harmless-but-ineffective `62d60680` Kaeru.
Proven `9f2b9148` staged for rollback (`lidar-unlock-artifacts/lidar-kaeru.bin` + region backups).

### F11 — THE REAL GATE FOUND & DECOMPILED (2026-12-21, via PyGhidra): `FUN_41e0de20` command-restriction predicate

My F9 note "no PyGhidra" was WRONG — this machine has it (Ghidra 12.2, bundled wheel
`/opt/ghidra/Ghidra/Features/PyGhidra/pypkg/dist/pyghidra-3.2.0-py3-none-any.whl`). Two earlier
mistakes compounded: (1) I chased string addr **0x41e2d62d** (mid-string) — the code references
the START **0x41e2d614** ("the command you input is restricted on locked hw"); (2) my capstone
PIC math used the wrong anchor. Correct idiom: `ldr rX,[pc,#imm]` loads pool word W; `add rX,pc`
at address `addi`; target = **W + (addi + 4)**. Inversion (pool 4-aligned, real `add rX,pc` at
anchor−4) pinned the referrers.

**The dispatcher** `FUN_41e1ce0e` (emits `[Cmd process]`, `[unknown command]`, etc.), right
before walking the registered-command list, does:
```
r0 = cmdbuf
r0 = FUN_41e0de20(cmdbuf)      ; @0x41e1cea8  — the lock-gate predicate
if (r0 == 0) goto walk_list    ; @0x41e1ceae cbz
else fastboot_fail("the command you input is restricted on locked hw")   ; @0x41e1ceb2
```
getvar/download never reach here (opcode-dispatched in the USB loop `FUN_41e1c170`), which is why
they always worked.

**The predicate** `FUN_41e0de20(cmd)` @ **0x41e0de20**:
```
if (FUN_41e0ddfc() != 0) {          // 0x41e0ddfc = IS-LOCKED check (nonzero = locked)
    for s in allowlist[5]:  if strncmp(cmd,s)==0 return 0;   // allowed even when locked
    for s in dyn_allow():   if strncmp(cmd,s)==0 return 0;
    for s in blocklist[8]:  if strncmp(cmd,s)==0 return 1;   // RESTRICTED
    for s in dyn_block():    if strncmp(cmd,s)==0 return 1;
}
return 0;                            // unlocked, or not listed -> allowed
```
- allowlist@0x41e2fd44 (5): `oem relock`,`oem flags`,`flash:unlock`,`flash:tucert`,`flash:tucode`
- blocklist@0x41e2fd58 (8): `verify`,`dump`,`erase`,`boot`,`env`,`signature`,`oem`,`flash`
- `FUN_41e1f42c` = strncmp(cmd, s, strlen(s)); so `flash recovery`→matches `flash`,
  `flashing unlock_critical`→also matches `flash` (5-char prefix), `erase swdl`→`erase`,
  `oem unlock`→`oem`. Matches the hardware failure set exactly.

**Why Kaeru's existing unlock missed it:** Kaeru does `FORCE_RETURN(UNLOCK_CHECK=0x41e01968, 1)`
— a DIFFERENT lock function. The command gate uses `FUN_41e0ddfc` (its own is-locked check) via
`FUN_41e0de20`, which Kaeru never patched. So the fuse/lock state still reads "locked" here.

**THE FIX (surgical):** make `FUN_41e0de20` return 0 unconditionally (prologue → `movs r0,#0;
bx lr` = `00 20 70 47`). That treats every command as not-restricted = full unlocked fastboot,
touching nothing else (the inner `FUN_41e0ddfc` is used elsewhere, so patch the outer predicate,
not the lock-state fn). Equivalent alt: force-branch the dispatcher cbz at 0x41e1ceae.

**Open question before deploying:** does the running LK come from expdb's LK portion (then a
direct byte-patch at file-offset for vaddr 0x41e0de20 works) or is it the real stock-LK partition
hooked at runtime by the Kaeru payload (then the fix must be a Kaeru FORCE_RETURN(0x41e0de20,0)
hook)? Determined by reading Koboreru/stage1/patch.py next.

### F12 — FIX BUILT & VERIFIED (2026-12-21): `lidar-kaeru-gatefix.bin`

Deployment model (from `kaeru/stage1/main.c`, `stage1/lkloader.c`): the preloader loads stock LK;
Koboreru(tee1) places **expdb's LK portion** in DRAM @0x41E00000 (this is the LK that RUNS);
patch.py pre-injects a stage1 stub into that LK (redirects platform_init → `kaeru_stage1()`, NOPs
the init_storage caller) and appends the Kaeru payload as a `kaeru` sub-partition. stage1 loads the
payload (stage2), which applies runtime hooks. **No LK hash/signature check anywhere** (the exploit's
premise). => a direct byte-patch of the LK portion in `lidar-kaeru.bin` patches the running code.

Verification that my RE (done on standalone `lk_a.bin`) applies to the RUNNING LK: the LK portion of
proven `lidar-kaeru.bin` is byte-identical to `lk_a.bin` at the predicate (file 0x0e020), the
dispatcher (0x1d00e) and the gate call site (0x1d0a8). The only LK diffs vs stock are 4 tiny
stage1-injection runs (vaddr ~0x41e00078, ~0x41e00128, ~0x41e19ee2 = init_storage NOP, and the
~460-byte stage1 blob at ~0x41e33c34) — none near 0x41e0de20.

**The patch:** at file offset **0x0e020** (vaddr 0x41e0de20, `FUN_41e0de20` prologue), replace the
`push.w {...}` (`2d e9 f3 47`) with **`00 20 70 47`** = `movs r0,#0 ; bx lr` → returns 0 (never
restricted). `FUN_41e0de20` has **exactly one caller** (0x41e1cea8, the dispatcher gate; verified by
deterministic BL-decode scan), so this is fully localized = unlocked fastboot command access, nothing
else touched.

Built from **proven `9f2b9148`** (NOT the ineffective secfix): `lidar-kaeru-gatefix.bin`,
sha256 **4e96cd6f679bdc51cf7adac58bdcc7c9ba833b09431e218c5c559d7b4889ecbb**, 237112 bytes, parses
`['LK'@0x0 (213200B), 'kaeru'@0x342d0 (22884B)]`, Kaeru payload byte-identical to proven, **only 3
bytes differ from proven** (0xe020-0xe022, the prologue patch). The useless sec=0 (F8) changes are
gone.

**Flash plan (needs user per-write go-ahead + fresh BootROM entry):** current live expdb = secfix
`62d60680`. Write with:
`flash_expdb_kaeru.py --image lidar-kaeru-gatefix.bin --expect lidar-kaeru-secfix.bin --region-only`
(backs up the live region, per-sector write+readback, full verify; ~2 sectors change: the LK patch
sector + the payload sector that reverts secfix→proven). Rollback = reflash proven `9f2b9148` the same
way (or restore the auto-backup region). Then cold-boot (power only) → expect rainbow intact AND
`fastboot flash recovery <twrp>` now writes to swdl instead of `restricted on locked hw`.

### F13 — DEPLOYED & HARDWARE-CONFIRMED (2026-12-21): the gate is down, `fastboot flash` works

`lidar-kaeru-gatefix.bin` (sha `4e96cd6f`) was flashed to expdb over BootROM/kamakiri exactly as
the F12 plan describes:

- Safety gate passed — live expdb region held the expected secfix `62d60680` bytes.
- Live region backed up first to
  `lidar-unlock-artifacts/backups/expdb_region_20261221_174151/expdb-region-live.bin`
  (sha `f8ea8a65`).
- **2/464 region sectors changed**, per-sector write + read-back, then full-region verify
  **SUCCEEDED**. (The 2 sectors = the LK predicate-patch sector @0xe020, and the payload sector
  that reverts the secfix sec-byte flips back to proven.)

Cold-boot (power only, no button) → **rainbow fastboot intact, no regression**:

| check | result |
| --- | --- |
| `fastboot getvar product` | `LIDAR` |
| `fastboot getvar kaeru-version` | `2.0.0-g14af1c2-dirty` |

The decisive test — previously `restricted on locked hw`:

```
$ fastboot flash recovery lidar-twrp-prod.img   # -> swdl (Kaeru wrapper remaps recovery->swdl)
Sending 'recovery' (19534 KB)   OKAY [ 0.519s]
Writing 'recovery'              OKAY [ 1.088s]
Finished. Total time: 1.653s
```

**`Writing 'recovery' OKAY`** — the gate is gone. This confirms the whole F10→F12 model: the
refusal was the dispatcher's `FUN_41e0de20` predicate (not UNLOCK_CHECK, not the per-command sec
flag), and forcing it to return 0 opens every blocked command (`flash`/`erase`/`oem`/`boot`/…)
against the hw-locked, signature-bypass-unlocked device. TWRP (19.5 MB) is now written to swdl
(not yet *booted* — that's the separate deferred recovery hand-off ~66 s boot-loop in
RECOVERY-FINDINGS.md).

**Current device/expdb state:** live expdb = `lidar-kaeru-gatefix.bin` (`4e96cd6f`). Rollback to
stock-gate behaviour if ever wanted: reflash secfix `62d60680` or proven `9f2b9148` via
`flash_expdb_kaeru.py --region-only` (swap `--image`/`--expect`), or restore the region backup
above. Stock `boot0`/`tee1`/`expdb` remain preserved in the Unraid full-dump.

**What this unblocks:** swdl/boot/system/recovery can now be flashed over the fast, reliable
fastboot channel (~1 s for 19.5 MB) instead of the ~0.6 MB/s BootROM-DA link. Next critical-path
step: get TWRP to actually boot on swdl (RECOVERY-FINDINGS.md).
