import queue
import threading
import tkinter as tk
from datetime import datetime
from tkinter import font as tkfont, messagebox, ttk

from modules import (
    events,
    notes_manager,
    registry,
    reminder_manager,
    voice_input,
)
from modules.assistant import handle
from modules.commands import register_all
from modules.datetime_parse import describe_date, describe_time, parse_when

BG = "#0f1115"
SURFACE = "#171a21"
SURFACE_2 = "#1e222b"
CONVO_BG = "#12151b"
BORDER = "#2a2f3a"
TEXT = "#e8ebf2"
MUTED = "#8b93a7"
ACCENT = "#5b8cff"
ACCENT_DARK = "#3f6fe0"
DANGER = "#ff6b6b"
SUCCESS = "#45d483"
WARNING = "#f5b942"
PURPLE = "#a78bfa"
USER_BUBBLE = "#24344f"
USER_BORDER = "#34507a"

FONT = "DejaVu Sans"


def _pick_font(root) -> str:
    available = set(tkfont.families(root))
    for name in (
        "Segoe UI",
        "Inter",
        "SF Pro Display",
        "Cantarell",
        "Ubuntu",
        "DejaVu Sans",
        "Helvetica",
    ):
        if name in available:
            return name
    return "TkDefaultFont"


def _clip(text: str, limit: int) -> str:
    text = " ".join(str(text).split())
    if len(text) <= limit:
        return text
    return text[: limit - 1].rstrip() + "…"


def round_rect(canvas, x1, y1, x2, y2, r, **kwargs):
    points = [
        x1 + r, y1,
        x2 - r, y1,
        x2, y1,
        x2, y1 + r,
        x2, y2 - r,
        x2, y2,
        x2 - r, y2,
        x1 + r, y2,
        x1, y2,
        x1, y2 - r,
        x1, y1 + r,
        x1, y1,
    ]
    return canvas.create_polygon(points, smooth=True, **kwargs)


class FlatButton(tk.Label):
    def __init__(
        self,
        parent,
        text,
        command,
        bg=SURFACE_2,
        fg=TEXT,
        hover=BORDER,
        font=None,
        padx=12,
        pady=6,
        **kwargs,
    ):
        super().__init__(
            parent,
            text=text,
            bg=bg,
            fg=fg,
            padx=padx,
            pady=pady,
            cursor="hand2",
            font=font or (FONT, 10, "bold"),
            **kwargs,
        )
        self._bg = bg
        self._hover = hover
        self._command = command
        self.bind("<Button-1>", self._on_click)
        self.bind("<Enter>", lambda _e: self.configure(bg=self._hover))
        self.bind("<Leave>", lambda _e: self.configure(bg=self._bg))

    def _on_click(self, _event):
        if self._command:
            self._command()


class StatusPill(tk.Canvas):
    STATES = {
        "idle": ("Idle", MUTED, "#1b1e26"),
        "listening": ("Listening", SUCCESS, "#14251d"),
        "thinking": ("Thinking", WARNING, "#2a2417"),
        "speaking": ("Speaking", PURPLE, "#221d33"),
    }

    def __init__(self, parent):
        super().__init__(parent, width=148, height=36, bg=BG, highlightthickness=0)
        self._state = None
        self.set_state("idle")

    def set_state(self, state):
        state = state if state in self.STATES else "idle"
        if state == self._state:
            return
        self._state = state
        label, color, fill = self.STATES[state]
        self.delete("all")
        round_rect(self, 1, 4, 145, 32, 14, fill=fill, outline=BORDER, width=1)
        self.create_oval(16, 14, 26, 24, fill=color, outline=color)
        self.create_text(36, 18, text=label, anchor="w", fill=TEXT, font=(FONT, 10, "bold"))


