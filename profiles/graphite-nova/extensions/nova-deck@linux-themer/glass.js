// Nova's glass: what the notch, the menus and the panels are all made of. It's the wallpaper,
// blurred, a little less colourful, under a white frost and a dark tint.
//
// This file is the one place for its numbers. The notch's shader (liquid.js) and the sheets
// below use them directly; dev/build.py turns them into Blur My Shell's pipelines for the
// menus and the dock.

import Clutter from 'gi://Clutter';
import Cogl from 'gi://Cogl';
import GObject from 'gi://GObject';
import Shell from 'gi://Shell';
import St from 'gi://St';

import * as Background from 'resource:///org/gnome/shell/ui/background.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';

const COLOUR = 0.80;                    // how much of the wallpaper's colour stays
const FROST = 0.10;                     // white
const TINT = [0.078, 0.092, 0.122];
const DEPTH = 0.56;                     // how much of the tint
const BLUR = 60;
const SMALL = 4;                        // it's blurred at a quarter of its size: it looks the same

const float = n => n.toFixed(4);

// glass(colour): what the blurred wallpaper looks like through it. rim(d): the light along its
// edge, where d is how far inside the edge a pixel is (negative). grain(p): keeps it from banding.
export const GLSL = `
vec3 glass(vec3 colour) {
  colour = mix(vec3(dot(colour, vec3(0.299, 0.587, 0.114))), colour, ${float(COLOUR)});
  return mix(mix(colour, vec3(1.0), ${float(FROST)}), vec3(${TINT.map(float).join(', ')}), ${float(DEPTH)});
}

float rim(float d) {
  return 0.055 * smoothstep(-1.9, -0.9, d);
}

float grain(vec2 p) {
  return (fract(sin(dot(p, vec2(12.9898, 78.233))) * 43758.5453) - 0.5) / 255.0;
}
`;

// The primary monitor's wallpaper, blurred. Whatever effect its parent has keeps the picture
// until the wallpaper changes.
export function frostedWallpaper() {
    const {primaryMonitor: monitor, primaryIndex} = Main.layoutManager;
    if (!monitor)
        return null;
    const {scaleFactor} = St.ThemeContext.get_for_stage(global.stage);
    const actor = new Clutter.Actor({
        width: Math.ceil(monitor.width / SMALL), height: Math.ceil(monitor.height / SMALL),
        scale_x: SMALL, scale_y: SMALL, clip_to_allocation: true,
    });
    actor.add_effect(new Shell.BlurEffect({
        mode: Shell.BlurMode.ACTOR, radius: BLUR * scaleFactor / SMALL, brightness: 1,
    }));
    const whole = new Clutter.Actor({
        width: monitor.width, height: monitor.height, scale_x: 1 / SMALL, scale_y: 1 / SMALL,
    });
    actor.add_child(whole);
    const wallpaper = new Background.BackgroundManager({
        container: whole, monitorIndex: primaryIndex, controlPosition: false,
    });
    actor.connect('destroy', () => wallpaper.destroy());
    return actor;
}

const SheetEffect = GObject.registerClass(
class NovaSheetEffect extends Shell.GLSLEffect {
    _init() {
        super._init();
        this._size = this.get_uniform_location('size');
        this._round = this.get_uniform_location('round_');
    }

    vfunc_build_pipeline() {
        this.add_glsl_snippet(Cogl.SnippetHook.FRAGMENT, `
uniform vec2 size;
uniform float round_;
${GLSL}`, `
vec2 p = cogl_tex_coord_in[0].xy * (size + 3.0) - 2.0;
vec2 q = abs(p - size * 0.5) - size * 0.5 + round_;
float d = length(max(q, 0.0)) + min(max(q.x, q.y), 0.0) - round_;
vec3 colour = glass(texture2D(cogl_sampler0, cogl_tex_coord_in[0].xy).rgb) + rim(d) * step(0.5, round_) + grain(p);
cogl_color_out = vec4(colour, 1.0) * clamp(0.5 - d, 0.0, 1.0) * cogl_color_in.a;
`, true);
    }

    shape(width, height, round) {
        // an effect's texture is 3 pixels larger than its actor: 2 before it, 1 after
        this.set_uniform_float(this._size, 2, [width, height]);
        this.set_uniform_float(this._round, 1, [round]);
        this.queue_repaint();
    }
});

// A sheet of it, to lie behind a panel's content. It fills its parent.
export const Sheet = GObject.registerClass(
class NovaSheet extends St.Widget {
    _init({round = 0, ...params} = {}) {
        super._init({x_expand: true, y_expand: true, clip_to_allocation: true, ...params});
        this._round = round * St.ThemeContext.get_for_stage(global.stage).scale_factor;
        this._effect = new SheetEffect();
        this.add_effect(this._effect);
        this._wallpaper = frostedWallpaper();
        if (this._wallpaper)
            this.add_child(this._wallpaper);
        this.connect('notify::allocation', () => this.align());
    }

    // Keeps the wallpaper in it where the real one is. `moved` is how far the panel is from
    // its place on its way in or out.
    align(moved = 0) {
        const {primaryMonitor: monitor} = Main.layoutManager;
        if (!this._wallpaper || !monitor)
            return;
        let [x, y] = [-monitor.x, -monitor.y];
        for (let a = this; a; a = a.get_parent()) {
            const box = a.get_allocation_box();
            x += box.x1;
            y += box.y1;
        }
        this._wallpaper.set({translation_x: -x - moved, translation_y: -y});
        this._effect.shape(this.width, this.height, this._round);
    }
});
