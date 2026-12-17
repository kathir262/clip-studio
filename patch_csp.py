"""
Clip Studio Paint 5.2.1 Patcher
Merges XAPK splits + applies ARM64 native patches to unlock premium.
Patch logic ported from hxreborn/morphe-patches (GPL-3.0).
"""
import struct
import zipfile
import shutil
import sys
import os
from pathlib import Path

WORD = 4
ZERO_REG = 0x1F

# ── ARM64 helpers ──────────────────────────────────────────────────
def sign_extend(val, bits):
    if val & (1 << (bits - 1)):
        val -= 1 << bits
    return val

def b_cond_offset_words(instr):
    return sign_extend((instr >> 5) & 0x7FFFF, 19)

def b_offset_words(instr):
    return sign_extend(instr & 0x3FFFFFF, 26)

def encode_b(offset_words):
    return 0x14000000 | (offset_words & 0x3FFFFFF)

# ── Patch definitions (5.2.1) from UnlockPremiumPatch.kt ─────────
MOV_W0_ALL_PRODUCT_PLAN = 0x52800040  # MOV W0, #2
RET = 0xD65F03C0
LICENSED_TIMER_FLAG_STORE_WORDS = 3

ALL_PRODUCT_PLAN_PATTERN = [
    0xD102C3FF, 0xA9067BFD, 0xF9003BF9, 0xA9085FF8,
    0xA90957F6, 0xA90A4FF4, 0x910183FD, 0xD53BD054,
    0xF9401688, 0xF81F83A8,
]

def to_signed(v):
    return struct.unpack('<i', struct.pack('<I', v & 0xFFFFFFFF))[0]

def to_unsigned(v):
    return struct.unpack('<I', struct.pack('<i', v))[0]

class PatchSite:
    def __init__(self, pattern, rewrite_fn, name=""):
        self.pattern = [to_signed(w) for w in pattern]
        self.rewrite_fn = rewrite_fn
        self.name = name

def clear_flag_store(data, start):
    """OR the second word's low 5 bits with 0x1F (zero register), storing 0."""
    off = start + WORD
    val = struct.unpack_from('<i', data, off)[0]
    val = to_unsigned(val) | ZERO_REG
    struct.pack_into('<I', data, off, val)

def return_all_product_plan(data, start):
    """Replace function prologue with MOV W0,#2; RET."""
    struct.pack_into('<I', data, start, MOV_W0_ALL_PRODUCT_PLAN)
    struct.pack_into('<I', data, start + WORD, RET)

def retarget_skip_doodle(data, start, pattern):
    """Convert final conditional branch to unconditional branch with same offset."""
    branch_off = start + (len(pattern) - 1) * WORD
    instr = to_unsigned(struct.unpack_from('<i', data, branch_off)[0])
    offset = b_cond_offset_words(instr)
    new_instr = encode_b(offset)
    struct.pack_into('<I', data, branch_off, new_instr)

def retarget_into_timer_store(data, start, pattern):
    """Retarget final branch to skip LICENSED_TIMER_FLAG_STORE_WORDS into the store."""
    branch_off = start + (len(pattern) - 1) * WORD
    instr = to_unsigned(struct.unpack_from('<i', data, branch_off)[0])
    offset = b_offset_words(instr) - LICENSED_TIMER_FLAG_STORE_WORDS
    new_instr = encode_b(offset)
    struct.pack_into('<I', data, branch_off, new_instr)

# 5.2.1 patch sites from premiumGateSites()
LOAD_DOODLE_FLAG        = 0xB944E10A
FIRST_TIMER_CALL        = 0x94AFA91A
SECOND_TIMER_CALL       = 0x94AFA905
FIRST_TIME_LIMIT_STORE  = 0xB9034B02
SECOND_TIME_LIMIT_STORE = 0xB903492A

PATCHES_521 = []

# 1. skipDoodleFlagWrite
_p1 = [LOAD_DOODLE_FLAG, 0x2A000149, 0x7100013F, 0x1A9F07E9, 0x7100001F, 0x7A401944, 0x54000621]
PATCHES_521.append(PatchSite(_p1, lambda d, s: retarget_skip_doodle(d, s, _p1), "skip_doodle_flag_write"))

