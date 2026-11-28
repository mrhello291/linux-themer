# linux-themer

Theme a GNOME desktop from one folder, and take it all back off again.

A **profile** is a folder holding everything a look needs: GNOME Shell CSS,
GTK 3/4 CSS, icon packs, fonts, shell extensions and their settings, and
per-app tweaks. `themer apply <profile>` puts it in place, mostly with
symlinks. `themer remove` undoes every change, even after the profile folder
has been deleted.

> Status: under construction. See [docs/roadmap.md](docs/roadmap.md).

- Design: [docs/architecture.md](docs/architecture.md)
