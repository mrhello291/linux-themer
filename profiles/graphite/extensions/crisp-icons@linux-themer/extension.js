// Crisp zoomed icons (linux-themer profile "graphite")
//
// Flourish's hover zoom scales a dock icon's _iconBin (up to 1.30x).  The
// St.Icon inside is a texture rendered for the icon's resting size, so the
// zoom just stretches those pixels and the icon goes soft.
//
// While an icon's bin is scaled up, this redraws the St.Icon at
// OVERSAMPLE x its size and pins the actor to its normal size: the larger
// texture is painted into the same box, so the zoom shows real pixels.  At
// rest the icon goes back to its native size, so idle icons are exactly as
// sharp as before.  St.Icon keeps showing the old texture until the new one
// has loaded, so the swap doesn't flicker, and St's texture cache makes
// later swaps instant.
//
// Applies to every IconGrid.BaseIcon (dock, dash, app grid).  Only icons that
// actually get scaled ever load a larger texture.

import St from 'gi://St';

import * as IconGrid from 'resource:///org/gnome/shell/ui/iconGrid.js';
import {Extension, InjectionManager} from 'resource:///org/gnome/shell/extensions/extension.js';

const OVERSAMPLE = 1.3;   // Flourish clamps its hover scale to 1.30
const ZOOM_THRESHOLD = 1.01;

export default class CrispIconsExtension extends Extension {
    enable() {
        this._injections = new InjectionManager();
        this._tracked = new Set();
        const tracked = this._tracked;
        const owner = this;

        const update = baseIcon => {
            const icon = baseIcon.icon;
            const bin = baseIcon._iconBin;
            if (!(icon instanceof St.Icon) || !bin)
                return;

            const zoomed = Math.max(bin.scale_x, bin.scale_y) > ZOOM_THRESHOLD;
            const base = baseIcon.iconSize;
            const target = zoomed ? Math.ceil(base * OVERSAMPLE) : base;
            if (icon._pcCrispSize === target && icon._pcCrispBase === base)
                return;

            const {scaleFactor} = St.ThemeContext.get_for_stage(global.stage);
            if (zoomed)
                icon.set_size(base * scaleFactor, base * scaleFactor);
            icon.icon_size = target;
            if (!zoomed)
                icon.set_size(-1, -1);
            icon._pcCrispSize = target;
            icon._pcCrispBase = base;
        };

        const track = baseIcon => {
            if (tracked.has(baseIcon) || !baseIcon._iconBin)
                return;
            tracked.add(baseIcon);
            baseIcon._iconBin.connectObject(
                'notify::scale-x', () => update(baseIcon), owner);
            baseIcon.connectObject('destroy', () => tracked.delete(baseIcon), owner);
        };

        // The texture is recreated on resize / theme change: re-apply.
        this._injections.overrideMethod(IconGrid.BaseIcon.prototype, '_createIconTexture',
            original => function (size) {
                original.call(this, size);
                track(this);
                update(this);
            });

        // Icons that already exist (the dock may have been built first).
        const walk = actor => {
            if (actor instanceof IconGrid.BaseIcon) {
                track(actor);
                update(actor);
            }
            for (const child of actor.get_children())
                walk(child);
        };
        walk(global.stage);

        this._update = update;
    }

    disable() {
        // GNOME can call disable() again while it restarts the extensions after one
        // switched off: the second time there's nothing left to undo
        if (!this._injections)
            return;
        this._injections.clear();
        this._injections = null;

        for (const baseIcon of this._tracked) {
            baseIcon._iconBin?.disconnectObject(this);
            baseIcon.disconnectObject(this);
            const icon = baseIcon.icon;
            if (icon instanceof St.Icon && icon._pcCrispSize !== undefined) {
                icon.icon_size = baseIcon.iconSize;
                icon.set_size(-1, -1);
                delete icon._pcCrispSize;
                delete icon._pcCrispBase;
            }
        }
        this._tracked.clear();
        this._tracked = null;
        this._update = null;
    }
}
