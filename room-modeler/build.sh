#!/bin/bash
set -euo pipefail

source_dir=$(cd "$(dirname "$0")" && pwd -P)
workspace=$(dirname "$source_dir")
destination="$workspace/outputs/照片建模.app"

staging=$(mktemp -d "${TMPDIR:-/tmp}/room-modeler-build.XXXXXX")
trap 'rm -rf "$staging"' EXIT
app="$staging/照片建模.app"
resources="$app/Contents/Resources"
mkdir -p "$app/Contents/MacOS" "$resources/engine"
ditto "$source_dir/web" "$resources/web"
if [[ ! -x "$source_dir/node_modules/.bin/esbuild" ]]; then
  npm --prefix "$source_dir" ci --no-audit --no-fund >&2
fi
(cd "$source_dir" && npm --silent run bundle-viewer -- --outfile="$resources/web/viewer.bundle.js")
cp "$source_dir/node_modules/three/LICENSE" "$resources/THREE-LICENSE.txt"
for file in analyze.py codex_client.py quality.py review.py build_scene.py render_overview.py import_room.gd; do cp "$source_dir/engine/$file" "$resources/engine/"; done
ditto "$source_dir/assets/furniture" "$resources/furniture"
ditto "$source_dir/assets/textures" "$resources/textures"

cat > "$app/Contents/Info.plist" <<'EOF'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>CFBundleIdentifier</key><string>cn.roommodeler.desktop</string>
<key>CFBundleExecutable</key><string>RoomModeler</string>
<key>CFBundleName</key><string>照片建模</string>
<key>CFBundleDisplayName</key><string>照片建模</string>
<key>CFBundlePackageType</key><string>APPL</string>
<key>CFBundleShortVersionString</key><string>0.6.0</string>
<key>CFBundleVersion</key><string>12</string>
<key>LSMinimumSystemVersion</key><string>13.0</string>
<key>NSHighResolutionCapable</key><true/>
</dict></plist>
EOF
swiftc -O -target "$(uname -m)-apple-macosx13.0" -framework AppKit -framework WebKit \
  -framework ImageIO -framework UniformTypeIdentifiers \
  "$source_dir/App.swift" "$source_dir/ModelLibrary.swift" -o "$app/Contents/MacOS/RoomModeler"
xattr -cr "$app"
codesign --force --sign - "$app"
codesign --verify --strict "$app"
mkdir -p "$workspace/outputs"
if [[ -e "$destination" ]]; then
  mv "$destination" "$staging/previous.app"
fi
if ! mv "$app" "$destination"; then
  if [[ -e "$staging/previous.app" ]]; then mv "$staging/previous.app" "$destination"; fi
  exit 1
fi
printf '%s\n' "$destination"
