"""Catppuccin Mocha, the one palette every generated file is made from.

Values from catppuccin/palette (MIT), release v1.8.0. The accent is mauve.
"""

MOCHA = {
    "rosewater": "#f5e0dc", "flamingo": "#f2cdcd", "pink": "#f5c2e7", "mauve": "#cba6f7",
    "red": "#f38ba8", "maroon": "#eba0ac", "peach": "#fab387", "yellow": "#f9e2af",
    "green": "#a6e3a1", "teal": "#94e2d5", "sky": "#89dceb", "sapphire": "#74c7ec",
    "blue": "#89b4fa", "lavender": "#b4befe",
    "text": "#cdd6f4", "subtext1": "#bac2de", "subtext0": "#a6adc8",
    "overlay2": "#9399b2", "overlay1": "#7f849c", "overlay0": "#6c7086",
    "surface2": "#585b70", "surface1": "#45475a", "surface0": "#313244",
    "base": "#1e1e2e", "mantle": "#181825", "crust": "#11111b",
}

ACCENT = "mauve"


def c(name: str) -> str:
    return MOCHA[name]


def rgba(name: str, alpha: float) -> str:
    h = MOCHA[name]
    r, g, b = (int(h[i:i + 2], 16) for i in (1, 3, 5))
    return f"rgba({r}, {g}, {b}, {alpha})"


# GNOME's named palette (blue_1 … dark_5), as libadwaita, adw-gtk3 and the shell
# sources name it, mapped onto Mocha: 1 is the lightest step, 5 the darkest.
GNOME_PALETTE = {
    "blue": ["lavender", "blue", "blue", "sapphire", "sapphire"],
    "green": ["green", "green", "green", "teal", "teal"],
    "yellow": ["yellow", "yellow", "yellow", "peach", "peach"],
    "orange": ["peach", "peach", "peach", "maroon", "maroon"],
    "red": ["maroon", "red", "red", "red", "red"],
    "purple": ["pink", "mauve", "mauve", "mauve", "mauve"],
    "brown": ["rosewater", "flamingo", "flamingo", "flamingo", "flamingo"],
    "light": ["text", "subtext1", "subtext0", "overlay2", "overlay1"],
    "dark": ["overlay0", "surface2", "surface1", "mantle", "crust"],
}


def gnome_palette() -> dict[str, str]:
    """{"blue_1": "#b4befe", …}: GNOME's palette names with Mocha's values."""
    return {f"{hue}_{i + 1}": c(name) for hue, names in GNOME_PALETTE.items()
            for i, name in enumerate(names)}


# The named colours libadwaita and adw-gtk3 draw with. One table for GTK 3 and GTK 4,
# so every app gets the same surfaces.
APP_COLORS = {
    "accent_bg_color": c(ACCENT), "accent_fg_color": c("crust"), "accent_color": c(ACCENT),
    "destructive_bg_color": c("red"), "destructive_fg_color": c("crust"), "destructive_color": c("red"),
    "success_bg_color": c("green"), "success_fg_color": c("crust"), "success_color": c("green"),
    "warning_bg_color": c("yellow"), "warning_fg_color": c("crust"), "warning_color": c("yellow"),
    "error_bg_color": c("red"), "error_fg_color": c("crust"), "error_color": c("red"),
    "window_bg_color": c("base"), "window_fg_color": c("text"),
    "view_bg_color": c("base"), "view_fg_color": c("text"),
    "headerbar_bg_color": c("mantle"), "headerbar_fg_color": c("text"),
    "headerbar_border_color": c("text"), "headerbar_backdrop_color": c("base"),
    "headerbar_shade_color": "rgba(0, 0, 0, 0.36)", "headerbar_darker_shade_color": "rgba(0, 0, 0, 0.9)",
    "sidebar_bg_color": c("mantle"), "sidebar_fg_color": c("text"),
    "sidebar_backdrop_color": c("mantle"), "sidebar_border_color": "rgba(0, 0, 0, 0.36)",
    "sidebar_shade_color": "rgba(0, 0, 0, 0.25)",
    "secondary_sidebar_bg_color": c("base"), "secondary_sidebar_fg_color": c("text"),
    "secondary_sidebar_backdrop_color": c("base"), "secondary_sidebar_border_color": "rgba(0, 0, 0, 0.36)",
    "secondary_sidebar_shade_color": "rgba(0, 0, 0, 0.25)",
    "card_bg_color": rgba("surface0", 0.6), "card_fg_color": c("text"), "card_shade_color": "rgba(0, 0, 0, 0.36)",
    "dialog_bg_color": c("mantle"), "dialog_fg_color": c("text"),
    "popover_bg_color": c("surface0"), "popover_fg_color": c("text"), "popover_shade_color": "rgba(0, 0, 0, 0.25)",
    "thumbnail_bg_color": c("surface0"), "thumbnail_fg_color": c("text"),
    "shade_color": "rgba(0, 0, 0, 0.25)", "scrollbar_outline_color": "rgba(0, 0, 0, 0.5)",
}
