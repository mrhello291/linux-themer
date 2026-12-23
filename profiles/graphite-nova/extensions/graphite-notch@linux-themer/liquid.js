// The ink: one fluid drawn by one shader behind the three parts of the top bar, their menus
// and the notification card. Every shape is a drop (a rounded box) that moves on springs.
// Where drops come close to each other or to the edge of the screen, the shader melts them
// together: that's what makes the necks, the bulges and the curved shoulders.
//
// What it's made of is frosted glass: the wallpaper, blurred once and kept, under a tint. It is
// not a live blur on purpose. That would have to repaint everything behind it on every frame,
// and it picks up its own picture again when only a part of the screen is redrawn.
//
// Nothing runs while the ink is still: the clock stops when every spring has settled.

import Clutter from 'gi://Clutter';
import Cogl from 'gi://Cogl';
import GObject from 'gi://GObject';
import Shell from 'gi://Shell';
import St from 'gi://St';

import * as Background from 'resource:///org/gnome/shell/ui/background.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';

const DROPS = 8;
const MARGIN = 44;              // room for springs that overshoot
const FADE = 0.12;              // seconds, with animations off
const BLUR = 60;
const SMALL = 4;                // the wallpaper is blurred at a quarter of its size: it looks the same
const STEP = 1 / 240;           // springs are integrated in steps this long, whatever the frame rate
const SHOULDER = '12.0';        // the curve between a drop at rest and the edge it hangs from
export const OFF = -40;         // a drop whose lower edge is here is behind the edge of the screen

const DECLARATIONS = `
uniform vec4 box[${DROPS}];     // left, top, right, bottom
uniform vec3 body[${DROPS}];    // corner radius; how far it melts into its neighbours (0: no
                                // drop); how solid it is
uniform float calm;             // animations are off: drops don't melt together, they fade
uniform vec4 view;              // where the texture lies on the monitor: x, y, width, height
uniform float wide;             // the monitor
uniform vec2 ripple;            // its size; its phase
uniform vec4 light;             // on what the pointer is on: from, to, how bright, how far down

float drop(vec2 p, vec4 b, float r) {
  vec2 h = max((b.zw - b.xy) * 0.5, vec2(0.0));
  vec2 q = abs(p - (b.xy + b.zw) * 0.5) - h + min(r, min(h.x, h.y));
  return length(max(q, 0.0)) + min(max(q.x, q.y), 0.0) - min(r, min(h.x, h.y));
}

float melt(float a, float b, float k) {
  float h = max(k - abs(a - b), 0.0) / k;
  return min(a, b) - h * h * k * 0.25;
}

float drops(vec2 p) {
  float d = 1000.0;
  for (int i = 0; i < ${DROPS}; i++)
    if (body[i].y > 0.0)
      d = melt(d, drop(p, box[i], body[i].x), body[i].y);
  return d;
}

// a shape hanging from the edges of the screen, by curved shoulders. One edge at a time: melted
// together the two would fill the corner between them
float hang(float d, vec2 p, float k) {
  return min(melt(d, p.y + 1.0, k), melt(d, min(p.x, wide - p.x) + 1.0, k));
}

// wide shoulders while the drops flow, small ones at rest: there they'd only be spikes along
// the edge
float ink(vec2 p) {
  float d = drops(p);
  d += ripple.x * sin(p.x * 0.043 + ripple.y) * sin(p.x * 0.017 - ripple.y * 0.6) * smoothstep(-30.0, 0.0, d);
  return hang(d, p, mix(${SHOULDER}, 30.0, smoothstep(0.0, 1.4, ripple.x)));
}
`;

const CODE = `
vec2 p = view.xy + cogl_tex_coord_in[0].xy * view.zw;
float d = ink(p);
float inside = clamp(0.5 - d, 0.0, 1.0);

if (calm > 0.5) {
  inside = 0.0;
  d = 1000.0;
  for (int i = 0; i < ${DROPS}; i++)
    if (body[i].y > 0.0) {
      float one = hang(drop(p, box[i], body[i].x), p, ${SHOULDER});
      inside = max(inside, clamp(0.5 - one, 0.0, 1.0) * body[i].z);
      d = min(d, one);
    }
}

vec3 colour = texture2D(cogl_sampler0, cogl_tex_coord_in[0].xy).rgb;
colour = mix(vec3(dot(colour, vec3(0.299, 0.587, 0.114))), colour, 0.8);
colour = mix(mix(colour, vec3(1.0), 0.10), vec3(0.078, 0.092, 0.122), 0.56);

float lit = smoothstep(light.x - 9.0, light.x + 9.0, p.x) * (1.0 - smoothstep(light.y - 9.0, light.y + 9.0, p.x));
lit *= light.z * (1.0 - smoothstep(light.w - 6.0, light.w + 10.0, p.y));
colour = mix(colour, vec3(0.70, 0.77, 0.86), 0.17 * lit);

colour += 0.055 * smoothstep(-1.9, -0.9, d);
colour += (fract(sin(dot(p, vec2(12.9898, 78.233))) * 43758.5453) - 0.5) / 255.0;
cogl_color_out = vec4(colour, 1.0) * inside * cogl_color_in.a;
`;

