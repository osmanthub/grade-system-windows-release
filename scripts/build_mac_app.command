#!/bin/zsh
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
APP_NAME="学生一体化成绩系统"
EXECUTABLE_NAME="GradeSystem"
APP_PATH="$ROOT_DIR/release/mac/${APP_NAME}.app"
STAGING_APP_PATH="/private/tmp/${APP_NAME}.app"
MACOS_DIR="$APP_PATH/Contents/MacOS"
RESOURCES_DIR="$APP_PATH/Contents/Resources"
STAGING_MACOS_DIR="$STAGING_APP_PATH/Contents/MacOS"
STAGING_RESOURCES_DIR="$STAGING_APP_PATH/Contents/Resources"
MODULE_CACHE="/private/tmp/grade_swift_module_cache"
ARM_BINARY="$ROOT_DIR/build/${APP_NAME}_arm64"
X86_BINARY="$ROOT_DIR/build/${APP_NAME}_x86_64"
PYINSTALLER_WORK="$ROOT_DIR/build/pyinstaller_backend_cli"
PYINSTALLER_SPEC="$ROOT_DIR/build/backend_cli_spec"
PYINSTALLER_CONFIG="$ROOT_DIR/build/pyinstaller_config"
BACKEND_RUNTIME_DIR="$RESOURCES_DIR/backend_runtime"

clean_macos_metadata() {
    local target="$1"
    chmod -R u+w "$target" 2>/dev/null || true
    xattr -rd com.apple.FinderInfo "$target" 2>/dev/null || true
    xattr -rd com.apple.ResourceFork "$target" 2>/dev/null || true
    xattr -cr "$target" || true
}

cd "$ROOT_DIR"

rm -rf "$APP_PATH" "$STAGING_APP_PATH"
mkdir -p "$MACOS_DIR" "$RESOURCES_DIR" "$MODULE_CACHE"

"$ROOT_DIR/.venv/bin/python" "$ROOT_DIR/assets/generate_app_icon.py" >/dev/null
cp "$ROOT_DIR/assets/AppIcon.icns" "$RESOURCES_DIR/AppIcon.icns"

CLANG_MODULE_CACHE_PATH="$MODULE_CACHE" \
SWIFT_MODULE_CACHE_PATH="$MODULE_CACHE" \
swiftc -target arm64-apple-macos10.15 native_mac_app/main.swift -o "$ARM_BINARY"

CLANG_MODULE_CACHE_PATH="$MODULE_CACHE" \
SWIFT_MODULE_CACHE_PATH="$MODULE_CACHE" \
swiftc -target x86_64-apple-macos10.15 native_mac_app/main.swift -o "$X86_BINARY"

lipo -create "$ARM_BINARY" "$X86_BINARY" -output "$MACOS_DIR/$EXECUTABLE_NAME"

mkdir -p "$PYINSTALLER_CONFIG"
rm -rf "$BACKEND_RUNTIME_DIR" "$RESOURCES_DIR/backend_cli"
PYINSTALLER_CONFIG_DIR="$PYINSTALLER_CONFIG" \
"$ROOT_DIR/.venv/bin/python" -m PyInstaller -y \
    --console \
    --onedir \
    --target-arch universal2 \
    --name backend_cli \
    --distpath "$BACKEND_RUNTIME_DIR" \
    --workpath "$PYINSTALLER_WORK" \
    --specpath "$PYINSTALLER_SPEC" \
    --collect-all openpyxl \
    --collect-all docx \
    --collect-all lxml \
    backend_cli.py

cat > "$APP_PATH/Contents/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>CFBundleExecutable</key>
    <string>$EXECUTABLE_NAME</string>
    <key>CFBundleIdentifier</key>
    <string>edu.local.integrated-grade-system.native</string>
    <key>CFBundleName</key>
    <string>$APP_NAME</string>
    <key>CFBundleDisplayName</key>
    <string>$APP_NAME</string>
    <key>CFBundleIconFile</key>
    <string>AppIcon</string>
    <key>CFBundlePackageType</key>
    <string>APPL</string>
    <key>CFBundleShortVersionString</key>
    <string>2.0</string>
    <key>CFBundleVersion</key>
    <string>5</string>
    <key>LSMinimumSystemVersion</key>
    <string>10.15</string>
    <key>NSHighResolutionCapable</key>
    <true/>
    <key>NSPrincipalClass</key>
    <string>NSApplication</string>
</dict>
</plist>
PLIST

for file in \
    backend_generate.py \
    backend_import_workbook.py \
    grade_workbook.py \
    generate_course_attainment_report.py \
    workbook_layout.py \
    requirements.txt
do
    cp "$ROOT_DIR/$file" "$RESOURCES_DIR/$file"
done

clean_macos_metadata "$APP_PATH"
rm -rf "$STAGING_APP_PATH"
cp -R "$APP_PATH" "$STAGING_APP_PATH"
clean_macos_metadata "$STAGING_APP_PATH"
codesign --force --deep --sign - "$STAGING_APP_PATH"
rm -rf "$APP_PATH"
ditto --norsrc --noextattr --noqtn "$STAGING_APP_PATH" "$APP_PATH"
clean_macos_metadata "$APP_PATH"
codesign --force --deep --sign - "$APP_PATH"
clean_macos_metadata "$APP_PATH"
codesign --force --deep --sign - "$APP_PATH"
ditto -c -k --norsrc --noextattr --noqtn --keepParent "$APP_PATH" "$ROOT_DIR/release/mac/${APP_NAME}.zip"

rm -rf "$ROOT_DIR/build/pkgroot"
mkdir -p "$ROOT_DIR/build/pkgroot/Applications"
cp -R "$APP_PATH" "$ROOT_DIR/build/pkgroot/Applications/$APP_NAME.app"
clean_macos_metadata "$ROOT_DIR/build/pkgroot/Applications/$APP_NAME.app"
pkgbuild --root "$ROOT_DIR/build/pkgroot" \
    --identifier "edu.local.integrated-grade-system.native" \
    --version "2.1" \
    --install-location "/" \
    "$ROOT_DIR/release/mac/${APP_NAME}.pkg"

DMG_PATH="$ROOT_DIR/release/mac/${APP_NAME}_macOS_安装镜像.dmg"
rm -f "$DMG_PATH"
if hdiutil create -volname "$APP_NAME" \
    -srcfolder "$APP_PATH" \
    -ov \
    -format UDZO \
    "$DMG_PATH"; then
    echo "安装镜像已生成：$DMG_PATH"
else
    echo "当前环境无法创建 dmg；已保留 app、zip 和 pkg。"
fi

clean_macos_metadata "$APP_PATH"
codesign --force --deep --sign - "$APP_PATH"
codesign --verify --deep --strict "$APP_PATH"

echo "macOS 原生应用已生成：$APP_PATH"
echo "压缩包已生成：$ROOT_DIR/release/mac/${APP_NAME}.zip"
echo "安装包已生成：$ROOT_DIR/release/mac/${APP_NAME}.pkg"
rm -rf "$STAGING_APP_PATH"
