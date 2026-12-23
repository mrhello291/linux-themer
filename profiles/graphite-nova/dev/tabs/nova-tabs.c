/* Vertical, hidden tabs for every GTK 4 app that uses libadwaita's tab bar.
 *
 * GTK 4 loads this from $GTK_PATH/4.0.0/immodules when an app starts. It waits for an
 * AdwTabBar to appear, collapses it, and lays a panel over the right edge of the pages the
 * bar belongs to: a short dash per tab, and a sheet of glass with the tabs themselves that
 * flows out of the edge when the pointer gets there. In an app without tabs it does nothing.
 * A tab can be pulled out of the list, into a window of its own or into another one.
 *
 * The app keeps its AdwTabView and its AdwTabBar, so its shortcuts, menus and rules about
 * closing are untouched. libadwaita isn't linked: its public functions are looked up in the
 * copy the app has already loaded, so apps without it aren't made to load it.
 *
 * NOVA_TABS=0 in an app's environment leaves its tab bar alone.
 */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <math.h>
#include <gtk/gtk.h>

#define PANEL_W 256
#define PAD 8
#define ROW_H 38
#define GAP 2
#define STEP (ROW_H + GAP)
#define CORNER 20           /* the panel's own corners */
#define FLARE 16            /* the curve that joins it to the window's side */
#define BLUR 32

#define ZONE_W 16           /* how close to the edge the pointer has to come */
#define ZONE_PAD 26         /* and how far above and below the dashes */
#define OPEN_MS 90
#define CLOSE_MS 260
#define PEEK_MS 1100
#define QUIET_US 1500000    /* no peeking while a window is still filling with tabs */
#define SWITCH_MS 500       /* something held over a tab opens it */
#define ESCAPE_MS 220       /* how long to wait for the release of an Escape key */
#define EXPECT_MS 500       /* a gap for a window that was let go closes after this at the latest */
#define ARRIVE_MS 1700      /* how long the list shows what another window brought */
#define PULL 40             /* a tab pulled this far to the side comes out of the list */

/* --- libadwaita, as the app has it ------------------------------------------------------ */

typedef GObject AdwPage;

static struct {
  GType bar, view, page;
  GtkWidget *(*bar_get_view) (GtkWidget *);
  int (*n_pages) (GtkWidget *);
  int (*n_pinned) (GtkWidget *);
  AdwPage *(*nth_page) (GtkWidget *, int);
  int (*position) (GtkWidget *, AdwPage *);
  AdwPage *(*selected) (GtkWidget *);
  void (*select) (GtkWidget *, AdwPage *);
  void (*close) (GtkWidget *, AdwPage *);
  gboolean (*reorder) (GtkWidget *, AdwPage *, int);
  void (*transfer) (GtkWidget *, AdwPage *, GtkWidget *, int);
  GMenuModel *(*menu) (GtkWidget *);
  GtkWidget *(*page_child) (AdwPage *);
  GtkWidget *(*dialog) (GtkWidget *);   /* may be missing */
  gboolean ready, failed;
} adw;

static gboolean
adw_find (void)
{
  if (adw.ready || adw.failed)
    return adw.ready;
  adw.bar = g_type_from_name ("AdwTabBar");
  adw.view = g_type_from_name ("AdwTabView");
  if (!adw.bar || !adw.view)
    return FALSE;                       /* not yet, or never */

  void *lib = dlopen ("libadwaita-1.so.0", RTLD_LAZY | RTLD_NOLOAD);
  gboolean ok = lib != NULL;
#define FIND(field, name) ok = ok && (*(void **) &adw.field = dlsym (lib, name)) != NULL
  FIND (bar_get_view, "adw_tab_bar_get_view");
  FIND (n_pages, "adw_tab_view_get_n_pages");
  FIND (n_pinned, "adw_tab_view_get_n_pinned_pages");
  FIND (nth_page, "adw_tab_view_get_nth_page");
  FIND (position, "adw_tab_view_get_page_position");
  FIND (selected, "adw_tab_view_get_selected_page");
  FIND (select, "adw_tab_view_set_selected_page");
  FIND (close, "adw_tab_view_close_page");
  FIND (reorder, "adw_tab_view_reorder_page");
  FIND (transfer, "adw_tab_view_transfer_page");
  FIND (menu, "adw_tab_view_get_menu_model");
  FIND (page_child, "adw_tab_page_get_child");
#undef FIND
  if (ok)
    *(void **) &adw.dialog = dlsym (lib, "adw_application_window_get_visible_dialog");
  adw.ready = ok;
  adw.failed = !ok;
  return ok;
}

/* --- springs: everything that moves ----------------------------------------------------- */

typedef struct { double x, v, to; } Spring;

static void
spring_jump (Spring *s)
{
  s->x = s->to;
  s->v = 0;
}

/* One frame of a damped spring; TRUE while it still moves. */
static gboolean
spring_step (Spring *s, double dt, double stiffness, double damping, double eps)
{
  double c = 2 * damping * sqrt (stiffness);
  for (int left = 1 + (int) (dt / 0.004), n = left; left > 0; left--)
    {
      s->v += (stiffness * (s->to - s->x) - c * s->v) * dt / n;
      s->x += s->v * dt / n;
    }
  if (fabs (s->to - s->x) < eps && fabs (s->v) < eps * 20)
    {
      spring_jump (s);
      return FALSE;
    }
  return TRUE;
}

/* --- the panel --------------------------------------------------------------------------- */

typedef struct _NovaTabs NovaTabs;

typedef struct {
  NovaTabs *tabs;               /* not owned */
  AdwPage *page;
  GtkWidget *box;               /* reaches the window's edge and the next tab, so no click falls between */
  GtkWidget *icon, *spinner, *title, *indicator, *close;
  GtkDropTarget *drop;
  Spring y;
  double placed;                /* where the last layout put it */
  gboolean fresh;               /* another window has just brought it */
  guint spin_timer;
} Row;

struct _NovaTabs {
  GtkWidget parent_instance;
  GtkWidget *view, *bar, *shut; /* not owned: the app's, and the inside of its tab bar */
  GtkWidget *scroller, *list, *tint, *accent, *menu;
  GPtrArray *rows;              /* Row, in the order of the pages */
  GdkPaintable *behind;         /* what the glass shows, while there is glass */

  Spring wide, tall, height, fade, glow, rail, sel, gap, hole;
  guint tick, open_timer, close_timer, peek_timer, peek_soon, switch_timer, expect_timer;
  gint64 last_frame, quiet_until;
  gboolean open, peeking, menu_up, pointer_in, drag_in;
  gboolean expecting;           /* another window is held over this one: the list stays out */
  gboolean taking;              /* and this is it being let go */
  Row *dragged;
  int slot;                     /* where a tab carried over the list would go, or -1 */
  int dragged_from;             /* its place before it was dragged */
  GtkWidget *window;            /* not owned: where carried tabs are caught, the whole of it */
  GtkEventController *catcher;
  AdwPage *switch_to;           /* not owned, only compared */
};

/* The tab that has been pulled out of its list and hangs from the pointer. It stays in its own
   window until it's put down, so whatever happens on the way, it can't get lost. */
static struct {
  GdkDrag *drag;
  GtkWidget *view;              /* weak, as is the page */
  AdwPage *page;                /* NULL once it's put down, or closed on the way */
  gboolean placed;
} carried;
static GType carried_type;

typedef struct { GtkWidgetClass parent_class; } NovaTabsClass;

typedef struct { GtkWidget parent_instance; NovaTabs *tabs; } NovaTabList;
typedef struct { GtkWidgetClass parent_class; } NovaTabListClass;

static GType nova_tabs_get_type (void);
static GType nova_tab_list_get_type (void);
G_DEFINE_FINAL_TYPE (NovaTabs, nova_tabs, GTK_TYPE_WIDGET)
G_DEFINE_FINAL_TYPE (NovaTabList, nova_tab_list, GTK_TYPE_WIDGET)

static GQuark panel_quark, mapped_quark, view_quark;

static const char CSS[] =
  "novatabs { color: var(--window-fg-color); }"
  "novatabs > .tint { color: color-mix(in srgb, color-mix(in srgb, var(--popover-bg-color) 93%, var(--window-fg-color)) 74%, transparent); }"
  "novatabs > .accent { color: var(--accent-color); }"
  "novatabs scrolledwindow, novatabs viewport, novatabs undershoot { background: none; border: none; box-shadow: none; }"
  "novatab > .face { margin: 0 8px 2px 8px; padding: 0 6px 0 12px; border-radius: 12px; color: alpha(currentColor, 0.72);"
  "  transition: background-color 160ms ease-out, color 160ms ease-out; }"
  "novatab:hover > .face { background-color: alpha(currentColor, 0.09); color: var(--window-fg-color); }"
  "novatab.selected > .face { color: var(--window-fg-color); font-weight: 600; }"
  "novatab.attention .title { color: color-mix(in srgb, var(--accent-color) 55%, var(--window-fg-color)); font-weight: 700; }"
  "novatab image, novatab spinner { margin-right: 6px; }"
  "novacarried { min-width: 150px; min-height: 38px; padding: 0 16px 0 12px; border-radius: 12px; font-weight: 600; color: var(--window-fg-color);"
  "  background-color: color-mix(in srgb, color-mix(in srgb, var(--popover-bg-color) 80%, var(--accent-color)) 92%, transparent); }"
  "novacarried image { margin-right: 6px; }"
  "novatab.over > .face { background-color: alpha(var(--accent-bg-color), 0.45); }"
  "novatab .title { margin: 0 4px; }"
  "novatab button { min-width: 26px; min-height: 26px; padding: 0; border-radius: 13px;"
  "  background: none; border: none; box-shadow: none; color: inherit; transition: opacity 160ms ease-out; }"
  "novatab button:hover { background-color: alpha(currentColor, 0.14); }"
  "novatab button:active { background-color: alpha(currentColor, 0.22); }"
  "novatab button.close { opacity: 0; }"
  "novatab:hover button.close { opacity: 1; }";

static void attach (GtkWidget *bar, GtkWidget *view);
static void start (NovaTabs *self);
static void set_open (NovaTabs *self, gboolean open);
static gboolean expect_over_cb (gpointer data);

static int count (NovaTabs *self) { return (int) self->rows->len; }
static Row *row_at (NovaTabs *self, int i) { return g_ptr_array_index (self->rows, i); }

static gboolean
animated (NovaTabs *self)
{
  gboolean on = TRUE;
  g_object_get (gtk_widget_get_settings (GTK_WIDGET (self)), "gtk-enable-animations", &on, NULL);
  return on && gtk_widget_get_mapped (GTK_WIDGET (self));
}

static double
dash_step (NovaTabs *self)
{
  double room = gtk_widget_get_height (GTK_WIDGET (self)) * 0.6;
  return count (self) > 1 ? MIN (9, room / count (self)) : 9;
}

static double
rail_height (NovaTabs *self)
{
  return MAX (1, count (self) - 1) * dash_step (self) + 3;
}

/* The tabs in the list without the one that's being carried. */
static int
others (NovaTabs *self)
{
  return count (self) - (carried.page && carried.view == self->view);
}

/* What the list has room for: with a gap where a carried tab would go. */
static int
listed (NovaTabs *self)
{
  return others (self) + (self->slot >= 0);
}

static double
list_height (NovaTabs *self)
{
  return listed (self) * STEP;
}

