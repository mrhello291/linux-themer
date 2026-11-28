// Parse the shell theme with GNOME Shell's own St.Theme and report errors.
// Usage: dev/check-shell-css.sh
imports.gi.versions.St = '18';
const {St, Gio} = imports.gi;
const path = ARGV[0];
const theme = new St.Theme();
try {
    theme.load_stylesheet(Gio.File.new_for_path(path));
    print('OK: ' + path);
} catch (e) {
    print('ERROR: ' + e.message);
    imports.system.exit(1);
}