const InkEffect = GObject.registerClass(
class NovaInkEffect extends Shell.GLSLEffect {
    _init() {
        super._init();
        this._at = {};
        for (const name of ['box', 'body', 'view', 'wide', 'ripple', 'light', 'calm'])
            this._at[name] = this.get_uniform_location(name);
    }

    vfunc_build_pipeline() {
        this.add_glsl_snippet(Cogl.SnippetHook.FRAGMENT, DECLARATIONS, CODE, true);
    }

    put(name, parts, values) {
        this.set_uniform_float(this._at[name], parts, values);
    }
});

// One number on a damped spring. `speed` is how fast it goes (radians a second), `damping`
// 1 for no overshoot at all, less for more wobble.
class Spring {
    constructor(value) {
        this.value = value;
        this.to = value;
        this.velocity = 0;
        this.speed = 18;
        this.damping = 1;
    }

    step(dt) {
        const pull = this.speed * this.speed * (this.to - this.value);
        this.velocity += (pull - 2 * this.damping * this.speed * this.velocity) * dt;
        this.value += this.velocity * dt;
    }

    get still() {
        return Math.abs(this.velocity) < 12 && Math.abs(this.to - this.value) < 0.4;
    }

    stop(value = this.to) {
        this.value = this.to = value;
        this.velocity = 0;
    }
}

const EDGES = ['middle', 'width', 'top', 'bottom', 'radius', 'melt'];

export class Drop {
    constructor(liquid) {
        this._liquid = liquid;
        this.on = false;
        this.fresh = false;
        this.helper = false;        // only there on the way, so not at all when nothing moves
        this.veil = 1;              // how solid it is; less than 1 only with animations off
        this.leaves = false;        // it's on its way out
        this.guide = null;          // called before every step, to steer the springs on the way
        this.moved = null;          // called after every frame
        this.arrived = null;        // called once, when it has settled
        for (const edge of EDGES)
            this[edge] = new Spring(0);
        this.melt.stop(28);
        this.radius.stop(16);
    }

    get left() {
        return this.middle.value - this.width.value / 2;
    }

    get right() {
        return this.middle.value + this.width.value / 2;
    }

    // Puts it somewhere without moving
    place(shape) {
        for (const [edge, value] of Object.entries(shape))
            this[edge].stop(value);
        if (!this.on)
            this.veil = this._liquid.calm ? 0 : 1;
        this.leaves = false;
        this.on = true;
        this._liquid.wake();
        return this;
    }

    // Lets it flow somewhere; it keeps the speed it has
    flow(shape, {speed, damping, guide = null, arrived = null, leaves = false} = {}) {
        for (const [edge, value] of Object.entries(shape)) {
            this[edge].to = value;
            if (speed)
                this[edge].speed = speed;
            if (damping)
                this[edge].damping = damping;
        }
        this.guide = guide;
        this.arrived = arrived;
        this.leaves = leaves;
        this.on = true;
        this.fresh = true;          // it can't have arrived before its first step
        this._liquid.wake();
        return this;
    }

    off() {
        this.on = false;
        this.guide = this.arrived = null;
        for (const edge of EDGES)
            this[edge].velocity = 0;
        this._liquid.wake();
    }

    get still() {
        return !this.fresh && EDGES.every(edge => this[edge].still);
    }
}

