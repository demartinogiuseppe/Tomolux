#!/usr/bin/env bash
# Build the ffmpeg program bundled in the standalone apps, from source:
#   ffmpeg (native codecs only) + x264 (H.264 encoder) + x265 (H.265 10-bit encoder).
# Nothing else is linked in (--disable-autodetect), so the licence of the result is
# simply GPL-2.0-or-later (ffmpeg built with --enable-gpl, x264, x265).
#
#   packaging/ffmpeg/build.sh OUTDIR
#
# OUTDIR receives:
#   ffmpeg[.exe]                       the program
#   licenses/ffmpeg/...                licence texts of ffmpeg, x264 and x265
#   build-info.txt                     versions, commits, checksums and configure line
#   ffmpeg-sources.tar.gz              the complete corresponding source: the exact source
#                                      trees built here, this script and versions.env
# Runs on Linux (gcc), macOS (clang) and Windows (MSYS2 UCRT64).
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
OUT="$(mkdir -p "$1" && cd "$1" && pwd)"
# shellcheck source=/dev/null
source "$HERE/versions.env"

WORK="$OUT/work"
SRC="$WORK/src"
PREFIX="$WORK/prefix"
rm -rf "$WORK"
mkdir -p "$SRC" "$PREFIX" "$OUT/licenses/ffmpeg"
JOBS="$(getconf _NPROCESSORS_ONLN 2>/dev/null || echo 4)"
export PKG_CONFIG_PATH="$PREFIX/lib/pkgconfig"

case "$(uname -s)" in
  Linux*) OS=linux ;;
  Darwin*) OS=macos ;;
  MINGW* | MSYS* | CYGWIN*) OS=windows ;;
  *) echo "unsupported system $(uname -s)" >&2; exit 1 ;;
esac
echo "== building ffmpeg $FFMPEG_VERSION for $OS with $JOBS jobs"

sha() { if command -v sha256sum >/dev/null; then sha256sum "$1" | cut -d' ' -f1; else shasum -a 256 "$1" | cut -d' ' -f1; fi; }

# ------------------------------------------------------------------ sources
cd "$SRC"
curl -fsSL --retry 4 -o "ffmpeg-$FFMPEG_VERSION.tar.xz" "https://ffmpeg.org/releases/ffmpeg-$FFMPEG_VERSION.tar.xz"
tar -xJf "ffmpeg-$FFMPEG_VERSION.tar.xz"

git clone --quiet --depth 1 --branch "$X264_REF" "$X264_REPO" x264
X264_COMMIT="$(git -C x264 rev-parse HEAD)"
git -C x264 archive --format=tar.gz --prefix="x264-$X264_COMMIT/" -o "$SRC/x264-$X264_COMMIT.tar.gz" HEAD

git clone --quiet --depth 1 --branch "$X265_REF" "$X265_REPO" x265
X265_COMMIT="$(git -C x265 rev-parse HEAD)"
git -C x265 archive --format=tar.gz --prefix="x265-$X265_REF/" -o "$SRC/x265-$X265_REF.tar.gz" HEAD

# ------------------------------------------------------------------ x264
cd "$SRC/x264"
./configure --prefix="$PREFIX" --enable-static --enable-pic --disable-cli --disable-opencl \
  --disable-lavf --disable-swscale --disable-ffms --disable-gpac --disable-lsmash
make -j"$JOBS"
make install

# ------------------------------------------------------------------ x265 (10-bit only: medconv's H.265 output is yuv420p10le)
X265_FLAGS=(-DCMAKE_INSTALL_PREFIX="$PREFIX" -DCMAKE_BUILD_TYPE=Release -DENABLE_SHARED=OFF -DENABLE_CLI=OFF
  -DHIGH_BIT_DEPTH=ON -DMAIN12=OFF -DCMAKE_POLICY_VERSION_MINIMUM=3.5)
GENERATOR="Unix Makefiles"
case "$OS" in
  macos) X265_FLAGS+=(-DENABLE_ASSEMBLY=OFF -DCMAKE_OSX_DEPLOYMENT_TARGET=11.0) ;;
  windows) GENERATOR="MSYS Makefiles" ;;
esac
# CMake 4 refuses the OLD behaviour of two policies that x265's CMakeLists still sets;
# the NEW behaviour is fine for this build. (The archived source is the unmodified tree;
# this script, included with it, makes the same change.)
sed -i.orig -e '/cmake_policy(SET CMP0025 OLD)/d' -e '/cmake_policy(SET CMP0054 OLD)/d' "$SRC/x265/source/CMakeLists.txt"
mkdir -p "$SRC/x265/build-medconv"
cd "$SRC/x265/build-medconv"
cmake -G "$GENERATOR" "${X265_FLAGS[@]}" ../source
make -j"$JOBS"
make install

