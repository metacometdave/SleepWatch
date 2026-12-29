#!/usr/bin/env python3
"""
SleepWatch - macOS menu bar app that turns WiFi and Bluetooth off during sleep
and reports how much battery each sleep used.

This file is the macOS shell: menu bar icon, panel, and messages to and from
ui/index.html. What happens on sleep and wake is in controller.py.
"""
import fcntl
import json
import os
import subprocess
import sys
import threading
import time

if __name__ == '__main__' and sys.argv[1:2] == ['--connect']:
    # A short-lived copy of the app that connects one Bluetooth device and exits.
    import native_bluetooth
    try:
        connected = native_bluetooth.connect(sys.argv[2])
    except Exception as e:
        print(f'Could not connect: {e}')
        connected = False
    os._exit(0 if connected else 1)

import objc
from AppKit import (
    NSAppearance, NSApplication, NSApplicationActivationPolicyAccessory, NSEventMaskLeftMouseUp,
    NSEventMaskRightMouseUp, NSEventTypeRightMouseUp, NSImage, NSMenu, NSMenuItem, NSPopover,
    NSPopoverBehaviorTransient, NSSquareStatusItemLength, NSStatusBar, NSView, NSViewController,
)
from Foundation import NSURL, NSMakeRect, NSMakeSize, NSMinYEdge, NSObject, NSThread
from PyObjCTools import AppHelper
from WebKit import WKWebsiteDataStore, WKWebView, WKWebViewConfiguration

import login_item
from bluetooth_manager import BluetoothManager
from config import CHOICES, DATA_DIR, Config
from controller import SleepController
from sleep_report import SleepHistory, read_battery
from sleep_watcher import SleepWatcher
from update_checker import check_for_updates
from version import GITHUB_RELEASES_URL, __version__
from wifi_manager import WiFiManager

RESOURCES = os.environ.get('RESOURCEPATH') or os.path.dirname(os.path.abspath(__file__))
PANEL_SIZE = (360, 590)

# The only settings the panel may switch.
SWITCHES = ('wifi_enabled', 'bluetooth_enabled', 'auto_reconnect_bluetooth',
            'compare_nights', 'check_updates_on_startup')


# Dark needs macOS 10.14. On 10.13 it's None, and the panel hides the choice.
APPEARANCES = {'light': 'NSAppearanceNameAqua', 'dark': 'NSAppearanceNameDarkAqua'}


def in_background(work, *args):
    threading.Thread(target=work, args=args, daemon=True).start()


def on_main(work, timeout=5):
    """Run work on the main thread and return its result, or None if it's too slow."""
    if NSThread.isMainThread():
        return work()
    done, result = threading.Event(), []

    def call():
        try:
            result.append(work())
        finally:
            done.set()

    AppHelper.callAfter(call)
    done.wait(timeout)
    return result[0] if result else None


def open_url(url):
    subprocess.Popen(['/usr/bin/open', url])


