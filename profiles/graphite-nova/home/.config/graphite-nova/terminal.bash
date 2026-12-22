# Graphite Nova in the terminal. Nothing here runs by itself: add this line to ~/.bashrc
# or ~/.bash_aliases
#
#     [ -r ~/.config/graphite-nova/terminal.bash ] && . ~/.config/graphite-nova/terminal.bash
#
# Each part is used only when its program is installed:
#     sudo apt install --no-install-recommends starship fastfetch btop bat eza
# NOVA_GREETING=0 before that line leaves the greeting out. The icons in ls and the prompt
# need a Nerd Font (https://www.nerdfonts.com) installed.

[[ $- == *i* ]] || return 0

_nova="${XDG_CONFIG_HOME:-$HOME/.config}/graphite-nova"

# bat, in the terminal's own colours (Ubuntu calls the program batcat)
export BAT_THEME=ansi BAT_STYLE=numbers,changes
if ! command -v bat > /dev/null && command -v batcat > /dev/null; then
    alias bat=batcat
fi

# A plain ls, or ls of some folders, shows icons. With options it's the real ls: eza reads
# some of them differently (ls -ltr is an error there).
if command -v eza > /dev/null; then
    unalias ls ll la 2> /dev/null
    function ls {           # not ls(): Ubuntu's own ls alias would be put in its place here
        case "$*" in
            -*|*' -'*) command ls --color=auto "$@" ;;
            *) eza --group-directories-first --icons=auto "$@" ;;
        esac
    }
    alias ll='eza -l --group-directories-first --icons=auto --git --time-style=relative'
    alias la='eza -la --group-directories-first --icons=auto --git --time-style=relative'
    alias lt='eza --tree --level=2 --group-directories-first --icons=auto'
fi

# btop saves its settings when it quits. These are kept apart from ~/.config/btop, so your own
# btop settings aren't touched, and what you change here stays changed.
if command -v btop > /dev/null; then
    function btop {
        local state="${XDG_STATE_HOME:-$HOME/.local/state}/graphite-nova"
        if [[ ! -e "$state/btop.conf" ]]; then
            mkdir -p "$state"
            printf '%s\n' 'color_theme = "graphite-nova"' 'theme_background = False' \
                'rounded_corners = True' 'update_ms = 1500' > "$state/btop.conf"
        fi
        command btop --config "$state/btop.conf" --themes-dir "$_nova/btop" "$@"
    }
fi

# The greeting: in a new terminal window or tab, once. Shells started inside it inherit
# NOVA_GREETED; over SSH, in tmux and in an editor's terminal there's none.
if [[ -z "$NOVA_GREETED$SSH_TTY$TMUX$VSCODE_INJECTION$TERMINAL_EMULATOR" && "${NOVA_GREETING:-1}" != 0 &&
      "$TERM_PROGRAM" != vscode && ${COLUMNS:-80} -ge 60 ]] && command -v fastfetch > /dev/null; then
    export NOVA_GREETED=1
    fastfetch --config "$_nova/fastfetch.jsonc"
fi

if command -v starship > /dev/null; then
    export STARSHIP_CONFIG="$_nova/starship.toml"
    eval "$(starship init bash)"
fi