class MicButton(tk.Canvas):
    SIZE = 116

    def __init__(self, parent, command):
        super().__init__(
            parent,
            width=self.SIZE,
            height=self.SIZE,
            bg=SURFACE,
            highlightthickness=0,
            cursor="hand2",
        )
        self.command = command
        self._state = "idle"
        self._hover = False
        self.bind("<Button-1>", lambda _e: self.command())
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self._draw()

    def _on_enter(self, _event):
        self._hover = True
        self._draw()

    def _on_leave(self, _event):
        self._hover = False
        self._draw()

    def set_state(self, state):
        if state == self._state:
            return
        self._state = state
        self._draw()

    def _draw(self):
        self.delete("all")
        s = self.SIZE
        pad = 6

        if self._state == "listening":
            fill, ring, icon = "#2a1620", DANGER, DANGER
        elif self._state == "speaking":
            fill, ring, icon = "#201b30", PURPLE, PURPLE
        else:
            fill = "#22314f" if self._hover else "#1b2436"
            ring, icon = ACCENT, TEXT

        self.create_oval(pad, pad, s - pad, s - pad, fill=fill, outline=ring, width=2)

        cx = s / 2
        x1, x2 = cx - 9, cx + 9
        y1 = s * 0.26
        y2 = y1 + 30
        round_rect(self, x1, y1, x2, y2, 9, fill=icon, outline=icon)
        self.create_arc(
            cx - 21,
            y1 + 12,
            cx + 21,
            y1 + 50,
            start=190,
            extent=160,
            style="arc",
            outline=icon,
            width=3,
        )
        self.create_line(cx, y1 + 50, cx, y1 + 60, fill=icon, width=3)
        self.create_line(cx - 11, y1 + 60, cx + 11, y1 + 60, fill=icon, width=3)


class ScrollableFrame(tk.Frame):
    def __init__(self, parent, bg=CONVO_BG):
        super().__init__(parent, bg=bg)
        self.canvas = tk.Canvas(self, bg=bg, highlightthickness=0, bd=0)
        self.scrollbar = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.inner = tk.Frame(self.canvas, bg=bg)

        self._window = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.canvas.configure(yscrollcommand=self.scrollbar.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        self.scrollbar.pack(side="right", fill="y")

        self.inner.bind("<Configure>", self._on_inner_configure)
        self.canvas.bind("<Configure>", self._on_canvas_configure)
        self.canvas.bind("<Enter>", self._bind_wheel)
        self.canvas.bind("<Leave>", self._unbind_wheel)

    def _on_inner_configure(self, _event=None):
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))

    def _on_canvas_configure(self, event):
        self.canvas.itemconfigure(self._window, width=event.width)

    def _bind_wheel(self, _event=None):
        self.canvas.bind_all("<MouseWheel>", self._on_wheel)
        self.canvas.bind_all("<Button-4>", self._on_wheel)
        self.canvas.bind_all("<Button-5>", self._on_wheel)

    def _unbind_wheel(self, _event=None):
        self.canvas.unbind_all("<MouseWheel>")
        self.canvas.unbind_all("<Button-4>")
        self.canvas.unbind_all("<Button-5>")

    def _on_wheel(self, event):
        if getattr(event, "num", None) == 4:
            delta = -1
        elif getattr(event, "num", None) == 5:
            delta = 1
        else:
            delta = -1 if event.delta > 0 else 1
        self.canvas.yview_scroll(delta, "units")

    def scroll_to_bottom(self):
        self.canvas.update_idletasks()
        self.canvas.yview_moveto(1.0)