export class Liquid {
    constructor() {
        this._drops = [];
        this._ripple = 0;
        this._phase = 0;
        this._spare = 0;
        this._bounds = null;
        this.room = 0;              // extra height to keep ready, for a menu that may grow

        this._light = {from: new Spring(0), to: new Spring(0), bright: new Spring(0), down: 0};

        this._effect = new InkEffect();
        this.actor = new Clutter.Actor({name: 'nova-ink', reactive: false, clip_to_allocation: true});
        this.actor.add_effect_with_name('ink', this._effect);
        this._frost();
        Main.layoutManager.addChrome(this.actor, {trackFullscreen: true});
        // under the bar and every menu, over the windows
        Main.layoutManager.uiGroup.set_child_below_sibling(this.actor, Main.layoutManager.panelBox);

        this._clock = new Clutter.Timeline({actor: this.actor, duration: 1000, repeat_count: -1});
        this._clock.connect('new-frame', () => this._frame(this._clock.get_delta() / 1000));
        Main.layoutManager.connectObject('monitors-changed', () => {
            this._bounds = null;
            this._frost();
            this.wake();
        }, this);
    }

    // The blurred wallpaper. The effect keeps its picture until the wallpaper changes.
    _frost() {
        this._wallpaper?.destroy();
        this._glass?.destroy();
        this._wallpaper = this._glass = null;
        const {primaryMonitor: monitor, primaryIndex} = Main.layoutManager;
        if (!monitor)
            return;
        this._glass = new Clutter.Actor({
            width: Math.ceil(monitor.width / SMALL), height: Math.ceil(monitor.height / SMALL),
            scale_x: SMALL, scale_y: SMALL, clip_to_allocation: true,
        });
        const {scaleFactor} = St.ThemeContext.get_for_stage(global.stage);
        this._glass.add_effect(new Shell.BlurEffect({
            mode: Shell.BlurMode.ACTOR, radius: BLUR * scaleFactor / SMALL, brightness: 1,
        }));
        const whole = new Clutter.Actor({
            width: monitor.width, height: monitor.height, scale_x: 1 / SMALL, scale_y: 1 / SMALL,
        });
        this._glass.add_child(whole);
        this._wallpaper = new Background.BackgroundManager({
            container: whole, monitorIndex: primaryIndex, controlPosition: false,
        });
        this.actor.add_child(this._glass);
    }

    // Lights up the ink between two places, down to a depth; null puts the light out
    shine(place, down = 0) {
        const {from, to, bright} = this._light;
        const on = place ? 1 : 0;
        if (bright.to === on && (!on || from.to === place.from && to.to === place.to))
            return;
        if (on) {
            this._light.down = down;
            // it grows with its part, but starts where it's needed
            if (bright.value < 0.05 || Math.abs(place.from - from.value) > 400) {
                from.stop(place.from);
                to.stop(place.to);
            }
            Object.assign(from, {to: place.from, speed: 26, damping: 0.9});
            Object.assign(to, {to: place.to, speed: 26, damping: 0.9});
        }
        // still at a few hundredths of the way, where a drop would stop at half a pixel
        Object.assign(bright, {to: on, speed: 20, damping: 1});
        this.wake();
    }

    drop() {
        if (this._drops.length === DROPS)
            throw new Error('the ink has no drop left');
        const drop = new Drop(this);
        this._drops.push(drop);
        return drop;
    }

    // Something that pours: what stays, and the helper that's only there on the way
    pair() {
        const pair = {body: this.drop(), helper: this.drop()};
        pair.helper.helper = true;
        return pair;
    }

    get calm() {
        return !St.Settings.get().enable_animations;
    }

    wake() {
        if (this._clock && !this._clock.is_playing()) {
            this._spare = 0;
            this._clock.rewind();
            this._clock.start();
        }
    }