static double
panel_width (NovaTabs *self)
{
  return MIN (PANEL_W, gtk_widget_get_width (GTK_WIDGET (self)) * 0.8);
}

static double
panel_height (NovaTabs *self)
{
  double room = gtk_widget_get_height (GTK_WIDGET (self)) - 2 * (FLARE + 4);
  return MAX (ROW_H, MIN (list_height (self) - GAP + 2 * PAD, room));
}

/* The outline, joined to the right side of the window by two curves. */
static GskPath *
outline (double right, double middle, double w, double h)
{
  const double k = 1 - 0.5523;
  double left = right - w, top = middle - h / 2, bottom = middle + h / 2;
  double r = MIN (CORNER, MIN (w, h) / 2), f = MIN (FLARE, w / 2);
  GskPathBuilder *b = gsk_path_builder_new ();

  gsk_path_builder_move_to (b, right, top - f);
  gsk_path_builder_cubic_to (b, right, top - f * k, right - f * k, top, right - f, top);
  gsk_path_builder_line_to (b, left + r, top);
  gsk_path_builder_cubic_to (b, left + r * k, top, left, top + r * k, left, top + r);
  gsk_path_builder_line_to (b, left, bottom - r);
  gsk_path_builder_cubic_to (b, left, bottom - r * k, left + r * k, bottom, left + r, bottom);
  gsk_path_builder_line_to (b, right - f, bottom);
  gsk_path_builder_cubic_to (b, right - f * k, bottom, right, bottom + f * k, right, bottom + f);
  gsk_path_builder_close (b);
  return gsk_path_builder_free_to_path (b);
}

/* --- moving ------------------------------------------------------------------------------ */

static void
drop_glass (NovaTabs *self)
{
  if (!self->behind)
    return;
  g_signal_handlers_disconnect_by_data (self->behind, self);
  g_clear_object (&self->behind);
}

/* The picture behind the glass follows the selected page. */
static void
take_glass (NovaTabs *self)
{
  AdwPage *page = adw.selected (self->view);
  GtkWidget *child = page ? adw.page_child (page) : NULL;

  if (self->behind && gtk_widget_paintable_get_widget (GTK_WIDGET_PAINTABLE (self->behind)) == child)
    return;
  drop_glass (self);
  if (!child)
    return;
  self->behind = gtk_widget_paintable_new (child);
  g_signal_connect_swapped (self->behind, "invalidate-contents", G_CALLBACK (gtk_widget_queue_draw), self);
}

static void
settle (NovaTabs *self)
{
  gboolean shown = self->wide.x > 0 || self->wide.to > 0;

  if (gtk_widget_get_child_visible (self->scroller) != shown)
    gtk_widget_set_child_visible (self->scroller, shown);
  if (!shown)
    drop_glass (self);
  gtk_widget_queue_allocate (self->list);
  gtk_widget_queue_draw (GTK_WIDGET (self));
}

static gboolean
step (NovaTabs *self, double dt)
{
  gboolean moving = FALSE;

  /* out: it swells from the edge first and then spreads along it; back: all at once */
  moving |= spring_step (&self->wide, dt, self->wide.to > 0 ? 420 : 520, self->wide.to > 0 ? 0.78 : 1, 0.001);
  moving |= spring_step (&self->tall, dt, self->tall.to > 0 ? 260 : 420, self->tall.to > 0 ? 0.76 : 1, 0.001);
  moving |= spring_step (&self->fade, dt, self->fade.to > 0 ? 260 : 900, 1, 0.004);
  moving |= spring_step (&self->height, dt, 320, 0.85, 0.2);
  moving |= spring_step (&self->glow, dt, 500, 1, 0.004);
  moving |= spring_step (&self->rail, dt, 300, 1, 0.004);
  moving |= spring_step (&self->hole, dt, 500, 1, 0.004);
  moving |= spring_step (&self->gap, dt, 420, 0.82, 0.002);
  if (!self->dragged)
    moving |= spring_step (&self->sel, dt, 420, 0.78, 0.002);
  for (int i = 0; i < count (self); i++)
    if (row_at (self, i) != self->dragged)
      moving |= spring_step (&row_at (self, i)->y, dt, 420, 0.82, 0.1);
  if (self->wide.to == 0 && self->wide.x < 0)
    spring_jump (&self->wide);
  return moving;
}

static gboolean
tick_cb (GtkWidget *widget, GdkFrameClock *clock, gpointer data)
{
  NovaTabs *self = (NovaTabs *) widget;
  gint64 now = gdk_frame_clock_get_frame_time (clock);
  double dt = self->last_frame ? CLAMP ((now - self->last_frame) / 1e6, 0.001, 0.034) : 0.016;
  gboolean moving = step (self, dt);

  self->last_frame = now;
  settle (self);
  if (moving)
    return G_SOURCE_CONTINUE;
  self->tick = 0;
  return G_SOURCE_REMOVE;
}

/* Go to where every spring points: over some frames, or at once without animations. */
static void
start (NovaTabs *self)
{
  if (!animated (self))
    {
      Spring *all[] = { &self->wide, &self->tall, &self->fade, &self->height, &self->glow, &self->rail, &self->sel,
                        &self->hole, &self->gap };
      for (guint i = 0; i < G_N_ELEMENTS (all); i++)
        spring_jump (all[i]);
      for (int i = 0; i < count (self); i++)
        spring_jump (&row_at (self, i)->y);
      settle (self);
      return;
    }
  if (self->tick)
    return;
  self->last_frame = 0;
  self->tick = gtk_widget_add_tick_callback (GTK_WIDGET (self), tick_cb, NULL, NULL);
}

/* Where everything belongs, after tabs came, went or moved. */
static void
arrange (NovaTabs *self)
{
  AdwPage *page = adw.selected (self->view);
  gboolean closed = self->wide.x <= 0;
  int at = 0;

  self->rail.to = count (self) > 1;
  if (count (self) < 2 && self->slot < 0)
    set_open (self, FALSE);
  self->height.to = panel_height (self);
  if (closed)
    spring_jump (&self->height);
  for (int i = 0; i < count (self); i++)
    {
      Row *row = row_at (self, i);
      if (carried.page == row->page)        /* not seen here: it waits in the gap */
        {
          row->y.to = MAX (self->slot, 0) * STEP;
          spring_jump (&row->y);
          continue;
        }
      if (at == self->slot)
        at++;
      row->y.to = at * STEP;
      if (closed)
        spring_jump (&row->y);
      if (row->page == page)
        self->sel.to = at;
      at++;
      if (row->page == page)
        gtk_widget_add_css_class (row->box, "selected");
      else
        gtk_widget_remove_css_class (row->box, "selected");
      gtk_accessible_update_state (GTK_ACCESSIBLE (row->box), GTK_ACCESSIBLE_STATE_SELECTED, row->page == page, -1);
    }
  if (self->wide.x > 0 || self->wide.to > 0)
    take_glass (self);
  gtk_widget_queue_resize (self->list);
  start (self);
}

/* --- coming and going -------------------------------------------------------------------- */

static void
scroll_to_selected (NovaTabs *self)
{
  GtkAdjustment *a = gtk_scrolled_window_get_vadjustment (GTK_SCROLLED_WINDOW (self->scroller));
  double page = panel_height (self) + GAP - 2 * PAD, most = list_height (self) - page;

  gtk_adjustment_configure (a, CLAMP (self->sel.to * STEP - (page - ROW_H) / 2, 0, MAX (0, most)),
                            0, list_height (self), STEP, page, page);
}

static void
show_panel (NovaTabs *self, gboolean show)
{
  if ((self->wide.to > 0) != show)
    {
      self->wide.to = self->tall.to = self->fade.to = show;
      if (show)
        {
          if (self->wide.x <= 0)
            scroll_to_selected (self);
          take_glass (self);
          gtk_widget_set_child_visible (self->scroller, TRUE);
          gtk_widget_queue_allocate (GTK_WIDGET (self));
        }
    }
  start (self);
}

static void
set_open (NovaTabs *self, gboolean open)
{
  g_clear_handle_id (&self->open_timer, g_source_remove);
  g_clear_handle_id (&self->close_timer, g_source_remove);
  if (open && count (self) < 2 && self->slot < 0)
    return;
  g_clear_handle_id (&self->peek_timer, g_source_remove);
  self->peeking = FALSE;
  self->open = open;
  self->glow.to = open;
  /* a panel on its way out, or only peeking, doesn't take clicks meant for the page */
  gtk_widget_set_can_target (self->scroller, open);
  show_panel (self, open);
}

static gboolean
open_cb (gpointer data)
{
  NovaTabs *self = data;
  self->open_timer = 0;
  set_open (self, TRUE);
  return G_SOURCE_REMOVE;
}

static gboolean
close_cb (gpointer data)
{
  NovaTabs *self = data;
  self->close_timer = 0;
  if (!self->menu_up && !self->dragged && !self->expecting)
    set_open (self, FALSE);
  return G_SOURCE_REMOVE;
}

static void
close_later (NovaTabs *self)
{
  if (self->open && !self->close_timer && !self->menu_up && !self->dragged && !self->expecting)
    self->close_timer = g_timeout_add (CLOSE_MS, close_cb, self);
}

static gboolean
peek_end_cb (gpointer data)
{
  NovaTabs *self = data;
  self->peek_timer = 0;
  self->peeking = FALSE;
  if (!self->open)
    show_panel (self, FALSE);
  return G_SOURCE_REMOVE;
}

/* Show the tabs for a moment: with the bar gone, nothing else tells what the keyboard did. */
static gboolean
peek_cb (gpointer data)
{
  NovaTabs *self = data;
  GtkRoot *root = gtk_widget_get_root (GTK_WIDGET (self));

  self->peek_soon = 0;
  if (self->open || count (self) < 2 || !gtk_widget_get_mapped (GTK_WIDGET (self)) ||
      !GTK_IS_WINDOW (root) || !gtk_window_is_active (GTK_WINDOW (root)))
    return G_SOURCE_REMOVE;
  self->peeking = TRUE;
  gtk_widget_set_can_target (self->scroller, FALSE);
  g_clear_handle_id (&self->peek_timer, g_source_remove);
  self->peek_timer = g_timeout_add (PEEK_MS, peek_end_cb, self);
  show_panel (self, TRUE);
  return G_SOURCE_REMOVE;
}

static void
peek_later (NovaTabs *self)
{
  if (self->open || self->peek_soon || g_get_monotonic_time () < self->quiet_until)
    return;
  self->peek_soon = g_timeout_add (40, peek_cb, self);
}

/* --- the pointer ------------------------------------------------------------------------- */

static gboolean
in_zone (NovaTabs *self, double x, double y)
{
  double w = gtk_widget_get_width (GTK_WIDGET (self)), h = gtk_widget_get_height (GTK_WIDGET (self));
  return count (self) > 1 && x >= w - ZONE_W && x <= w && fabs (y - h / 2) <= rail_height (self) / 2 + ZONE_PAD;
}

static gboolean
in_panel (NovaTabs *self, double x, double y, double margin)
{
  double w = gtk_widget_get_width (GTK_WIDGET (self)), h = gtk_widget_get_height (GTK_WIDGET (self));
  return self->wide.to > 0 && x >= w - panel_width (self) - margin &&
         fabs (y - h / 2) <= panel_height (self) / 2 + margin;
}

