// Ask St (GNOME Shell's CSS engine) what a selector chain resolves to.
// Usage: dev/st-query.sh "stage|.calendar|.calendar-week-number" [pseudo-class] ...
imports.gi.versions.St = '18';
const {St, Gio} = imports.gi;
const theme = new St.Theme({
    application_stylesheet: Gio.File.new_for_path(ARGV[0]),
});
// Extension stylesheets (e.g. Blur My Shell) load after the theme, like in the shell.
for (const extra of (imports.gi.GLib.getenv('ST_EXTRA_CSS') || '').split(':').filter(Boolean))
    theme.load_stylesheet(Gio.File.new_for_path(extra));
const ctx = new St.ThemeContext();
ctx.set_theme(theme);
for (const chain of ARGV.slice(1)) {
    let node = ctx.get_root_node();
    for (const part of chain.split('|')) {
        // "type", "#id", ".a.b" or "#id.a.b", then an optional "@pseudo:classes"
        const [sel, pseudo] = part.split('@');
        const m = sel.match(/^[\w-]*(?:#([\w-]+))?((?:\.[\w-]+)*)$/);
        const id = m?.[1] ?? null;
        const cls = m?.[2] ? m[2].slice(1).replace(/\./g, ' ') : null;
        node = St.ThemeNode.new(ctx, node, theme, St.Widget.$gtype,
            id, cls, pseudo ? pseudo.replace(/:/g, ' ') : null, '');
    }
    const bg = node.get_background_color();
    const fg = node.get_foreground_color();
    const hex = c => '#' + [c.red, c.green, c.blue].map(v => v.toString(16).padStart(2, '0')).join('') + (c.alpha !== 255 ? '/' + c.alpha : '');
    const shadow = node.get_box_shadow();
    print(`${chain}\n    bg ${hex(bg)}  fg ${hex(fg)}` + (shadow ? `  shadow ${hex(shadow.color)}` : ''));
}
