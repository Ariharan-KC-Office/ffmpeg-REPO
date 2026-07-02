#!/usr/bin/env python3
"""
codec_distribute.py
-------------------
Convert a folder of source audio files into a mix of codecs / sample rates
matching a target distribution, using ffmpeg.

Target distribution (share of total files):
    PCM   51%  ->  16 kHz (40%)  +  8 kHz (11%)
    AAC   21%  ->  16 kHz
    MP3   12%  ->  16 kHz
    FLAC   6%  ->  16 kHz
    Opus   6%  ->   8 kHz
    G.711  2%  ->   8 kHz  (mu-law 1% + a-law 1%)
    AMR    1%  ->   8 kHz  (AMR-NB, mono)
    Vorbis 1%  ->  16 kHz

Usage:
    python codec_distribute.py INPUT_DIR OUTPUT_DIR [--seed 42] [--dry-run]

Notes:
- Files are shuffled (seeded, reproducible) and allocated by the largest-
  remainder method so the counts sum exactly to the number of input files.
- A manifest.csv is written to OUTPUT_DIR listing source -> target + settings.
- FFMPEG path is set explicitly below (FFMPEG_PATH). If that file is not
  found, the script falls back to "ffmpeg" on the system PATH.
"""

import argparse
import csv
import math
import os
import random
import shutil
import subprocess
import sys

# ---- ffmpeg location -----------------------------------------------------
# Explicit path to ffmpeg.exe. If this file exists it is used directly;
# otherwise the script falls back to "ffmpeg" found on the system PATH.
FFMPEG_PATH = r"C:\Users\OW_USER\AppData\Local\Microsoft\WinGet\Packages\Gyan.FFmpeg_Microsoft.Winget.Source_8wekyb3d8bbwe\ffmpeg-8.1.2-full_build\bin\ffmpeg.exe" 


def resolve_ffmpeg():
    if os.path.isfile(FFMPEG_PATH):
        return FFMPEG_PATH
    found = shutil.which("ffmpeg")
    if found:
        return found
    sys.exit("ERROR: ffmpeg not found. Set FFMPEG_PATH at the top of this "
             "script to your ffmpeg.exe, or add ffmpeg to your PATH.")


FFMPEG = resolve_ffmpeg()

# ---- Target format table -------------------------------------------------
# share      : fraction of the total file count
# sr         : output sample rate (Hz)
# codec      : ffmpeg -c:a value
# ext        : output file extension
# mono       : force single channel (required by AMR-NB and typical for G.711)
# extra      : extra ffmpeg args (bitrate, etc.)
FORMATS = [
    {"key": "pcm_16k",  "share": 0.40, "sr": 16000, "codec": "pcm_s16le",        "ext": "wav",  "mono": False, "extra": []},
    {"key": "pcm_8k",   "share": 0.11, "sr": 8000,  "codec": "pcm_s16le",        "ext": "wav",  "mono": False, "extra": []},
    {"key": "aac_16k",  "share": 0.21, "sr": 16000, "codec": "aac",              "ext": "aac",  "mono": False, "extra": ["-b:a", "64k"]},
    {"key": "mp3_16k",  "share": 0.12, "sr": 16000, "codec": "libmp3lame",       "ext": "mp3",  "mono": False, "extra": ["-b:a", "64k"]},
    {"key": "flac_16k", "share": 0.06, "sr": 16000, "codec": "flac",             "ext": "flac", "mono": False, "extra": []},
    {"key": "opus_8k",  "share": 0.06, "sr": 8000,  "codec": "libopus",          "ext": "opus", "mono": False, "extra": ["-b:a", "24k"]},
    {"key": "g711_ulaw_8k", "share": 0.01, "sr": 8000, "codec": "pcm_mulaw",     "ext": "wav",  "mono": True,  "extra": []},
    {"key": "g711_alaw_8k", "share": 0.01, "sr": 8000, "codec": "pcm_alaw",      "ext": "wav",  "mono": True,  "extra": []},
    {"key": "amr_8k",   "share": 0.01, "sr": 8000,  "codec": "libopencore_amrnb", "ext": "amr", "mono": True,  "extra": ["-b:a", "12.2k"]},
    {"key": "vorbis_16k", "share": 0.01, "sr": 16000, "codec": "libvorbis",      "ext": "ogg",  "mono": False, "extra": ["-q:a", "4"]},
]