static void
pointer_at (NovaTabs *self, double x, double y, gboolean pressed)
{
  gboolean zone = in_zone (self, x, y);

  self->pointer_in = in_panel (self, x, y, 0);
  if (self->open)
    {
      if (zone || in_panel (self, x, y, 14))
        g_clear_handle_id (&self->close_timer, g_source_remove);
      else
        close_later (self);
      return;
    }
  /* a held button is a scrollbar or a selection being dragged past */
  zone = zone && !pressed;
  if (zone && !self->open_timer)
    self->open_timer = g_timeout_add (OPEN_MS, open_cb, self);
  else if (!zone)
    g_clear_handle_id (&self->open_timer, g_source_remove);
  if (self->glow.to != zone)
    {
      self->glow.to = zone;
      start (self);
    }
}

static void
motion_cb (GtkEventControllerMotion *c, double x, double y, NovaTabs *self)
{
  GdkModifierType held = gtk_event_controller_get_current_event_state (GTK_EVENT_CONTROLLER (c));

  if (carried.drag || self->drag_in)
    return;                     /* these come during a drag as well, with the button held */
  if (self->expecting)
    {
      /* the pointer is the app's again, so the window was let go: the desktop is about to say what
         came of it. If it never does, the gap mustn't stay. */
      if (!self->expect_timer)
        self->expect_timer = g_timeout_add (EXPECT_MS, expect_over_cb, self);
      return;
    }
  pointer_at (self, x, y, (held & (GDK_BUTTON1_MASK | GDK_BUTTON2_MASK | GDK_BUTTON3_MASK)) != 0);
}

static void
leave_cb (NovaTabs *self)
{
  self->pointer_in = FALSE;
  g_clear_handle_id (&self->open_timer, g_source_remove);
  if (self->open)
    close_later (self);
  else if (self->glow.to > 0)
    {
      self->glow.to = 0;
      start (self);
    }
}

static void
pressed_cb (GtkGestureClick *g, int n, double x, double y, NovaTabs *self)
{
  GdkDevice *device = gtk_event_controller_get_current_event_device (GTK_EVENT_CONTROLLER (g));
  gboolean touch = device && gdk_device_get_source (device) == GDK_SOURCE_TOUCHSCREEN;

  if (self->open && !self->menu_up && !in_panel (self, x, y, 0))
    set_open (self, FALSE);
  else if (!self->open && touch && in_zone (self, x, y))
    {
      set_open (self, TRUE);        /* a finger can't hover */
      gtk_gesture_set_state (GTK_GESTURE (g), GTK_EVENT_SEQUENCE_CLAIMED);
      return;
    }
  else if (!self->open)
    g_clear_handle_id (&self->open_timer, g_source_remove);
  gtk_gesture_set_state (GTK_GESTURE (g), GTK_EVENT_SEQUENCE_DENIED);
}

/* --- something dragged over the tabs, such as files ---------------------------------------- */

static gboolean
is_carried (GdkDrop *drop)
{
  return drop && carried.drag && gdk_drop_get_drag (drop) == carried.drag;
}

static GtkWidget *
find_child (GtkWidget *from, const char *type, AdwPage *page)
{
  for (GtkWidget *w = gtk_widget_get_first_child (from); w; w = gtk_widget_get_next_sibling (w))
    {
      if (g_str_equal (G_OBJECT_TYPE_NAME (w), type) &&
          g_object_class_find_property (G_OBJECT_GET_CLASS (w), "page"))
        {
          g_autoptr (GObject) has = NULL;
          g_object_get (w, "page", &has, NULL);
          if (has == page)
            return w;
        }
      GtkWidget *found = find_child (w, type, page);
      if (found)
        return found;
    }
  return NULL;
}

/* The app's own tab for a page, if it handles drops the way this expects (libadwaita 1.x). */
static GtkWidget *
own_tab (Row *row)
{
  GtkWidget *tab = row->tabs->bar ? find_child (row->tabs->bar, "AdwTab", row->page) : NULL;
  GSignalQuery drop = { 0 }, value = { 0 };

  if (!tab)
    return NULL;
  g_signal_query (g_signal_lookup ("extra-drag-drop", G_OBJECT_TYPE (tab)), &drop);
  g_signal_query (g_signal_lookup ("extra-drag-value", G_OBJECT_TYPE (tab)), &value);
  if (drop.n_params != 2 || value.n_params != 1 || drop.return_type != G_TYPE_BOOLEAN ||
      value.return_type != GDK_TYPE_DRAG_ACTION)
    return NULL;
  return tab;
}

/* Take what the app's own tabs take: Files accepts files, the others may accept nothing. */
static void
copy_drop_targets (NovaTabs *self)
{
  gboolean preload = FALSE;

  if (self->bar)
    g_object_get (self->bar, "extra-drag-preload", &preload, NULL);
  for (int i = 0; i < count (self); i++)
    {
      Row *row = row_at (self, i);
      GtkWidget *tab = own_tab (row);
      g_autoptr (GListModel) all = tab ? gtk_widget_observe_controllers (tab) : NULL;
      const GType *types = NULL;
      gsize n = 0;
      GdkDragAction actions = 0;

      for (guint j = 0; all && j < g_list_model_get_n_items (all); j++)
        {
          g_autoptr (GObject) c = g_list_model_get_item (all, j);
          if (!GTK_IS_DROP_TARGET (c))
            continue;
          types = gtk_drop_target_get_gtypes (GTK_DROP_TARGET (c), &n);
          actions = gtk_drop_target_get_actions (GTK_DROP_TARGET (c));
        }
      gtk_drop_target_set_gtypes (row->drop, (GType *) types, n);
      gtk_drop_target_set_actions (row->drop, actions);
      gtk_drop_target_set_preload (row->drop, preload);
    }
}

static GdkDragAction
drop_action (Row *row)
{
  GtkWidget *tab = own_tab (row);
  const GValue *value = gtk_drop_target_get_value (row->drop);
  GdkDragAction action = 0;

  if (!tab)
    return 0;
  g_signal_emit_by_name (tab, "extra-drag-value", value, &action);
  return action & GDK_ACTION_COPY ? GDK_ACTION_COPY :
         action & GDK_ACTION_MOVE ? GDK_ACTION_MOVE :
         action & GDK_ACTION_LINK ? GDK_ACTION_LINK : 0;
}

static GdkDragAction
row_drop_enter_cb (GtkDropTarget *t, double x, double y, Row *row)
{
  gtk_widget_add_css_class (row->box, "over");
  return drop_action (row);
}

static void
row_drop_leave_cb (GtkDropTarget *t, Row *row)
{
  gtk_widget_remove_css_class (row->box, "over");
}

static gboolean
row_drop_cb (GtkDropTarget *t, const GValue *value, double x, double y, Row *row)
{
  GtkWidget *tab = own_tab (row);
  GdkDragAction action = drop_action (row);
  gboolean taken = FALSE;

  gtk_widget_remove_css_class (row->box, "over");
  if (tab)
    g_signal_emit_by_name (tab, "extra-drag-drop", value, action, &taken);
  return taken;
}

static gboolean
switch_cb (gpointer data)
{
  NovaTabs *self = data;

  self->switch_timer = 0;
  for (int i = 0; i < count (self); i++)
    if (row_at (self, i)->page == self->switch_to)
      adw.select (self->view, self->switch_to);
  return G_SOURCE_REMOVE;
}

static void
drag_over_cb (GtkDropControllerMotion *c, double x, double y, NovaTabs *self)
{
  AdwPage *over = NULL;

  if (is_carried (gtk_drop_controller_motion_get_drop (c)))
    return;                     /* carried_over_cb() sees to it */
  pointer_at (self, x, y, FALSE);
  if (self->pointer_in && self->open)
    {
      graphene_point_t p;
      if (gtk_widget_compute_point (GTK_WIDGET (self), self->list, &GRAPHENE_POINT_INIT (x, y), &p) &&
          p.y >= 0 && (int) (p.y / STEP) < count (self))
        over = row_at (self, (int) (p.y / STEP))->page;
    }
  if (over == self->switch_to)
    return;
  self->switch_to = over;
  g_clear_handle_id (&self->switch_timer, g_source_remove);
  if (over)
    self->switch_timer = g_timeout_add (SWITCH_MS, switch_cb, self);
}

static void
drag_enter_cb (GtkDropControllerMotion *c, double x, double y, NovaTabs *self)
{
  self->drag_in = TRUE;
  copy_drop_targets (self);
  drag_over_cb (c, x, y, self);
}

static void
drag_leave_cb (NovaTabs *self)
{
  self->drag_in = FALSE;
  self->switch_to = NULL;
  g_clear_handle_id (&self->switch_timer, g_source_remove);
  leave_cb (self);
}

/* --- one tab ------------------------------------------------------------------------------ */

static gboolean
spin_cb (gpointer data)
{
  Row *row = data;
  row->spin_timer = 0;
  gtk_widget_set_visible (row->spinner, TRUE);
  gtk_spinner_start (GTK_SPINNER (row->spinner));
  gtk_widget_set_visible (row->icon, FALSE);
  return G_SOURCE_REMOVE;
}

static void
update_row (Row *row)
{
  g_autofree char *title = NULL, *tooltip = NULL, *hint = NULL;
  g_autoptr (GIcon) icon = NULL, indicator = NULL;
  gboolean loading, attention, activatable, pinned;

  g_object_get (row->page, "title", &title, "tooltip", &tooltip, "icon", &icon, "loading", &loading,
                "needs-attention", &attention, "indicator-icon", &indicator, "indicator-activatable", &activatable,
                "indicator-tooltip", &hint, "pinned", &pinned, NULL);

  gtk_label_set_text (GTK_LABEL (row->title), title ? title : "");
  gtk_accessible_update_property (GTK_ACCESSIBLE (row->box), GTK_ACCESSIBLE_PROPERTY_LABEL, title ? title : "", -1);
  if (tooltip && *tooltip)
    gtk_widget_set_tooltip_markup (row->title, tooltip);
  else
    gtk_widget_set_tooltip_text (row->title, title);

  if (loading && !row->spin_timer && !gtk_widget_get_visible (row->spinner))
    row->spin_timer = g_timeout_add (250, spin_cb, row);     /* a quick load shouldn't flicker */
  if (!loading)
    {
      g_clear_handle_id (&row->spin_timer, g_source_remove);
      gtk_spinner_stop (GTK_SPINNER (row->spinner));
      gtk_widget_set_visible (row->spinner, FALSE);
    }
  gtk_image_set_from_gicon (GTK_IMAGE (row->icon), icon);
  gtk_widget_set_visible (row->icon, icon && !gtk_widget_get_visible (row->spinner));

  gtk_widget_set_visible (row->indicator, indicator != NULL);
  if (indicator)
    gtk_button_set_child (GTK_BUTTON (row->indicator), gtk_image_new_from_gicon (indicator));
  gtk_widget_set_can_target (row->indicator, activatable);
  gtk_widget_set_tooltip_markup (row->indicator, hint && *hint ? hint : NULL);

  gtk_widget_set_visible (row->close, !pinned);
  if (attention)
    gtk_widget_add_css_class (row->box, "attention");
  else
    gtk_widget_remove_css_class (row->box, "attention");
  gtk_widget_queue_draw (GTK_WIDGET (row->tabs));
}

static void
menu_gone_cb (gpointer data)
{
  NovaTabs *self = data;
  if (self->view)
    g_signal_emit_by_name (self->view, "setup-menu", NULL);
  g_object_unref (self);
}

