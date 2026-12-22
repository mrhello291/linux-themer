// Quick notes: one plain text file, ~/.local/share/graphite-nova/notes.txt.

import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Pango from 'gi://Pango';
import St from 'gi://St';

Gio._promisify(Gio.File.prototype, 'load_contents_async');

const DIR = GLib.build_filenamev([GLib.get_user_data_dir(), 'graphite-nova']);
const FILE = GLib.build_filenamev([DIR, 'notes.txt']);
const SAVE_AFTER_MS = 800;

export class Notes {
    constructor() {
        this._saveId = 0;
        this._loaded = false;
        this.actor = new St.ScrollView({
            style_class: 'nova-notes',
            overlay_scrollbars: true,
            hscrollbar_policy: St.PolicyType.NEVER,
            vscrollbar_policy: St.PolicyType.AUTOMATIC,
        });
        const box = new St.BoxLayout({orientation: Clutter.Orientation.VERTICAL, x_expand: true});
        this._entry = new St.Entry({
            style_class: 'nova-notes-entry',
            hint_text: 'Jot something down',
            can_focus: true,
            x_expand: true,
            y_expand: true,
            y_align: Clutter.ActorAlign.START,
        });
        const text = this._text = this._entry.clutter_text;
        text.set({
            single_line_mode: false,
            activatable: false,
            line_wrap: true,
            line_wrap_mode: Pango.WrapMode.WORD_CHAR,
            max_length: 0,
        });
        box.add_child(this._entry);
        this.actor.set_child(box);
        this._load().catch(logError);
    }

    async _load() {
        let saved = '';
        try {
            const [data] = await Gio.File.new_for_path(FILE).load_contents_async(null);
            saved = new TextDecoder().decode(data);
        } catch (e) {
            if (!e.matches?.(Gio.IOErrorEnum, Gio.IOErrorEnum.NOT_FOUND)) {
                // it's there but unreadable: never write over it
                logError(e, 'Nova notes');
                if (this._text)
                    this._text.editable = false;
                return;
            }
        }
        if (!this._text)
            return;                             // closed before it was read
        this._entry.set_text(saved);
        this._saved = saved;
        this._loaded = true;
        this._text.connect('text-changed', () => {
            this._cancelSave();
            this._saveId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, SAVE_AFTER_MS, () => {
                this._saveId = 0;
                this.save();
                return GLib.SOURCE_REMOVE;
            });
        });
    }

    save() {
        this._cancelSave();
        if (!this._loaded)
            return;
        const text = this._entry.get_text();
        if (text === this._saved)
            return;
        try {
            GLib.mkdir_with_parents(DIR, 0o700);
            GLib.file_set_contents_full(FILE, text, GLib.FileSetContentsFlags.CONSISTENT, 0o600);
            this._saved = text;
        } catch (e) {
            logError(e, 'Nova notes');
        }
    }

    _cancelSave() {
        if (this._saveId)
            GLib.source_remove(this._saveId);
        this._saveId = 0;
    }

    // save what's there; the actor goes with the deck
    close() {
        this.save();
        this._loaded = false;
        this._text = null;
    }
}
