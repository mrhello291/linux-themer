// The showcase driver: lets tests/sandbox/showcase drive its headless GNOME Shell over
// D-Bus (org.gnome.Shell.Eval, Screenshot, Screencast) by switching on GNOME's unsafe mode.
//
// Unsafe mode lets any program on the session bus run code in the shell, so it only ever
// switches on in the showcase's own sandbox: HOME ends in /showcase-home and THEMER_SANDBOX=1
// (both set by tests/sandbox/env.sh). Anywhere else it logs why and does nothing.
//
// "unlock-dialog" in its session modes keeps it on while the screen is locked (the lock
// screen shot), where the shell would otherwise switch every extension off.
import GLib from 'gi://GLib';

function inShowcase() {
    return GLib.get_home_dir().endsWith('/showcase-home') && GLib.getenv('THEMER_SANDBOX') === '1';
}

export default class ShowcaseDriver {
    enable() {
        this._on = inShowcase();
        if (!this._on) {
            console.warn('themer showcase driver: not in the showcase sandbox, so unsafe mode stays off');
            return;
        }
        global.context.unsafe_mode = true;
    }

    disable() {
        if (this._on)
            global.context.unsafe_mode = false;
        this._on = false;
    }
}