static void
menu_closed_cb (NovaTabs *self)
{
  self->menu_up = FALSE;
  if (!self->pointer_in)
    close_later (self);
  /* after the chosen action has run: the app looks up the tab it was opened for */
  g_idle_add_once (menu_gone_cb, g_object_ref (self));
}

static void
popup_menu (Row *row, double x, double y)
{
  NovaTabs *self = row->tabs;
  GMenuModel *model = adw.menu (self->view);
  graphene_point_t p;

  if (!model || !gtk_widget_compute_point (row->box, GTK_WIDGET (self), &GRAPHENE_POINT_INIT (x, y), &p))
    return;
  g_signal_emit_by_name (self->view, "setup-menu", row->page);
  if (!self->menu)
    {
      self->menu = gtk_popover_menu_new_from_model (model);
      gtk_popover_set_has_arrow (GTK_POPOVER (self->menu), FALSE);
      gtk_popover_set_position (GTK_POPOVER (self->menu), GTK_POS_BOTTOM);
      gtk_widget_set_halign (self->menu, GTK_ALIGN_END);
      gtk_widget_set_parent (self->menu, GTK_WIDGET (self));
      g_signal_connect_swapped (self->menu, "closed", G_CALLBACK (menu_closed_cb), self);
    }
  else
    gtk_popover_menu_set_menu_model (GTK_POPOVER_MENU (self->menu), model);
  gtk_popover_set_pointing_to (GTK_POPOVER (self->menu), &(GdkRectangle) { p.x, p.y, 1, 1 });
  self->menu_up = TRUE;
  g_clear_handle_id (&self->close_timer, g_source_remove);
  gtk_popover_popup (GTK_POPOVER (self->menu));
}

static void
row_pressed_cb (GtkGestureClick *g, int n, double x, double y, Row *row)
{
  GdkEvent *event = gtk_event_controller_get_current_event (GTK_EVENT_CONTROLLER (g));
  guint button = gtk_gesture_single_get_current_button (GTK_GESTURE_SINGLE (g));
  GtkWidget *at = gtk_widget_pick (row->box, x, y, GTK_PICK_DEFAULT);

  if (event && gdk_event_triggers_context_menu (event))
    {
      gtk_gesture_set_state (GTK_GESTURE (g), GTK_EVENT_SEQUENCE_CLAIMED);
      popup_menu (row, x, y);
    }
  else if (button == GDK_BUTTON_PRIMARY && !(at && gtk_widget_get_ancestor (at, GTK_TYPE_BUTTON)))
    adw.select (row->tabs->view, row->page);
}

static void
row_released_cb (GtkGestureClick *g, int n, double x, double y, Row *row)
{
  if (gtk_gesture_single_get_current_button (GTK_GESTURE_SINGLE (g)) == GDK_BUTTON_MIDDLE &&
      gtk_widget_contains (row->box, x, y))
    adw.close (row->tabs->view, row->page);
}

typedef struct { GtkWidget *view; AdwPage *page; } Closing;

static void
close_page_cb (gpointer data)
{
  Closing *c = data;
  /* it may have closed or moved to another window in the meantime */
  for (int i = 0; i < adw.n_pages (c->view); i++)
    if (adw.nth_page (c->view, i) == c->page)
      {
        adw.close (c->view, c->page);
        break;
      }
  g_object_unref (c->page);
  g_object_unref (c->view);
  g_free (c);
}

static void
close_clicked_cb (Row *row)
{
  Closing *c = g_new (Closing, 1);
  c->view = g_object_ref (row->tabs->view);
  c->page = g_object_ref (row->page);
  g_idle_add_once (close_page_cb, c);       /* not while its own button is being clicked */
}

static void
indicator_clicked_cb (Row *row)
{
  g_signal_emit_by_name (row->tabs->view, "indicator-activated", row->page);
}

/* --- a tab carried out of its list ---------------------------------------------------------- */

static gboolean
has_page (GtkWidget *view, AdwPage *page)
{
  for (int i = 0; view && i < adw.n_pages (view); i++)
    if (adw.nth_page (view, i) == page)
      return TRUE;
  return FALSE;
}

/* Whether the app makes windows for tabs, asked the way this expects (libadwaita 1.x). */
static gboolean
makes_windows (GtkWidget *view)
{
  GSignalQuery q = { 0 };

  g_signal_query (g_signal_lookup ("create-window", adw.view), &q);
  return q.signal_id && q.n_params == 0 && (q.return_type & ~G_SIGNAL_TYPE_STATIC_SCOPE) == adw.view &&
         g_signal_has_handler_pending (view, q.signal_id, 0, TRUE);
}

static void
move_to_new_window (GtkWidget *view, AdwPage *page)
{
  GtkWidget *other = NULL;

  /* the app only lends its new view: releasing it here would break it when its window closes */
  g_signal_emit_by_name (view, "create-window", &other);
  if (other && other != view && has_page (view, page))
    adw.transfer (view, page, other, adw.n_pinned (other));
}

static void
set_slot (NovaTabs *self, int slot)
{
  if (self->slot == slot)
    return;
  if (slot >= 0)
    {
      self->gap.to = slot;
      if (self->slot < 0)
        spring_jump (&self->gap);
    }
  self->hole.to = slot >= 0;
  self->slot = slot;
  arrange (self);
}

/* It's over: put down in a list already, let go somewhere else, or given up with Escape. */
static void
carry_end (gboolean let_go)
{
  GdkDrag *drag = g_steal_pointer (&carried.drag);
  GtkWidget *view = carried.view ? g_object_ref (carried.view) : NULL;
  AdwPage *page = carried.page ? g_object_ref (carried.page) : NULL;
  NovaTabs *self = view ? g_object_get_qdata (G_OBJECT (view), panel_quark) : NULL;

  g_signal_handlers_disconnect_by_data (drag, &carried);
  g_clear_weak_pointer (&carried.view);
  g_clear_weak_pointer (&carried.page);
  if (self)
    {
      self->slot = -1;
      self->hole.to = 0;
      arrange (self);
    }
  if (let_go && page && has_page (view, page) && adw.n_pages (view) > 1)
    move_to_new_window (view, page);
  gdk_drag_drop_done (drag, let_go || carried.placed);
  g_clear_object (&page);
  g_clear_object (&view);
  g_object_unref (drag);
}

/* Let go over another app's window, or given up there with Escape? On Wayland both arrive as the
   same cancel. But the Escape key comes up a moment later, and that this window gets to see. */
typedef struct {
  GtkWidget *view, *window;
  AdwPage *page;
  GtkEventController *keys;
  guint timer;
} Doubt;
static Doubt *doubt;

static void
doubt_end (gboolean let_go)
{
  Doubt *d = g_steal_pointer (&doubt);

  if (!d)
    return;
  g_clear_handle_id (&d->timer, g_source_remove);
  if (d->window)
    gtk_widget_remove_controller (d->window, d->keys);
  if (let_go && d->view && has_page (d->view, d->page) && adw.n_pages (d->view) > 1)
    move_to_new_window (d->view, d->page);
  g_clear_weak_pointer (&d->window);
  g_clear_weak_pointer (&d->view);
  g_object_unref (d->page);
  g_free (d);
}

static gboolean
doubt_over_cb (gpointer data)
{
  doubt->timer = 0;
  doubt_end (TRUE);
  return G_SOURCE_REMOVE;
}

static void
doubt_key_cb (GtkEventControllerKey *c, guint key, guint code, GdkModifierType state, gpointer data)
{
  if (key == GDK_KEY_Escape)
    g_idle_add_once ((GSourceOnceFunc) doubt_end, GINT_TO_POINTER (FALSE));
}

static void
doubt_begin (GtkWidget *view, AdwPage *page)
{
  GtkWidget *window = GTK_WIDGET (gtk_widget_get_root (view));

  doubt_end (FALSE);
  if (!window)
    return;
  doubt = g_new0 (Doubt, 1);
  g_set_weak_pointer (&doubt->view, view);
  g_set_weak_pointer (&doubt->window, window);
  doubt->page = g_object_ref (page);
  doubt->keys = gtk_event_controller_key_new ();
  gtk_event_controller_set_propagation_phase (doubt->keys, GTK_PHASE_CAPTURE);
  g_signal_connect (doubt->keys, "key-released", G_CALLBACK (doubt_key_cb), NULL);
  gtk_widget_add_controller (window, doubt->keys);
  doubt->timer = g_timeout_add (ESCAPE_MS, doubt_over_cb, NULL);
}

static void
carry_finished_cb (GdkDrag *drag, gpointer data)
{
  carry_end (!carried.placed);
}

static void
carry_cancelled_cb (GdkDrag *drag, GdkDragCancelReason reason, gpointer data)
{
  /* no action: it was over something that doesn't take tabs */
  if (reason == GDK_DRAG_CANCEL_ERROR && gdk_drag_get_selected_action (drag) == 0 && carried.view && carried.page)
    doubt_begin (carried.view, carried.page);
  carry_end (reason == GDK_DRAG_CANCEL_NO_TARGET);
}

/* A window with a single tab may never have shown its tab bar (Ptyxis), so it has no panel yet to
   catch another tab with. */
static void
find_hidden_bars (GtkWidget *from)
{
  if (G_OBJECT_TYPE (from) == adw.bar)
    {
      GtkWidget *view = adw.bar_get_view (from);
      if (view && gtk_widget_get_mapped (view) && !g_object_get_qdata (G_OBJECT (view), panel_quark))
        {
          attach (from, view);
          g_object_set_qdata (G_OBJECT (from), panel_quark, g_object_get_qdata (G_OBJECT (view), panel_quark));
        }
      return;
    }
  if (G_OBJECT_TYPE (from) != adw.view)         /* the pages have none of interest */
    for (GtkWidget *w = gtk_widget_get_first_child (from); w; w = gtk_widget_get_next_sibling (w))
      find_hidden_bars (w);
}

/* From here on the tab hangs from the pointer, and can be put down anywhere on the screen. */
static void
carry (Row *row, GtkGesture *g, double x, double y)
{
  NovaTabs *self = row->tabs;
  GdkDevice *device = gtk_event_controller_get_current_event_device (GTK_EVENT_CONTROLLER (g));
  GdkSurface *surface = gtk_native_get_surface (gtk_widget_get_native (row->box));
  g_autoptr (GBytes) nothing = g_bytes_new_static ("", 0);
  g_autoptr (GdkContentProvider) content = NULL;
  g_autoptr (GIcon) icon = NULL;
  g_autoptr (GList) windows = NULL;
  GtkWidget *face, *title;
  GdkDrag *drag;

  if (carried.drag || !device)
    return;
  doubt_end (FALSE);
  windows = gtk_window_list_toplevels ();
  for (GList *l = windows; l; l = l->next)
    find_hidden_bars (l->data);
  /* the second one is what the desktop itself accepts: a tab let go there gets its own window */
  content = gdk_content_provider_new_union ((GdkContentProvider *[2]) {
      gdk_content_provider_new_typed (carried_type, &carried),
      gdk_content_provider_new_for_bytes ("application/x-rootwindow-drop", nothing) }, 2);
  drag = gdk_drag_begin (surface, device, content, GDK_ACTION_MOVE, 0, 0);
  if (!drag)
    return;

  face = g_object_new (GTK_TYPE_BOX, "css-name", "novacarried", NULL);
  g_object_get (row->page, "icon", &icon, NULL);
  if (icon)
    gtk_box_append (GTK_BOX (face), gtk_image_new_from_gicon (icon));
  title = gtk_label_new (gtk_label_get_text (GTK_LABEL (row->title)));
  gtk_label_set_ellipsize (GTK_LABEL (title), PANGO_ELLIPSIZE_END);
  gtk_label_set_max_width_chars (GTK_LABEL (title), 24);
  gtk_box_append (GTK_BOX (face), title);
  gtk_drag_icon_set_child (GTK_DRAG_ICON (gtk_drag_icon_get_for_drag (drag)), face);
  gdk_drag_set_hotspot (drag, (int) CLAMP (x - PAD, 12, 120), (int) CLAMP (y, 6, ROW_H - 6));

  carried.drag = drag;
  carried.placed = FALSE;
  g_set_weak_pointer (&carried.view, self->view);
  g_set_weak_pointer (&carried.page, row->page);
  g_signal_connect (drag, "dnd-finished", G_CALLBACK (carry_finished_cb), &carried);
  g_signal_connect (drag, "cancel", G_CALLBACK (carry_cancelled_cb), &carried);
  self->dragged = NULL;
  row->y.v = self->sel.v = 0;
  /* on its way out it may have pushed past others; given up, it's to be where it was */
  adw.reorder (self->view, row->page, CLAMP (self->dragged_from, adw.n_pinned (self->view), count (self) - 1));
  arrange (self);
  gtk_event_controller_reset (GTK_EVENT_CONTROLLER (g));
}

