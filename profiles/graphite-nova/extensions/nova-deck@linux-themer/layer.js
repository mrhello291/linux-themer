// The glass layer Nova's panels open on: it covers the primary monitor, takes the keyboard
// and the pointer while it's open, and closes on Escape or a click beside the content.
// The blur behind it is live, so it costs GPU time only while a panel is open. What a panel's
// content lies on is a Sheet (glass.js), which isn't.

import Clutter from 'gi://Clutter';
import Meta from 'gi://Meta';
import Shell from 'gi://Shell';
import St from 'gi://St';

import * as Layout from 'resource:///org/gnome/shell/ui/layout.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';

const FADE_MS = 200;
const WHOLE_FRAMES = Clutter.DrawDebugFlag.DISABLE_CLIPPED_REDRAWS;

// GNOME repaints only what changed, such as a button under the pointer. A live blur reads what
// is on the screen around that spot, which then already holds the blurred panel: it comes out
// blurred and darkened twice, as a dark box. So while a panel is open every frame is drawn
// whole. The count is on the stage because each extension has its own copy of this file, and
// one panel can still be fading out when the next one opens.
function drawWholeFrames(on) {
    const stage = global.stage;
    const before = stage._novaWholeFrames ?? 0;
    const now = stage._novaWholeFrames = Math.max(0, before + (on ? 1 : -1));
    if (before === 0 && now === 1)
        Clutter.add_debug_flags(0, WHOLE_FRAMES, 0);
    else if (before === 1 && now === 0)
        Clutter.remove_debug_flags(0, WHOLE_FRAMES, 0);
}

const RADIUS = 60, BRIGHTNESS = 0.80;

function blurEffect(radius, brightness) {
    const {scaleFactor} = St.ThemeContext.get_for_stage(global.stage);
    return new Shell.BlurEffect({
        mode: Shell.BlurMode.BACKGROUND,
        radius: radius * scaleFactor,
        brightness,
    });
}

export class GlassLayer {
    // onOpen(layer): add the content; onKey(symbol, event) → true when handled;
    // onClosed(): the content is gone. blur: false leaves the desktop behind it sharp.
    constructor({onOpen, onKey, onClosing, onClosed, blur = true, styleClass = ''}) {
        this._onOpen = onOpen;
        this._onKey = onKey ?? (() => false);
        this._onClosing = onClosing ?? (() => {});
        this._onClosed = onClosed ?? (() => {});
        this._blur = blur;
        this._styleClass = styleClass;
        this.actor = null;
        this._grab = null;
    }

    get isOpen() {
        return this.actor !== null && this._grab !== null;
    }

    toggle() {
        if (this.isOpen)
            this.close();
        else
            this.open();
    }

    open() {
        if (this.actor)
            this._destroy();
        if (Main.sessionMode.isLocked)
            return false;

        const monitor = Main.layoutManager.primaryMonitor;
        if (!monitor)
            return false;

        this.actor = new St.Widget({
            style_class: `nova-layer ${this._styleClass}`,
            layout_manager: new Clutter.BinLayout(),
            reactive: true,
            can_focus: true,
            opacity: 0,
        });
        this.actor.add_constraint(new Layout.MonitorConstraint({primary: true}));
        if (this._blur) {
            drawWholeFrames(true);
            this.backdrop = new St.Widget({
                style_class: 'nova-layer-backdrop',
                x_expand: true,
                y_expand: true,
            });
            this.backdrop.add_effect_with_name('blur', blurEffect(0, 1));
            this.actor.add_child(this.backdrop);
        }
        Main.layoutManager.modalDialogGroup.add_child(this.actor);
        this._onOpen(this);

        this._grab = Main.pushModal(this.actor, {actionMode: Shell.ActionMode.POPUP});

        this.actor.connect('key-press-event', (_, event) => {
            const symbol = event.get_key_symbol();
            if (this._onKey(symbol, event))
                return Clutter.EVENT_STOP;
            if (symbol === Clutter.KEY_Escape) {
                this.close();
                return Clutter.EVENT_STOP;
            }
            return Clutter.EVENT_PROPAGATE;
        });
        this.actor.connect('button-press-event', (_, event) => {
            const target = global.stage.get_event_actor(event);
            if (target === this.actor || target === this.backdrop) {
                this.close();
                return Clutter.EVENT_STOP;
            }
            return Clutter.EVENT_PROPAGATE;
        });
        Main.overview.connectObject('showing', () => this.close(), this);
        Main.layoutManager.connectObject('monitors-changed', () => this.close(true), this);

        this.actor.ease({
            opacity: 255,
            duration: FADE_MS,
            mode: Clutter.AnimationMode.EASE_OUT_QUAD,
        });
        this._easeBlur(RADIUS, BRIGHTNESS, FADE_MS, Clutter.AnimationMode.EASE_OUT_QUAD);
        return true;
    }

    // Opacity doesn't reach a live blur: left alone it would snap on, and off again at the end.
    _easeBlur(radius, brightness, duration, mode) {
        const {scaleFactor} = St.ThemeContext.get_for_stage(global.stage);
        this.backdrop?.ease_property('@effects.blur.radius', Math.round(radius * scaleFactor), {duration, mode});
        this.backdrop?.ease_property('@effects.blur.brightness', brightness, {duration, mode});
    }

    close(immediate = false) {
        if (!this.isOpen)
            return;
        Main.popModal(this._grab);
        this._grab = null;
        this._disconnect();
        this._onClosing();
        if (immediate) {
            this._destroy();
            return;
        }
        const actor = this.actor;
        actor.reactive = false;
        this._easeBlur(0, 1, FADE_MS * 0.8, Clutter.AnimationMode.EASE_IN_QUAD);
        actor.ease({
            opacity: 0,
            duration: FADE_MS * 0.8,
            mode: Clutter.AnimationMode.EASE_IN_QUAD,
            onStopped: () => {
                if (this.actor === actor)
                    this._destroy();
            },
        });
    }

    destroy() {
        this.close(true);
        this._destroy();
    }

    _disconnect() {
        Main.overview.disconnectObject(this);
        Main.layoutManager.disconnectObject(this);
    }

    _destroy() {
        if (!this.actor)
            return;
        this._disconnect();
        const actor = this.actor;
        this.actor = null;
        this.backdrop = null;
        this._onClosed();
        actor.destroy();
        if (this._blur)
            drawWholeFrames(false);
    }
}

// A keyboard shortcut from the extension's own settings, on the desktop, in the overview and
// while one of these layers is open (so the same keys close it).
export function bindKey(settings, name, callback) {
    Main.wm.addKeybinding(name, settings, Meta.KeyBindingFlags.IGNORE_AUTOREPEAT,
        Shell.ActionMode.NORMAL | Shell.ActionMode.OVERVIEW | Shell.ActionMode.POPUP, callback);
}

export function unbindKey(name) {
    Main.wm.removeKeybinding(name);
}