AUDIO_EXTS = {".wav", ".flac", ".mp3", ".m4a", ".aac", ".ogg", ".opus", ".amr", ".wma", ".aif", ".aiff"}


def check_ffmpeg():
    enc = subprocess.run([FFMPEG, "-hide_banner", "-encoders"],
                         capture_output=True, text=True).stdout
    return {f["key"]: (f["codec"] in enc) for f in FORMATS}


def collect_files(input_dir):
    files = []
    for root, _, names in os.walk(input_dir):
        for n in names:
            if os.path.splitext(n)[1].lower() in AUDIO_EXTS:
                files.append(os.path.join(root, n))
    return sorted(files)


def allocate(n, formats):
    """Largest-remainder allocation so counts sum exactly to n."""
    raw = [(f["key"], n * f["share"]) for f in formats]
    floors = {k: math.floor(v) for k, v in raw}
    remainder = n - sum(floors.values())
    # distribute leftover to the largest fractional parts
    fracs = sorted(raw, key=lambda kv: (kv[1] - math.floor(kv[1])), reverse=True)
    for i in range(remainder):
        floors[fracs[i % len(fracs)][0]] += 1
    return floors


def build_cmd(src, dst, fmt):
    cmd = [FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-i", src,
           "-ar", str(fmt["sr"]), "-c:a", fmt["codec"]]
    if fmt["mono"]:
        cmd += ["-ac", "1"]
    cmd += fmt["extra"]
    cmd += [dst]
    return cmd


def main():
    ap = argparse.ArgumentParser(description="Distribute/downsample audio into a codec mix via ffmpeg.")
    ap.add_argument("input_dir")
    ap.add_argument("output_dir")
    ap.add_argument("--seed", type=int, default=42, help="Shuffle seed for reproducible allocation.")
    ap.add_argument("--dry-run", action="store_true", help="Plan only; write no files.")
    args = ap.parse_args()

    print(f"Using ffmpeg: {FFMPEG}")
    available = check_ffmpeg()
    files = collect_files(args.input_dir)
    if not files:
        sys.exit(f"No audio files found under {args.input_dir}")

    counts = allocate(len(files), FORMATS)

    print(f"Found {len(files)} files. Planned allocation:")
    for f in FORMATS:
        flag = "" if available[f["key"]] else "  [encoder MISSING -> will skip]"
        print(f"  {f['key']:<14} {counts[f['key']]:>5}  ({f['share']*100:.0f}%){flag}")

    # assign files to buckets
    random.seed(args.seed)
    shuffled = files[:]
    random.shuffle(shuffled)
    plan, idx = [], 0
    for f in FORMATS:
        for _ in range(counts[f["key"]]):
            plan.append((shuffled[idx], f)); idx += 1

    os.makedirs(args.output_dir, exist_ok=True)
    manifest = os.path.join(args.output_dir, "manifest.csv")
    ok = skip = fail = 0

    with open(manifest, "w", newline="", encoding="utf-8") as mf:
        w = csv.writer(mf)
        w.writerow(["source", "target", "format_key", "codec", "sample_rate_hz", "channels", "status"])
        for src, fmt in plan:
            base = os.path.splitext(os.path.basename(src))[0]
            out_sub = os.path.join(args.output_dir, fmt["key"])
            dst = os.path.join(out_sub, f"{base}.{fmt['ext']}")
            ch = "mono" if fmt["mono"] else "source"

            if not available[fmt["key"]]:
                skip += 1
                w.writerow([src, dst, fmt["key"], fmt["codec"], fmt["sr"], ch, "SKIPPED_no_encoder"])
                continue
            if args.dry_run:
                w.writerow([src, dst, fmt["key"], fmt["codec"], fmt["sr"], ch, "DRY_RUN"])
                continue

            os.makedirs(out_sub, exist_ok=True)
            r = subprocess.run(build_cmd(src, dst, fmt), capture_output=True, text=True)
            if r.returncode == 0:
                ok += 1
                w.writerow([src, dst, fmt["key"], fmt["codec"], fmt["sr"], ch, "OK"])
            else:
                fail += 1
                w.writerow([src, dst, fmt["key"], fmt["codec"], fmt["sr"], ch, f"FAIL: {r.stderr.strip()[:120]}"])
                print(f"  FAIL {os.path.basename(src)} -> {fmt['key']}: {r.stderr.strip()[:120]}")

    print(f"\nDone. OK={ok}  skipped={skip}  failed={fail}")
    print(f"Manifest: {manifest}")


if __name__ == "__main__":
    main()