/* Where in the list a tab let go here would go; -1 beside the list of its own window. Another
   window takes it anywhere, at the end of its list. */
static int
slot_at (NovaTabs *self, GtkEventController *c, double x, double y, graphene_point_t *at)
{
  gboolean own = carried.view == self->view;
  int last = others (self);
  graphene_point_t p;

  if (!gtk_widget_compute_point (gtk_event_controller_get_widget (c), GTK_WIDGET (self), &GRAPHENE_POINT_INIT (x, y), at))
    return -1;
  if (self->open && in_panel (self, at->x, at->y, own ? 0 : 14) &&
      gtk_widget_compute_point (GTK_WIDGET (self), self->list, at, &p))
    return CLAMP ((int) floor (p.y / STEP), adw.n_pinned (self->view), last);
  return own ? -1 : last;
}

static gboolean
carried_accept_cb (GtkDropTarget *t, GdkDrop *drop, NovaTabs *self)
{
  return is_carried (drop) && carried.page && gtk_widget_get_mapped (GTK_WIDGET (self));
}

static GdkDragAction
carried_over_cb (GtkDropTarget *t, double x, double y, NovaTabs *self)
{
  graphene_point_t p = { -1, -1 };

  if (!carried.page)
    return 0;
  set_slot (self, slot_at (self, GTK_EVENT_CONTROLLER (t), x, y, &p));
  if (carried.view == self->view)
    pointer_at (self, p.x, p.y, FALSE);
  else if (!self->open)
    set_open (self, TRUE);
  return GDK_ACTION_MOVE;
}

static void
carried_away_cb (GtkDropTarget *t, NovaTabs *self)
{
  set_slot (self, -1);
  leave_cb (self);
}

static gboolean
carried_dropped_cb (GtkDropTarget *t, const GValue *value, double x, double y, NovaTabs *self)
{
  graphene_point_t p;
  int slot = slot_at (self, GTK_EVENT_CONTROLLER (t), x, y, &p);
  g_autoptr (GObject) from = carried.view ? g_object_ref (G_OBJECT (carried.view)) : NULL;
  g_autoptr (GObject) page = carried.page ? g_object_ref (carried.page) : NULL;

  if (!from || !page)
    return FALSE;
  if (slot < 0)
    return TRUE;                /* carry_end() makes a window for it */
  carried.placed = TRUE;
  g_clear_weak_pointer (&carried.page);
  self->slot = -1;
  self->hole.to = 0;
  spring_jump (&self->hole);
  if ((GtkWidget *) from == self->view)
    adw.reorder (self->view, page, slot);
  else
    adw.transfer ((GtkWidget *) from, page, self->view, slot);
  arrange (self);
  spring_jump (&self->sel);     /* the gap has become the tab */
  self->pointer_in = in_panel (self, p.x, p.y, 0);
  close_later (self);
  return TRUE;
}

/* Tabs are caught by the whole window, its header bar and sidebar included. */
static void
catch_carried (NovaTabs *self)
{
  GtkWidget *window = self->view ? GTK_WIDGET (gtk_widget_get_root (self->view)) : NULL;

  if (window == self->window)
    return;
  if (self->window)
    gtk_widget_remove_controller (self->window, self->catcher);
  self->catcher = NULL;
  g_set_weak_pointer (&self->window, window);
  if (!window)
    return;
  self->catcher = GTK_EVENT_CONTROLLER (gtk_drop_target_new (carried_type, GDK_ACTION_MOVE));
  gtk_event_controller_set_propagation_phase (self->catcher, GTK_PHASE_CAPTURE);
  g_signal_connect (self->catcher, "accept", G_CALLBACK (carried_accept_cb), self);
  g_signal_connect (self->catcher, "enter", G_CALLBACK (carried_over_cb), self);
  g_signal_connect (self->catcher, "motion", G_CALLBACK (carried_over_cb), self);
  g_signal_connect (self->catcher, "leave", G_CALLBACK (carried_away_cb), self);
  g_signal_connect (self->catcher, "drop", G_CALLBACK (carried_dropped_cb), self);
  gtk_widget_add_controller (window, self->catcher);
}

/* Dragging a tab up or down moves it there. Pulled to the side, or past the ends of the list, it
   comes out. A pinned tab stays in. */
static void
drag_update_cb (GtkGestureDrag *g, double dx, double dy, Row *row)
{
  NovaTabs *self = row->tabs;
  int pinned = adw.n_pinned (self->view), first, last, at;
  double x, y, w = gtk_widget_get_width (GTK_WIDGET (self)), h = gtk_widget_get_height (GTK_WIDGET (self));
  gboolean is_pinned = FALSE;
  graphene_point_t p;

  if (carried.drag)
    return;
  if (!self->dragged)
    {
      if (!gtk_drag_check_threshold (row->box, 0, 0, (int) dx, (int) dy))
        return;
      self->dragged = row;
      self->dragged_from = adw.position (self->view, row->page);
      gtk_gesture_set_state (GTK_GESTURE (g), GTK_EVENT_SEQUENCE_CLAIMED);
    }
  g_object_get (row->page, "pinned", &is_pinned, NULL);
  gtk_gesture_drag_get_start_point (g, &x, &y);
  if (!is_pinned && makes_windows (self->view) &&
      gtk_widget_compute_point (row->box, GTK_WIDGET (self), &GRAPHENE_POINT_INIT (x + dx, y + dy), &p) &&
      ((-dx > PULL && -dx > fabs (row->placed + dy - self->dragged_from * STEP)) ||
       p.x < w - panel_width (self) - 14 || p.x > w + 14 || fabs (p.y - h / 2) > panel_height (self) / 2 + 2 * PULL))
    {
      carry (row, GTK_GESTURE (g), x, y);
      return;
    }
  first = is_pinned ? 0 : pinned;
  last = is_pinned ? pinned - 1 : count (self) - 1;
  /* the offset is in the row's coordinates, and the row moves along */
  row->y.x = CLAMP (row->placed + dy, first * STEP, last * STEP);
  self->sel.x = row->y.x / STEP;
  at = CLAMP ((int) round (row->y.x / STEP), first, last);
  if (at != adw.position (self->view, row->page))
    adw.reorder (self->view, row->page, at);
  settle (self);
}

static void
drag_end_cb (GtkGestureDrag *g, double dx, double dy, Row *row)
{
  NovaTabs *self = row->tabs;
  if (self->dragged != row)
    return;
  self->dragged = NULL;
  row->y.v = self->sel.v = 0;
  if (!self->pointer_in)
    close_later (self);
  start (self);
}

static GtkWidget *
flat_button (const char *icon, const char *class)
{
  GtkWidget *b = icon ? gtk_button_new_from_icon_name (icon) : gtk_button_new ();
  gtk_widget_add_css_class (b, class);
  gtk_widget_set_valign (b, GTK_ALIGN_CENTER);
  return b;
}

static Row *
row_new (NovaTabs *self, AdwPage *page)
{
  Row *row = g_new0 (Row, 1);
  GtkGesture *click, *drag;
  GtkWidget *face;

  row->tabs = self;
  row->page = g_object_ref (page);
  row->box = g_object_new (GTK_TYPE_BOX, "css-name", "novatab", "accessible-role", GTK_ACCESSIBLE_ROLE_TAB, NULL);
  row->icon = gtk_image_new ();
  row->spinner = gtk_spinner_new ();
  gtk_widget_set_visible (row->spinner, FALSE);
  row->title = gtk_label_new (NULL);
  gtk_label_set_ellipsize (GTK_LABEL (row->title), PANGO_ELLIPSIZE_END);
  gtk_label_set_xalign (GTK_LABEL (row->title), 0);
  gtk_label_set_width_chars (GTK_LABEL (row->title), 1);
  gtk_widget_set_hexpand (row->title, TRUE);
  gtk_widget_add_css_class (row->title, "title");
  row->indicator = flat_button (NULL, "indicator");
  row->close = flat_button ("window-close-symbolic", "close");
  face = gtk_box_new (GTK_ORIENTATION_HORIZONTAL, 0);        /* and this is what's seen of it */
  gtk_widget_add_css_class (face, "face");
  gtk_box_append (GTK_BOX (face), row->icon);
  gtk_box_append (GTK_BOX (face), row->spinner);
  gtk_box_append (GTK_BOX (face), row->title);
  gtk_box_append (GTK_BOX (face), row->indicator);
  gtk_box_append (GTK_BOX (face), row->close);
  gtk_box_append (GTK_BOX (row->box), face);
  g_signal_connect_swapped (row->close, "clicked", G_CALLBACK (close_clicked_cb), row);
  g_signal_connect_swapped (row->indicator, "clicked", G_CALLBACK (indicator_clicked_cb), row);

  click = gtk_gesture_click_new ();
  gtk_gesture_single_set_button (GTK_GESTURE_SINGLE (click), 0);
  g_signal_connect (click, "pressed", G_CALLBACK (row_pressed_cb), row);
  g_signal_connect (click, "released", G_CALLBACK (row_released_cb), row);
  gtk_widget_add_controller (row->box, GTK_EVENT_CONTROLLER (click));

  drag = gtk_gesture_drag_new ();
  g_signal_connect (drag, "drag-update", G_CALLBACK (drag_update_cb), row);
  g_signal_connect (drag, "drag-end", G_CALLBACK (drag_end_cb), row);
  gtk_widget_add_controller (row->box, GTK_EVENT_CONTROLLER (drag));

  row->drop = gtk_drop_target_new (G_TYPE_INVALID, 0);
  g_signal_connect (row->drop, "enter", G_CALLBACK (row_drop_enter_cb), row);
  g_signal_connect (row->drop, "leave", G_CALLBACK (row_drop_leave_cb), row);
  g_signal_connect (row->drop, "drop", G_CALLBACK (row_drop_cb), row);
  gtk_widget_add_controller (row->box, GTK_EVENT_CONTROLLER (row->drop));

  g_signal_connect_swapped (page, "notify", G_CALLBACK (update_row), row);
  gtk_widget_set_parent (row->box, self->list);
  update_row (row);
  return row;
}