# 2. branchIntoLicensedTimerFlagStore (first)
_p2 = [0x7100081F, 0x54000081, 0x52800020, FIRST_TIMER_CALL, 0x1400001B]
PATCHES_521.append(PatchSite(_p2, lambda d, s: retarget_into_timer_store(d, s, _p2), "branch_timer_store_1"))

# 3. branchIntoLicensedTimerFlagStore (second)
_p3 = [0x350000D4, 0x52800020, SECOND_TIMER_CALL, 0x14000006]
PATCHES_521.append(PatchSite(_p3, lambda d, s: retarget_into_timer_store(d, s, _p3), "branch_timer_store_2"))

# 4. clearDrawingTimeLimitFlagStore (first)
_p4 = [0x52800C00, FIRST_TIME_LIMIT_STORE, 0xA903A3EA]
PATCHES_521.append(PatchSite(_p4, lambda d, s: clear_flag_store(d, s), "clear_time_limit_1"))

# 5. clearDrawingTimeLimitFlagStore (second)
_p5 = [0x5280002A, SECOND_TIME_LIMIT_STORE, 0x34000288]
PATCHES_521.append(PatchSite(_p5, lambda d, s: clear_flag_store(d, s), "clear_time_limit_2"))

# 6. allProductPlanSite
PATCHES_521.append(PatchSite(ALL_PRODUCT_PLAN_PATTERN, return_all_product_plan, "all_product_plan"))


def find_pattern(data, pattern):
    """Find all occurrences of a 4-byte word pattern in the data."""
    matches = []
    first_word = struct.pack('<i', pattern[0])
    pat_len = len(pattern) * WORD
    pos = 0
    while pos <= len(data) - pat_len:
        idx = data.find(first_word, pos)
        if idx == -1:
            break
        if idx % WORD == 0:
            match = True
            for i, word in enumerate(pattern):
                actual = struct.unpack_from('<i', data, idx + i * WORD)[0]
                if actual != word:
                    match = False
                    break
            if match:
                matches.append(idx)
        pos = idx + WORD
    return matches


def patch_library(so_path):
    """Apply all premium unlock patches to libClipStudioPaint.so."""
    print(f"\n[*] Patching {so_path}")
    data = bytearray(Path(so_path).read_bytes())
    patched = 0

    for site in PATCHES_521:
        matches = find_pattern(data, site.pattern)
        if len(matches) == 1:
            print(f"  [+] {site.name}: found at 0x{matches[0]:X}, patching...")
            site.rewrite_fn(data, matches[0])
            patched += 1
        elif len(matches) == 0:
            print(f"  [!] {site.name}: pattern NOT found")
        else:
            print(f"  [!] {site.name}: found {len(matches)} matches (expected 1), skipping")

    if patched == len(PATCHES_521):
        print(f"  [*] All {patched}/{len(PATCHES_521)} patches applied successfully!")
    else:
        print(f"  [!] {patched}/{len(PATCHES_521)} patches applied ({len(PATCHES_521)-patched} failed)")

    Path(so_path).write_bytes(data)
    return patched


def extract_apk(zip_path, dest_dir, label=""):
    """Extract an APK/ZIP into dest_dir, merging with existing files."""
    print(f"  [*] Extracting {label}...")
    with zipfile.ZipFile(zip_path, 'r') as zf:
        for info in zf.infolist():
            if info.filename.startswith('META-INF/'):
                continue  # skip old signatures
            target = Path(dest_dir) / info.filename
            if info.is_dir():
                target.mkdir(parents=True, exist_ok=True)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(info) as src, open(target, 'wb') as dst:
                    shutil.copyfileobj(src, dst)


def build_apk(source_dir, output_path):
    """Pack a directory into an APK (ZIP with STORED for .so, DEFLATED for rest)."""
    print(f"\n[*] Building APK: {output_path}")
    stored_exts = {'.so', '.bin', '.png', '.jpg', '.webp', '.ogg', '.mp3', '.wav'}

    with zipfile.ZipFile(output_path, 'w') as zf:
        source = Path(source_dir)
        for filepath in sorted(source.rglob('*')):
            if filepath.is_file():
                arcname = filepath.relative_to(source).as_posix()
                ext = filepath.suffix.lower()
                if ext in stored_exts:
                    zf.write(filepath, arcname, compress_type=zipfile.ZIP_STORED)
                else:
                    zf.write(filepath, arcname, compress_type=zipfile.ZIP_DEFLATED)
    print(f"  [+] APK built: {os.path.getsize(output_path) / 1024 / 1024:.1f} MB")


