// The shortcuts there are now, read from the settings GNOME itself uses, so a changed
// shortcut shows as you changed it.

import Gio from 'gi://Gio';
import GLib from 'gi://GLib';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';

const ACTIVE = 1;                   // ExtensionState.ACTIVE
const WM = 'org.gnome.desktop.wm.keybindings';
const SHELL = 'org.gnome.shell.keybindings';
const MUTTER = 'org.gnome.mutter.keybindings';
const WAYLAND = 'org.gnome.mutter.wayland.keybindings';
const MEDIA = 'org.gnome.settings-daemon.plugins.media-keys';

// [group, schema, key, name]. The first name found for a shortcut is the one shown.
const KNOWN = [
    ['Windows', WM, 'close', 'Close the window'],
    ['Windows', WM, 'minimize', 'Minimise'],
    ['Windows', WM, 'toggle-maximized', 'Maximise or restore'],
    ['Windows', WM, 'maximize', 'Maximise'],
    ['Windows', WM, 'unmaximize', 'Restore'],
    ['Windows', WM, 'toggle-fullscreen', 'Full screen'],
    ['Windows', WM, 'begin-move', 'Move with the keyboard'],
    ['Windows', WM, 'begin-resize', 'Resize with the keyboard'],
    ['Windows', WM, 'activate-window-menu', 'Window menu'],
    ['Windows', MUTTER, 'toggle-tiled-left', 'Tile to the left'],
    ['Windows', MUTTER, 'toggle-tiled-right', 'Tile to the right'],
    ['Switching', WM, 'switch-applications', 'Next app'],
    ['Switching', WM, 'switch-windows', 'Next window'],
    ['Switching', WM, 'switch-group', 'Next window of the app'],
    ['Switching', WM, 'cycle-windows', 'Go through windows directly'],
    ['Switching', WM, 'show-desktop', 'Show the desktop'],
    ['Switching', WM, 'switch-input-source', 'Next keyboard layout'],
    ['Workspaces', WM, 'switch-to-workspace-left', 'Workspace to the left'],
    ['Workspaces', WM, 'switch-to-workspace-right', 'Workspace to the right'],
    ['Workspaces', WM, 'move-to-workspace-left', 'Move the window left'],
    ['Workspaces', WM, 'move-to-workspace-right', 'Move the window right'],
    ['Workspaces', WM, 'switch-to-workspace-1', 'First workspace'],
    ['Workspaces', WM, 'switch-to-workspace-last', 'Last workspace'],
    ['Workspaces', WM, 'move-to-monitor-left', 'Move to the screen on the left'],
    ['Workspaces', WM, 'move-to-monitor-right', 'Move to the screen on the right'],
    ['Desktop', SHELL, 'toggle-overview', 'Overview'],
    ['Desktop', SHELL, 'toggle-application-view', 'All apps'],
    ['Desktop', SHELL, 'toggle-quick-settings', 'Quick settings'],
    ['Desktop', SHELL, 'toggle-message-tray', 'Calendar and notifications'],
    ['Desktop', SHELL, 'focus-active-notification', 'Go to the notification'],
    ['Desktop', WM, 'panel-run-dialog', 'Run a command'],
    ['Desktop', MUTTER, 'switch-monitor', 'Screen layout'],
    ['Desktop', MEDIA, 'screensaver', 'Lock the screen'],
    ['Desktop', MEDIA, 'logout', 'Log out'],
    ['Screenshots', SHELL, 'show-screenshot-ui', 'Screenshot, with choices'],
    ['Screenshots', SHELL, 'screenshot', 'Screenshot of everything'],
    ['Screenshots', SHELL, 'screenshot-window', 'Screenshot of the window'],
    ['Screenshots', SHELL, 'show-screen-recording-ui', 'Record the screen'],
    ['Apps', MEDIA, 'terminal', 'Terminal'],
    ['Apps', MEDIA, 'www', 'Browser'],
    ['Apps', MEDIA, 'home', 'Files'],
    ['Apps', MEDIA, 'email', 'Mail'],
    ['Apps', MEDIA, 'calculator', 'Calculator'],
    ['Apps', MEDIA, 'control-center', 'Settings'],
    ['Apps', MEDIA, 'search', 'Search'],
    ['Apps', MEDIA, 'help', 'Help'],
    ['Accessibility', MEDIA, 'magnifier', 'Zoom on or off'],
    ['Accessibility', MEDIA, 'magnifier-zoom-in', 'Zoom in'],
    ['Accessibility', MEDIA, 'magnifier-zoom-out', 'Zoom out'],
    ['Accessibility', MEDIA, 'screenreader', 'Screen reader'],
    ['Accessibility', WAYLAND, 'restore-shortcuts', 'Take shortcuts back from an app'],
];