static void
row_free (gpointer data)
{
  Row *row = data;
  if (row->tabs->dragged == row)
    row->tabs->dragged = NULL;
  g_clear_handle_id (&row->spin_timer, g_source_remove);
  g_signal_handlers_disconnect_by_data (row->page, row);
  gtk_widget_unparent (row->box);
  g_object_unref (row->page);
  g_free (row);
}

/* --- the list ----------------------------------------------------------------------------- */

static void
nova_tab_list_measure (GtkWidget *widget, GtkOrientation o, int for_size, int *min, int *nat, int *min_b, int *nat_b)
{
  NovaTabs *self = ((NovaTabList *) widget)->tabs;

  if (o == GTK_ORIENTATION_HORIZONTAL)
    {
      *min = 0;
      *nat = PANEL_W;
    }
  else
    *min = *nat = self ? (int) list_height (self) : 0;
}

static void
nova_tab_list_allocate (GtkWidget *widget, int width, int height, int baseline)
{
  NovaTabs *self = ((NovaTabList *) widget)->tabs;

  for (int i = 0; self && i < count (self); i++)
    {
      Row *row = row_at (self, i);
      int min;
      gtk_widget_measure (row->box, GTK_ORIENTATION_HORIZONTAL, -1, &min, NULL, NULL, NULL);
      row->placed = row->y.x;
      gtk_widget_allocate (row->box, MAX (min, width), STEP, -1,
                           gsk_transform_translate (NULL, &GRAPHENE_POINT_INIT (0, row->y.x)));
    }
}

static void
nova_tab_list_snapshot (GtkWidget *widget, GtkSnapshot *snapshot)
{
  NovaTabs *self = ((NovaTabList *) widget)->tabs;
  GdkRGBA c;
  GskRoundedRect r;
  double stretch;

  if (!self || !count (self))
    return;
  /* the highlight is one drop that runs to the selected tab, and gets longer on its way */
  stretch = MIN (ROW_H * 0.5, fabs (self->sel.v) * 0.9);
  gtk_widget_get_color (self->accent, &c);
  c.alpha = 0.26;
  if (!carried.page || adw.selected (self->view) != carried.page)
    {
      gsk_rounded_rect_init_from_rect (&r, &GRAPHENE_RECT_INIT (PAD, self->sel.x * STEP - stretch / 2,
                                                                gtk_widget_get_width (widget) - 2 * PAD, ROW_H + stretch), 12);
      gtk_snapshot_push_rounded_clip (snapshot, &r);
      gtk_snapshot_append_color (snapshot, &c, &r.bounds);
      gtk_snapshot_pop (snapshot);
    }
  if (self->hole.x > 0.01)      /* where a carried tab would go */
    {
      c.alpha *= self->hole.x;
      gsk_rounded_rect_init_from_rect (&r, &GRAPHENE_RECT_INIT (PAD, self->gap.x * STEP,
                                                                gtk_widget_get_width (widget) - 2 * PAD, ROW_H), 12);
      gtk_snapshot_push_rounded_clip (snapshot, &r);
      gtk_snapshot_append_color (snapshot, &c, &r.bounds);
      gtk_snapshot_pop (snapshot);
    }

  for (int i = 0; i < count (self); i++)
    if (row_at (self, i) != self->dragged && row_at (self, i)->page != carried.page)
      gtk_widget_snapshot_child (widget, row_at (self, i)->box, snapshot);
  if (self->dragged)
    gtk_widget_snapshot_child (widget, self->dragged->box, snapshot);
}

static void
nova_tab_list_class_init (NovaTabListClass *klass)
{
  GtkWidgetClass *w = GTK_WIDGET_CLASS (klass);
  w->measure = nova_tab_list_measure;
  w->size_allocate = nova_tab_list_allocate;
  w->snapshot = nova_tab_list_snapshot;
  gtk_widget_class_set_css_name (w, "novatablist");
  gtk_widget_class_set_accessible_role (w, GTK_ACCESSIBLE_ROLE_TAB_LIST);
}

static void nova_tab_list_init (NovaTabList *self) {}

/* --- drawing the panel -------------------------------------------------------------------- */

/* The panel's outline at this moment, or NULL while it's away. */
static GskPath *
outline_now (NovaTabs *self)
{
  double w = gtk_widget_get_width (GTK_WIDGET (self)), h = gtk_widget_get_height (GTK_WIDGET (self));
  double from = rail_height (self) + 12, tall = from + (self->height.x - from) * self->tall.x;

  return self->wide.x > 0.002 ? outline (w, h / 2, panel_width (self) * self->wide.x, MAX (8, tall)) : NULL;
}

/* Without a graphics card the blur would be done by the processor: then the panel is plain. */
static gboolean
has_glass (NovaTabs *self)
{
  GtkNative *native = gtk_widget_get_native (GTK_WIDGET (self));
  GskRenderer *renderer = native ? gtk_native_get_renderer (native) : NULL;

  return self->behind && renderer && !g_str_equal (G_OBJECT_TYPE_NAME (renderer), "GskCairoRenderer");
}

static gboolean
nova_tabs_contains (GtkWidget *widget, double x, double y)
{
  NovaTabs *self = (NovaTabs *) widget;
  return self->open && in_panel (self, x, y, 0);
}

static void
nova_tabs_measure (GtkWidget *widget, GtkOrientation o, int for_size, int *min, int *nat, int *min_b, int *nat_b)
{
  int m, n;
  /* asked for because GTK wants a child measured before it's placed; it takes what it gets */
  gtk_widget_measure (((NovaTabs *) widget)->scroller, o, -1, &m, &n, NULL, NULL);
  *min = *nat = 0;
}

static void
nova_tabs_allocate (GtkWidget *widget, int width, int height, int baseline)
{
  NovaTabs *self = (NovaTabs *) widget;
  double w = panel_width (self), h = panel_height (self);
  int min_w, min_h;

  self->height.to = h;
  if (self->wide.x <= 0)
    spring_jump (&self->height);
  else if (self->height.x != h)
    start (self);
  if (gtk_widget_get_child_visible (self->scroller))
    {
      gtk_widget_measure (self->scroller, GTK_ORIENTATION_HORIZONTAL, -1, &min_w, NULL, NULL, NULL);
      gtk_widget_measure (self->scroller, GTK_ORIENTATION_VERTICAL, -1, &min_h, NULL, NULL, NULL);
      gtk_widget_allocate (self->scroller, MAX (min_w, w), MAX (min_h, h + GAP - 2 * PAD), -1,
                           gsk_transform_translate (NULL, &GRAPHENE_POINT_INIT (width - w, round ((height - h) / 2) + PAD)));
    }
  if (self->menu)
    gtk_popover_present (GTK_POPOVER (self->menu));
}

static void
draw_dash (GtkSnapshot *snapshot, double right, double y, double len, const GdkRGBA *c)
{
  GskRoundedRect r;
  gsk_rounded_rect_init_from_rect (&r, &GRAPHENE_RECT_INIT (right - len, y - 1.5, len, 3), 1.5);
  gtk_snapshot_push_rounded_clip (snapshot, &r);
  gtk_snapshot_append_color (snapshot, c, &r.bounds);
  gtk_snapshot_pop (snapshot);
}

static void
draw_rail (NovaTabs *self, GtkSnapshot *snapshot, double w, double h)
{
  double seen = self->rail.x * CLAMP (1 - self->wide.x * 2, 0, 1), pitch = dash_step (self), glow = self->glow.x;
  double top = h / 2 - (count (self) - 1) * pitch / 2;
  GdkRGBA fg, accent, c;

  if (seen <= 0.01 || count (self) < 2)
    return;
  gtk_widget_get_color (GTK_WIDGET (self), &fg);
  gtk_widget_get_color (self->accent, &accent);
  for (int i = 0; i < count (self); i++)
    {
      gboolean calls = gtk_widget_has_css_class (row_at (self, i)->box, "attention");
      double near = CLAMP (1 - fabs (self->sel.x - i), 0, 1);     /* it makes room for the bright one */
      c = calls ? accent : fg;
      c.alpha *= seen * (calls ? 0.95 : 0.26 + 0.24 * glow) * (1 - near);
      draw_dash (snapshot, w - 5, top + i * pitch, 9 + 3 * glow, &c);
    }
  c = fg;
  c.alpha *= seen * (0.7 + 0.25 * glow);
  draw_dash (snapshot, w - 5, top + self->sel.x * pitch, 15 + 5 * glow, &c);
}

/* The list, fading out at an end where there is more of it. */
static void
draw_list (NovaTabs *self, GtkSnapshot *snapshot)
{
  GtkAdjustment *a = gtk_scrolled_window_get_vadjustment (GTK_SCROLLED_WINDOW (self->scroller));
  double above = gtk_adjustment_get_value (a) - gtk_adjustment_get_lower (a);
  double below = gtk_adjustment_get_upper (a) - gtk_adjustment_get_page_size (a) - gtk_adjustment_get_value (a);
  gboolean fades = above > 0.5 || below > 0.5;
  graphene_rect_t r;

  if (fades && gtk_widget_compute_bounds (self->scroller, GTK_WIDGET (self), &r) && r.size.height > 2 * ROW_H)
    {
      float edge = 26 / r.size.height;
      GskColorStop stops[] = {
        { 0, { 0, 0, 0, 1 - CLAMP (above / 26, 0, 1) } }, { edge, { 0, 0, 0, 1 } },
        { 1 - edge, { 0, 0, 0, 1 } }, { 1, { 0, 0, 0, 1 - CLAMP (below / 26, 0, 1) } },
      };
      gtk_snapshot_push_mask (snapshot, GSK_MASK_MODE_ALPHA);
      gtk_snapshot_append_linear_gradient (snapshot, &r, &r.origin, &GRAPHENE_POINT_INIT (r.origin.x, r.origin.y + r.size.height),
                                           stops, G_N_ELEMENTS (stops));
      gtk_snapshot_pop (snapshot);
      gtk_widget_snapshot_child (GTK_WIDGET (self), self->scroller, snapshot);
      gtk_snapshot_pop (snapshot);
    }
  else
    gtk_widget_snapshot_child (GTK_WIDGET (self), self->scroller, snapshot);
}

static void
nova_tabs_snapshot (GtkWidget *widget, GtkSnapshot *snapshot)
{
  NovaTabs *self = (NovaTabs *) widget;
  double w = gtk_widget_get_width (widget), h = gtk_widget_get_height (widget);
  g_autoptr (GskPath) path = outline_now (self);

  draw_rail (self, snapshot, w, h);
  if (path)
    {
      graphene_rect_t bounds;
      GdkRGBA tint;

      gtk_widget_get_color (self->tint, &tint);
      if (!gsk_path_get_bounds (path, &bounds))
        return;
      gtk_snapshot_push_fill (snapshot, path, GSK_FILL_RULE_WINDING);
      if (has_glass (self))
        {
          gtk_snapshot_push_blur (snapshot, BLUR);
          gdk_paintable_snapshot (self->behind, snapshot, w, h);
          /* and mirrored beyond the window's side, or the blur would fade out towards it */
          gtk_snapshot_translate (snapshot, &GRAPHENE_POINT_INIT (2 * w, 0));
          gtk_snapshot_scale (snapshot, -1, 1);
          gdk_paintable_snapshot (self->behind, snapshot, w, h);
          gtk_snapshot_pop (snapshot);
        }
      else
        tint.alpha = MAX (tint.alpha, 0.96);
      gtk_snapshot_append_color (snapshot, &tint, &bounds);
      if (self->fade.x > 0.01)
        {
          gtk_snapshot_push_opacity (snapshot, CLAMP (self->fade.x, 0, 1));
          gtk_snapshot_save (snapshot);
          gtk_snapshot_translate (snapshot, &GRAPHENE_POINT_INIT ((1 - self->wide.x) * 36, 0));
          draw_list (self, snapshot);
          gtk_snapshot_restore (snapshot);
          gtk_snapshot_pop (snapshot);
        }
      gtk_snapshot_pop (snapshot);
    }
}

