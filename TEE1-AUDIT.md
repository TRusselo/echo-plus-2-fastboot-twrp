# tee1 (Koboreru) address audit — 2019 lidar preloader

> The `tee1` gate has two problems, now both confirmed by disassembly:
> 1. `LK_PART_NAME` was the diagnostic placeholder `"nonexistent_diag"` (fixed → `"expdb"`).
> 2. Several `devices/lidar.h` addresses are **wrong** — adapted from donut's
>    *different* preloader build, not re-derived for the 2019 lidar preloader.

## Load-address mapping (the key to any further RE)

The 2019 preloader lives inside `lidar_2019_preloader_downgrade_boot0.bin`
(4 MB boot0 image):

| File offset | Content |
| --- | --- |
| `0x000` | `EMMC_BOOT` GFH header |
| `0x200` | `BRLYT` GFH header (code size `0x23E00`) |
| `0x800` | `GFH_FILE_INFO` (`MMM\x01` + `"FILE_INFO"`) |
| `0xB00` | **reset vector / code start** |

**Mapping:** `file_offset → runtime = file_offset + 0x200500`, i.e. file `0xB00`
is `PRELOADER_BASE 0x00201000`. The reset handler is ARM (A32) from `0xB04`,
then `ldr pc, [pc, #-4]` at `0xC4C` jumps to Thumb at **`0x0020e139`**.

Verified against two clean function prologues (see below).

## Audit results (against `lk`-style disassembly, Thumb-2)

### ✅ Confirmed correct

| Macro | Value | Evidence |
| --- | --- | --- |
| `MTEE_VERIFY_DECRYPT_ADDR` | `0x0021AEBC` | `push {r3, r4, r5, lr}` |
| `USB_HANDSHAKE_ADDR` | `0x0020DA18` | `push {r4, r5, lr}` |

### ❌ Wrong (mid-function / unrelated code)

| Macro | Current | Evidence |
| --- | --- | --- |
| `BDEV_INIT_ADDR` | `0x00213F40` | `bl #0x18c0` — mid-function |
| `PART_GET_ADDR` | `0x00212E28` | list-insertion code (`str.w r4,[r6,#0x80]` …) |
| `PART_LOAD_ADDR` | `0x00213024` | `ldr r3, [r1]` — mid-function |
| `TEE_SET_ENTRY_ADDR` | `0x0021619C` | `beq` — tail of a function |
| `patch_ret(0x002180D8,0)` | `0x002180D8` | `adds r2, r2, #6` — mid-function |

> The three critical ones for the basic unlock path — `part_get`, `part_load`,
> `boot_device_init` — all point at unrelated code, not their prologues.

### Data addresses (SRAM; copied from donut, unverified for lidar)

| Macro | Value | Note |
| --- | --- | --- |
| `BDEV_ADDR` | `0x00102A20` | = donut |
| `BDEV_LH_ADDR` | `0x00102188` | = donut |
| `TEE_SECMEM_SIZE_ADDR` | `0x0010952C` | donut `0x00109520` |
| `USB_STRING_TABLE_ADDR` | `0x00109E24` | donut `0x00109E18` |
| `MTEE_IMG_VFY_PUBK_ADDR` | `0x002224A0` | donut `0x00221ccc` |

`BDEV_ADDR` / `BDEV_LH_ADDR` are SRAM bdev-struct pointers fixed by the linker
script and identical to donut; treat the rest as unverified until the code is
re-derived.

## Anchors for finding the correct addresses

The preloader's rodata carries the partition subsystem's strings. Locating the
code that references these (they use `ldr rX,[pc,#off]; add rX,pc` PIC) is the
path to `part_get` / `part_load` / `boot_device_init`:

| String | file offset | runtime |
| --- | --- | --- |
| `[%s] part_get fail` | `0x20f06` | `0x00221406` |
| `[%s] part_load fail` | `0x20f31` | `0x00221431` |
| `[%s] part_store fail` | `0x20fb1` | — |
| `%s %s partition not found` | `0x1f199` | `0x0021f699` |
| `partition.c` | `0x1fe3e` | — |
| `%s failed to get valid LK partition!` | `0x1f4af` | — |
| `%s Second Bootloader Load Failed` | `0x1f528` | — |

`printf` (the `[%s]`-format log) is the function at **`0x00215238`**
(`bl #0x15238`); the partition loader calls it with the strings above, and in
between calls `part_get` / `part_load`.

## Remaining work (blocking the basic unlock)

1. Find `part_get`, `part_load`, `boot_device_init` prologues in the code
   region (`0xB00`–`0x1E000`), by tracing the string references above or with a
   proper analyzer (Ghidra would make this fast; only capstone is installed).
2. Find the "allow unsigned DAs" patch target (donut `0x002180E0`, crumpet
   `0x00217F2C`) — the DA-signature check function's prologue.
3. Re-verify `TEE_SET_ENTRY_ADDR` and the three data addresses above.
4. Rebuild `tee-payload-lidar.img` and reflash `tee1`.

Until (1) is done, do **not** boot with `LK_PART_NAME "expdb"` — the wrong
`part_get` address will jump into unrelated code and crash.