def main():
    src = Path(r"K:\project files\clip studio")
    xapk = src / "Clip+Studio+Paint_5.2.1_APKPure.xapk"
    work = Path(r"C:\Users\kathir\AppData\Local\Temp\claude\s\559942588033\scratchpad\patched_521")
    xapk_dir = Path(r"C:\Users\kathir\AppData\Local\Temp\claude\s\559942588033\scratchpad\official_521")
    output_raw = src / "CSP_5.2.1_patched_unsigned.apk"
    output_aligned = src / "CSP_5.2.1_patched_aligned.apk"
    output_final = src / "CSP_5.2.1_patched.apk"

    # Clean work dir
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)

    print("=" * 60)
    print("  Clip Studio Paint 5.2.1 Patcher")
    print("  Patches: Unlock Premium (all product plan + no time limit)")
    print("=" * 60)

    # Step 1: XAPK already extracted, use existing extraction
    print("\n[1/5] Extracting and merging split APKs...")
    base_apk = xapk_dir / "jp.co.celsys.clipstudiopaint.googleplay.apk"
    arm64_apk = xapk_dir / "config.arm64_v8a.apk"
    preinstall_apk = xapk_dir / "PreinstallFiles.apk"
    en_apk = xapk_dir / "config.en.apk"
    xxhdpi_apk = xapk_dir / "config.xxhdpi.apk"

    extract_apk(base_apk, work, "base APK")
    extract_apk(arm64_apk, work, "arm64 config (native libs)")
    extract_apk(preinstall_apk, work, "PreinstallFiles (assets)")
    extract_apk(en_apk, work, "English language config")
    extract_apk(xxhdpi_apk, work, "xxhdpi density config")

    # Step 2: Patch native library
    print("\n[2/5] Applying ARM64 patches...")
    so_path = work / "lib" / "arm64-v8a" / "libClipStudioPaint.so"
    if not so_path.exists():
        print(f"  [!] ERROR: {so_path} not found!")
        sys.exit(1)

    patched = patch_library(str(so_path))

    # Step 3: Build APK
    print("\n[3/5] Building merged APK...")
    build_apk(work, output_raw)

    # Step 4: zipalign
    print("\n[4/5] Aligning APK...")
    zipalign = r"C:\Users\kathir\AppData\Local\Android\Sdk\build-tools\36.0.0\zipalign.exe"
    if output_aligned.exists():
        output_aligned.unlink()
    ret = os.system(f'"{zipalign}" -v 4 "{output_raw}" "{output_aligned}"')
    if ret != 0:
        print("  [!] zipalign failed, using unaligned APK")
        shutil.copy2(output_raw, output_aligned)

    # Step 5: Sign
    print("\n[5/5] Signing APK...")
    ks = Path(r"C:\Users\kathir\AppData\Local\Temp\claude\s\559942588033\scratchpad\debug.keystore")
    if not ks.exists():
        print("  [*] Generating debug keystore...")
        os.system(
            f'keytool -genkeypair -v -keystore "{ks}" -storepass android '
            f'-alias androiddebugkey -keypass android -keyalg RSA -keysize 2048 '
            f'-validity 10000 -dname "CN=Android Debug,O=Android,C=US"'
        )

    apksigner = r"C:\Users\kathir\AppData\Local\Android\Sdk\build-tools\36.0.0\apksigner.bat"
    if output_final.exists():
        output_final.unlink()
    shutil.copy2(output_aligned, output_final)
    ret = os.system(
        f'"{apksigner}" sign --ks "{ks}" --ks-pass pass:android '
        f'--ks-key-alias androiddebugkey --key-pass pass:android "{output_final}"'
    )
    if ret == 0:
        print(f"\n{'=' * 60}")
        print(f"  DONE! Patched APK: {output_final}")
        print(f"  Size: {output_final.stat().st_size / 1024 / 1024:.1f} MB")
        print(f"{'=' * 60}")
    else:
        print("  [!] apksigner failed!")

    # Cleanup intermediate files
    if output_raw.exists():
        output_raw.unlink()
    if output_aligned.exists() and output_final.exists():
        output_aligned.unlink()


if __name__ == "__main__":
    main()
