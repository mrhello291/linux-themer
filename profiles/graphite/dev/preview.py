#!/usr/bin/env python3
"""Render real GTK3 / GTK4 / libadwaita titlebars to PNG for side-by-side checks.

Usage:  dev/preview.py gtk4|adw|gtk3 OUT.png [hover|backdrop|max]

Each toolkit needs its own process, so run it once per kind. The window pops up
for about a second while it renders; that is expected.
"""
import sys

import gi

kind, out = sys.argv[1], sys.argv[2]
state = sys.argv[3] if len(sys.argv) > 3 else ""

if kind in ("gtk4", "adw"):
    gi.require_version("Gtk", "4.0")
    gi.require_version("Adw", "1")
    from gi.repository import Adw, GLib, Gtk

    if kind == "adw":
        Adw.init()
        window = Adw.Window(default_width=520, default_height=150, title="libadwaita")
        view = Adw.ToolbarView()
        header = Adw.HeaderBar()
        view.add_top_bar(header)
        view.set_content(Gtk.Label(label="libadwaita · Aurora"))
        window.set_content(view)
    else:
        window = Gtk.Window(default_width=520, default_height=150, title="GTK 4")
        header = Gtk.HeaderBar()
        window.set_titlebar(header)
        window.set_child(Gtk.Label(label="GTK 4 · Aurora"))

    def walk(w):
        c = w.get_first_child()
        while c:
            yield c
            yield from walk(c)
            c = c.get_next_sibling()

    def shoot():
        if state == "backdrop":
            window.set_state_flags(Gtk.StateFlags.BACKDROP, False)
        if state == "hover":
            for w in walk(header):
                if w.get_css_name() == "button" and w.has_css_class("close"):
                    w.set_state_flags(Gtk.StateFlags.PRELIGHT, False)
        GLib.timeout_add(300, save)
        return False

    def save():
        p = Gtk.WidgetPaintable.new(window)
        s = Gtk.Snapshot()
        p.snapshot(s, window.get_width(), window.get_height())
        tex = window.get_native().get_renderer().render_texture(s.to_node(), None)
        tex.save_to_png(out)
        for w in walk(header):
            if w.get_css_name() == "button" and any(
                w.has_css_class(c) for c in ("close", "minimize", "maximize")
            ):
                img = w.get_first_child()
                ok, b = img.compute_bounds(window)
                print(kind, [c for c in w.get_css_classes()], "x=%.0f w=%.0f h=%.0f" % (b.get_x(), b.get_width(), b.get_height()))
        window.close()
        loop.quit()
        return False

    window.present()
    loop = GLib.MainLoop()
    GLib.timeout_add(700, shoot)
    GLib.timeout_add_seconds(6, lambda: loop.quit())
    loop.run()

else:
    gi.require_version("Gtk", "3.0")
    from gi.repository import GLib, Gtk

    window = Gtk.Window(title="GTK 3")
    window.set_default_size(520, 150)
    header = Gtk.HeaderBar(title="GTK 3", show_close_button=True)
    window.set_titlebar(header)
    window.add(Gtk.Label(label="GTK 3 · Aurora"))
    window.show_all()

    def walk(w):
        if isinstance(w, Gtk.Container):
            kids = []
            w.forall(kids.append)  # forall also reaches internal children
            for c in kids:
                yield c
                yield from walk(c)

    def shoot():
        if state == "backdrop":
            window.set_state_flags(Gtk.StateFlags.BACKDROP, False)
        if state == "hover":
            for w in walk(header):
                if isinstance(w, Gtk.Button) and w.get_style_context().has_class("close"):
                    w.set_state_flags(Gtk.StateFlags.PRELIGHT, False)
        GLib.timeout_add(300, save)
        return False

    def save():
        gw = window.get_window()
        alloc = window.get_allocation()
        from gi.repository import Gdk

        pb = Gdk.pixbuf_get_from_window(gw, 0, 0, gw.get_width(), gw.get_height())
        pb.savev(out, "png", [], [])
        for w in walk(header):
            if isinstance(w, Gtk.Button) and w.get_style_context().has_class("titlebutton"):
                a = w.get_allocation()
                print("gtk3", w.get_style_context().list_classes(), "x=%d w=%d h=%d" % (a.x, a.width, a.height))
        window.destroy()
        Gtk.main_quit()
        return False

    GLib.timeout_add(700, shoot)
    GLib.timeout_add_seconds(6, Gtk.main_quit)
    Gtk.main()
