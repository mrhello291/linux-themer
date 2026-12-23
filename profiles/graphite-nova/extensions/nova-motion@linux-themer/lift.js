// The motion itself: into place from slightly smaller and lower, and back. The last part of
// the way in is slow, so it settles instead of stopping.

import Clutter from 'gi://Clutter';

export function rise(actor, {scale, lower, ms}) {
    actor.set_pivot_point(0.5, 0.5);
    actor.set({scale_x: scale, scale_y: scale, translation_y: lower, opacity: 0});
    actor.ease({
        scale_x: 1, scale_y: 1, translation_y: 0, opacity: 255,
        duration: ms, mode: Clutter.AnimationMode.EASE_OUT_QUINT,
    });
}

// What fades it out is up to who calls this: GNOME already does, for most
export function sink(actor, {scale, lower, ms}) {
    actor.set_pivot_point(0.5, 0.5);
    actor.ease({
        scale_x: scale, scale_y: scale, translation_y: lower,
        duration: ms, mode: Clutter.AnimationMode.EASE_IN_CUBIC,
    });
}

export function settle(actor) {
    actor.set({scale_x: 1, scale_y: 1, translation_y: 0});      // this ends a motion under way too
}
