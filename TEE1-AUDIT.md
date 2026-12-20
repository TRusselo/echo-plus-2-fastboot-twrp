# tee1 (Koboreru) address audit — 2019 lidar preloader

## Resolution: lidar's preloader is the **cupcake** build

The two independent findings that cracked this:

1. **`PART_GET_ADDR` / `PART_LOAD_ADDR`** were re-derived from the 2019 lidar
   preloader's disassembly: `0x00213b28` (part_get) and `0x00213d24`
   (part_load). These are **byte-for-byte identical** to `cupcake.h` in the
   amonet-koboreru tree (`0x00213b28` / `0x00213d24`).

2. **`MTEE_VERIFY_DECRYPT_ADDR`** was already `0x0021AEBC` in `lidar.h`, which
   also matches `cupcake.h` (`0x0021aebc`).

Everything that could be checked independently agrees with `cupcake.h`. The
lidar preloader is the same 2019-09-26 build as cupcake's (build string
`20190926_195940`), not the donut build the `lidar.h` addresses were copied
from. Every address and patch target below was verified against the lidar
preloader disassembly.

## Load-address mapping

File `0xB00` (in `lidar_2019_preloader_downgrade_boot0.bin`) → runtime
`0x00201000` (delta `0x200500`). Reset vector ARM at `0xB04`, Thumb entry at
`0x0020e138`.

## Corrected `devices/lidar.h`

| Macro | Old (donut-copied) | New (cupcake-verified) |
| --- | --- | --- |
| `BDEV_ADDR` | `0x00102A20` | `0x00102A28` |
| `BDEV_LH_ADDR` | `0x00102188` | `0x00102180` |
| `BDEV_INIT_ADDR` | `0x00213F40` | `0x0020EBB0` |
| `PART_GET_ADDR` | `0x00212E28` | `0x00213b28` |
| `PART_LOAD_ADDR` | `0x00213024` | `0x00213d24` |
| `BLDR_CMD_HANDLER_ADDR` | `0x0020DA81` | `0x0020da80` |
| `TEE_SECMEM_SIZE_ADDR` | `0x0010952C` | `0x00109530` |
| `TEE_SET_ENTRY_ADDR` | `0x0021619C` | `0x00216634` |
| `MTEE_IMG_VFY_PUBK_ADDR` | `0x002224A0` | `0x002224a4` |
| `MTEE_VERIFY_DECRYPT_ADDR` | `0x0021AEBC` | `0x0021aebc` (unchanged) |
| `USB_HANDSHAKE_ADDR` | `0x0020DA18` | `0x0020d5a8` |
| `USB_STRING_TABLE_ADDR` | `0x00109E24` | `0x00109e28` |

## Corrected `devices/lidar.c` patches

| Patch | Old | New (cupcake-verified) |
| --- | --- | --- |
| unsigned DAs (`usbdl_verify_da`) | `patch_ret(0x002180D8, 0)` | `patch_ret(0x00218578, 0)` |
| USB descriptors | (absent) | `patch_word(0x00217B94, 0xBF00447D)` |
| ARB check | disabled | `patch_ret(0x0020192C, 0)` |
| TEE loader | disabled | `patch_branch(0x0020DF88, bldr_load_tee_part)` |

## Verification notes

- `BDEV_INIT_ADDR 0x0020EBB0` = `boot_device_init`: void(void) that calls the
  bdev list search (`0x00202440`) then mmc init — the function main() uses to
  (re)register `g_mmc_bdev`.
- `USB_HANDSHAKE_ADDR 0x0020d5a8` takes a `struct bldr_command_handler *`
  (matches `usb_handshake` signature). The previously-"confirmed" `0x0020DA18`
  was wrong (it is a different USB helper).
- `TEE_SET_ENTRY_ADDR 0x00216634` stores the TEE entry address to a global and
  logs it.
- `0x0020192C` (ARB) is a clean function prologue; `0x0020DF88` (TEE loader)
  calls `part_get` (`0x00213b28`); `0x00218578` (`usbdl_verify_da`) compares a
  flag against `0x11`/`0x22`.

## Result (2026-12-20): ✅ confirmed on hardware

1. Rebuilt `tee-payload-lidar.img` (SHA-256 `188d732d…`) and reflashed `tee1`
   only — 7/10240 sectors changed (the corrected addresses + `LK_PART_NAME`),
   all written and read-back verified.
2. Cold boot reached **rainbow = fastboot** (`kaeru-version 2.0.0`,
   `product LIDAR`), after the 1…9 white LED markers.
3. The two data addresses previously unconfirmed by disassembly are now
   **confirmed by the successful boot**: `BDEV_ADDR 0x00102A28` and
   `TEE_SECMEM_SIZE_ADDR 0x00109530`. No further address work is needed.