# ------------------------------------------------------------------ ffmpeg
case "$OS" in
  linux) EXTRA_LDFLAGS="-static-libgcc -static-libstdc++"; EXTRA_LIBS="-lstdc++ -lpthread -lm" ;;
  macos) EXTRA_LDFLAGS="-mmacosx-version-min=11.0"; EXTRA_LIBS="-lc++" ;;
  windows) EXTRA_LDFLAGS="-static"; EXTRA_LIBS="-lstdc++ -lpthread" ;;
esac
cd "$SRC/ffmpeg-$FFMPEG_VERSION"
CONFIGURE=(--prefix="$PREFIX" --pkg-config-flags=--static --enable-static --disable-shared
  --enable-gpl --enable-libx264 --enable-libx265
  --disable-autodetect --disable-network --disable-doc --disable-ffplay --disable-ffprobe --disable-debug
  --extra-cflags="-I$PREFIX/include" --extra-ldflags="-L$PREFIX/lib $EXTRA_LDFLAGS" --extra-libs="$EXTRA_LIBS")
./configure "${CONFIGURE[@]}" || { tail -50 ffbuild/config.log; exit 1; }
make -j"$JOBS"

EXE=ffmpeg
[ "$OS" = windows ] && EXE=ffmpeg.exe
cp "$EXE" "$OUT/$EXE"
[ "$OS" = windows ] || strip "$OUT/$EXE" 2>/dev/null || true

# ------------------------------------------------------------------ licences and build information
for f in COPYING.GPLv2 COPYING.GPLv3 COPYING.LGPLv2.1 COPYING.LGPLv3 LICENSE.md CREDITS; do
  [ -f "$f" ] && cp "$f" "$OUT/licenses/ffmpeg/ffmpeg-$f"
done
cp "$SRC/x264/COPYING" "$OUT/licenses/ffmpeg/x264-COPYING"
cp "$SRC/x265/COPYING" "$OUT/licenses/ffmpeg/x265-COPYING"

{
  echo "ffmpeg program bundled with medconv"
  echo "Licence: GPL-2.0-or-later (ffmpeg with --enable-gpl, x264, x265; no other external library)"
  echo
  echo "ffmpeg $FFMPEG_VERSION  https://ffmpeg.org/releases/ffmpeg-$FFMPEG_VERSION.tar.xz"
  echo "  sha256 $(sha "$SRC/ffmpeg-$FFMPEG_VERSION.tar.xz")"
  echo "x264 $X264_REF  $X264_REPO  commit $X264_COMMIT"
  echo "  sha256 $(sha "$SRC/x264-$X264_COMMIT.tar.gz") (git archive)"
  echo "x265 $X265_REF  $X265_REPO  commit $X265_COMMIT"
  echo "  sha256 $(sha "$SRC/x265-$X265_REF.tar.gz") (git archive)"
  echo
  echo "Built on $OS with: $(cc --version 2>/dev/null | head -1 || true)"
  echo "ffmpeg configure: ${CONFIGURE[*]}"
  echo "x265 cmake: ${X265_FLAGS[*]}"
  echo
  "$OUT/$EXE" -hide_banner -version
} > "$OUT/build-info.txt"
cp "$OUT/build-info.txt" "$OUT/licenses/ffmpeg/build-info.txt"

# ------------------------------------------------------------------ corresponding source
STAGE="$WORK/ffmpeg-sources"
mkdir -p "$STAGE/build-scripts"
cp "$SRC/ffmpeg-$FFMPEG_VERSION.tar.xz" "$SRC/x264-$X264_COMMIT.tar.gz" "$SRC/x265-$X265_REF.tar.gz" "$STAGE/"
cp "$HERE/build.sh" "$HERE/versions.env" "$STAGE/build-scripts/"
cp "$OUT/build-info.txt" "$STAGE/"
cat > "$STAGE/README.txt" <<'TXT'
Complete corresponding source of the ffmpeg program included in the medconv apps.

- ffmpeg-*.tar.xz       FFmpeg release tarball, as downloaded from ffmpeg.org
- x264-*.tar.gz         x264 source tree at the commit that was built
- x265-*.tar.gz         x265 source tree at the release tag that was built
- build-scripts/        the script and versions used to build it (build.sh OUTDIR)
- build-info.txt        versions, commits, checksums, configure options and compiler

These components are licensed under the GNU General Public License, version 2 or later.
TXT
tar -C "$WORK" -czf "$OUT/ffmpeg-sources.tar.gz" ffmpeg-sources

rm -rf "$WORK"
echo "== done"
cat "$OUT/build-info.txt" | head -12
