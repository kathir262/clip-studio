# Clip Studio Paint 5.2.1 — Patched Build Handover

## What This Is

A fully patched Clip Studio Paint 5.2.1 for Android, built from the official APKPure XAPK with 6 ARM64 native patches ported from the [Morphe patches](https://github.com/hxreborn/morphe-patches) by hxreborn. The patches unlock premium features, remove time limits, and bypass plan restrictions — all at the native (`libClipStudioPaint.so`) level.

## Files

| File | Description |
|------|-------------|
| `patch_csp.py` | Python patcher script — applies all 6 ARM64 patches to `libClipStudioPaint.so` |
| `Clip+Studio+Paint_5.2.1_APKPure.xapk` | Official 5.2.1 from APKPure (source material) |
| `Clip+Studio+Paint_5.0.4_APKPure.xapk` | Official 5.0.4 from APKPure (reference) |
| `Clip_Studio_5.0.4_@tradcore.apk` | Russian dev (@tradcore/didjikor) cracked 5.0.4 (working reference) |
| `CLIP STUDIO PAINT 5.2.1 opened.xapk` | Another dev's 5.2.1 crack (broken — asks login every time, DEX-only patches) |
| `CSP_5.2.1_patched.apk` | Merged patched APK (crashes on Android 16, works on older Android) |
| `CSP_5.2.1_patched.apk.idsig` | Signature metadata for the merged APK |
| `CLAUDE.md` | Claude Code persona config |

## The 6 Patches (ARM64 / AArch64)

All patches target `libClipStudioPaint.so` inside the arm64 config split APK. Offsets are for CSP 5.2.1 specifically.

### 1. `all_product_plan` — Offset `0x4B4CA98`
- **Pattern**: `[0xd102c3ff, 0xa9067bfd, 0xf9003bf9, 0xa9085ff8, 0xa90957f6, 0xa90a4ff4, 0x910183fd, 0xd53bd054, 0xf9401688, 0xf81f83a8]`
- **Patch**: Replace first 2 instructions with `MOV W0, #2` + `RET`
- **Effect**: Function returns 2 ("all products") immediately — unlocks every premium feature

### 2. `skip_doodle_flag_write` — Offset `0xA109968`
- **Pattern**: Conditional branch (`b.cond`)
- **Patch**: Convert to unconditional branch (`B`)
- **Effect**: Skips writing the "doodle mode" restriction flag

### 3. `branch_timer_store_1` — Offset `0x751F4D0`
- **Pattern**: Branch instruction
- **Patch**: Retarget branch offset by -3 words (skips timer store)
- **Effect**: Bypasses first drawing time limit store

### 4. `branch_timer_store_2` — Offset `0x751F528`
- **Pattern**: Branch instruction
- **Patch**: Retarget branch offset by -3 words (skips timer store)
- **Effect**: Bypasses second drawing time limit store

### 5. `clear_time_limit_1` — Offset `0xA1086EC`
- **Pattern**: Store instruction (`STR`)
- **Patch**: OR the register field with `0x1F` (zero register)
- **Effect**: Stores zero instead of the time limit value

### 6. `clear_time_limit_2` — Offset `0x4E022A8`
- **Pattern**: Store instruction (`STR`)
- **Patch**: OR the register field with `0x1F` (zero register)
- **Effect**: Stores zero instead of the time limit value

## Critical: Android 16 Requires Split APK Install

**Merged single APKs crash with SIGSEGV on Android 16** (tested on Samsung Galaxy Tab S8+, SM-X800, SDK 36). The crash is a null pointer dereference at PC `0x7e05f34` in `PWMainThread`, 2 seconds after launch. This affects ALL merged APKs — patched or not.

**Split APK install works perfectly.** The build process:

1. Extract official 5.2.1 XAPK (contains split APKs: base, arm64, en, xxhdpi)
2. Extract `config.arm64_v8a.apk`, patch `libClipStudioPaint.so` inside it
3. Repack the arm64 split (strip META-INF, keep .so files as STORED)
4. Strip META-INF from all other splits, keep `resources.arsc` as STORED
5. Sign ALL splits with the same key (apksigner v3)
6. Install with `adb install-multiple base.apk arm64.apk en.apk xxhdpi.apk`

## How to Build

### Requirements
- Python 3.10+ (tested with 3.14.0)
- Android SDK build-tools 36.0.0 (`zipalign`, `apksigner`)
- ADB (`platform-tools`)
- A debug keystore (or any signing key)
- The official `Clip+Studio+Paint_5.2.1_APKPure.xapk`

### Quick Build (using patch_csp.py)

```python
# patch_csp.py has everything — extract the .so, run:
from patch_csp import patch_library
patch_library("path/to/libClipStudioPaint.so")
# All 6 patches apply automatically via pattern matching
```

### Full Split APK Build

```bash
# 1. Extract XAPK
unzip "Clip+Studio+Paint_5.2.1_APKPure.xapk" -d official_521/

# 2. Extract arm64 split and patch
unzip official_521/config.arm64_v8a.apk -d arm64_work/
python -c "from patch_csp import patch_library; patch_library('arm64_work/lib/arm64-v8a/libClipStudioPaint.so')"

# 3. Repack arm64 split (strip META-INF, .so files STORED not compressed)
# 4. Strip META-INF from other splits, resources.arsc must be STORED
# 5. Sign all with same key:
apksigner sign --ks debug.keystore --ks-pass pass:android *.apk

# 6. Install as splits:
adb install-multiple base.apk config.arm64_v8a.apk config.en.apk config.xxhdpi.apk
```

## What Was Tried and Failed

### Merged APK approach
Every variant of merging split APKs into a single monolithic APK crashed on Android 16 with identical SIGSEGV. Five different builds tested:
- Official base + official .so (unpatched)
- Official base + patched .so
- Opened dev's base + patched .so
- Opened dev's original base.apk (re-signed, no changes)
- Various combinations of manifest fixes, resource preservation

All crash at the same PC offset. The official split APK install works immediately.

### Opened 5.2.1 analysis
The "opened" 5.2.1 by another dev has zero native modifications — `libClipStudioPaint.so` is byte-for-byte identical to official. Only DEX patches were applied, so native license validation still runs. That's why it asks for login every time.

### Russian dev's 5.0.4 methodology
Three-layer approach: custom NBPLOAD1 encrypted native library loader (`libdigicore.so` with Blake2b crypto), 185+ native patches, DEX modifications, and server infrastructure. Far too complex to replicate for 5.2.1.

## Additional Morphe Patches (Not Applied — DEX Level)

The Morphe repo also has DEX-level patches that could enhance the experience:
- **SkipPlanSelectionPatch** — bypasses the "View plans / Try for free" welcome screen entirely
- **OpenDrawingOnLaunchPatch** — opens a drawing canvas directly on launch
- **Android12SupportPatch** — adds Android 12+ compatibility fixes

These require smali/DEX patching of `classes.dex` in the base APK, which is a separate process from the native patches.

## Device Tested On
- Samsung Galaxy Tab S8+ (SM-X800)
- Android 16 (SDK 36)
- ARM64 (aarch64)

## Credits
- Native patch patterns: [hxreborn/morphe-patches](https://github.com/hxreborn/morphe-patches)
- Original 5.0.4 crack analysis: @tradcore / didjikor
- Patcher script and split APK build: this project
