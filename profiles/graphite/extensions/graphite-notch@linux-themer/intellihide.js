// Panel intellihide controller for Graphite Notch (GNOME Shell 50)
//
// Removes panel struts so windows can use the full monitor height, hides the
// panel smoothly via GPU translation_y when an active-workspace window overlaps
// it (keeps Blur My Shell's static blur child moving in lockstep without
// relayout churn), and reveals on top-edge pressure, Overview, or shortcuts.

import Clutter from 'gi://Clutter';
import GLib from 'gi://GLib';
import Meta from 'gi://Meta';
import Shell from 'gi://Shell';

import * as Layout from 'resource:///org/gnome/shell/ui/layout.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import * as PopupMenu from 'resource:///org/gnome/shell/ui/popupMenu.js';

const HIDE_DURATION_MS = 220;
const SHOW_DURATION_MS = 230;
const LEAVE_GRACE_MS = 220;
const OVERLAP_DEBOUNCE_MS = 70;
const PRESSURE_THRESHOLD = 36;
const PRESSURE_TIMEOUT_MS = 450;

const HANDLED_WINDOW_TYPES = new Set([
    Meta.WindowType.NORMAL,
    Meta.WindowType.DIALOG,
    Meta.WindowType.MODAL_DIALOG,
    Meta.WindowType.TOOLBAR,
    Meta.WindowType.UTILITY,
    Meta.WindowType.SPLASHSCREEN,
]);

export class PanelIntellihide {
    constructor(injectionManager, {isExternalHold, onVisibilityChanged, onMenuOpened} = {}) {
        this._injections = injectionManager;
        this._isExternalHold = isExternalHold ?? (() => false);
        this._onVisibilityChanged = onVisibilityChanged ?? (() => {});
        this._onMenuOpened = onMenuOpened ?? (() => {});

        this._panelBox = Main.layoutManager.panelBox;
        this._visible = true;
        this._pointerRevealed = false;
        this._unredirectDisabled = false;
        this._blockerMenu = null;

        this._overlapTimeoutId = 0;
        this._leaveTimeoutId = 0;
        this._cursorSignalId = 0;
        this._windowSignals = new Map();

        this._cursorTracker = global.backend?.get_cursor_tracker?.() ?? null;
        this._panelPressure = null;
        this._panelBarrier = null;
    }

    get visible() {
        return this._visible;
    }

    enable() {
        Main.layoutManager.removeChrome(this._panelBox);
        Main.layoutManager.addChrome(this._panelBox, {
            affectsStruts: false,
            trackFullscreen: true,
        });

        // Wrap Super+S / Super+V so Quick Settings & Calendar reveal the panel first
        for (const method of ['toggleQuickSettings', 'toggleCalendar']) {
            const self = this;
            this._injections.overrideMethod(Main.panel.constructor.prototype, method,
                original => function (...args) {
                    if (!self._visible) {
                        self._pointerRevealed = false;
                        self.show(true);
                    }
                    const res = original.apply(this, args);
                    self._watchActiveMenu();
                    return res;
                });
        }

        // Track any panel menu opening/closing so the bar stays pinned while open
        const self = this;
        this._injections.overrideMethod(PopupMenu.PopupMenuManager.prototype, '_onMenuOpenState',
            original => function (menu, open) {
                const res = original.call(this, menu, open);
                if (this === Main.panel.menuManager) {
                    if (open)
                        self._onMenuOpened();
                    self._scheduleEvaluation(40);
                }
                return res;
            });

        this._initPressureBarrier();
        this._connectSignals();

        for (const actor of global.get_window_actors())
            this._trackWindowActor(actor);

        this._scheduleEvaluation(100);
    }

    disable() {
        this._clearTimers();
        this._stopWatchingPointer();
        this._releaseMenuWatcher();
        this._destroyPressureBarrier();

        global.display.disconnectObject(this);
        global.workspace_manager.disconnectObject(this);
        Main.overview.disconnectObject(this);
        Main.layoutManager.disconnectObject(this);

        for (const [actor, metaWindow] of this._windowSignals) {
            actor.disconnectObject(this);
            metaWindow?.disconnectObject(this);
        }
        this._windowSignals.clear();

        this._panelBox.remove_all_transitions();
        this._panelBox.translation_y = 0;
        this._panelBox.opacity = 255;
        this._panelBox.show();
        this._setUnredirectDisabled(false);

        Main.layoutManager.removeChrome(this._panelBox);
        Main.layoutManager.addChrome(this._panelBox, {
            affectsStruts: true,
            trackFullscreen: true,
        });
        this._visible = true;
    }

    syncHoldState() {
        this._evaluate();
    }

