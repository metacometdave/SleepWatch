# Quick Start

1. Click the SleepWatch icon in the menu bar.
2. In **Devices**, star what should reconnect after waking. If Bluetooth needs `blueutil`, the panel offers to install it.
3. In **Settings**, turn on **Launch at login**.
4. To measure your savings, choose **Start comparing** in **Report**.

## Check it works

1. Close the lid for 30 seconds, then open it.
2. WiFi and Bluetooth should return to how you had them, and your devices should reconnect.
3. Leave the Mac asleep for an hour or more on battery. A report appears the next time you open the panel.

## Try the Sleep Report commands yourself

```bash
pmset -g batt
pmset -g log | grep -E "Wake +(DarkWake|Wake) from" | tail
```