static void
nova_tabs_unmap (GtkWidget *widget)
{
  NovaTabs *self = (NovaTabs *) widget;

  /* gone with its window or behind another view: come back closed */
  g_clear_handle_id (&self->peek_soon, g_source_remove);
  g_clear_handle_id (&self->expect_timer, g_source_remove);
  self->pointer_in = FALSE;
  if (self->expecting)
    {
      self->expecting = FALSE;
      self->slot = -1;
      self->hole.to = 0;
    }
  GTK_WIDGET_CLASS (nova_tabs_parent_class)->unmap (widget);
  set_open (self, FALSE);
}

static void
nova_tabs_dispose (GObject *object)
{
  NovaTabs *self = (NovaTabs *) object;

  g_clear_handle_id (&self->open_timer, g_source_remove);
  g_clear_handle_id (&self->close_timer, g_source_remove);
  g_clear_handle_id (&self->peek_timer, g_source_remove);
  g_clear_handle_id (&self->peek_soon, g_source_remove);
  g_clear_handle_id (&self->switch_timer, g_source_remove);
  g_clear_handle_id (&self->expect_timer, g_source_remove);
  if (self->tick)
    gtk_widget_remove_tick_callback (GTK_WIDGET (self), self->tick);
  self->tick = 0;
  drop_glass (self);
  g_clear_pointer (&self->rows, g_ptr_array_unref);
  if (self->list)
    ((NovaTabList *) self->list)->tabs = NULL;
  self->list = NULL;
  g_clear_pointer (&self->menu, gtk_widget_unparent);
  g_clear_pointer (&self->scroller, gtk_widget_unparent);
  g_clear_pointer (&self->tint, gtk_widget_unparent);
  g_clear_pointer (&self->accent, gtk_widget_unparent);
  G_OBJECT_CLASS (nova_tabs_parent_class)->dispose (object);
}

static void
nova_tabs_class_init (NovaTabsClass *klass)
{
  GtkWidgetClass *w = GTK_WIDGET_CLASS (klass);
  G_OBJECT_CLASS (klass)->dispose = nova_tabs_dispose;
  w->measure = nova_tabs_measure;
  w->size_allocate = nova_tabs_allocate;
  w->snapshot = nova_tabs_snapshot;
  w->contains = nova_tabs_contains;
  w->unmap = nova_tabs_unmap;
  gtk_widget_class_set_css_name (w, "novatabs");
}

/* A child that is never drawn: its text colour is a colour from the stylesheet. */
static GtkWidget *
swatch (NovaTabs *self, const char *class)
{
  GtkWidget *w = gtk_label_new (NULL);
  gtk_widget_add_css_class (w, class);
  gtk_widget_set_child_visible (w, FALSE);
  gtk_widget_set_parent (w, GTK_WIDGET (self));
  return w;
}

static void
nova_tabs_init (NovaTabs *self)
{
  self->slot = -1;
  self->rows = g_ptr_array_new_with_free_func (row_free);
  self->tint = swatch (self, "tint");
  self->accent = swatch (self, "accent");
  self->list = g_object_new (nova_tab_list_get_type (), NULL);
  ((NovaTabList *) self->list)->tabs = self;
  self->scroller = gtk_scrolled_window_new ();
  gtk_scrolled_window_set_policy (GTK_SCROLLED_WINDOW (self->scroller), GTK_POLICY_NEVER, GTK_POLICY_EXTERNAL);
  gtk_scrolled_window_set_child (GTK_SCROLLED_WINDOW (self->scroller), self->list);
  gtk_widget_set_child_visible (self->scroller, FALSE);
  gtk_widget_set_can_target (self->scroller, FALSE);
  gtk_widget_set_parent (self->scroller, GTK_WIDGET (self));
  gtk_widget_set_can_focus (self->scroller, FALSE);         /* the keyboard stays in the page */
}

/* --- whole windows ------------------------------------------------------------------------- */

/* Only the desktop can see a window being dragged over another one, and knows which are on this
   workspace. So it says when windows are to become one, through two actions of the window that
   gets the tabs: nova-expect opens its list with a gap in it, or gives up on that again, and
   nova-take takes the tabs of the windows with these ids. */

static NovaTabs *
panel_of (GtkWidget *window)
{
  GWeakRef *ref = g_object_get_qdata (G_OBJECT (window), view_quark);
  g_autoptr (GtkWidget) view = ref ? g_weak_ref_get (ref) : NULL;

  if (!view || GTK_WIDGET (gtk_widget_get_root (view)) != window || !makes_windows (view))
    return NULL;
  find_hidden_bars (window);
  return g_object_get_qdata (G_OBJECT (view), panel_quark);
}

/* A question about one of its tabs is open: it would be gone with the window. */
static gboolean
asks_something (GtkWidget *window)
{
  g_autoptr (GList) all = gtk_window_list_toplevels ();

  if (adw.dialog && g_type_is_a (G_OBJECT_TYPE (window), g_type_from_name ("AdwApplicationWindow")) && adw.dialog (window))
    return TRUE;
  for (GList *l = all; l; l = l->next)
    if (gtk_window_get_transient_for (l->data) == GTK_WINDOW (window) && gtk_window_get_modal (l->data) &&
        gtk_widget_get_visible (l->data))
      return TRUE;
  return FALSE;
}

static void
move_page (GtkWidget *from, int nth, GtkWidget *to, int before)
{
  AdwPage *page = adw.nth_page (from, nth);
  gboolean pinned = FALSE;

  g_object_get (page, "pinned", &pinned, NULL);
  adw.transfer (from, page, to, (pinned ? adw.n_pinned (to) : adw.n_pages (to)) - before);
}

/* All tabs, in their order; pinned ones join the pinned ones. The tab in front goes last, so its
   window doesn't switch through the others on the way. */
static void
move_all (GtkWidget *from, GtkWidget *to)
{
  int n = adw.n_pages (from), pinned = adw.n_pinned (from);
  int front = n ? adw.position (from, adw.selected (from)) : 0;

  for (int i = 0; i < n - 1 && adw.n_pages (from) > 1; i++)
    move_page (from, i < front ? 0 : 1, to, 0);
  if (adw.n_pages (from) > 0)
    move_page (from, 0, to, (front < pinned ? pinned : n) - 1 - front);
}

/* Each tab was selected as it came, so go back to the right one. Never straight, always from
   another: when a window of Files closes, the tab it showed last is switched off, wherever it is
   by then, and takes the actions of its new window with it. Only being switched to turns it on. */
static void
select_again (GtkWidget *view, AdwPage *page)
{
  if (!page || !has_page (view, page))
    return;
  if (adw.selected (view) == page && adw.n_pages (view) > 1)
    adw.select (view, adw.nth_page (view, adw.nth_page (view, 0) == page ? 1 : 0));
  adw.select (view, page);
}

static void
expect_over (NovaTabs *self)
{
  g_clear_handle_id (&self->expect_timer, g_source_remove);
  if (!self->expecting)
    return;
  self->expecting = FALSE;
  set_slot (self, -1);
  leave_cb (self);
}

static gboolean
expect_over_cb (gpointer data)
{
  ((NovaTabs *) data)->expect_timer = 0;
  expect_over (data);
  return G_SOURCE_REMOVE;
}

static void
expect_cb (GSimpleAction *action, GVariant *on, gpointer window)
{
  NovaTabs *self = panel_of (window);

  if (!self || carried.drag)
    return;
  if (!g_variant_get_boolean (on))
    {
      expect_over (self);
      return;
    }
  g_clear_handle_id (&self->expect_timer, g_source_remove);
  self->expecting = TRUE;
  set_slot (self, count (self));
  set_open (self, TRUE);
}

static void
take_cb (GSimpleAction *action, GVariant *what, gpointer window)
{
  NovaTabs *self = panel_of (window);
  GtkApplication *app = gtk_window_get_application (window);
  g_autoptr (GVariantIter) ids = NULL;
  g_autoptr (GObject) front = NULL;     /* the tab to end up with */
  gboolean follow;
  int had;
  guint id;

  if (!self || !app)
    return;
  had = count (self);
  g_set_object (&front, adw.selected (self->view));
  g_clear_handle_id (&self->expect_timer, g_source_remove);
  self->expecting = FALSE;
  self->slot = -1;
  self->hole.to = 0;
  spring_jump (&self->hole);

  g_variant_get (what, "(aub)", &ids, &follow);
  while (g_variant_iter_next (ids, "u", &id))
    {
      GtkWidget *other = GTK_WIDGET (gtk_application_get_window_by_id (app, id));
      NovaTabs *from = other && other != window && G_OBJECT_TYPE (other) == G_OBJECT_TYPE (window) ? panel_of (other) : NULL;
      g_autoptr (GtkWidget) view = from && !asks_something (other) ? g_object_ref (from->view) : NULL;

      if (!view || !adw.n_pages (view))
        continue;
      if (follow)
        g_set_object (&front, adw.selected (view));
      self->taking = TRUE;
      move_all (view, self->view);
      self->taking = FALSE;
      if (!adw.n_pages (view))
        gtk_window_close (GTK_WINDOW (other));  /* no app does this itself */
    }
  if (count (self) != had)
    select_again (self->view, front);

  arrange (self);
  g_clear_handle_id (&self->peek_soon, g_source_remove);
  if (count (self) == had)
    {
      leave_cb (self);
      return;
    }
  if (!self->open)
    {
      peek_cb (self);
      if (self->peeking)
        {
          g_clear_handle_id (&self->peek_timer, g_source_remove);
          self->peek_timer = g_timeout_add (ARRIVE_MS, peek_end_cb, self);
        }
    }
  else
    {
      g_clear_handle_id (&self->close_timer, g_source_remove);
      self->close_timer = g_timeout_add (ARRIVE_MS, close_cb, self);
    }
  for (int i = 0; i < count (self); i++)
    {
      Row *row = row_at (self, i);
      if (row->fresh)
        row->y.x = MIN (row->y.to, had * STEP);         /* down from where the gap was */
      row->fresh = FALSE;
    }
  start (self);
}

static void
view_ref_free (gpointer data)
{
  g_weak_ref_clear (data);
  g_free (data);
}

/* Only in apps that move tabs between their windows themselves. */
static void
offer_joining (GtkWidget *view)
{
  static const GActionEntry actions[] = {
    { "nova-expect", expect_cb, "b", NULL, NULL, { 0 } },
    { "nova-take", take_cb, "(aub)", NULL, NULL, { 0 } },
  };
  GtkRoot *window = gtk_widget_get_root (view);
  GWeakRef *ref;

  if (!GTK_IS_APPLICATION_WINDOW (window) || !makes_windows (view))
    return;
  ref = g_object_get_qdata (G_OBJECT (window), view_quark);
  if (ref)
    {
      g_autoptr (GtkWidget) first = g_weak_ref_get (ref);
      if (!first)
        g_weak_ref_set (ref, view);
      return;
    }
  ref = g_new0 (GWeakRef, 1);
  g_weak_ref_init (ref, view);
  g_object_set_qdata_full (G_OBJECT (window), view_quark, ref, view_ref_free);
  g_action_map_add_action_entries (G_ACTION_MAP (window), actions, G_N_ELEMENTS (actions), window);
}