    show(immediate = false) {
        this._cancelLeaveTimeout();
        if (this._visible && this._panelBox.visible && this._panelBox.translation_y === 0)
            return;

        this._visible = true;
        this._onVisibilityChanged(true);

        const height = this._panelHeight();
        this._panelBox.remove_all_transitions();
        if (!this._panelBox.visible) {
            this._panelBox.translation_y = -height;
            this._panelBox.opacity = 0;
            this._panelBox.show();
        }
        this._setUnredirectDisabled(true);

        if (immediate) {
            this._panelBox.translation_y = 0;
            this._panelBox.opacity = 255;
            this._startWatchingPointerIfNeeded();
            return;
        }

        this._panelBox.ease({
            translation_y: 0,
            opacity: 255,
            duration: SHOW_DURATION_MS,
            mode: Clutter.AnimationMode.EASE_OUT_EXPO,
            onComplete: () => {
                this._startWatchingPointerIfNeeded();
            },
        });
    }

    hide() {
        this._cancelLeaveTimeout();
        if (!this._visible && !this._panelBox.visible)
            return;

        if (this._shouldStayVisible())
            return;

        this._visible = false;
        this._pointerRevealed = false;
        this._stopWatchingPointer();
        this._onVisibilityChanged(false);

        const height = this._panelHeight();
        this._panelBox.remove_all_transitions();
        this._panelBox.ease({
            translation_y: -height,
            opacity: 0,
            duration: HIDE_DURATION_MS,
            mode: Clutter.AnimationMode.EASE_OUT_QUAD,
            onComplete: () => {
                if (!this._visible) {
                    this._panelBox.hide();
                    this._setUnredirectDisabled(false);
                }
            },
        });
    }

    _panelHeight() {
        return Math.max(28, Main.panel.height || this._panelBox.height || 32);
    }

    _setUnredirectDisabled(disabled) {
        if (disabled === this._unredirectDisabled)
            return;
        if (disabled)
            global.compositor?.disable_unredirect?.();
        else
            global.compositor?.enable_unredirect?.();
        this._unredirectDisabled = disabled;
    }

    _connectSignals() {
        Main.overview.connectObject(
            'showing', () => {
                this._pointerRevealed = false;
                this.show();
            },
            'hidden', () => this._scheduleEvaluation(40),
            this);

        global.display.connectObject(
            'window-created', (_, metaWindow) => {
                const actor = metaWindow.get_compositor_private();
                if (actor)
                    this._trackWindowActor(actor);
                this._scheduleEvaluation();
            },
            'restacked', () => this._scheduleEvaluation(),
            'notify::focus-window', () => this._scheduleEvaluation(),
            this);

        global.workspace_manager.connectObject(
            'active-workspace-changed', () => this._scheduleEvaluation(),
            this);

        Main.layoutManager.connectObject(
            'monitors-changed', () => {
                this._destroyPressureBarrier();
                this._initPressureBarrier();
                this._scheduleEvaluation(60);
            },
            this);
    }

    _trackWindowActor(actor) {
        if (this._windowSignals.has(actor))
            return;
        const metaWindow = actor.meta_window;
        if (!metaWindow || !HANDLED_WINDOW_TYPES.has(metaWindow.window_type))
            return;

        this._windowSignals.set(actor, metaWindow);
        actor.connectObject(
            'destroy', () => {
                metaWindow.disconnectObject(this);
                this._windowSignals.delete(actor);
                this._scheduleEvaluation();
            }, this);

        metaWindow.connectObject(
            'position-changed', () => this._scheduleEvaluation(),
            'size-changed', () => this._scheduleEvaluation(),
            'workspace-changed', () => this._scheduleEvaluation(),
            'notify::minimized', () => this._scheduleEvaluation(),
            'notify::fullscreen', () => this._scheduleEvaluation(),
            this);
    }

    _initPressureBarrier() {
        const monitor = Main.layoutManager.primaryMonitor;
        if (!monitor)
            return;

        this._panelPressure = new Layout.PressureBarrier(
            PRESSURE_THRESHOLD,
            PRESSURE_TIMEOUT_MS,
            Shell.ActionMode.NORMAL);

        this._panelPressure.connectObject('trigger', () => {
            if (monitor.inFullscreen)
                return;
            this._pointerRevealed = true;
            this.show();
        }, this);

        this._panelBarrier = new Meta.Barrier({
            backend: global.backend,
            x1: monitor.x + 2,
            x2: monitor.x + monitor.width - 2,
            y1: monitor.y,
            y2: monitor.y,
            directions: Meta.BarrierDirection.POSITIVE_Y,
        });
        this._panelPressure.addBarrier(this._panelBarrier);
    }

    _destroyPressureBarrier() {
        if (this._panelBarrier && this._panelPressure)
            this._panelPressure.removeBarrier(this._panelBarrier);
        this._panelBarrier?.destroy();
        this._panelBarrier = null;
        this._panelPressure?.disconnectObject(this);
        this._panelPressure?.destroy?.();
        this._panelPressure = null;
    }

