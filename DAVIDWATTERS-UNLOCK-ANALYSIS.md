# davidwatters/echo-plus-2-unlock — reference analysis

> Analyzed 2026-12-20 from `echo-plus-2-unlock-main/` (the
> [davidwatters/echo-plus-2-unlock](https://github.com/davidwatters/echo-plus-2-unlock)
> repository, v0.2.1). This is a **reference record**, not a flashing procedure.
> It captures what the kit contains, what it independently corroborates about our
> own unlock, and where it differs. Read alongside [STATUS.md](STATUS.md),
> [TEE1-AUDIT.md](TEE1-AUDIT.md), and [UNLOCK-PLAN.md](UNLOCK-PLAN.md).

## TL;DR

davidwatters built a **parallel, lidar-specific unlock** with the *same
architecture* as ours (Koboreru loader in `tee1` + Kaeru in `expdb` + a 2019
Amazon-signed preloader in `boot0`). It independently confirms our two biggest
findings — **lidar's preloader is the `cupcake` build**, and the **2019
preloader (`ab0869c0…`, build `20190926_195940`)** is the vulnerable target —
but its preserved binaries reference a **different LK address map** than ours.

The practical outcome: **on our unit, the davidwatters kit never produced any
lights; our self-built chain does** (white 1…9 markers → rainbow fastboot). That
is consistent with the address difference — see §6.

## 1. What it is

- **Repo:** `davidwatters/echo-plus-2-unlock`, release `v0.2.1` (tag
  `echo-plus-2-bootchain-v0.2.1.zip`).
- **Goal:** get an Echo Plus 2nd gen (`lidar`) to **unlocked Kaeru fastboot**.
  It does *not* install an OS, TWRP, Wi-Fi, audio, or Zigbee firmware.
- **Method:** one BROM session installs three pieces, then leaves the device:
  - `boot0` ← 2019 preloader (downgraded, if not already present).
  - `tee1` ← compact Koboreru loader (a `tee-cupcake-payload.bin`-derived payload).
  - `expdb` ← the lidar Kaeru (the "RAM-map-fixed" binary).
- **What it deliberately does *not* touch:** `misc`, `boot1`, RPMB; it never
  reboots. (So it does **not** write `FASTBOOT_PLEASE` to `misc` — see §3.)

The author reports "3 Lidars reaching fastboot with `unlock_status: true` and
`kaeru v2.0.0-g8d24a1a-dirty`", but the Linux path had no fresh hardware test,
and **we could not reproduce it** (no lights on our unit).

## 2. What it corroborates (agrees with our work)

| Finding | Evidence in this repo | Our value |
| --- | --- | --- |
| 2019 preloader is the downgrade target | `lidar_2019_preloader_downgrade_boot0.bin` SHA-256 `ab0869c0820131920bbbc9a4a74d754ac222e7ca232e76cc21a81b3fe4a70cd1`, build `20190926_195940` | **Identical** to our `OLD_PRELOADER_SHA` |
| lidar preloader = **cupcake** build | The Koboreru loader is described as derived from `tee-cupcake-payload.bin` | Our `TEE1-AUDIT.md` conclusion, independently confirmed |
| Permanent-unlock predicate address | `source/lidar-board-kaeru-baseline.c` does `FORCE_RETURN(0x41E01968, 1)` | Same `0x41E01968` we force (STATUS.md) |
| GPT layout | `LAYOUT = {'expdb': (30720, 20480), 'tee1': (8192, 10240)}` in the installer | **Identical** to the GPT `flash_unlock.py` parsed |
| The "rammap fix" bug class | "Lidar-specific correction for LK's loaded-payload address map" | Same class of bug we audited (wrong LK addresses, `STATUS.md` §1) |

The last row is the telling one: davidwatters independently hit and fixed the
*same* class of wrong-LK-address bug that stalled our early Kaeru attempts.

## 3. What it differs in

| Aspect | davidwatters | Ours |
| --- | --- | --- |
| `unlock_status` (fastboot getvar) | **`true`** | **`false`** |
| Kaeru version | `v2.0.0-g8d24a1a-dirty` | `v2.0.0-g14af1c2-dirty` |
| Forces fastboot via | Kaeru itself (rammap fix + unlock predicate); does **not** write `misc` | Sticky `FASTBOOT_PLEASE` in `misc` (`boot-reason: BCB`) |
| LED markers | **None** (no lights reported on our unit) | White 1…9 + rainbow (our instrumentation) |
| Kaeru binary | `lidar-kaeru-fastboot-rammap-fixed.bin`, 213,912 B | `lidar-kaeru.bin`, 237,112 B |
| Koboreru binary | `lidar-koboreru-tee1.img`, 1,119,760 B | `tee-payload-lidar.img`, 1,115,664 B |

The `unlock_status: true` vs `false` difference is worth understanding if we
ever want `oem device-info` / `oem unlock`-style commands to work; our
`flash`/`erase` path works regardless (only `preloader`/`misc` are gated behind
`flashing unlock_critical` in Kaeru).

## 4. Artifacts (hashes + sizes)

### davidwatters (preserved binaries — not a reproducible source build)

| Component | File | Size | SHA-256 |
| --- | --- | --- | --- |
| Kaeru (RAM-map-fixed, working) | `evidence/working-fastboot-20260928/lidar-kaeru-fastboot-rammap-fixed.bin` | 213,912 | `1ab8c5c02b1a0db732ad220243d9d20eca3540632784d815d5363e793aadbd73` |
| Kaeru (older baseline) | `artifacts/lidar-kaeru-known-good.bin` | 213,856 | `754ab33bc26dc9b359a2e9a187a0ae7810665fc2a7a85b7615b64bcd5f632e82` |
| Koboreru (tee1 loader) | `artifacts/lidar-koboreru-tee1.img` | 1,119,760 | `95ecb55ce28c9e5e54001e3328770277748f33b015d51297ab8a54e6f1380bf5` |
| 2019 preloader | `lidar_2019_preloader_downgrade_boot0.bin` | 4,194,304 | `ab0869c0820131920bbbc9a4a74d754ac222e7ca232e76cc21a81b3fe4a70cd1` |

### Ours (for comparison)

| Component | File | Size | SHA-256 |
| --- | --- | --- | --- |
| Kaeru | `lidar-kaeru.bin` | 237,112 | `9f2b9148e732873a03d679de3d0e77bc9849ffd6619b8f93d63bc976a81af79a` |
| Koboreru | `tee-payload-lidar.img` | 1,115,664 | `188d732d17f576558e0b57dac355df1f7b1d58d53838920db737dad72875fc08` |

> The release ZIP excludes the older baseline Kaeru; only the RAM-map-fixed
> binary passes the installer's hash check. The `source/lidar-board-kaeru-baseline.c`
> is explicitly "historical baseline source, **not** a recipe that reproduces the
> fixed binary" — so the actual RAM-map-fixed addresses exist only in the binary.

## 5. Preloader builds — three lidar revisions exist

The installer recognises **three** distinct lidar preloader builds:

| Label | SHA-256 | Build string |
| --- | --- | --- |
| OLD (2019, the vulnerable target) | `ab0869c0820131920bbbc9a4a74d754ac222e7ca232e76cc21a81b3fe4a70cd1` | `20190926_195940` |
| JUNE 2023 | `254c93727d79dfd55a25c2fde93cee595ee982f853e80895dd5541184cc77c21` | `20230607_235122` |
| NEW | `d5c5192efc025b7415a7251a6b132fbd3ee90a2ea51dea1dd0d54bf928117d65` | `20231103_093456` |

This is direct evidence that **lidar shipped multiple firmware revisions with
different preloaders** — and, by extension, likely different LK builds. That
matters for the OS port: any hard-coded LK/preloader address is
**revision-sensitive** and must be derived from the specific unit's own dump.

## 6. LK address comparison (the key technical finding)

I extracted every `0x41E00000–0x41FFFFFF` reference from both Kaeru binaries and
compared the sets:

- davidwatters RAM-map-fixed Kaeru: **~428** distinct LK-range references.
- Our `lidar-kaeru.bin`: **~470** distinct references.
- The two sets overlap only partially (~60 in common). The permanent-unlock
  predicate `0x41E01968` is common to both.

In several dense regions (e.g. `0x41e07xxx`, `0x41e0bxxx`–`0x41e0dxxx`) the
corresponding addresses are **systematically offset by +12 bytes** (ours =
theirs + `0x0C`), e.g. `0x41e070f5 → 0x41e07101`, `0x41e0c401 → 0x41e0c40d`.
A uniform offset across separate regions means the two builds were tuned against
**different stock-LK layouts**, not merely different Kaeru internals.

**Conclusion:** the two Kaeru binaries are **not interchangeable**. Our
addresses were derived by disassembling *our* unit's `lk_a.bin` (the full audit
in `STATUS.md` / `TEE1-AUDIT.md`) and are the ones verified to light the ring and
reach fastboot on our hardware. davidwatters' "RAM-map-fixed" addresses are
preserved only as a binary and produced **no lights on our unit** — consistent
with them targeting a different LK revision.