// Extensions with shortcuts worth listing: [group, uuid, {key: name}]
const EXTENSIONS = [
    ['Graphite Nova', 'nova-deck@linux-themer', {'toggle-deck': 'Side deck'}],
    ['Graphite Nova', 'nova-radial@linux-themer', {'toggle-radial': 'Radial menu'}],
    ['Graphite Nova', 'nova-power@linux-themer', {'toggle-power': 'Power screen'}],
    ['Graphite Nova', 'graphite-notch@linux-themer', {'summon-bar': 'Top bar, for a moment'}],
    ['Graphite Nova', 'nova-join@linux-themer', {'gather-windows': 'Windows into tabs'}],
    ['Graphite Nova', 'nova-keys@linux-themer', {'toggle-keys': 'This sheet'}],
    ['Tiling', 'tiling-assistant@ubuntu.com', {
        'tile-left-half': 'Left half', 'tile-right-half': 'Right half',
        'tile-top-half': 'Top half', 'tile-bottom-half': 'Bottom half',
        'tile-maximize': 'Fill the screen', 'restore-window': 'Back to its own size',
        'tile-topleft-quarter': 'Top left corner', 'tile-topright-quarter': 'Top right corner',
        'tile-bottomleft-quarter': 'Bottom left corner', 'tile-bottomright-quarter': 'Bottom right corner',
    }],
    ['Desktop', 'clipboard-indicator@tudmotu.com', {'toggle-menu': 'Clipboard history'}],
    ['Desktop', 'caffeine@patapon.info', {'toggle-shortcut': 'Caffeine'}],
];

// The same in every GNOME app with tabs, and in no setting that all of them share. Many laptops
// have no keys for PgUp and PgDn, and nothing on the keyboard says where they are.
const TABS = [
    ['Next tab', ['Ctrl', 'PgDn']],
    ['Previous tab', ['Ctrl', 'PgUp']],
    ['Tab 1 to 9', ['Alt', '1…9']],
    ['Move the tab down', ['Ctrl', 'Shift', 'PgDn']],
    ['Move the tab up', ['Ctrl', 'Shift', 'PgUp']],
    ['PgDn on many laptops', ['Fn', '↓']],
    ['PgUp on many laptops', ['Fn', '↑']],
];

const ORDER = ['Graphite Nova', 'Windows', 'Tabs in apps', 'Tiling', 'Switching', 'Workspaces', 'Desktop',
    'Screenshots', 'Apps', 'Your own', 'Accessibility'];

const NAMES = {
    Return: 'Enter', Above_Tab: '`', Page_Up: 'PgUp', Page_Down: 'PgDn', space: 'Space',
    Escape: 'Esc', Left: '←', Right: '→', Up: '↑', Down: '↓', Print: 'PrtSc', Delete: 'Del',
    slash: '/', backslash: '\\', apostrophe: '\'', grave: '`', equal: '=', plus: '+', minus: '-',
    comma: ',', period: '.', semicolon: ';', bracketleft: '[', bracketright: ']',
};
const MODIFIERS = {super: 'Super', control: 'Ctrl', ctrl: 'Ctrl', primary: 'Ctrl', alt: 'Alt', mod1: 'Alt', shift: 'Shift'};
const MODIFIER_ORDER = ['Super', 'Ctrl', 'Alt', 'Shift'];

// '<Super><Shift>Left' → ['Super', 'Shift', '←']; null for keys that carry their own label
export function parts(accelerator) {
    const modifiers = [...accelerator.matchAll(/<([^>]+)>/g)].map(m => MODIFIERS[m[1].toLowerCase()] ?? m[1]);
    const key = accelerator.replace(/<[^>]+>/g, '');
    if (!key || key.startsWith('XF86'))
        return null;
    modifiers.sort((a, b) => MODIFIER_ORDER.indexOf(a) - MODIFIER_ORDER.indexOf(b));
    const name = NAMES[key] ?? (key.startsWith('KP_') ? `Pad ${key.slice(3)}`
        : key.length === 1 ? key.toUpperCase() : key.replace(/_/g, ' '));
    return [...new Set(modifiers), name];
}

function settingsFor(id) {
    return Gio.SettingsSchemaSource.get_default().lookup(id, true)
        ? new Gio.Settings({schema_id: id}) : null;
}

function read(settings, key) {
    if (!settings?.settings_schema.has_key(key))
        return [];
    const value = settings.get_value(key).recursiveUnpack();
    return (Array.isArray(value) ? value : [value]).filter(v => typeof v === 'string');
}

export function shortcuts() {
    const groups = new Map(ORDER.map(g => [g, []]));
    // the first accelerator with a key on every keyboard; the rest are the same thing again
    const add = (group, name, accelerators) => {
        const all = accelerators.map(parts).filter(Boolean);
        const best = all.find(p => !p.at(-1).startsWith('Pad ')) ?? all[0];
        if (best)
            groups.get(group).push({name, keys: best});
    };
    for (const [group, uuid, keys] of EXTENSIONS) {
        const ext = Main.extensionManager.lookup(uuid);
        if (ext?.state !== ACTIVE)
            continue;
        let settings = null;
        try {
            settings = ext.stateObj.getSettings();
        } catch {
            continue;
        }
        for (const [key, name] of Object.entries(keys))
            add(group, name, read(settings, key));
    }
    const cache = new Map();
    for (const [group, schema, key, name] of KNOWN) {
        if (!cache.has(schema))
            cache.set(schema, settingsFor(schema));
        add(group, name, read(cache.get(schema), key));
    }
    groups.get('Tabs in apps').push(...TABS.map(([name, keys]) => ({name, keys})));
    groups.get('Desktop').unshift({name: 'Overview', keys: ['Super']});
    groups.get('Switching').push({name: 'App 1 to 9 in the dock', keys: ['Super', '1…9']});
    const media = cache.get(MEDIA);
    for (const path of read(media, 'custom-keybindings')) {
        const own = new Gio.Settings({schema_id: `${MEDIA}.custom-keybinding`, path});
        const name = own.get_string('name') || GLib.path_get_basename(own.get_string('command'));
        if (name)
            add('Your own', name, [own.get_string('binding')]);
    }
    return [...groups].filter(([, items]) => items.length);
}