    _scheduleEvaluation(delayMs = OVERLAP_DEBOUNCE_MS) {
        if (this._overlapTimeoutId)
            GLib.source_remove(this._overlapTimeoutId);
        this._overlapTimeoutId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, delayMs, () => {
            this._overlapTimeoutId = 0;
            this._evaluate();
            return GLib.SOURCE_REMOVE;
        });
    }

    _evaluate() {
        this._watchActiveMenu();

        if (this._shouldStayVisible()) {
            this.show();
            return;
        }

        if (this._hasOverlappingWindow())
            this.hide();
        else
            this.show();
    }

    _shouldStayVisible() {
        if (Main.overview.visible)
            return true;
        if (this._hasOpenMenu())
            return true;
        if (this._isExternalHold())
            return true;
        if (this._pointerRevealed && this._isPointerNearPanel())
            return true;
        return false;
    }

    _hasOpenMenu() {
        if (Main.panel.menuManager?.activeMenu?.isOpen)
            return true;
        return this._findPanelGrabMenu() !== null;
    }

    _findPanelGrabMenu() {
        let actor = global.stage.get_grab_actor?.();
        const seen = new Set();
        while (actor) {
            if (this._panelBox.contains(actor))
                return true;
            const menu = actor._delegate;
            if (menu instanceof PopupMenu.PopupMenuBase && menu.sourceActor && !seen.has(menu)) {
                seen.add(menu);
                actor = menu.sourceActor;
            } else {
                actor = actor.get_parent();
            }
        }
        return null;
    }

    _watchActiveMenu() {
        const active = Main.panel.menuManager?.activeMenu ?? null;
        if (active === this._blockerMenu)
            return;
        this._releaseMenuWatcher();
        if (!active)
            return;
        this._blockerMenu = active;
        active.connectObject('open-state-changed', (_, open) => {
            if (!open) {
                this._releaseMenuWatcher();
                this._scheduleEvaluation(60);
            }
        }, this);
    }

    _releaseMenuWatcher() {
        if (this._blockerMenu) {
            this._blockerMenu.disconnectObject(this);
            this._blockerMenu = null;
        }
    }

    _hasOverlappingWindow() {
        const monitor = Main.layoutManager.primaryMonitor;
        if (!monitor)
            return false;

        const panelBottom = monitor.y + this._panelHeight() + 2;
        const workspace = global.workspace_manager.get_active_workspace();
        if (!workspace)
            return false;

        for (const win of workspace.list_windows()) {
            if (win.minimized || win.is_override_redirect?.())
                continue;
            if (!HANDLED_WINDOW_TYPES.has(win.window_type))
                continue;
            if (win.get_monitor() !== monitor.index)
                continue;
            if (win.is_fullscreen() || win.maximized_vertically)
                return true;

            const rect = win.get_frame_rect();
            const horizOverlap = rect.x < monitor.x + monitor.width && rect.x + rect.width > monitor.x;
            if (horizOverlap && rect.y < panelBottom && rect.y + rect.height > monitor.y)
                return true;
        }
        return false;
    }

    _isPointerNearPanel() {
        const monitor = Main.layoutManager.primaryMonitor;
        if (!monitor)
            return false;
        const [x, y] = global.get_pointer();
        return x >= monitor.x && x <= monitor.x + monitor.width &&
               y >= monitor.y && y <= monitor.y + this._panelHeight() + 10;
    }

    _startWatchingPointerIfNeeded() {
        if (!this._pointerRevealed || this._cursorSignalId || !this._cursorTracker)
            return;
        this._cursorSignalId = this._cursorTracker.connect('position-invalidated', () => {
            if (this._isPointerNearPanel() || this._isExternalHold() || this._hasOpenMenu()) {
                this._cancelLeaveTimeout();
                return;
            }
            if (!this._leaveTimeoutId) {
                this._leaveTimeoutId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, LEAVE_GRACE_MS, () => {
                    this._leaveTimeoutId = 0;
                    if (!this._isPointerNearPanel() && !this._isExternalHold() && !this._hasOpenMenu()) {
                        this._pointerRevealed = false;
                        this._evaluate();
                    }
                    return GLib.SOURCE_REMOVE;
                });
            }
        });
    }

    _stopWatchingPointer() {
        if (this._cursorSignalId && this._cursorTracker) {
            this._cursorTracker.disconnect(this._cursorSignalId);
            this._cursorSignalId = 0;
        }
    }

    _cancelLeaveTimeout() {
        if (this._leaveTimeoutId) {
            GLib.source_remove(this._leaveTimeoutId);
            this._leaveTimeoutId = 0;
        }
    }

    _clearTimers() {
        this._cancelLeaveTimeout();
        if (this._overlapTimeoutId) {
            GLib.source_remove(this._overlapTimeoutId);
            this._overlapTimeoutId = 0;
        }
    }
}
