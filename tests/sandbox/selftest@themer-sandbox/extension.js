// Sandbox self-test: runs inside the isolated headless GNOME Shell only.
// Waits for the session to settle, writes a JSON report (extension states, the
// loaded shell stylesheet, icon theme) and screenshots to $THEMER_SELFTEST_OUT,
// then asks the shell to quit.
//
// THEMER_SELFTEST_ICONS=a,b looks those icon names up the way the shell does
// (St.IconTheme) and reports the file each resolves to; THEMER_SELFTEST_QUICK=1
// skips the screenshots.
//
// With THEMER_SELFTEST_WATCH=1 it stays instead: every time the shell's theme
// changes it writes theme.json (the stylesheet now loaded, and a count) and a
// screenshot theme-<n>-<name>.png, until the scenario stops the shell.
import GLib from 'gi://GLib';
import Gio from 'gi://Gio';
import Meta from 'gi://Meta';
import Shell from 'gi://Shell';
import St from 'gi://St';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';

const OUT = GLib.getenv('THEMER_SELFTEST_OUT');
const WAIT = Number(GLib.getenv('THEMER_SELFTEST_WAIT') || '8');
const UUIDS = (GLib.getenv('THEMER_SELFTEST_UUIDS') || '').split(',').filter(s => s);
const WATCH = GLib.getenv('THEMER_SELFTEST_WATCH') === '1';
const ICONS = (GLib.getenv('THEMER_SELFTEST_ICONS') || '').split(',').filter(s => s);
const QUICK = GLib.getenv('THEMER_SELFTEST_QUICK') === '1';

function sleep(seconds) {
    return new Promise(resolve => GLib.timeout_add(GLib.PRIORITY_DEFAULT, seconds * 1000, () => {
        resolve();
        return GLib.SOURCE_REMOVE;
    }));
}

function shot(name) {
    return new Promise(resolve => {
        const file = Gio.File.new_for_path(`${OUT}/${name}.png`);
        const stream = file.replace(null, false, Gio.FileCreateFlags.NONE, null);
        const shooter = new Shell.Screenshot();
        const [w, h] = [global.stage.width, global.stage.height];
        shooter.screenshot_area(0, 0, w, h, stream, (obj, res) => {
            try {
                obj.screenshot_area_finish(res);
            } catch (e) {
                logError(e, 'selftest screenshot');
            }
            stream.close(null);
            resolve();
        });
    });
}

export default class SelfTest {
    enable() {
        if (!OUT)
            return;
        if (WATCH) {
            this._watch().catch(e => logError(e, 'selftest watch'));
            return;
        }
        this._run().catch(e => {
            logError(e, 'selftest');
            this._write({error: String(e)});
        }).finally(() => Meta.exit(Meta.ExitCode.SUCCESS));
    }

    disable() {
        if (this._themeId)
            St.ThemeContext.get_for_stage(global.stage).disconnect(this._themeId);
        this._themeId = 0;
    }

    async _watch() {
        await sleep(WAIT);
        let n = 0;
        const note = async () => {
            const sheet = Main.getThemeStylesheet ? Main.getThemeStylesheet() : null;
            const path = sheet ? sheet.get_path() : null;
            const count = ++n;
            const name = path ? path.split('/').slice(-3)[0] : 'default';
            await sleep(2);         // let it draw before the screenshot
            await shot(`theme-${count}-${name}`);
            GLib.file_set_contents(`${OUT}/theme.json`, JSON.stringify({n: count, stylesheet: path}));
        };
        this._themeId = St.ThemeContext.get_for_stage(global.stage).connect('changed', () => {
            note().catch(e => logError(e, 'selftest theme note'));
        });
        await note();
    }

    _write(report) {
        const text = JSON.stringify(report, null, 1);
        GLib.file_set_contents(`${OUT}/report.json`, text);
    }

    async _run() {
        await sleep(WAIT);
        const report = {extensions: {}};
        for (const uuid of UUIDS) {
            const ext = Main.extensionManager.lookup(uuid);
            report.extensions[uuid] = ext
                ? {state: ext.state, error: ext.error || null, path: ext.path}
                : {state: 'not found'};
        }
        const sheet = Main.getThemeStylesheet ? Main.getThemeStylesheet() : null;
        report.stylesheet = sheet ? sheet.get_path() : null;
        report.iconTheme = St.Settings.get().gtk_icon_theme;
        report.panelHeight = Main.panel.height;
        if (ICONS.length) {
            report.icons = {};
            try {
                const theme = new St.IconTheme();
                for (const name of ICONS) {
                    const info = theme.lookup_icon(name, 48, 0);
                    report.icons[name] = info ? info.get_filename() : null;
                }
            } catch (e) {
                report.iconsError = String(e);
            }
        }
        if (QUICK) {
            this._write(report);
            return;
        }
        await shot('desktop');
        Main.overview.show();
        await sleep(3);
        await shot('overview');
        Main.overview.hide();
        await sleep(1);
        Main.panel.statusArea.quickSettings?.menu.open();
        await sleep(2);
        await shot('quick-settings');
        this._write(report);
    }
}
