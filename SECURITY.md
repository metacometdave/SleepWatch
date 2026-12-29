# Security

## Reporting a problem

Please don't open a public issue. Contact the maintainer privately through [GitHub](https://github.com/metacometdave) first.

## What SleepWatch can touch

- **Radios and Bluetooth devices.** It switches WiFi and Bluetooth power and reconnects paired devices. It never needs an admin password.
- **Files.** Settings are in `~/.sleepwatch.json`. Sleep history is in `~/Library/Application Support/SleepWatch/`. Only your user account can read them, and they hold Bluetooth addresses and sleep times.
- **Network.** One HTTPS request to GitHub's API for the latest version number, at launch or when you ask. Turn it off in Settings. SleepWatch never downloads or installs an update. It opens the releases page.

## How it protects itself

- The panel is a local page that can't load anything from the network. Only its own script can run, checked by hash.
- The app accepts a short list of messages from the panel, and only from its own page.
- Saved files and GitHub's replies are checked before use. Anything unexpected is ignored.
- Commands run without a shell. Only a valid Bluetooth address is ever passed to one.
- Release builds install dependencies by exact version and checksum.

## Known limits

- Releases aren't notarized by Apple, so macOS warns the first time you open one. Compare the download's SHA-256 with the one in the release notes: `shasum -a 256 SleepWatch.zip`
- A program already running as you can change SleepWatch's files, as it can any app's.
