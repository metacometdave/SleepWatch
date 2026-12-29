#!/bin/bash
# Build SleepWatch.app for Intel and Apple Silicon.
# Usage: ./build.sh           a release build that runs on every supported Mac
#        ./build.sh --local   a quick build for this Mac only, with any Python 3
set -e
cd "$(dirname "$0")"

# The app can only run where the Python inside it can. python.org's 3.13 and 3.12
# support both chips back to macOS 10.13. Homebrew's Python supports one chip and
# recent macOS only, and Python 3.14 needs macOS 10.15.
PYTHON=""
for version in 3.13 3.12; do
    candidate="/Library/Frameworks/Python.framework/Versions/$version/bin/python$version"
    if [ -x "$candidate" ]; then PYTHON="$candidate"; break; fi
done
if [ -z "$PYTHON" ]; then
    if [ "$1" != "--local" ]; then
        echo "❌ A release build needs Python 3.13 from python.org (the universal2 installer):"
        echo "   https://www.python.org/downloads/macos/"
        echo "   To build for this Mac only, run: ./build.sh --local"
        exit 1
    fi
    PYTHON="$(command -v python3)"
fi

echo "🔨 Building with $PYTHON"
rm -rf build dist .build-venv
"$PYTHON" -m venv .build-venv
source .build-venv/bin/activate
if [ "$1" = "--local" ]; then
    pip install -q -r requirements-build.in
else
    # Checksums stop a tampered or swapped package from getting into a release.
    pip install -q --require-hashes --only-binary :all: -r requirements-build.txt
fi
python setup.py -q py2app

if [ "$1" != "--local" ]; then
    python check_bundle.py dist/SleepWatch.app
fi

# Apple Silicon only runs signed code. "-" is a free local signature.
codesign --force --deep --sign - dist/SleepWatch.app
codesign --verify --deep --strict dist/SleepWatch.app

# ditto keeps the links inside the app. Plain zip breaks them, and the signature too.
ditto -c -k --keepParent dist/SleepWatch.app dist/SleepWatch.zip

echo "✅ dist/SleepWatch.app"
echo "📦 dist/SleepWatch.zip ($(du -h dist/SleepWatch.zip | cut -f1))"
echo "🔒 SHA-256: $(shasum -a 256 dist/SleepWatch.zip | cut -d' ' -f1)"
