# SleepWatch ⚡

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Platform: macOS](https://img.shields.io/badge/platform-macOS-blue.svg)](https://www.apple.com/macos)
[![GitHub release](https://img.shields.io/github/v/release/metacometdave/SleepWatch)](https://github.com/metacometdave/SleepWatch/releases)
[![PRs Welcome](https://img.shields.io/badge/PRs-welcome-brightgreen.svg)](CONTRIBUTING.md)

A lightweight macOS menu bar app that automatically turns off WiFi and Bluetooth when your Mac goes to sleep, reconnects your devices when it wakes, and shows how much battery each sleep used.

**Minimize battery drain when your MacBook lid is closed.**

## Features

- 🌙 **Sleep Report** - See the battery each sleep used and what woke your Mac
- ⚖️ **Compare nights** - Leave the radios on every other night to measure your real savings
- 🔋 **Radios off during sleep** - WiFi and Bluetooth turn off, then return to how you had them
- ⭐ **Starred devices** - Reconnect your favorites, or whatever was connected last
- 🚀 **Launch at login** - One switch in Settings
- 🔄 **Update checks** - Tells you when a new version is out

## Why SleepWatch?

macOS can keep WiFi and Bluetooth partly active during sleep, and that can wake your Mac and use battery. How much depends on your Mac, network and devices, so SleepWatch measures it instead of promising a number. Turn on **Compare nights** and it shows battery used per hour with the radios off and on, once it has three sleeps of each. It compares only the radios SleepWatch controls, so a radio you always keep off, or leave out in Settings, doesn't hold it up.

Battery level is reported in whole percents, so only sleeps of an hour or more, on battery throughout, count toward the comparison.

## Installation

### Download & Install (Recommended)

1. **Download** the latest release: [SleepWatch.zip](https://github.com/metacometdave/SleepWatch/releases)
2. **Unzip** the downloaded file
3. **Move** `SleepWatch.app` to your `/Applications` folder
4. **Launch** SleepWatch from Applications
5. **Allow Bluetooth** if macOS asks

That's it! The app will appear in your menu bar as a black lightning bolt icon

### Supported Macs

| | Supported |
|---|---|
| **macOS** | 10.13 High Sierra and later |
| **Chips** | Intel and Apple Silicon, in one app |
| **Laptops** | Full Sleep Report, including battery use |
| **Desktops** | Reports wakes instead of battery use |

The installed app needs nothing else. On macOS 10.13, install the latest Safari update, because the panel is drawn by the same engine.

### Auto-start on Login

1. Move `SleepWatch.app` to `/Applications` and open it
2. Click the menu bar icon and choose **Settings**
3. Turn on **Launch at login**

### Install from Source

If you prefer to run from source:

```bash
# Clone the repository
git clone https://github.com/metacometdave/SleepWatch.git
cd SleepWatch

# Optional: when running from source, blueutil is the most reliable route to Bluetooth
brew install blueutil

# Create virtual environment and install Python packages
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt

# Run the app
python sleepwatch.py
```

## Usage

Click the menu bar icon to open the panel.

| Tab | What's there |
|--------|-------------|
| **Report** | Your last seven sleeps of an hour or more. Swipe, use the arrow keys, or click a day. Each dot on the arc is a wake. |
| **Devices** | Star the Bluetooth devices to reconnect, or switch to whatever was connected last |
| **Settings** | What turns off during sleep, Compare nights, launch at login, light or dark appearance, updates, hide icon, quit |

Right-click the icon for a quick way to quit.

## Configuration

Settings are stored in `~/.sleepwatch.json`:

```json
{
  "wifi_enabled": true,
  "bluetooth_enabled": true,
  "auto_reconnect_bluetooth": true,
  "favorite_devices": ["00:1A:7D:DA:71:13", "00:1B:3F:22:44:55"],
  "reconnect_mode": "favorites",
  "compare_nights": false,
  "appearance": "auto",
  "hide_icon": false,
  "check_updates_on_startup": true
}
```

Quit SleepWatch before editing this file. Sleep history is in `~/Library/Application Support/SleepWatch/` and never leaves your Mac.

## How It Works

1. **Sleep** - On `NSWorkspaceWillSleepNotification`, SleepWatch notes the battery level and radio state, then turns the radios off before macOS sleeps
2. **Wake** - On `NSWorkspaceDidWakeNotification`, it turns back on only what it turned off and reconnects your devices. macOS rejoins WiFi itself
3. **Report** - It reads `pmset -g log` to find what woke the Mac in between

## Comparison to Alternatives

| Feature | SleepWatch | Bluesnooze | SleepWatcher Scripts |
|---------|--------------|------------|----------------------|
| **WiFi Control** | ✅ | ❌ | ✅ (manual) |
| **Bluetooth Control** | ✅ | ✅ | ✅ (manual) |
| **Favorite Devices** | ✅ | ❌ | ❌ |
| **Smart Reconnection** | ✅ | ✅ | ⚠️ Basic |
| **Menu Bar UI** | ✅ | ✅ | ❌ |
| **In-App Settings** | ✅ | ❌ | ❌ |
| **Hide Icon** | ✅ | ✅ | ❌ |
| **Launch at Login Toggle** | ✅ | ❌ (manual) | ❌ |
| **Open Source** | ✅ | ✅ | ✅ |
| **Language** | Python | Swift | Shell |
| **Homebrew Install** | ⚠️ Coming | ✅ | N/A |

## Troubleshooting

### App doesn't start

See what it prints:

```bash
/Applications/SleepWatch.app/Contents/MacOS/SleepWatch --self-test
```

### Devices don't reconnect
- Make sure **Reconnect Bluetooth devices** is on in Settings
- Check that the device is starred, if you chose **Starred devices**
- Check that devices are actually paired in System Settings

### WiFi doesn't turn off
- Check that **Turn off Wi-Fi** is on in Settings
- With **Compare nights** on, the radios stay on every other night
- If your Mac requires an administrator to change WiFi power, SleepWatch can't switch it

## Development

### Project Structure

```
sleepwatch/
├── sleepwatch.py          # Menu bar icon, panel, and messages to the page
├── ui/index.html          # The panel
├── controller.py          # What happens on sleep and wake
├── sleep_report.py        # Battery history and wake reasons
├── sleep_watcher.py       # Sleep/wake notifications
├── wifi_manager.py        # WiFi power
├── bluetooth_manager.py   # Bluetooth power and devices
├── native_bluetooth.py    # Bluetooth through macOS, with nothing to install
├── update_csp.py          # Run after editing the panel's script
├── check_bundle.py        # Confirms a build runs on old and new Macs
├── login_item.py          # Launch at login
├── config.py              # Settings
└── tests/                 # python3 -m unittest discover tests
```

### Running from Source

```bash
# Create virtual environment
python3 -m venv venv
source venv/bin/activate

# Install dependencies
pip install -r requirements.txt

# Run
python sleepwatch.py
```

### Building the App

```bash
./build.sh           # for every supported Mac; needs Python 3.13 from python.org
./build.sh --local   # for this Mac only, with any Python 3
```

A release build stops if any part of the app wouldn't run on an older Mac or the other chip. GitHub Actions tests and builds every push, then opens the app on macOS 15 and 26, on Intel and Apple Silicon.

## Contributing

Contributions are welcome! Please:

1. Fork the repo
2. Create a feature branch (`git checkout -b feature/amazing-feature`)
3. Commit your changes (`git commit -m 'Add amazing feature'`)
4. Push to the branch (`git push origin feature/amazing-feature`)
5. Open a Merge Request

## License

MIT License - see [LICENSE](LICENSE) file for details.

## Credits

Built with:
- [PyObjC](https://github.com/ronaldoussoren/pyobjc) - Python bridge to macOS
- [blueutil](https://github.com/toy/blueutil) - Bluetooth when running from source
- macOS `networksetup` - Built-in WiFi management

Inspired by [Bluesnooze](https://github.com/odlp/bluesnooze) but extended to handle WiFi and favorite device management.

## FAQs

### Can I hide the menu bar icon?

Yes, in **Settings**. SleepWatch keeps running. To bring the icon back, open SleepWatch again while it's running. If you run from source, restart it with `python sleepwatch.py --show-icon`.

### Why can't this be distributed via the App Store?

SleepWatch uses system-level APIs to control WiFi and Bluetooth which requires special permissions that App Store apps cannot request. However, the app is open source and the release builds can be notarized by Apple for security.

### Can I customize which devices auto-reconnect?

Yes. In **Devices**, choose **Starred devices** and star the ones you want.

### Does this work with third-party Bluetooth devices?

Yes! Any Bluetooth device that pairs with your Mac can be managed by SleepWatch.

### How do updates work?

SleepWatch checks GitHub at launch and shows a new version in **Settings**. Clicking it opens the releases page in your browser. SleepWatch never installs anything itself.

## Contributing

Contributions are welcome! Whether it's:
- 🐛 Bug fixes
- ✨ New features
- 📝 Documentation improvements
- 💡 Ideas and suggestions

Please read [CONTRIBUTING.md](CONTRIBUTING.md) for details on how to get started.

## Support

- 🐛 **Bug reports:** [GitHub Issues](https://github.com/metacometdave/SleepWatch/issues)
- 💬 **Questions:** [Discussions](https://github.com/metacometdave/SleepWatch/discussions)
- ⭐ **Star the repo** if you find it useful!

---

Made with 🌙 to save your battery life