    _frame(elapsed) {
        // GNOME's own animation speed (extensions such as Impatience change it) counts here too
        let time = Math.min(elapsed, 0.05) / Math.max(0.05, St.Settings.get().slow_down_factor) + this._spare;
        const live = this._drops.filter(d => d.on);
        let speed = 0;
        if (this.calm) {
            // no movement: what comes is where it's going at once, and fades in; what goes fades
            // out where it is
            for (const d of live) {
                d.veil = Math.min(1, Math.max(0, d.veil + (d.leaves ? -1 : 1) * elapsed / FADE));
                d.fresh = d.leaves ? d.veil > 0 : d.veil < 1;
            }
            for (let i = 0; i < 4; i++) {           // a drop can wait for another one
                for (const d of live) {
                    if (d.leaves && d.veil > 0)
                        continue;
                    d.guide?.(d);
                    EDGES.forEach(edge => d[edge].stop());
                }
            }
        } else {
            for (; time >= STEP; time -= STEP) {
                for (const d of live) {
                    d.guide?.(d);
                    for (const edge of EDGES)
                        d[edge].step(STEP);
                    d.fresh = false;
                    d.veil = 1;
                }
            }
            this._spare = time;
            for (const d of live)
                speed = Math.max(speed, Math.abs(d.bottom.velocity), Math.abs(d.width.velocity) * 0.5);
        }
        const {from, to, bright} = this._light, light = [from, to, bright];
        for (let left = Math.min(elapsed, 0.05); left > 0; left -= STEP)
            light.forEach(spring => spring.step(Math.min(left, STEP)));
        const lit = Math.abs(bright.to - bright.value) < 0.01 && from.still && to.still;
        if (lit)
            light.forEach(spring => spring.stop());

        this._ripple += (Math.min(speed / 700, 1) * 2.6 - this._ripple) * 0.16;
        this._phase += elapsed * 13;

        const settled = live.filter(d => d.still);
        const rest = settled.length === live.length && this._ripple < 0.15;
        if (rest)
            this._ripple = 0;
        for (const d of settled)
            EDGES.forEach(edge => d[edge].stop());

        for (const d of live)
            d.moved?.(d);
        for (const d of settled) {
            const arrived = d.arrived;
            d.arrived = d.guide = null;
            arrived?.(d);
        }
        const still = rest && lit && this._drops.every(d => !d.on || d.still);
        this._draw(still);
        if (still)
            this._clock.stop();
    }

    _seen() {
        const {calm} = this;
        return this._drops.filter(d => d.on && d.bottom.value > OFF + 1 && !(calm && d.helper));
    }

    // Shows a drop that was moved by hand while the screen is being laid out, in that same frame
    now() {
        if (this._bounds)
            this._send(Main.layoutManager.primaryMonitor, this._seen());
    }

    _draw(still) {
        const monitor = Main.layoutManager.primaryMonitor;
        const live = this._seen();
        if (!monitor || !live.length) {
            this.actor.opacity = 0;
            return;
        }
        this._fit(monitor, live, still);
        this._send(monitor, live);
        this.actor.opacity = 255;
    }

    _send(monitor, live) {
        const boxes = [], bodies = [];
        for (let i = 0; i < DROPS; i++) {
            const d = live[i];
            boxes.push(...d ? [d.left, d.top.value, d.right, d.bottom.value] : [0, 0, 0, 0]);
            bodies.push(...d ? [Math.max(0, d.radius.value), Math.max(1, d.melt.value), d.veil] : [0, 0, 0]);
        }
        this._effect.put('box', 4, boxes);
        this._effect.put('body', 3, bodies);
        this._effect.put('calm', 1, [this.calm ? 1 : 0]);
        this._effect.put('ripple', 2, [this._ripple, this._phase]);
        const {from, to, bright} = this._light;
        this._effect.put('light', 4, [from.value, to.value, bright.value, this._light.down]);
        this._effect.queue_repaint();
    }

    // The actor is only as large as what's drawn, so what changes elsewhere on the screen
    // doesn't repaint it. While the ink moves it only grows: a new size means a new texture.
    _fit(monitor, live, still) {
        let [x1, x2, y2] = [Infinity, -Infinity, 0];
        for (const d of live) {
            const half = Math.max(d.width.value, d.width.to) / 2 + MARGIN;
            x1 = Math.min(x1, d.middle.value - half, d.middle.to - half);
            x2 = Math.max(x2, d.middle.value + half, d.middle.to + half);
            y2 = Math.max(y2, d.bottom.value + MARGIN, d.bottom.to + MARGIN);
        }
        y2 += this.room;
        const old = this._bounds;
        if (!still && old) {
            if (x1 >= old.x1 && x2 <= old.x2 && y2 <= old.y2)
                return;
            [x1, x2, y2] = [Math.min(x1, old.x1), Math.max(x2, old.x2), Math.max(y2, old.y2)];
        }
        x1 = Math.max(0, Math.floor(x1 / 16) * 16);
        x2 = Math.min(monitor.width, Math.ceil(x2 / 16) * 16);
        y2 = Math.min(monitor.height, Math.ceil(y2 / 16) * 16);
        if (old && old.x1 === x1 && old.x2 === x2 && old.y2 === y2)
            return;
        this._bounds = {x1, x2, y2};
        this.actor.set_position(monitor.x + x1, monitor.y);
        this.actor.set_size(x2 - x1, y2);
        this._glass?.set_position(-x1, 0);
        // an effect's texture is 3 pixels larger than its actor: 2 before it, 1 after
        this._effect.put('view', 4, [x1 - 2, -2, x2 - x1 + 3, y2 + 3]);
        this._effect.put('wide', 1, [monitor.width]);
    }

