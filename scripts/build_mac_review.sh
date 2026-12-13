#!/bin/bash
# From project root. The caller supplies a clean staging directory with a frozen universal2 backend under runtime/.
set -euo pipefail
: "${V:?Specify staging directory in V}"
name="学生一体化成绩系统审核版"
program=GradeReview
bundle="$V/payload/Applications/$name.app"
mkdir -p "$bundle/Contents/MacOS" "$bundle/Contents/Resources" "$V/cache" "$V/artifacts"
export SWIFT_MODULE_CACHE_PATH="$V/cache" CLANG_MODULE_CACHE_PATH="$V/cache"
for arch in arm64 x86_64; do
    swiftc -D REVIEW_BUILD -target "${arch}-apple-macos10.15" -module-cache-path "$V/cache" -debug-prefix-map "$PWD"=. native_mac_app/main.swift -o "$V/GradeReview-$arch"
done
lipo -create "$V/GradeReview-arm64" "$V/GradeReview-x86_64" -output "$bundle/Contents/MacOS/$program"
ditto --norsrc --noextattr --noqtn "$V/runtime" "$bundle/Contents/Resources/backend_runtime"
cp assets/AppIcon.icns "$bundle/Contents/Resources/"
cat > "$bundle/Contents/Info.plist" <<END
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>CFBundleIdentifier</key><string>edu.local.integrated-grade-system.review</string>
<key>CFBundleExecutable</key><string>$program</string>
<key>CFBundleName</key><string>$name</string>
<key>CFBundleDisplayName</key><string>$name</string>
<key>CFBundlePackageType</key><string>APPL</string>
<key>CFBundleIconFile</key><string>AppIcon</string>
<key>CFBundleShortVersionString</key><string>2.3.4</string>
<key>CFBundleVersion</key><string>15</string>
<key>LSMinimumSystemVersion</key><string>14.0</string>
<key>NSHighResolutionCapable</key><true/>
<key>NSPrincipalClass</key><string>NSApplication</string>
</dict></plist>
END
chflags nohidden "$bundle"
xattr -cr "$bundle"
codesign --force --deep --sign - "$bundle"
codesign --verify --deep --strict "$bundle"
lipo -archs "$bundle/Contents/MacOS/$program"
lipo -archs "$bundle/Contents/Resources/backend_runtime/backend_cli/backend_cli"
"${BUILD_PYTHON:-python3}" scripts/verify_review_tree.py "$bundle"
pkgbuild --root "$V/payload" --identifier edu.local.integrated-grade-system.review --version 2.3.4 --install-location / "$V/GradeSystemReview.pkg"
printf '%s\n' '{"os":["14.0"],"arch":["arm64","x86_64"]}' | plutil -convert xml1 -o "$V/requirements.plist" -
productbuild --product "$V/requirements.plist" --package "$V/GradeSystemReview.pkg" "$V/artifacts/GradeSystem-2.3.4-macOS.pkg"