/* --- following the app's tabs --------------------------------------------------------------- */

static void
attached_cb (GtkWidget *view, AdwPage *page, int position, NovaTabs *self)
{
  Row *row = row_new (self, page);

  g_ptr_array_insert (self->rows, position, row);
  row->y.to = position * STEP;
  row->fresh = self->taking;
  spring_jump (&row->y);
  gtk_widget_insert_before (GTK_WIDGET (self), view, NULL);      /* above the new page */
  arrange (self);
  peek_later (self);
}

static void
detached_cb (GtkWidget *view, AdwPage *page, int position, NovaTabs *self)
{
  if (carried.page == page)
    g_clear_weak_pointer (&carried.page);       /* closed while it was being carried */
  for (int i = 0; i < count (self); i++)
    if (row_at (self, i)->page == page)
      {
        g_ptr_array_remove_index (self->rows, i);
        break;
      }
  g_clear_handle_id (&self->peek_soon, g_source_remove);         /* closing a tab needs no announcement */
  arrange (self);
}

static void
reordered_cb (GtkWidget *view, AdwPage *page, int position, NovaTabs *self)
{
  for (int i = 0; i < count (self); i++)
    if (row_at (self, i)->page == page)
      {
        Row *row = g_ptr_array_steal_index (self->rows, i);
        g_ptr_array_insert (self->rows, position, row);
        break;
      }
  arrange (self);
}

static void
selected_cb (NovaTabs *self)
{
  arrange (self);
  peek_later (self);
}

static void
detach (NovaTabs *self)
{
  GtkWidget *view = self->view;
  g_autoptr (GListModel) all = gtk_widget_observe_controllers (view);

  g_object_ref (self);
  g_signal_handlers_disconnect_by_data (view, self);
  for (guint i = g_list_model_get_n_items (all); i > 0; i--)
    {
      g_autoptr (GtkEventController) c = g_list_model_get_item (all, i - 1);
      if (g_object_get_qdata (G_OBJECT (c), panel_quark) == self)
        gtk_widget_remove_controller (view, c);
    }
  g_object_set_qdata (G_OBJECT (view), panel_quark, NULL);
  if (self->window)
    gtk_widget_remove_controller (self->window, self->catcher);
  g_clear_weak_pointer (&self->window);
  if (self->bar)
    {
      g_object_set_qdata (G_OBJECT (self->bar), panel_quark, NULL);
      g_clear_weak_pointer (&self->bar);
    }
  if (self->shut)
    {
      gtk_widget_set_visible (self->shut, TRUE);
      gtk_widget_set_can_focus (self->shut, TRUE);
    }
  g_clear_weak_pointer (&self->shut);
  g_ptr_array_set_size (self->rows, 0);
  gtk_widget_unparent (GTK_WIDGET (self));
  self->view = NULL;
  g_object_unref (self);
}

static void
listen (NovaTabs *self, GtkEventController *c)
{
  gtk_event_controller_set_propagation_phase (c, GTK_PHASE_CAPTURE);
  g_object_set_qdata (G_OBJECT (c), panel_quark, self);
  gtk_widget_add_controller (self->view, c);
}

/* AdwTabView places and draws its pages and nothing else, so the panel is added to both. */
static void (*view_allocate) (GtkWidget *, int, int, int);
static void (*view_snapshot) (GtkWidget *, GtkSnapshot *);

static void
view_allocate_cb (GtkWidget *view, int width, int height, int baseline)
{
  GtkWidget *panel = g_object_get_qdata (G_OBJECT (view), panel_quark);
  int min;

  view_allocate (view, width, height, baseline);
  if (!panel)
    return;
  gtk_widget_measure (panel, GTK_ORIENTATION_HORIZONTAL, -1, &min, NULL, NULL, NULL);
  gtk_widget_allocate (panel, width, height, -1, NULL);
}

static void
view_snapshot_cb (GtkWidget *view, GtkSnapshot *snapshot)
{
  NovaTabs *panel = g_object_get_qdata (G_OBJECT (view), panel_quark);
  g_autoptr (GskPath) path = panel && has_glass (panel) ? outline_now (panel) : NULL;
  graphene_rect_t bounds;

  if (path && gsk_path_get_bounds (path, &bounds))
    {
      /* the page stops where the glass begins: in a see-through window its text would show sharp
         underneath the blurred copy */
      gtk_snapshot_push_mask (snapshot, GSK_MASK_MODE_INVERTED_ALPHA);
      gtk_snapshot_append_fill (snapshot, path, GSK_FILL_RULE_WINDING, &(GdkRGBA) { 0, 0, 0, 1 });
      gtk_snapshot_pop (snapshot);
      view_snapshot (view, snapshot);
      gtk_snapshot_pop (snapshot);
    }
  else
    view_snapshot (view, snapshot);
  if (panel)
    gtk_widget_snapshot_child (view, GTK_WIDGET (panel), snapshot);
}

static void
first_time (GtkWidget *view)
{
  GtkWidgetClass *klass = GTK_WIDGET_GET_CLASS (view);
  GtkCssProvider *css;

  if (view_allocate)
    return;
  view_allocate = klass->size_allocate;
  view_snapshot = klass->snapshot;
  klass->size_allocate = view_allocate_cb;
  klass->snapshot = view_snapshot_cb;
  css = gtk_css_provider_new ();
  gtk_css_provider_load_from_string (css, CSS);
  gtk_style_context_add_provider_for_display (gtk_widget_get_display (view), GTK_STYLE_PROVIDER (css),
                                              GTK_STYLE_PROVIDER_PRIORITY_THEME + 1);
  g_object_unref (css);
}

static void
attach (GtkWidget *bar, GtkWidget *view)
{
  NovaTabs *self;
  GtkEventController *c;
  gint64 *mapped = g_object_get_qdata (G_OBJECT (view), mapped_quark);

  if (g_object_get_qdata (G_OBJECT (view), panel_quark) || gtk_widget_in_destruction (view))
    return;
  first_time (view);

  self = g_object_new (nova_tabs_get_type (), NULL);
  self->view = view;
  g_set_weak_pointer (&self->bar, bar);
  g_set_weak_pointer (&self->shut, gtk_widget_get_first_child (bar));
  self->quiet_until = (mapped ? *mapped : g_get_monotonic_time ()) + QUIET_US;
  g_object_set_qdata (G_OBJECT (view), panel_quark, self);
  gtk_widget_set_parent (GTK_WIDGET (self), view);

  for (int i = 0; i < adw.n_pages (view); i++)
    g_ptr_array_add (self->rows, row_new (self, adw.nth_page (view, i)));
  g_signal_connect (view, "page-attached", G_CALLBACK (attached_cb), self);
  g_signal_connect (view, "page-detached", G_CALLBACK (detached_cb), self);
  g_signal_connect (view, "page-reordered", G_CALLBACK (reordered_cb), self);
  g_signal_connect_swapped (view, "notify::selected-page", G_CALLBACK (selected_cb), self);
  g_signal_connect_swapped (view, "destroy", G_CALLBACK (detach), self);
  g_signal_connect_swapped (view, "notify::root", G_CALLBACK (catch_carried), self);
  catch_carried (self);

  c = gtk_event_controller_motion_new ();
  g_signal_connect (c, "enter", G_CALLBACK (motion_cb), self);
  g_signal_connect (c, "motion", G_CALLBACK (motion_cb), self);
  g_signal_connect_swapped (c, "leave", G_CALLBACK (leave_cb), self);
  listen (self, c);
  c = gtk_drop_controller_motion_new ();
  g_signal_connect (c, "enter", G_CALLBACK (drag_enter_cb), self);
  g_signal_connect (c, "motion", G_CALLBACK (drag_over_cb), self);
  g_signal_connect_swapped (c, "leave", G_CALLBACK (drag_leave_cb), self);
  listen (self, c);
  c = GTK_EVENT_CONTROLLER (gtk_gesture_click_new ());
  gtk_gesture_single_set_button (GTK_GESTURE_SINGLE (c), 0);
  g_signal_connect (c, "pressed", G_CALLBACK (pressed_cb), self);
  listen (self, c);

  /* the bar stays, so whatever the app does with it still works; only its inside is gone */
  if (self->shut)
    {
      gtk_widget_set_visible (self->shut, FALSE);
      gtk_widget_set_can_focus (self->shut, FALSE);     /* it takes the focus even when it can't be seen */
    }
  arrange (self);
  spring_jump (&self->sel);
  if (mapped && g_get_monotonic_time () > self->quiet_until)
    peek_later (self);
}

static void
bar_view_cb (GtkWidget *bar)
{
  GtkWidget *view = adw.bar_get_view (bar);
  NovaTabs *old = g_object_get_qdata (G_OBJECT (bar), panel_quark);

  if (old && old->view && old->view != view)
    detach (old);
  if (view && gtk_widget_get_mapped (bar))
    attach (bar, view);
  g_object_set_qdata (G_OBJECT (bar), panel_quark, view ? g_object_get_qdata (G_OBJECT (view), panel_quark) : NULL);
}

/* Runs after any widget has appeared, so the common case has to be over quickly. */
static gboolean
mapped_cb (GSignalInvocationHint *hint, guint n, const GValue *params, gpointer data)
{
  GtkWidget *widget = g_value_get_object (params);
  GType type = G_OBJECT_TYPE (widget);

  if (!adw.ready && !adw_find ())
    return !adw.failed;
  if (type == adw.view && !g_object_get_qdata (G_OBJECT (widget), mapped_quark))
    {
      gint64 *now = g_new (gint64, 1);
      *now = g_get_monotonic_time ();
      g_object_set_qdata_full (G_OBJECT (widget), mapped_quark, now, g_free);
      offer_joining (widget);
    }
  else if (type == adw.bar)
    {
      if (!g_signal_handler_find (widget, G_SIGNAL_MATCH_FUNC, 0, 0, NULL, bar_view_cb, NULL))
        g_signal_connect (widget, "notify::view", G_CALLBACK (bar_view_cb), NULL);
      bar_view_cb (widget);
    }
  return TRUE;
}

/* --- what GIO calls --------------------------------------------------------------------------- */

G_MODULE_EXPORT void g_io_module_load (GIOModule *module);
G_MODULE_EXPORT void g_io_module_unload (GIOModule *module);

void
g_io_module_load (GIOModule *module)
{
  g_type_module_use (G_TYPE_MODULE (module));       /* never unloaded */
  if (g_strcmp0 (g_getenv ("NOVA_TABS"), "0") == 0 || gtk_check_version (4, 16, 0))
    return;
  panel_quark = g_quark_from_static_string ("nova-tabs");
  mapped_quark = g_quark_from_static_string ("nova-tabs-mapped");
  view_quark = g_quark_from_static_string ("nova-tabs-view");
  carried_type = g_pointer_type_register_static ("NovaCarriedTab");
  g_type_class_ref (GTK_TYPE_WIDGET);
  g_signal_add_emission_hook (g_signal_lookup ("map", GTK_TYPE_WIDGET), 0, mapped_cb, NULL, NULL);
}

void
g_io_module_unload (GIOModule *module)
{
}