    destroy() {
        this._clock.stop();
        this._clock = null;
        Main.layoutManager.disconnectObject(this);
        Main.layoutManager.removeChrome(this.actor);
        this._wallpaper?.destroy();
        this._wallpaper = this._glass = null;
        this.actor.destroy();
        this.actor = null;
        this._drops = [];
    }
}

// -- The movements ----------------------------------------------------------------------
//
// Each one uses two drops: the one that stays (a menu's body, a card) and a helper that is
// only there on the way: the round tip that runs ahead, or the thread that stretches and
// breaks. On arrival the helper is inside the other one, so taking it away can't be seen.

const mix = (a, b, t) => a + (b - a) * t;
const ramp = (from, to, x) => {
    const t = Math.min(1, Math.max(0, (x - from) / (to - from)));
    return t * t * (3 - 2 * t);
};
const spring = (drop, edges, speed, damping) => {
    for (const edge of edges)
        Object.assign(drop[edge], {speed, damping});
};

// Out of a part and down into a menu that hangs from the top edge: a round tip falls on a
// thin stem, spreads, and the stem fills up behind it.
// from: {middle, bottom}; to: {left, right, bottom, radius}
export function pour({body, helper: tip}, from, to) {
    const radius = to.radius ?? 26;
    let width, middle, way;             // read again on every step: a menu can still change its size
    const read = () => {
        width = to.right - to.left;
        middle = (to.left + to.right) / 2;
        way = to.bottom - start;
        tip.bottom.to = to.bottom;
    };
    if (!body.on)
        body.place({middle: from.middle, width: 30, top: OFF, bottom: from.bottom - 12, radius: 15, melt: 40});
    if (!tip.on) {
        tip.place({middle: body.middle.value, width: Math.max(46, body.width.value - 30),
            top: body.bottom.value - 56, bottom: body.bottom.value, radius: 26, melt: 46});
    }
    const start = tip.bottom.value;
    spring(tip, ['bottom'], 15.5, 0.80);
    spring(tip, ['top'], 24, 0.95);
    spring(tip, ['width', 'middle'], 19, 0.74);
    spring(tip, ['radius', 'melt'], 22, 1);
    spring(body, ['bottom'], 26, 0.9);
    spring(body, ['width', 'middle'], 18, 0.78);
    spring(body, ['radius', 'melt', 'top'], 18, 1);

    tip.flow({}, {guide: d => {
        read();
        const done = Math.abs(way) < 1 ? 1 : (d.bottom.value - start) / way, spread = ramp(0.22, 0.72, done);
        d.width.to = mix(Math.min(130, width * 0.5), width - 10, spread);
        d.middle.to = mix(from.middle, middle, spread);
        d.top.to = d.bottom.value - mix(84, Math.max(90, to.bottom * 0.6), ramp(0.3, 0.95, done));
        d.radius.to = mix(60, radius, ramp(0.5, 1, done));
        d.melt.to = mix(74, 2, ramp(0.8, 1, done));
    }, arrived: d => d.off()});
    body.flow({top: OFF, radius, melt: 28}, {guide: d => {
        read();
        const done = Math.abs(way) < 1 ? 1 : (tip.bottom.value - start) / way, fill = ramp(0.34, 0.86, done);
        d.width.to = mix(Math.min(52, width * 0.3), width, fill);
        d.middle.to = mix(from.middle, middle, fill);
        d.bottom.to = mix(tip.bottom.value - 40, to.bottom, ramp(0.7, 1, done));
    }});
}

// From wherever it is to another menu, or to the same one at a new size. tight: what's in it
// has the new size already, so the ink may not be late (only the last bit of it wobbles)
export function reshape({body, helper}, to, {tight = false} = {}) {
    helper.off();
    spring(body, ['bottom'], 20, tight ? 0.7 : 0.72);
    spring(body, ['width', 'middle'], 20, 0.76);
    spring(body, ['radius', 'melt', 'top'], 20, 1);
    if (tight) {
        const behind = to.bottom - body.bottom.value;
        if (behind > 0) {
            body.bottom.value = to.bottom;
            body.bottom.velocity = Math.min(260, behind * 14);
        }
    }
    body.flow({
        width: to.right - to.left, middle: (to.left + to.right) / 2, bottom: to.bottom,
        top: to.top ?? OFF, radius: to.radius ?? 26, melt: to.top === undefined ? 28 : 14,
    });
}