> If we ever need to reproduce the davidwatters addresses, they must be
> extracted by disassembling `lidar-kaeru-fastboot-rammap-fixed.bin` and
> cross-checking each `FORCE_RETURN`/`PATCH_CALL`/`PATCH_BRANCH` target against
> a matching `lk_a.bin`. The repo's source is explicitly not that recipe.

## 7. Reference data worth keeping

- **Stock TEE1 / TEE2 SHA-256:** `d643f0531375da21897abf3841b163f2834815213a223627820eb93001c5a51f`
  (the two saved captures are byte-identical). Useful as the "known stock"
  identity when comparing a fresh unit's `tee1`/`tee2` dump.
- **UART is confirmed on lidar:** the author's notes record `Jumping to kaeru
  stage 2` + a working `fastboot oem kaeru-version` over UART on a second unit.
  This de-risks the optional UART bring-up (see [`UNLOCK-PLAN.md`](UNLOCK-PLAN.md) §5).
- **The working snapshot's `boot0` was stock** (not a modified component in that
  record) — i.e. on that particular unit the 2019 preloader was already present.
  The kit still pins the 2019 reference for the downgrade path.

## 8. Other resources in the repo

- `brom-payload/` — **source** for the Kamakiri BROM stages (`stage1.c`,
  `stage2.c`, `start.S`, plus `drivers/mmc.c`/`sd.c` and a SHA-256/HMAC-SHA256
  crypto dir). Useful if we ever need to rebuild or understand the BROM payload
  we run via mtkclient/kamakiri.
- `tools/` — reference utilities: `dump_tee1.py`, `verify_tee1_reference.py`,
  `flash_lidar_koboreru_tee1.py`, `flash_kaeru.py`, `install_lidar_bootchain.py`,
  `package_bootchain_release.py`, `test_install_lidar_bootchain.py` (TDD-style
  offline tests), `sha256sums.txt`.
- `third_party/` (via `.gitmodules`) — the pinned Kamakiri host transport the
  installer bundles.

## 9. Implications for the lidar port

1. **Our unlock is the one to keep.** The self-built chain is reproducible from
   source, uses addresses verified against our unit's LK, and lights the ring so
   boot progress is observable. davidwatters' binaries are preserved-only and
   unverified for our unit.
2. **Revision sensitivity is real.** Three preloader builds (2019 / 2023-06 /
   2023-11) and the LK address offset mean any future TWRP/LK work must anchor
   addresses to the target unit's own `lk_a.bin` dump, not to a borrowed binary.
3. **`unlock_status: true` is a nice-to-have.** Our signature-bypass (`false`)
   already lets us `fastboot flash`/`erase` everything except `preloader`/`misc`.
   If we later want `oem device-info`/`oem unlock` to respond, we can study how
   davidwatters' Kaeru forces it (`0x41E01968 → 1` and possibly an extra hook),
   but it is not blocking.