class AssistantUI:
    def __init__(self, root):
        self.root = root
        self.root.title("Voice Assistant")
        self.root.configure(bg=BG)
        self.root.geometry("1160x760")
        self.root.minsize(980, 660)

        self._event_queue = queue.Queue()
        self._busy = threading.Lock()
        self._shutdown = threading.Event()
        self.auto_listen = threading.Event()
        self._auto_thread = None

        global FONT
        FONT = _pick_font(self.root)
        self._setup_style()
        self._build()

        events.subscribe(self._on_event)
        self._refresh_notes()
        self._refresh_reminders()
        self._add_message(
            "Welcome back. Press the mic or Space to talk, or type a command below.",
            "system",
        )

        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self.root.bind("<space>", self._on_space)
        self.root.bind("<Escape>", lambda _e: self._stop_auto())
        self.root.after(40, self._poll_events)

        threading.Thread(target=self._reminder_loop, daemon=True).start()

    # ---------------------------------------------------------------- styling
    def _setup_style(self):
        style = ttk.Style(self.root)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure(
            "Vertical.TScrollbar",
            background=SURFACE_2,
            troughcolor=SURFACE,
            bordercolor=SURFACE,
            arrowcolor=MUTED,
            relief="flat",
        )
        style.map(
            "Vertical.TScrollbar",
            background=[("active", BORDER)],
            arrowcolor=[("active", TEXT)],
        )

    # ----------------------------------------------------------------- layout
    def _build(self):
        header = tk.Frame(self.root, bg=BG)
        header.pack(fill="x", padx=20, pady=(16, 10))

        title_wrap = tk.Frame(header, bg=BG)
        title_wrap.pack(side="left")
        tk.Label(
            title_wrap,
            text="Voice Assistant",
            bg=BG,
            fg=TEXT,
            font=(FONT, 20, "bold"),
        ).pack(anchor="w")
        tk.Label(
            title_wrap,
            text="Offline notes, reminders & quick answers",
            bg=BG,
            fg=MUTED,
            font=(FONT, 10),
        ).pack(anchor="w", pady=(2, 0))

        self.status_pill = StatusPill(header)
        self.status_pill.pack(side="right", pady=8)

        content = tk.Frame(self.root, bg=BG)
        content.pack(fill="both", expand=True, padx=20, pady=(0, 16))

        sidebar = tk.Frame(content, bg=BG, width=330)
        sidebar.pack(side="right", fill="y")
        sidebar.pack_propagate(False)

        left = tk.Frame(
            content,
            bg=SURFACE,
            highlightthickness=1,
            highlightbackground=BORDER,
        )
        left.pack(side="left", fill="both", expand=True, padx=(0, 16))

        self._build_conversation(left)
        self._build_sidebar(sidebar)

    def _build_conversation(self, parent):
        toolbar = tk.Frame(parent, bg=SURFACE)
        toolbar.pack(fill="x", padx=14, pady=(12, 6))
        tk.Label(
            toolbar,
            text="Conversation",
            bg=SURFACE,
            fg=TEXT,
            font=(FONT, 12, "bold"),
        ).pack(side="left")

        quick = tk.Frame(toolbar, bg=SURFACE)
        quick.pack(side="right")
        actions = (
            ("Read notes", "read my notes"),
            ("Time", "what time is it"),
            ("Date", "what is the date"),
            ("Help", "help"),
        )
        for label, command in actions:
            FlatButton(
                quick,
                label,
                lambda c=command: self._dispatch_text(c),
                bg=SURFACE_2,
                fg=MUTED,
                hover=BORDER,
                font=(FONT, 9, "bold"),
                padx=9,
                pady=4,
            ).pack(side="left", padx=(6, 0))

        self.log = ScrollableFrame(parent, bg=CONVO_BG)
        self.log.pack(fill="both", expand=True, padx=14, pady=(0, 10))

        input_row = tk.Frame(parent, bg=SURFACE)
        input_row.pack(fill="x", padx=14, pady=(0, 10))

        self.entry_wrap, self.entry = self._make_entry(
            input_row, "Type a command…", font_size=11
        )
        self.entry_wrap.pack(side="left", fill="x", expand=True)
        self.entry.bind("<Return>", self._send_text)

        FlatButton(
            input_row,
            "Send",
            self._send_text,
            bg=ACCENT,
            fg="#0b1020",
            hover=ACCENT_DARK,
            font=(FONT, 10, "bold"),
            padx=20,
            pady=10,
        ).pack(side="left", padx=(10, 0))

        controls = tk.Frame(parent, bg=SURFACE)
        controls.pack(fill="x", padx=14, pady=(0, 14))

        self.mic = MicButton(controls, self._on_talk)
        self.mic.pack(side="left")

        info = tk.Frame(controls, bg=SURFACE)
        info.pack(side="left", fill="both", expand=True, padx=(16, 0), pady=8)

        tk.Label(
            info,
            text="Press the mic or Space to talk.",
            bg=SURFACE,
            fg=TEXT,
            font=(FONT, 11, "bold"),
        ).pack(anchor="w")
        tk.Label(
            info,
            text='Say "read my notes", "set a reminder…", or type a command.',
            bg=SURFACE,
            fg=MUTED,
            font=(FONT, 9),
            wraplength=440,
            justify="left",
        ).pack(anchor="w", pady=(2, 10))

        toggles = tk.Frame(info, bg=SURFACE)
        toggles.pack(anchor="w")

        self.auto_toggle = FlatButton(
            toggles,
            "○  Auto-listen",
            self._toggle_auto,
            bg=SURFACE_2,
            fg=MUTED,
            font=(FONT, 9, "bold"),
        )
        self.auto_toggle.pack(side="left")

        FlatButton(
            toggles,
            "Stop",
            self._stop_auto,
            bg=SURFACE_2,
            fg=DANGER,
            font=(FONT, 9, "bold"),
        ).pack(side="left", padx=(8, 0))

    def _build_sidebar(self, parent):
        notes_card, self.notes_count, notes_body = self._make_card(parent, "Notes")
        notes_card.pack(fill="both", expand=True)

        _, self.notes_list = self._make_list(notes_body)

        note_row = tk.Frame(notes_body, bg=SURFACE)
        note_row.pack(fill="x", pady=(8, 0))
        self.note_wrap, self.note_entry = self._make_entry(
            note_row, "New note…", font_size=10
        )
        self.note_wrap.pack(side="left", fill="x", expand=True)
        self.note_entry.bind("<Return>", lambda _e: self._add_note())
        FlatButton(
            note_row,
            "Add",
            self._add_note,
            bg=ACCENT,
            fg="#0b1020",
            hover=ACCENT_DARK,
            font=(FONT, 9, "bold"),
            padx=12,
            pady=8,
        ).pack(side="left", padx=(8, 0))

        FlatButton(
            notes_body,
            "Delete selected",
            self._delete_note,
            bg=SURFACE,
            fg=DANGER,
            hover=SURFACE_2,
            font=(FONT, 9, "bold"),
            padx=0,
            pady=4,
        ).pack(anchor="w", pady=(6, 0))

        rem_card, self.reminders_count, rem_body = self._make_card(
            parent, "Reminders"
        )
        rem_card.pack(fill="both", expand=True, pady=(12, 0))

        _, self.reminders_list = self._make_list(rem_body)

        FlatButton(
            rem_body,
            "Add reminder",
            self._add_reminder_dialog,
            bg=ACCENT,
            fg="#0b1020",
            hover=ACCENT_DARK,
            font=(FONT, 9, "bold"),
            padx=12,
            pady=8,
        ).pack(anchor="w", pady=(8, 0))

        tk.Label(
            rem_body,
            text='Or say "set a reminder…".',
            bg=SURFACE,
            fg=MUTED,
            font=(FONT, 9, "italic"),
        ).pack(anchor="w", pady=(6, 0))

        FlatButton(
            rem_body,
            "Delete selected",
            self._delete_reminder,
            bg=SURFACE,
            fg=DANGER,
            hover=SURFACE_2,
            font=(FONT, 9, "bold"),
            padx=0,
            pady=4,
        ).pack(anchor="w", pady=(4, 0))

    def _make_card(self, parent, title):
        card = tk.Frame(
            parent,
            bg=SURFACE,
            highlightthickness=1,
            highlightbackground=BORDER,
        )
        head = tk.Frame(card, bg=SURFACE)
        head.pack(fill="x", padx=14, pady=(12, 6))
        tk.Label(
            head,
            text=title,
            bg=SURFACE,
            fg=TEXT,
            font=(FONT, 12, "bold"),
        ).pack(side="left")
        count = tk.Label(
            head,
            text="0",
            bg=SURFACE_2,
            fg=MUTED,
            font=(FONT, 9, "bold"),
            padx=8,
            pady=2,
        )
        count.pack(side="right")
        body = tk.Frame(card, bg=SURFACE)
        body.pack(fill="both", expand=True, padx=14, pady=(0, 12))
        return card, count, body

    def _make_list(self, parent):
        wrap = tk.Frame(parent, bg=SURFACE)
        wrap.pack(fill="both", expand=True)
        listbox = tk.Listbox(
            wrap,
            bg=SURFACE_2,
            fg=TEXT,
            selectbackground=ACCENT,
            selectforeground="#0b1020",
            bd=0,
            highlightthickness=0,
            activestyle="none",
            font=(FONT, 10),
            exportselection=False,
        )
        listbox.pack(side="left", fill="both", expand=True)
        scrollbar = ttk.Scrollbar(wrap, orient="vertical", command=listbox.yview)
        scrollbar.pack(side="right", fill="y")
        listbox.configure(yscrollcommand=scrollbar.set)
        return wrap, listbox

    def _make_entry(self, parent, placeholder, font_size=10):
        wrap = tk.Frame(
            parent,
            bg=SURFACE_2,
            highlightthickness=1,
            highlightbackground=BORDER,
        )
        entry = tk.Entry(
            wrap,
            bg=SURFACE_2,
            fg=TEXT,
            insertbackground=TEXT,
            relief="flat",
            bd=0,
            font=(FONT, font_size),
        )
        entry.pack(fill="x", padx=10, pady=8)
        entry._placeholder = placeholder
        entry._showing_placeholder = False

        entry.bind("<FocusIn>", lambda _e: self._clear_placeholder(entry))
        entry.bind("<FocusOut>", lambda _e: self._set_placeholder(entry))
        entry.bind("<Key>", lambda _e: self._clear_placeholder(entry), add="+")
        entry.bind(
            "<FocusIn>",
            lambda _e: wrap.configure(highlightbackground=ACCENT),
            add="+",
        )
        entry.bind(
            "<FocusOut>",
            lambda _e: wrap.configure(highlightbackground=BORDER),
            add="+",
        )

        self._set_placeholder(entry)
        return wrap, entry

    # ------------------------------------------------------------- placeholder
    def _set_placeholder(self, entry):
        if getattr(entry, "_showing_placeholder", False):
            return
        if not entry.get().strip():
            entry._showing_placeholder = True
            entry.configure(fg=MUTED)
            entry.insert(0, entry._placeholder)

    def _clear_placeholder(self, entry):
        if getattr(entry, "_showing_placeholder", False):
            entry.delete(0, "end")
            entry._showing_placeholder = False
            entry.configure(fg=TEXT)

    def _entry_text(self, entry):
        if getattr(entry, "_showing_placeholder", False):
            return ""
        return entry.get().strip()

    def _clear_entry(self, entry):
        entry.delete(0, "end")
        entry._showing_placeholder = False
        self._set_placeholder(entry)

    # -------------------------------------------------------------- messages
    def _add_message(self, text, who):
        if not text:
            return

        now = datetime.now().strftime("%H:%M")

        if who == "system":
            tk.Label(
                self.log.inner,
                text=text,
                bg=CONVO_BG,
                fg=MUTED,
                font=(FONT, 9, "italic"),
                wraplength=620,
                justify="center",
            ).pack(pady=(10, 8), padx=20)
            self.log.scroll_to_bottom()
            return

        is_user = who == "user"
        row = tk.Frame(self.log.inner, bg=CONVO_BG)
        row.pack(fill="x", padx=10, pady=4)

        container = tk.Frame(row, bg=CONVO_BG)
        container.pack(side="right" if is_user else "left")

        meta = f"You · {now}" if is_user else f"Assistant · {now}"
        tk.Label(
            container,
            text=meta,
            bg=CONVO_BG,
            fg=MUTED,
            font=(FONT, 8),
        ).pack(anchor="e" if is_user else "w", pady=(0, 2))

        bubble_bg = USER_BUBBLE if is_user else SURFACE_2
        bubble = tk.Frame(
            container,
            bg=bubble_bg,
            highlightthickness=1,
            highlightbackground=USER_BORDER if is_user else BORDER,
        )
        bubble.pack(anchor="e" if is_user else "w")
        tk.Label(
            bubble,
            text=text,
            bg=bubble_bg,
            fg=TEXT,
            font=(FONT, 11),
            wraplength=520,
            justify="left",
            padx=14,
            pady=10,
        ).pack()

        self.log.scroll_to_bottom()

    def _show_toast(self, text):
        toast = tk.Toplevel(self.root)
        toast.withdraw()
        toast.overrideredirect(True)
        toast.configure(bg=DANGER)

        wrap = tk.Frame(toast, bg="#1c1418")
        wrap.pack(fill="both", expand=True, padx=2, pady=2)
        tk.Label(
            wrap,
            text="REMINDER",
            bg="#1c1418",
            fg=DANGER,
            font=(FONT, 8, "bold"),
        ).pack(anchor="w", padx=14, pady=(10, 0))
        tk.Label(
            wrap,
            text=text,
            bg="#1c1418",
            fg=TEXT,
            font=(FONT, 11),
            wraplength=300,
            justify="left",
        ).pack(anchor="w", padx=14, pady=(4, 12))

        toast.update_idletasks()
        width = 340
        height = max(90, toast.winfo_reqheight())
        x = self.root.winfo_rootx() + self.root.winfo_width() - width - 28
        y = self.root.winfo_rooty() + self.root.winfo_height() - height - 28
        toast.geometry(f"{width}x{height}+{x}+{y}")
        toast.deiconify()
        try:
            toast.attributes("-topmost", True)
        except tk.TclError:
            pass
        toast.bind("<Button-1>", lambda _e: toast.destroy())
        toast.after(8000, toast.destroy)

    # --------------------------------------------------------------- data sync
    def _refresh_notes(self):
        notes = notes_manager.read_notes()
        self.notes_list.delete(0, "end")
        for note in notes:
            self.notes_list.insert("end", _clip(note, 46))
        self.notes_count.configure(text=str(len(notes)))

    def _refresh_reminders(self):
        reminders = reminder_manager.read_reminders()
        self.reminders_list.delete(0, "end")
        for reminder in reminders:
            bits = []
            date_str = reminder.get("date")
            time_str = reminder.get("time")
            if date_str:
                try:
                    bits.append(describe_date(date_str))
                except Exception:
                    bits.append(date_str)
            if time_str:
                try:
                    bits.append(describe_time(time_str))
                except Exception:
                    bits.append(time_str)
            label = reminder.get("text", "Reminder")
            if bits:
                label += "  ·  " + ", ".join(bits)
            self.reminders_list.insert("end", _clip(label, 48))
        self.reminders_count.configure(text=str(len(reminders)))

    def _add_note(self):
        text = self._entry_text(self.note_entry)
        if not text:
            return
        notes_manager.add_note(text)
        self._clear_entry(self.note_entry)
        self.notes_list.see("end")

    def _delete_note(self):
        selection = self.notes_list.curselection()
        if not selection:
            return
        if not messagebox.askyesno(
            "Delete note", "Delete the selected note?", parent=self.root
        ):
            return
        notes_manager.delete_note(selection[0])

    def _delete_reminder(self):
        selection = self.reminders_list.curselection()
        if not selection:
            return
        if not messagebox.askyesno(
            "Delete reminder", "Delete the selected reminder?", parent=self.root
        ):
            return
        reminder_manager.delete_reminder(selection[0])

    def _add_reminder_dialog(self):
        dialog = tk.Toplevel(self.root)
        dialog.title("New reminder")
        dialog.configure(bg=SURFACE)
        dialog.transient(self.root)
        dialog.resizable(False, False)
        dialog.grab_set()

        wrap = tk.Frame(dialog, bg=SURFACE)
        wrap.pack(fill="both", expand=True, padx=20, pady=18)

        tk.Label(
            wrap,
            text="New reminder",
            bg=SURFACE,
            fg=TEXT,
            font=(FONT, 14, "bold"),
        ).pack(anchor="w")

        tk.Label(
            wrap,
            text="Reminder",
            bg=SURFACE,
            fg=MUTED,
            font=(FONT, 9, "bold"),
        ).pack(anchor="w", pady=(14, 4))
        text_wrap, text_entry = self._make_entry(wrap, "Take medicine", font_size=11)
        text_wrap.pack(fill="x")

        tk.Label(
            wrap,
            text="When",
            bg=SURFACE,
            fg=MUTED,
            font=(FONT, 9, "bold"),
        ).pack(anchor="w", pady=(12, 4))
        when_wrap, when_entry = self._make_entry(
            wrap, "tomorrow at 3 PM", font_size=11
        )
        when_wrap.pack(fill="x")

        error = tk.Label(
            wrap,
            text="",
            bg=SURFACE,
            fg=DANGER,
            font=(FONT, 9),
            wraplength=360,
            justify="left",
        )
        error.pack(anchor="w", pady=(6, 0))

        buttons = tk.Frame(wrap, bg=SURFACE)
        buttons.pack(fill="x", pady=(12, 0))

        def save():
            text = self._entry_text(text_entry)
            when = self._entry_text(when_entry)
            if not text:
                error.configure(text="Please enter what to remind you about.")
                return
            if not when:
                error.configure(text="Please enter when, e.g. tomorrow at 3 PM.")
                return
            date_str, time_str = parse_when(when)
            if not time_str:
                error.configure(
                    text="I couldn't find a time. Try 3 PM, 15:00, or noon."
                )
                return
            reminder_manager.add_reminder(text, time_str, date_str)
            dialog.destroy()

        FlatButton(
            buttons,
            "Save",
            save,
            bg=ACCENT,
            fg="#0b1020",
            hover=ACCENT_DARK,
            font=(FONT, 10, "bold"),
            padx=18,
            pady=8,
        ).pack(side="right")
        FlatButton(
            buttons,
            "Cancel",
            dialog.destroy,
            bg=SURFACE_2,
            fg=TEXT,
            font=(FONT, 10, "bold"),
            padx=16,
            pady=8,
        ).pack(side="right", padx=(0, 8))

        text_entry.bind("<Return>", lambda _e: when_entry.focus_set())
        when_entry.bind("<Return>", lambda _e: save())
        dialog.bind("<Escape>", lambda _e: dialog.destroy())

        dialog.update_idletasks()
        width = 420
        height = dialog.winfo_reqheight()
        x = self.root.winfo_rootx() + (self.root.winfo_width() - width) // 2
        y = self.root.winfo_rooty() + (self.root.winfo_height() - height) // 2
        dialog.geometry(f"{width}x{height}+{x}+{y}")
        text_entry.focus_set()

    # ---------------------------------------------------------------- commands
    def _send_text(self, _event=None):
        text = self._entry_text(self.entry)
        if not text:
            return "break"
        self._clear_entry(self.entry)
        self._dispatch_text(text)
        self.entry.focus_set()
        return "break"

    def _dispatch_text(self, text):
        text = text.strip()
        if not text:
            return
        events.emit("user_text", text=text)
        threading.Thread(target=self._run_text, args=(text,), daemon=True).start()

    def _run_text(self, text):
        if not self._busy.acquire(blocking=False):
            events.emit(
                "assistant_text",
                text="One moment — I'm still finishing the previous request.",
            )
            return
        try:
            result = handle(text)
            if result == registry.EXIT:
                events.emit("exit_requested")
        finally:
            self._busy.release()
            events.emit("status", state="idle")

    def _run_listen(self) -> str:
        if not self._busy.acquire(blocking=False):
            return "busy"
        try:
            command = voice_input.listen()
            if not command:
                return "empty"
            result = handle(command)
            if result == registry.EXIT:
                events.emit("exit_requested")
                return "exit"
            return "handled"
        finally:
            self._busy.release()
            events.emit("status", state="idle")

    # ------------------------------------------------------------------ audio
    def _on_talk(self):
        if self.auto_listen.is_set():
            self._stop_auto()
            return
        if self._busy.locked():
            return
        threading.Thread(target=self._run_listen, daemon=True).start()

    def _toggle_auto(self):
        if self.auto_listen.is_set():
            self._stop_auto()
        else:
            self._start_auto()

    def _start_auto(self):
        if self._shutdown.is_set():
            return
        self.auto_listen.set()
        if not self._auto_thread or not self._auto_thread.is_alive():
            self._auto_thread = threading.Thread(target=self._auto_loop, daemon=True)
            self._auto_thread.start()
        self._update_auto_label()

    def _stop_auto(self):
        self.auto_listen.clear()
        self._update_auto_label()

    def _auto_loop(self):
        while self.auto_listen.is_set() and not self._shutdown.is_set():
            outcome = self._run_listen()
            if outcome == "exit":
                break
            wait = 1.2 if outcome in ("empty", "busy") else 0.25
            if self._shutdown.wait(wait):
                break
        self.auto_listen.clear()

    def _update_auto_label(self):
        if self.auto_listen.is_set():
            self.auto_toggle.configure(text="●  Auto-listen", fg=SUCCESS)
        else:
            self.auto_toggle.configure(text="○  Auto-listen", fg=MUTED)

    def _reminder_loop(self):
        while not self._shutdown.is_set():
            try:
                if not self._busy.locked():
                    reminder_manager.check_reminders()
            except Exception:
                pass
            self._shutdown.wait(2.0)

    # ------------------------------------------------------------------ events
    def _on_event(self, event, payload):
        self._event_queue.put((event, payload))

    def _poll_events(self):
        try:
            while True:
                event, payload = self._event_queue.get_nowait()
                self._handle_event(event, payload)
        except queue.Empty:
            pass
        if not self._shutdown.is_set():
            self.root.after(40, self._poll_events)

    def _handle_event(self, event, payload):
        if event == "status":
            state = payload.get("state", "idle")
            self.status_pill.set_state(state)
            if state == "listening":
                self.mic.set_state("listening")
            elif state == "speaking":
                self.mic.set_state("speaking")
            else:
                self.mic.set_state("idle")
        elif event == "user_text":
            self._add_message(payload.get("text", ""), "user")
        elif event == "assistant_text":
            self._add_message(payload.get("text", ""), "assistant")
        elif event == "notes_changed":
            self._refresh_notes()
        elif event == "reminders_changed":
            self._refresh_reminders()
        elif event == "reminder_fired":
            self._show_toast(payload.get("text", "Reminder"))
        elif event == "exit_requested":
            self._stop_auto()
            self.status_pill.set_state("idle")
            self.mic.set_state("idle")
            self._add_message(
                "Session ended. Press the mic to start again.", "system"
            )

    def _on_space(self, _event):
        widget = self.root.focus_get()
        if isinstance(widget, (tk.Entry, tk.Text)):
            return None
        self._on_talk()
        return "break"

    def _on_close(self):
        self._shutdown.set()
        self.auto_listen.clear()
        events.unsubscribe(self._on_event)
        self.root.destroy()


def main():
    root = tk.Tk()
    register_all()
    AssistantUI(root)
    root.mainloop()


if __name__ == "__main__":
    main()