// How much of what belongs on a shape can be seen while the ink is still on its way: 0 to 1
export function shown(drop, to, reach = 70) {
    const missing = Math.max(drop.left - to.left, to.right - drop.right, to.bottom - drop.bottom.value, 0);
    return (1 - ramp(5, reach, missing)) * drop.veil;
}

// Back up into the part it came from: it draws together from below, then lifts
export function draw({body, helper: tip}, into, arrived = null) {
    tip.off();
    const start = body.width.value, thin = Math.min(start, 74), from = body.bottom.value;
    spring(body, ['width', 'middle'], 23, 1);
    spring(body, ['radius', 'melt'], 26, 1);
    spring(body, ['top'], 20, 1);
    body.flow({width: thin, middle: into.middle, top: OFF, melt: 40, bottom: OFF}, {leaves: true, guide: d => {
        const drawn = start - thin < 1 ? 1 : (start - d.width.value) / (start - thin);
        d.bottom.damping = 1;
        d.bottom.speed = mix(10, 23, ramp(0, 0.7, drawn));
        d.radius.to = mix(26, 48, ramp(0, 0.5, drawn)) * ramp(OFF, from * 0.4, d.bottom.value) + 12;
    }, arrived: d => {
        d.off();
        arrived?.();
    }});
}

// Out of the notch as a small drop that falls on a thread, lets go, and only then spreads
// into a card that floats below it. to: {left, right, top, bottom, radius}
export function drip({body, helper: thread}, from, to) {
    const width = to.right - to.left, middle = (to.left + to.right) / 2;
    const size = Math.min(46, to.bottom - to.top), radius = to.radius ?? 22;
    let falling = !body.on;
    if (falling) {
        body.place({middle: from.middle, width: size, top: from.bottom - size - 4, bottom: from.bottom - 4,
            radius: size / 2, melt: 40});
        thread.place({middle: from.middle, width: 30, top: OFF, bottom: from.bottom, radius: 10, melt: 30});
    }
    spring(body, ['melt', 'radius'], 18, 1);
    spring(thread, ['width'], 13, 1);
    spring(thread, ['bottom'], 40, 1);
    const spread = d => {
        falling = false;
        spring(d, ['bottom'], 19, 0.62);
        spring(d, ['top'], 19, 0.75);
        spring(d, ['width', 'middle'], 19, 0.62);
        for (const [edge, value] of Object.entries({width, middle, top: to.top, bottom: to.bottom, radius, melt: 14}))
            d[edge].to = value;
        if (thread.on)
            thread.flow({bottom: OFF, width: 22}, {arrived: x => x.off()});
    };
    if (!falling) {
        body.flow({});
        spread(body);
        return;
    }
    spring(body, ['bottom', 'top'], 20, 0.9);
    spring(body, ['width'], 20, 1);
    body.flow({top: to.top + 16, bottom: to.top + 16 + size, width: size - 4}, {guide: d => {
        if (!falling)
            return;
        thread.bottom.to = d.top.value + 8;
        thread.width.to = 3;
        if (d.top.value > to.top + 1)
            spread(d);
    }});
}

// Back into the notch: the card gathers into a drop, a thread catches it and pulls it in
export function suck({body, helper: thread}, into, arrived = null) {
    const start = body.width.value;
    spring(body, ['width', 'middle'], 26, 1);
    spring(body, ['radius', 'melt'], 24, 1);
    if (!thread.on)
        thread.place({middle: into.middle, width: 26, top: OFF, bottom: into.bottom - 8, radius: 12, melt: 40});
    spring(thread, ['bottom', 'width'], 26, 1);
    thread.flow({width: 26, bottom: into.bottom + 6}, {});
    const top = body.top.value, bottom = body.bottom.value, low = Math.min(bottom, top + 50);
    body.flow({width: 48, middle: into.middle, radius: 24, melt: 30}, {leaves: true, guide: d => {
        const drawn = start < 49 ? 1 : (start - d.width.value) / (start - 48);
        const up = drawn > 0.86 || d.top.to === OFF - 50;
        spring(d, ['top', 'bottom'], up ? 19 : 15, 1);
        d.bottom.to = up ? OFF : low;
        d.top.to = up ? OFF - 50 : top;
        d.melt.to = up ? 46 : 16;
        if (up)
            thread.bottom.to = d.bottom.value < into.bottom + 20 ? OFF : Math.max(into.bottom, d.top.value + 8);
    }, arrived: d => {
        d.off();
        thread.off();
        arrived?.();
    }});
}