class AppDelegate(NSObject, protocols=[objc.protocolNamed('WKScriptMessageHandler')]):

    def applicationDidFinishLaunching_(self, notification):
        self.config = Config()
        self.wifi = WiFiManager()
        self.bluetooth = BluetoothManager(on_main)
        self.history = SleepHistory()
        self.controller = SleepController(self.config, self.wifi, self.bluetooth, self.history)
        self.hardware = {'wifi': None, 'bluetooth': None, 'devices': [], 'battery': True}
        self.update = {'status': 'idle', 'version': None}
        self.page_ready = False

        self.build_status_item()
        self.build_panel()
        if '--self-test' in sys.argv:
            AppHelper.callLater(30, self.finish_self_test, None)
            return

        self.watcher = SleepWatcher.alloc().init()
        self.watcher.start(self.controller.on_sleep, self.woke)

        in_background(self.startup)

    @objc.python_method
    def startup(self):
        self.controller.recover()
        self.read_hardware()
        if self.config.get('check_updates_on_startup'):
            self.check_updates()

    # Sleep and wake

    @objc.python_method
    def woke(self):
        in_background(self.after_wake, self.controller.cycle)

    @objc.python_method
    def after_wake(self, cycle):
        sleep = self.controller.on_wake(cycle)
        self.read_hardware()
        if sleep:
            time.sleep(5)  # reading the power log is heavy, so let the Mac settle
            self.controller.add_wake_reasons(sleep)
            AppHelper.callAfter(self.push_state)

    # Menu bar icon and panel

    @objc.python_method
    def build_status_item(self):
        self.item = NSStatusBar.systemStatusBar().statusItemWithLength_(NSSquareStatusItemLength)
        button = self.item.button()
        image = NSImage.alloc().initWithContentsOfFile_(os.path.join(RESOURCES, 'icon@2x.png'))
        if image:
            image.setSize_(NSMakeSize(22, 22))  # 44 pixels, so it's sharp on Retina displays
            image.setTemplate_(True)
            button.setImage_(image)
        else:
            button.setTitle_('SW')
        button.setToolTip_('SleepWatch')
        button.setTarget_(self)
        button.setAction_('iconClicked:')
        button.sendActionOn_(NSEventMaskLeftMouseUp | NSEventMaskRightMouseUp)
        self.item.setVisible_(not self.config.get('hide_icon'))

    @objc.python_method
    def build_panel(self):
        frame = NSMakeRect(0, 0, *PANEL_SIZE)
        settings = WKWebViewConfiguration.alloc().init()
        settings.setWebsiteDataStore_(WKWebsiteDataStore.nonPersistentDataStore())
        settings.userContentController().addScriptMessageHandler_name_(self, 'sleepwatch')
        self.web = WKWebView.alloc().initWithFrame_configuration_(frame, settings)
        self.web.setValue_forKey_(False, 'drawsBackground')  # show the panel's own material

        view = NSView.alloc().initWithFrame_(frame)
        view.setWantsLayer_(True)
        view.layer().setCornerRadius_(12)
        view.layer().setMasksToBounds_(True)
        view.addSubview_(self.web)
        holder = NSViewController.alloc().init()
        holder.setView_(view)

        self.popover = NSPopover.alloc().init()
        self.popover.setContentViewController_(holder)
        self.popover.setContentSize_(NSMakeSize(*PANEL_SIZE))
        self.popover.setBehavior_(NSPopoverBehaviorTransient)
        self.apply_appearance()

        folder = os.path.join(RESOURCES, 'ui')
        self.web.loadFileURL_allowingReadAccessToURL_(
            NSURL.fileURLWithPath_(os.path.join(folder, 'index.html')),
            NSURL.fileURLWithPath_(folder))

    @objc.python_method
    def apply_appearance(self):
        """Set the panel's look. The page follows it, and None means follow the Mac."""
        name = APPEARANCES.get(self.config.get('appearance'))
        look = NSAppearance.appearanceNamed_(name) if name else None
        self.popover.setAppearance_(look)
        self.web.setAppearance_(look)

    def iconClicked_(self, sender):
        event = NSApplication.sharedApplication().currentEvent()
        if event and event.type() == NSEventTypeRightMouseUp:
            self.show_menu(sender)
        elif self.popover.isShown():
            self.popover.performClose_(None)
        else:
            self.open_panel()

    @objc.python_method
    def show_menu(self, button):
        """A plain menu on right-click, so Quit works even if the panel doesn't load."""
        menu = NSMenu.alloc().init()
        quit_item = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(
            'Quit SleepWatch', 'quitClicked:', '')
        quit_item.setTarget_(self)
        menu.addItem_(quit_item)
        menu.popUpMenuPositioningItem_atLocation_inView_(None, (0, button.bounds().size.height + 4), button)

    def quitClicked_(self, sender):
        self.quit()

    @objc.python_method
    def open_panel(self):
        button = self.item.button()
        NSApplication.sharedApplication().activateIgnoringOtherApps_(True)
        self.popover.showRelativeToRect_ofView_preferredEdge_(button.bounds(), button, NSMinYEdge)
        self.web.window().makeFirstResponder_(self.web)
        self.push_state()
        self.call_page('opened')
        in_background(self.read_hardware)

    def applicationShouldHandleReopen_hasVisibleWindows_(self, app, visible):
        """Opening SleepWatch while it's running brings a hidden icon back."""
        if self.config.get('hide_icon'):
            self.config.set('hide_icon', False)
            self.item.setVisible_(True)
        # Give a returning icon time to be placed before the panel points at it.
        AppHelper.callLater(0.3, self.open_panel)
        return False

    # Talking to the page

    @objc.python_method
    def call_page(self, function, *args):
        if self.page_ready:
            script = f"SleepWatch.{function}({', '.join(json.dumps(a) for a in args)})"
            self.web.evaluateJavaScript_completionHandler_(script, None)

    @objc.python_method
    def read_hardware(self):
        """Ask macOS for radio and device state. Slow, so call it off the main thread."""
        hardware = {
            'wifi': self.wifi.get_power_state(),
            'bluetooth': self.bluetooth.get_power_state(),
            'devices': self.bluetooth.get_paired_devices(),
            'battery': read_battery() is not None,
        }
        AppHelper.callAfter(self.push_state, hardware)

    @objc.python_method
    def push_state(self, hardware=None):
        if hardware:
            self.hardware = hardware
        devices = [{
            'name': d.get('name') or d['address'],
            'address': d['address'],
            'connected': bool(d.get('connected')),
            'favorite': self.config.is_favorite(d['address']),
        } for d in self.hardware['devices']]
        devices.sort(key=lambda d: (not d['connected'], d['name'].lower()))
        self.call_page('update', {
            'version': __version__,
            'settings': {k: self.config.get(k) for k in (*SWITCHES, *CHOICES)},
            'radios': {'wifi': self.hardware['wifi'], 'bluetooth': self.hardware['bluetooth']},
            'devices': devices,
            'battery': self.hardware['battery'],
            'bluetooth_ready': self.bluetooth.is_available(),
            'nights': self.history.recent(),
            'compare': self.history.compare(),
            'login': login_item.status(),
            'can_go_dark': NSAppearance.appearanceNamed_(APPEARANCES['dark']) is not None,
            'update': self.update,
        })

    def userContentController_didReceiveScriptMessage_(self, controller, message):
        # Only our own page may give orders, not a frame or anything it might navigate to.
        url = self.web.URL()
        if not (message.frameInfo().isMainFrame() and url and url.isFileURL()):
            return
        try:
            body = message.body()
            self.handle_action(body['action'], body['value'])
        except (KeyError, TypeError, IndexError) as e:
            print(f'Ignored a malformed message from the panel: {e}')

    @objc.python_method
    def handle_action(self, action, value):
        if action == 'ready':
            self.page_ready = True
            self.push_state()
            if '--self-test' in sys.argv:
                self.open_panel()
                AppHelper.callLater(3, self.self_test)
        elif action == 'set' and value['key'] in SWITCHES:
            self.config.set(str(value['key']), bool(value['on']))
        elif action == 'choose' and value['to'] in CHOICES.get(value['key'], ()):
            self.config.set(str(value['key']), str(value['to']))
            self.apply_appearance()
        elif action == 'favorite':
            self.config.toggle_favorite(str(value))
        elif action == 'login':
            self.set_login(bool(value))
        elif action == 'refresh':
            in_background(self.read_hardware)
        elif action == 'update':
            if self.update['status'] == 'available':
                open_url(GITHUB_RELEASES_URL)
            else:
                in_background(self.check_updates)
        elif action == 'hide':
            self.config.set('hide_icon', True)
            self.popover.performClose_(None)
            self.item.setVisible_(False)
        elif action == 'close':
            self.popover.performClose_(None)
        elif action == 'quit':
            self.quit()

    # Actions

    @objc.python_method
    def set_login(self, on):
        status = login_item.set_enabled(on)
        if status == 'unavailable':
            self.call_page('toast', 'Move SleepWatch to Applications first')
        elif on and status != 'on':
            login_item.open_settings()
            self.call_page('toast', 'Turn on SleepWatch in Login Items')
        self.push_state()

    @objc.python_method
    def set_update(self, status, version=None):
        self.update = {'status': status, 'version': version}
        self.push_state()

    @objc.python_method
    def check_updates(self):
        AppHelper.callAfter(self.set_update, 'checking')
        has_update, version = check_for_updates()
        if not version:
            AppHelper.callAfter(self.set_update, 'failed')
        elif has_update:
            AppHelper.callAfter(self.set_update, 'available', version)
        else:
            AppHelper.callAfter(self.set_update, 'current')

    # Used by automated builds: open the panel for real, then exit 0 if it drew.

    @objc.python_method
    def self_test(self, looks=('dark', 'light'), rows=None):
        """Switch to each look, and check that the page really changed."""
        if not looks:
            self.finish_self_test(rows)
            return
        self.config.config['appearance'] = looks[0]  # not saved
        self.apply_appearance()

        def check(result, error):
            seen, count = (str(result) + ' ').split(' ')[:2]
            print(f'Asked for {looks[0]}, panel is {seen}', flush=True)
            if seen == looks[0]:
                self.self_test(looks[1:], count)
            else:
                self.finish_self_test(None)

        AppHelper.callLater(1, lambda: self.web.evaluateJavaScript_completionHandler_(
            "(matchMedia('(prefers-color-scheme: dark)').matches ? 'dark ' : 'light ')"
            " + document.querySelectorAll('#settings .row').length", check))

    @objc.python_method
    def finish_self_test(self, rows):
        ok = bool(rows) and int(rows) > 0 and self.popover.isShown()
        print(f'Self-test {"passed" if ok else "failed"}: {rows} rows, '
              f'Bluetooth {"direct" if self.bluetooth.native else "not direct"}, '
              f'login {login_item.status()}', flush=True)
        os._exit(0 if ok else 1)

    @objc.python_method
    def quit(self):
        self.watcher.stop()
        NSApplication.sharedApplication().terminate_(None)


def only_copy_running():
    """Take a lock that lasts as long as the app does.

    Two copies would each mistake the other's radio changes for the user's.
    """
    DATA_DIR.mkdir(mode=0o700, parents=True, exist_ok=True)
    handle = os.open(DATA_DIR / 'lock', os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        os.close(handle)
        return False
    return True


def main():
    if '--show-icon' in sys.argv:
        Config().set('hide_icon', False)
    if '--self-test' not in sys.argv and not only_copy_running():
        print('SleepWatch is already running.')
        return
    app = NSApplication.sharedApplication()
    app.setActivationPolicy_(NSApplicationActivationPolicyAccessory)
    delegate = AppDelegate.alloc().init()
    app.setDelegate_(delegate)
    AppHelper.runEventLoop()


if __name__ == '__main__':
    main()
