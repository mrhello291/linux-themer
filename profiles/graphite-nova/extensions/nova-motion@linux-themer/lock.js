// The lock screen fades in over the windows while the clock settles, instead of coming down
// like a curtain, and fades away again when it's unlocked.
//
// Locking hangs on GNOME's curtain: the screen counts as locked when it has come down. So the
// curtain still comes down, on time. It's drawn standing still, and as opaque as it is far
// down. There's no motion of ours that could stop half way and leave the desktop showing:
// a curtain that's down is always solid.
//
// Unlocking has no motion in GNOME: the lock screen is gone at once. By then the session is
// open, so what fades away is only a picture of it.

import Clutter from 'gi://Clutter';
import Mtk from 'gi://Mtk';
import St from 'gi://St';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import {State} from 'resource:///org/gnome/shell/ui/messageTray.js';
import {adjustAnimationTime} from 'resource:///org/gnome/shell/misc/animationUtils.js';

import {rise} from './lift.js';

const CLOCK = {scale: 0.92, lower: 30, ms: 520};
const FRONT_MS = 180, WALL_MS = 420;      // unlocking
const LONGEST = 34;                         // two frames

// What's on the screen right now
function snap() {
    const {stage, screen_width: width, screen_height: height, display} = global;
    const scale = Math.max(...Main.layoutManager.monitors.map(({index}) => display.get_monitor_scale(index)));
    const content = stage.paint_to_content(new Mtk.Rectangle({x: 0, y: 0, width, height}), scale,
        stage.get_color_state(), Clutter.PaintFlag.NO_CURSORS);
    return new Clutter.Actor({width, height, content});
}

export class Lock {
    constructor() {
        this._shield = Main.screenShield;               // none where the screen can't be locked
        this._group = this._shield?._lockDialogGroup;
        this._settled = null;                           // the lock screen whose clock has been moved
        this._picture = null;
        this._group?.connectObject('notify::translation-y', () => this._follow(), this);
        // faded as one: the curtain has a colour of its own, which is behind all the rest and
        // does come down
        this._redirect = this._group?.offscreen_redirect;
        this._group?.set_offscreen_redirect(Clutter.OffscreenRedirect.AUTOMATIC_FOR_OPACITY);
        this._follow();
    }

    _follow() {
        if (!this._group)
            return;
        const {_group: group, _shield: {_dialog: dialog, _lockScreenState: state}} = this;
        const up = Math.clamp(-group.translation_y / global.screen_height, 0, 1);
        const was = this._up;
        this._up = up;
        group.opacity = Math.round(255 * (1 - up));
        if (!dialog)
            return;
        // once it's up it has to be out of the way: it would still catch the pointer
        dialog.translation_y = up < 1 ? -group.translation_y : 0;
        const sliding = !!group.get_transition('translation-y');
        if (state === State.SHOWING && sliding && this._settled !== dialog) {
            this._settled = dialog;
            rise(dialog._stack, CLOCK);
        } else if (state === State.HIDING && was === 0 && up === 1) {
            this._leave(dialog);
        }
    }

    // Two pictures of the screen, one without the clock and the password: those go first, and
    // the blur after them
    _leave(dialog) {
        this._gone();
        if (!St.Settings.get().enable_animations)
            return;
        const front = dialog._stack.get_parent();
        dialog.translation_y = -this._group.translation_y;
        this._group.opacity = 255;
        try {
            const picture = new Clutter.Actor({width: global.screen_width, height: global.screen_height});
            const whole = snap();
            front.opacity = 0;
            picture.add_child(snap());
            picture.add_child(whole);
            this._picture = picture;
        } catch (e) {
            logError(e, 'Nova motion');         // it's only a picture: unlocking goes on
        }
        front.opacity = 255;
        dialog.translation_y = 0;
        this._group.opacity = 0;
        if (!this._picture)
            return;
        // above what comes back with the session (the notch, the dock), and seen over a
        // window that covers the screen too
        global.stage.add_child(this._picture);
        global.compositor.disable_unredirect();
        const [wall, whole] = this._picture.get_children();
        const front_ms = adjustAnimationTime(FRONT_MS), wall_ms = adjustAnimationTime(WALL_MS), wait = front_ms / 2;
        const left = (from, ms) => Math.round(255 * (1 - Math.clamp((this._time - from) / ms, 0, 1)) ** 2);
        this._time = 0;
        this._clock = new Clutter.Timeline({actor: this._picture, duration: 1000, repeat_count: -1});
        this._clock.connect('new-frame', () => {
            // the shell is busy when a session comes back: a long wait between two frames would
            // be the whole of it, and nothing would be seen
            this._time += Math.min(this._clock.get_delta(), LONGEST);
            whole.opacity = left(0, front_ms);
            wall.opacity = left(wait, wall_ms);
            if (this._time >= wait + wall_ms)
                this._gone();
        });
        this._clock.start();
    }

    _gone() {
        const picture = this._picture;
        if (!picture)
            return;
        this._picture = null;
        this._clock.stop();
        this._clock = null;
        global.compositor.enable_unredirect();
        picture.destroy();
    }

    destroy() {
        this._gone();
        if (!this._group)
            return;
        this._group.disconnectObject(this);
        this._group.set_offscreen_redirect(this._redirect);
        this._group.opacity = 255;
        if (this._shield._dialog)
            this._shield._dialog.translation_y = 0;
    }
}
