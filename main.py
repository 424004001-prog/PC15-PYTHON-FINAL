import re
import sqlite3
import tkinter as tk
from tkinter import ttk, messagebox
from datetime import datetime


# =============================================================================
# DATABASE LAYER (SQLite)
# =============================================================================
class EventDatabase:
    def __init__(self, db_name="eventease.db"):
        self.conn = sqlite3.connect(db_name)
        self.create_tables()
        self.seed_sample_events()

    def create_tables(self):
        cur = self.conn.cursor()
        cur.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                student_id TEXT UNIQUE NOT NULL,
                full_name TEXT NOT NULL,
                school_email TEXT UNIQUE NOT NULL,
                password TEXT NOT NULL,
                role TEXT DEFAULT 'student'
            )
        """)
        cur.execute("""
            CREATE TABLE IF NOT EXISTS events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                event_date TEXT NOT NULL,
                venue TEXT NOT NULL,
                capacity INTEGER NOT NULL
            )
        """)
        cur.execute("""
            CREATE TABLE IF NOT EXISTS registrations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                event_id INTEGER NOT NULL,
                registered_at TEXT NOT NULL,
                UNIQUE(user_id, event_id),
                FOREIGN KEY(user_id) REFERENCES users(id),
                FOREIGN KEY(event_id) REFERENCES events(id) ON DELETE CASCADE
            )
        """)
        self.conn.commit()

    def seed_sample_events(self):
        cur = self.conn.cursor()
        cur.execute("SELECT COUNT(*) FROM events")
        if cur.fetchone()[0] == 0:
            samples = [
                ("Tambay", "2026-01-12", "Student Lounge", 8),
                ("Suntukan", "2026-12-19", "Campus Gym", 4),
                ("Mobile Legends Tournament", "2026-12-20", "AVR Hall B", 12),
            ]
            cur.executemany(
                "INSERT INTO events (title, event_date, venue, capacity) VALUES (?, ?, ?, ?)",
                samples,
            )
            self.conn.commit()

    # --- User Auth & Anti-Outsider Sign-Up ---
    def register_student(self, student_id, full_name, school_email, password):
        try:
            cur = self.conn.cursor()
            cur.execute(
                "INSERT INTO users (student_id, full_name, school_email, password, role) VALUES (?, ?, ?, ?, 'student')",
                (student_id, full_name, school_email, password),
            )
            self.conn.commit()
            return True, "Account created! You can now sign in."
        except sqlite3.IntegrityError:
            return False, "Student ID or School Email is already registered."

    def authenticate(self, identifier, password):
        cur = self.conn.cursor()
        cur.execute(
            """
            SELECT id, student_id, full_name, school_email, role
            FROM users
            WHERE (student_id = ? OR school_email = ?) AND password = ?
            """,
            (identifier, identifier, password),
        )
        return cur.fetchone()

    def update_student_profile(self, user_id, full_name, school_email, new_password=None):
        try:
            cur = self.conn.cursor()
            if new_password:
                cur.execute(
                    """
                    UPDATE users
                    SET full_name = ?, school_email = ?, password = ?
                    WHERE id = ?
                    """,
                    (full_name, school_email, new_password, user_id),
                )
            else:
                cur.execute(
                    """
                    UPDATE users
                    SET full_name = ?, school_email = ?
                    WHERE id = ?
                    """,
                    (full_name, school_email, user_id),
                )
            self.conn.commit()
            return True, "Profile information updated successfully!"
        except sqlite3.IntegrityError:
            return False, "That school email is already linked to another student account."

    # --- Event CRUD (Admin) ---
    def get_all_events(self):
        cur = self.conn.cursor()
        cur.execute("""
            SELECT e.id, e.title, e.event_date, e.venue, e.capacity,
                   COUNT(r.id) AS registered_count
            FROM events e
            LEFT JOIN registrations r ON e.id = r.event_id
            GROUP BY e.id
            ORDER BY e.event_date ASC
        """)
        return cur.fetchall()

    def add_event(self, title, event_date, venue, capacity):
        cur = self.conn.cursor()
        cur.execute(
            "INSERT INTO events (title, event_date, venue, capacity) VALUES (?, ?, ?, ?)",
            (title, event_date, venue, capacity),
        )
        self.conn.commit()

    def update_event(self, event_id, title, event_date, venue, capacity):
        cur = self.conn.cursor()
        cur.execute(
            """
            UPDATE events
            SET title = ?, event_date = ?, venue = ?, capacity = ?
            WHERE id = ?
            """,
            (title, event_date, venue, capacity, event_id),
        )
        self.conn.commit()

    def delete_event(self, event_id):
        cur = self.conn.cursor()
        cur.execute("DELETE FROM registrations WHERE event_id = ?", (event_id,))
        cur.execute("DELETE FROM events WHERE id = ?", (event_id,))
        self.conn.commit()

    # --- Student Registrations ---
    def register_for_event(self, user_id, event_id):
        cur = self.conn.cursor()
        cur.execute("SELECT capacity FROM events WHERE id = ?", (event_id,))
        row = cur.fetchone()
        if not row:
            return False, "Event not found."
        capacity = row[0]

        cur.execute("SELECT COUNT(*) FROM registrations WHERE event_id = ?", (event_id,))
        taken = cur.fetchone()[0]
        if taken >= capacity:
            return False, "This event is already full."

        try:
            now = datetime.now().strftime("%Y-%m-%d %H:%M")
            cur.execute(
                "INSERT INTO registrations (user_id, event_id, registered_at) VALUES (?, ?, ?)",
                (user_id, event_id, now),
            )
            self.conn.commit()
            return True, "Successfully registered for the event!"
        except sqlite3.IntegrityError:
            return False, "You are already registered for this event."

    def get_user_registrations(self, user_id):
        cur = self.conn.cursor()
        cur.execute("""
            SELECT e.id, e.title, e.event_date, e.venue, r.registered_at
            FROM registrations r
            JOIN events e ON r.event_id = e.id
            WHERE r.user_id = ?
            ORDER BY e.event_date ASC
        """, (user_id,))
        return cur.fetchall()

    def cancel_registration(self, user_id, event_id):
        cur = self.conn.cursor()
        cur.execute(
            "DELETE FROM registrations WHERE user_id = ? AND event_id = ?",
            (user_id, event_id),
        )
        self.conn.commit()


# =============================================================================
# MAIN APPLICATION UI
# =============================================================================
class EventEaseApp:
    # School verification rules (9-digit Student ID + @ntc.edu.ph)
    ALLOWED_EMAIL_DOMAIN = "@ntc.edu.ph"
    STUDENT_ID_PATTERN = r"^\d{9}$"
    ADMIN_USER = "admin"
    ADMIN_PASS = "admin123"

    def __init__(self, root):
        self.root = root
        self.root.title("EventEase | School Event Management System")
        self.root.geometry("1240x770")
        self.root.minsize(1120, 700)
        self.root.configure(bg="#f1f5f9")

        self.db = EventDatabase()
        self.current_user = None
        self.bookmarked_ids = set()
        self.selected_admin_event_id = None
        self.sidebar_expanded = False
        self._sidebar_hide_job = None

        self.colors = {
            "sidebar_bg": "#0f172a",
            "sidebar_active": "#2563eb",
            "canvas_bg": "#f1f5f9",
            "card_bg": "#ffffff",
            "border": "#cbd5e1",
            "text_dark": "#0f172a",
            "text_muted": "#64748b",
            "accent": "#2563eb",
            "accent_hover": "#1d4ed8",
            "success": "#10b981",
            "warning": "#f59e0b",
            "danger": "#ef4444",
        }

        # Hidden Admin Access Shortcut (Ctrl + Shift + A)
        self.root.bind("<Control-Shift-A>", self.open_secret_admin_login)

        self.show_auth_screen(mode="signin")

    def clear_window(self):
        if self._sidebar_hide_job is not None:
            self.root.after_cancel(self._sidebar_hide_job)
            self._sidebar_hide_job = None
        for widget in self.root.winfo_children():
            widget.destroy()

    # =========================================================================
    # REUSABLE LIVE SEARCH BAR HELPER
    # =========================================================================
    def create_live_search_bar(self, parent, placeholder, on_search_callback, bg="white"):
        bar = tk.Frame(parent, bg=bg)
        bar.pack(fill="x", pady=(0, 12))

        box = tk.Frame(
            bar, bg="#f8fafc",
            highlightbackground=self.colors["border"], highlightthickness=1, padx=10, pady=4
        )
        box.pack(side="left", fill="x", expand=True)

        tk.Label(box, text="🔍", font=("Segoe UI", 10), bg="#f8fafc", fg=self.colors["text_muted"]).pack(side="left", padx=(0, 6))

        search_var = tk.StringVar()
        entry = tk.Entry(
            box, textvariable=search_var, font=("Segoe UI", 10),
            bg="#f8fafc", fg=self.colors["text_dark"], bd=0, highlightthickness=0
        )
        entry.pack(side="left", fill="x", expand=True, ipady=3)

        has_placeholder = {"active": True}
        entry.insert(0, placeholder)
        entry.config(fg=self.colors["text_muted"])

        def on_focus_in(e):
            if has_placeholder["active"]:
                entry.delete(0, "end")
                entry.config(fg=self.colors["text_dark"])
                has_placeholder["active"] = False

        def on_focus_out(e):
            if not entry.get().strip():
                has_placeholder["active"] = True
                entry.insert(0, placeholder)
                entry.config(fg=self.colors["text_muted"])

        entry.bind("<FocusIn>", on_focus_in)
        entry.bind("<FocusOut>", on_focus_out)

        def handle_change(*args):
            if has_placeholder["active"]:
                on_search_callback("")
            else:
                on_search_callback(search_var.get().strip().lower())

        search_var.trace_add("write", handle_change)

        def clear_search():
            has_placeholder["active"] = False
            search_var.set("")
            entry.focus()

        clear_btn = tk.Button(
            box, text="✕", font=("Segoe UI", 9, "bold"),
            bg="#f8fafc", fg=self.colors["text_muted"], activebackground="#e2e8f0",
            bd=0, cursor="hand2", command=clear_search
        )
        clear_btn.pack(side="right", padx=(4, 0))

        return search_var

    # =========================================================================
    # 1. STUDENT SIGN-IN & ANTI-OUTSIDER SIGN-UP GATE
    # =========================================================================
    def show_auth_screen(self, mode="signin"):
        self.clear_window()
        self.current_user = None

        container = tk.Frame(self.root, bg=self.colors["canvas_bg"])
        container.pack(fill="both", expand=True)

        # Left Branding Panel
        left_panel = tk.Frame(container, bg=self.colors["sidebar_bg"], width=460)
        left_panel.pack(side="left", fill="y")
        left_panel.pack_propagate(False)

        brand_box = tk.Frame(left_panel, bg=self.colors["sidebar_bg"])
        brand_box.place(relx=0.5, rely=0.47, anchor="center")

        ee_badge = tk.Label(
            brand_box, text="EE", font=("Segoe UI", 28, "bold"),
            bg=self.colors["accent"], fg="white", width=4, pady=8
        )
        ee_badge.pack(pady=(0, 18))
        ee_badge.bind("<Double-Button-1>", self.open_secret_admin_login)

        tk.Label(
            brand_box, text="EventEase", font=("Segoe UI", 28, "bold"),
            bg=self.colors["sidebar_bg"], fg="white"
        ).pack()

        tk.Label(
            brand_box,
            text="Campus Event Scheduling &\nVerified Student Registration Hub",
            font=("Segoe UI", 11), bg=self.colors["sidebar_bg"], fg="#94a3b8", justify="center"
        ).pack(pady=(8, 28))

        rules = [
            "Restricted to enrolled students only",
            "Requires 9-digit Student ID (e.g., 424004001)",
            f"Requires official {self.ALLOWED_EMAIL_DOMAIN} email",
            "Instant digital pass & slot reservation",
        ]
        for item in rules:
            tk.Label(
                brand_box, text=item, font=("Segoe UI", 10),
                bg=self.colors["sidebar_bg"], fg="#cbd5e1", anchor="w"
            ).pack(fill="x", pady=4)

        # Right Auth Card Panel
        right_panel = tk.Frame(container, bg=self.colors["canvas_bg"])
        right_panel.pack(side="right", fill="both", expand=True)

        card = tk.Frame(
            right_panel, bg=self.colors["card_bg"],
            highlightbackground=self.colors["border"], highlightthickness=1, padx=38, pady=32
        )
        card.place(relx=0.5, rely=0.5, anchor="center", width=450)

        tab_bar = tk.Frame(card, bg="#e2e8f0", padx=3, pady=3)
        tab_bar.pack(fill="x", pady=(0, 20))

        signin_tab = tk.Button(
            tab_bar, text="Sign In", font=("Segoe UI", 10, "bold"), relief="flat", cursor="hand2",
            bg="white" if mode == "signin" else "#e2e8f0",
            fg=self.colors["text_dark"] if mode == "signin" else self.colors["text_muted"],
            command=lambda: self.show_auth_screen("signin")
        )
        signin_tab.pack(side="left", fill="x", expand=True, ipady=6)

        signup_tab = tk.Button(
            tab_bar, text="Student Sign Up", font=("Segoe UI", 10, "bold"), relief="flat", cursor="hand2",
            bg="white" if mode == "signup" else "#e2e8f0",
            fg=self.colors["text_dark"] if mode == "signup" else self.colors["text_muted"],
            command=lambda: self.show_auth_screen("signup")
        )
        signup_tab.pack(side="right", fill="x", expand=True, ipady=6)

        if mode == "signin":
            self._build_signin_form(card)
        else:
            self._build_signup_form(card)

    def _build_signin_form(self, card):
        tk.Label(card, text="Welcome Back", font=("Segoe UI", 19, "bold"), bg="white", fg=self.colors["text_dark"]).pack(anchor="w")
        tk.Label(card, text="Sign in with your 9-digit Student ID or official school email.", font=("Segoe UI", 9), bg="white", fg=self.colors["text_muted"]).pack(anchor="w", pady=(2, 18))

        tk.Label(card, text="Student ID or School Email", font=("Segoe UI", 9, "bold"), bg="white", fg=self.colors["text_dark"]).pack(anchor="w", pady=(0, 4))
        self.login_id_var = tk.StringVar()
        id_entry = tk.Entry(card, textvariable=self.login_id_var, font=("Segoe UI", 11), bg="#f8fafc", relief="solid", bd=1)
        id_entry.pack(fill="x", ipady=7, pady=(0, 14))
        id_entry.focus()

        tk.Label(card, text="Password", font=("Segoe UI", 9, "bold"), bg="white", fg=self.colors["text_dark"]).pack(anchor="w", pady=(0, 4))
        self.login_pass_var = tk.StringVar()
        pass_entry = tk.Entry(card, textvariable=self.login_pass_var, show="•", font=("Segoe UI", 11), bg="#f8fafc", relief="solid", bd=1)
        pass_entry.pack(fill="x", ipady=7, pady=(0, 8))
        pass_entry.bind("<Return>", lambda e: self.handle_signin())

        self.auth_msg_var = tk.StringVar()
        tk.Label(card, textvariable=self.auth_msg_var, font=("Segoe UI", 9, "bold"), bg="white", fg=self.colors["danger"], wraplength=370, justify="left").pack(anchor="w", pady=(0, 12))

        tk.Button(
            card, text="Sign In to Portal  →", font=("Segoe UI", 11, "bold"),
            bg=self.colors["accent"], fg="white", activebackground=self.colors["accent_hover"],
            activeforeground="white", relief="flat", cursor="hand2", command=self.handle_signin
        ).pack(fill="x", ipady=9)

    def _build_signup_form(self, card):
        tk.Label(card, text="Create Student Account", font=("Segoe UI", 18, "bold"), bg="white", fg=self.colors["text_dark"]).pack(anchor="w")
        tk.Label(card, text="Verified school credentials are required to prevent outsider access.", font=("Segoe UI", 9), bg="white", fg=self.colors["text_muted"]).pack(anchor="w", pady=(2, 14))

        fields = [
            ("Student ID (9-digit number, e.g., 424004001)", "reg_sid_var", False),
            ("Full Name", "reg_name_var", False),
            (f"Official School Email (*{self.ALLOWED_EMAIL_DOMAIN})", "reg_email_var", False),
            ("Password (Min. 6 characters)", "reg_pass_var", True),
            ("Confirm Password", "reg_confirm_var", True),
        ]

        for label_text, attr_name, is_pass in fields:
            tk.Label(card, text=label_text, font=("Segoe UI", 9, "bold"), bg="white", fg=self.colors["text_dark"]).pack(anchor="w", pady=(0, 3))
            var = tk.StringVar()
            setattr(self, attr_name, var)
            ent = tk.Entry(card, textvariable=var, show="•" if is_pass else "", font=("Segoe UI", 10), bg="#f8fafc", relief="solid", bd=1)
            ent.pack(fill="x", ipady=5, pady=(0, 9))

        self.auth_msg_var = tk.StringVar()
        tk.Label(card, textvariable=self.auth_msg_var, font=("Segoe UI", 9, "bold"), bg="white", fg=self.colors["danger"], wraplength=370, justify="left").pack(anchor="w", pady=(0, 10))

        tk.Button(
            card, text="Verify & Create Account", font=("Segoe UI", 10, "bold"),
            bg=self.colors["success"], fg="white", relief="flat", cursor="hand2",
            command=self.handle_signup
        ).pack(fill="x", ipady=9)

    def handle_signup(self):
        sid = self.reg_sid_var.get().strip()
        name = self.reg_name_var.get().strip()
        email = self.reg_email_var.get().strip().lower()
        pw = self.reg_pass_var.get().strip()
        confirm = self.reg_confirm_var.get().strip()

        if not all([sid, name, email, pw, confirm]):
            self.auth_msg_var.set("All fields are required.")
            return
        if not re.match(self.STUDENT_ID_PATTERN, sid):
            self.auth_msg_var.set("Invalid Student ID format. Must be a 9-digit number (e.g., 424004001).")
            return
        if not email.endswith(self.ALLOWED_EMAIL_DOMAIN):
            self.auth_msg_var.set(f"Outsider blocked: You must use an official {self.ALLOWED_EMAIL_DOMAIN} email.")
            return
        if len(pw) < 6:
            self.auth_msg_var.set("Password must be at least 6 characters long.")
            return
        if pw != confirm:
            self.auth_msg_var.set("Passwords do not match.")
            return

        ok, msg = self.db.register_student(sid, name, email, pw)
        if ok:
            messagebox.showinfo("Registration Verified", msg)
            self.show_auth_screen("signin")
        else:
            self.auth_msg_var.set(msg)

    def handle_signin(self):
        identifier = self.login_id_var.get().strip()
        password = self.login_pass_var.get().strip()

        if not identifier or not password:
            self.auth_msg_var.set("Please enter your credentials.")
            return

        if identifier == self.ADMIN_USER and password == self.ADMIN_PASS:
            self.current_user = {"id": 0, "student_id": "ADMIN", "name": "Administrator", "role": "admin"}
            self.open_admin_dashboard()
            return

        user = self.db.authenticate(identifier, password)
        if not user:
            self.auth_msg_var.set("Invalid credentials or unregistered account. Please sign up first.")
            return

        self.current_user = {
            "id": user[0],
            "student_id": user[1],
            "name": user[2],
            "email": user[3],
            "role": user[4],
        }
        self.build_student_shell()

    def open_secret_admin_login(self, event=None):
        popup = tk.Toplevel(self.root)
        popup.title("Restricted Console")
        popup.geometry("330x195")
        popup.configure(bg="#0f172a")
        popup.grab_set()

        tk.Label(popup, text="Admin Security Passcode", font=("Segoe UI", 12, "bold"), bg="#0f172a", fg="white").pack(pady=(22, 10))
        code_var = tk.StringVar()
        entry = tk.Entry(popup, textvariable=code_var, show="*", font=("Segoe UI", 11), justify="center")
        entry.pack(padx=32, fill="x", ipady=6)
        entry.focus()

        def verify(e=None):
            if code_var.get() == self.ADMIN_PASS:
                popup.destroy()
                self.current_user = {"id": 0, "student_id": "ADMIN", "name": "Administrator", "role": "admin"}
                self.open_admin_dashboard()
            else:
                messagebox.showerror("Access Denied", "Invalid admin passcode.", parent=popup)

        entry.bind("<Return>", verify)
        tk.Button(popup, text="Unlock Admin Portal", bg="#2563eb", fg="white", font=("Segoe UI", 9, "bold"), relief="flat", command=verify).pack(pady=16, ipadx=14, ipady=5)

    # =========================================================================
    # 2. STUDENT SHELL + HOVER-TO-POP-UP LEFT SIDEBAR + MY PROFILE
    # =========================================================================
    def build_student_shell(self):
        self.clear_window()

        shell = tk.Frame(self.root, bg=self.colors["canvas_bg"])
        shell.pack(fill="both", expand=True)

        # Slim left strip with hoverable logo trigger
        self.collapsed_strip = tk.Frame(shell, bg=self.colors["sidebar_bg"], width=56)
        self.collapsed_strip.pack(side="left", fill="y")
        self.collapsed_strip.pack_propagate(False)

        logo_trigger = tk.Label(
            self.collapsed_strip,
            text="⬡",
            font=("Segoe UI", 18, "bold"),
            bg=self.colors["sidebar_bg"],
            fg="#38bdf8",
            cursor="hand2",
            pady=18,
        )
        logo_trigger.pack(fill="x", pady=(10, 0))

        # Main Content Area
        self.main_area = tk.Frame(shell, bg=self.colors["canvas_bg"])
        self.main_area.pack(side="left", fill="both", expand=True)

        # Full Sidebar Drawer (pops out when mouse points to the logo/left strip)
        self.sidebar = tk.Frame(
            shell,
            bg=self.colors["sidebar_bg"],
            width=255,
            highlightbackground="#1e293b",
            highlightthickness=1,
        )
        self.sidebar.pack_propagate(False)

        header = tk.Frame(self.sidebar, bg=self.colors["sidebar_bg"])
        header.pack(fill="x", padx=20, pady=(24, 18))
        tk.Label(header, text="⬡ EventEase", font=("Segoe UI", 16, "bold"), bg=self.colors["sidebar_bg"], fg="white").pack(anchor="w")
        tk.Label(header, text="VERIFIED STUDENT HUB", font=("Segoe UI", 8, "bold"), bg=self.colors["sidebar_bg"], fg="#38bdf8").pack(anchor="w", pady=(2, 0))

        self.nav_buttons = {}
        nav_items = [
            ("overview", "Home Overview", self.show_home_overview),
            ("browse", "Browse & Register", self.show_browse_events),
            ("my_regs", "My Event Passes", self.show_my_registrations),
            ("saved", "Bookmarked Events", self.show_bookmarked_events),
            ("profile", "My Profile", self.show_student_profile),
        ]

        tk.Label(self.sidebar, text="NAVIGATION", font=("Segoe UI", 8, "bold"), bg=self.colors["sidebar_bg"], fg="#64748b").pack(anchor="w", padx=22, pady=(8, 6))

        for key, label, cmd in nav_items:
            btn = tk.Button(
                self.sidebar, text=label, font=("Segoe UI", 10, "bold"),
                bg=self.colors["sidebar_bg"], fg="#cbd5e1",
                activebackground=self.colors["sidebar_active"], activeforeground="white",
                bd=0, anchor="w", padx=22, pady=11, cursor="hand2",
                command=lambda k=key, c=cmd: self.switch_tab(k, c)
            )
            btn.pack(fill="x", pady=2)
            self.nav_buttons[key] = btn

        # Left Sidebar Widget: Live Campus Clock & Student Profile Card
        bottom_box = tk.Frame(self.sidebar, bg="#1e293b", padx=14, pady=14)
        bottom_box.pack(side="bottom", fill="x", padx=14, pady=16)

        self.clock_label = tk.Label(bottom_box, text="", font=("Segoe UI", 8, "bold"), bg="#1e293b", fg="#38bdf8")
        self.clock_label.pack(anchor="w")
        self.update_sidebar_clock()

        tk.Frame(bottom_box, bg="#334155", height=1).pack(fill="x", pady=8)

        self.sidebar_name_var = tk.StringVar(value=f"👤 {self.current_user['name']}")
        tk.Label(bottom_box, textvariable=self.sidebar_name_var, font=("Segoe UI", 10, "bold"), bg="#1e293b", fg="white").pack(anchor="w")
        tk.Label(bottom_box, text=f"ID: {self.current_user['student_id']}", font=("Segoe UI", 8), bg="#1e293b", fg="#94a3b8").pack(anchor="w", pady=(1, 10))

        tk.Button(
            bottom_box, text="Sign Out", font=("Segoe UI", 9, "bold"),
            bg="#334155", fg="white", activebackground="#ef4444", activeforeground="white",
            relief="flat", cursor="hand2", command=lambda: self.show_auth_screen("signin")
        ).pack(fill="x", ipady=4)

        for widget in (self.collapsed_strip, logo_trigger):
            widget.bind("<Enter>", self._on_sidebar_enter)
            widget.bind("<Leave>", self._on_sidebar_leave)

        self._bind_hover_recursive(self.sidebar)

        self.switch_tab("overview", self.show_home_overview)
        self.set_sidebar_expanded(False)

    def _bind_hover_recursive(self, widget):
        widget.bind("<Enter>", self._on_sidebar_enter, add="+")
        widget.bind("<Leave>", self._on_sidebar_leave, add="+")
        for child in widget.winfo_children():
            self._bind_hover_recursive(child)

    def _on_sidebar_enter(self, event=None):
        if self._sidebar_hide_job is not None:
            self.root.after_cancel(self._sidebar_hide_job)
            self._sidebar_hide_job = None
        self.set_sidebar_expanded(True)

    def _on_sidebar_leave(self, event=None):
        if self._sidebar_hide_job is not None:
            self.root.after_cancel(self._sidebar_hide_job)
        self._sidebar_hide_job = self.root.after(220, self._check_pointer_and_hide)

    def _check_pointer_and_hide(self):
        self._sidebar_hide_job = None
        if not hasattr(self, "sidebar") or not self.sidebar.winfo_exists():
            return

        px, py = self.root.winfo_pointerx(), self.root.winfo_pointery()

        def inside(w):
            if not w or not w.winfo_exists() or not w.winfo_ismapped():
                return False
            x1, y1 = w.winfo_rootx(), w.winfo_rooty()
            x2, y2 = x1 + w.winfo_width(), y1 + w.winfo_height()
            return x1 <= px <= x2 and y1 <= py <= y2

        if not (inside(self.sidebar) or inside(self.collapsed_strip)):
            self.set_sidebar_expanded(False)

    def set_sidebar_expanded(self, expanded: bool):
        if not hasattr(self, "sidebar") or not self.sidebar.winfo_exists():
            return
        self.sidebar_expanded = expanded
        if expanded:
            self.sidebar.place(x=0, y=0, relheight=1.0)
            self.sidebar.lift()
        else:
            self.sidebar.place_forget()

    def update_sidebar_clock(self):
        if hasattr(self, "clock_label") and self.clock_label.winfo_exists():
            now = datetime.now().strftime("%b %d, %Y • %I:%M:%S %p")
            self.clock_label.config(text=f"🕒 {now}")
            self.root.after(1000, self.update_sidebar_clock)

    def switch_tab(self, active_key, view_func):
        for key, btn in self.nav_buttons.items():
            btn.config(
                bg=self.colors["sidebar_active"] if key == active_key else self.colors["sidebar_bg"],
                fg="white" if key == active_key else "#cbd5e1",
            )
        for widget in self.main_area.winfo_children():
            widget.destroy()
        view_func()
        self.set_sidebar_expanded(False)

    # =========================================================================
    # 3. STUDENT VIEWS (WITH LIVE SEARCH & PROFILE EDITOR)
    # =========================================================================
    def show_home_overview(self):
        wrapper = tk.Frame(self.main_area, bg=self.colors["canvas_bg"], padx=28, pady=22)
        wrapper.pack(fill="both", expand=True)

        banner = tk.Frame(wrapper, bg="#1e293b", padx=24, pady=20)
        banner.pack(fill="x", pady=(0, 20))
        tk.Label(banner, text=f"Welcome, {self.current_user['name']}!", font=("Segoe UI", 20, "bold"), bg="#1e293b", fg="white").pack(anchor="w")
        tk.Label(banner, text="Explore campus events, reserve your seat, and manage your digital passes.", font=("Segoe UI", 10), bg="#1e293b", fg="#cbd5e1").pack(anchor="w", pady=(4, 0))

        grid = tk.Frame(wrapper, bg=self.colors["canvas_bg"])
        grid.pack(fill="both", expand=True)
        grid.columnconfigure(0, weight=3)
        grid.columnconfigure(1, weight=2)

        left_col = tk.Frame(grid, bg=self.colors["canvas_bg"])
        left_col.grid(row=0, column=0, sticky="nsew", padx=(0, 18))

        action_card = tk.Frame(left_col, bg="white", highlightbackground=self.colors["border"], highlightthickness=1, padx=20, pady=18)
        action_card.pack(fill="x", pady=(0, 18))
        tk.Label(action_card, text="STUDENT PORTAL", font=("Segoe UI", 8, "bold"), bg="#dbeafe", fg="#1d4ed8", padx=8, pady=2).pack(anchor="w")
        tk.Label(action_card, text="Browse & Reserve Campus Seats", font=("Segoe UI", 14, "bold"), bg="white", fg=self.colors["text_dark"]).pack(anchor="w", pady=(8, 4))
        tk.Label(action_card, text="Check open slots and register immediately for upcoming school activities.", font=("Segoe UI", 10), bg="white", fg=self.colors["text_muted"]).pack(anchor="w", pady=(0, 14))

        btn_row = tk.Frame(action_card, bg="white")
        btn_row.pack(anchor="w")
        tk.Button(
            btn_row, text="Browse Events  →", font=("Segoe UI", 10, "bold"),
            bg=self.colors["accent"], fg="white", relief="flat", padx=16, pady=8, cursor="hand2",
            command=lambda: self.switch_tab("browse", self.show_browse_events)
        ).pack(side="left", padx=(0, 10))
        tk.Button(
            btn_row, text="My Event Passes", font=("Segoe UI", 10, "bold"),
            bg="#e2e8f0", fg=self.colors["text_dark"], relief="flat", padx=16, pady=8, cursor="hand2",
            command=lambda: self.switch_tab("my_regs", self.show_my_registrations)
        ).pack(side="left")

        # Live Event Capacity Progress Bars
        cap_card = tk.Frame(left_col, bg="white", highlightbackground=self.colors["border"], highlightthickness=1, padx=20, pady=18)
        cap_card.pack(fill="both", expand=True)
        tk.Label(cap_card, text="Live Event Capacity Overview", font=("Segoe UI", 13, "bold"), bg="white", fg=self.colors["text_dark"]).pack(anchor="w", pady=(0, 12))

        events = self.db.get_all_events()
        for ev_id, title, ev_date, venue, cap, taken in events:
            row = tk.Frame(cap_card, bg="#f8fafc", padx=12, pady=9, highlightbackground="#e2e8f0", highlightthickness=1)
            row.pack(fill="x", pady=5)
            top = tk.Frame(row, bg="#f8fafc")
            top.pack(fill="x")
            tk.Label(top, text=f"{title}  ({venue})", font=("Segoe UI", 10, "bold"), bg="#f8fafc", fg=self.colors["text_dark"]).pack(side="left")
            tk.Label(top, text=f"{taken}/{cap} Slots Filled", font=("Segoe UI", 9, "bold"), bg="#f8fafc", fg=self.colors["text_muted"]).pack(side="right")

            bg_bar = tk.Frame(row, bg="#e2e8f0", height=8)
            bg_bar.pack(fill="x", pady=(6, 0))
            pct = min(1.0, max(0.03, taken / cap)) if cap > 0 else 0
            bar_color = "#ef4444" if taken >= cap else "#06b6d4"
            tk.Frame(bg_bar, bg=bar_color, height=8).place(relx=0, rely=0, relwidth=pct, relheight=1)

        # Right Column: Schedule Table + Live Search
        right_col = tk.Frame(grid, bg="white", highlightbackground=self.colors["border"], highlightthickness=1, padx=20, pady=18)
        right_col.grid(row=0, column=1, sticky="nsew")
        tk.Label(right_col, text="Upcoming Schedule", font=("Segoe UI", 13, "bold"), bg="white", fg=self.colors["text_dark"]).pack(anchor="w", pady=(0, 10))

        tree = ttk.Treeview(right_col, columns=("event", "date", "open"), show="headings", height=12)
        tree.heading("event", text="Event")
        tree.heading("date", text="Date")
        tree.heading("open", text="Open")
        tree.column("event", width=180)
        tree.column("date", width=95, anchor="center")
        tree.column("open", width=55, anchor="center")

        def filter_schedule(query=""):
            for r in tree.get_children():
                tree.delete(r)
            for ev_id, title, ev_date, venue, cap, taken in events:
                if not query or query in title.lower() or query in ev_date.lower() or query in venue.lower():
                    tree.insert("", "end", values=(title, ev_date, max(0, cap - taken)))

        self.create_live_search_bar(right_col, "Search schedule by name or date...", filter_schedule)
        tree.pack(fill="both", expand=True)
        filter_schedule()

    def show_browse_events(self):
        wrapper = tk.Frame(self.main_area, bg=self.colors["canvas_bg"], padx=28, pady=24)
        wrapper.pack(fill="both", expand=True)

        tk.Label(wrapper, text="Browse & Register for Events", font=("Segoe UI", 18, "bold"), bg=self.colors["canvas_bg"], fg=self.colors["text_dark"]).pack(anchor="w")
        tk.Label(wrapper, text="Type in the search bar to filter events live by title, venue, or date.", font=("Segoe UI", 10), bg=self.colors["canvas_bg"], fg=self.colors["text_muted"]).pack(anchor="w", pady=(2, 16))

        table_card = tk.Frame(wrapper, bg="white", highlightbackground=self.colors["border"], highlightthickness=1, padx=18, pady=18)
        table_card.pack(fill="both", expand=True)

        top_controls = tk.Frame(table_card, bg="white")
        top_controls.pack(fill="x")

        count_var = tk.StringVar()
        tk.Label(top_controls, textvariable=count_var, font=("Segoe UI", 9, "bold"), bg="white", fg=self.colors["text_muted"]).pack(side="right", padx=(12, 0), pady=(0, 12))

        cols = ("id", "title", "date", "venue", "slots")
        tree = ttk.Treeview(table_card, columns=cols, show="headings", height=12)
        tree.heading("id", text="ID")
        tree.heading("title", text="Event Title")
        tree.heading("date", text="Date")
        tree.heading("venue", text="Venue")
        tree.heading("slots", text="Available Slots")

        tree.column("id", width=50, anchor="center")
        tree.column("title", width=260)
        tree.column("date", width=120, anchor="center")
        tree.column("venue", width=180)
        tree.column("slots", width=130, anchor="center")

        current_query = {"text": ""}

        def refresh_table(query=None):
            if query is not None:
                current_query["text"] = query
            q = current_query["text"]

            for row in tree.get_children():
                tree.delete(row)

            all_events = self.db.get_all_events()
            shown = 0
            for ev_id, title, ev_date, venue, cap, taken in all_events:
                if not q or q in title.lower() or q in venue.lower() or q in ev_date.lower() or q == str(ev_id):
                    open_slots = max(0, cap - taken)
                    tree.insert("", "end", values=(ev_id, title, ev_date, venue, f"{open_slots} / {cap}"))
                    shown += 1

            count_var.set(f"Showing {shown} of {len(all_events)} events")

        search_holder = tk.Frame(top_controls, bg="white")
        search_holder.pack(side="left", fill="x", expand=True)
        self.create_live_search_bar(search_holder, "Live search events by title, venue, or date...", refresh_table)

        tree.pack(fill="both", expand=True)
        refresh_table("")

        btn_bar = tk.Frame(table_card, bg="white")
        btn_bar.pack(fill="x", pady=(14, 0))

        def register_selected():
            sel = tree.selection()
            if not sel:
                messagebox.showwarning("Select Event", "Please select an event from the list first.")
                return
            ev_id = tree.item(sel[0])["values"][0]
            ok, msg = self.db.register_for_event(self.current_user["id"], ev_id)
            if ok:
                messagebox.showinfo("Registered", msg)
                refresh_table()
            else:
                messagebox.showwarning("Notice", msg)

        def bookmark_selected():
            sel = tree.selection()
            if not sel:
                messagebox.showwarning("Select Event", "Please select an event to bookmark.")
                return
            ev_id = tree.item(sel[0])["values"][0]
            self.bookmarked_ids.add(ev_id)
            messagebox.showinfo("Bookmarked", "Event saved to your Bookmarked Events list!")

        tk.Button(btn_bar, text="Register for Selected Event", font=("Segoe UI", 10, "bold"), bg=self.colors["accent"], fg="white", relief="flat", padx=16, pady=8, cursor="hand2", command=register_selected).pack(side="left", padx=(0, 10))
        tk.Button(btn_bar, text="⭐ Bookmark Event", font=("Segoe UI", 10, "bold"), bg="#e2e8f0", fg=self.colors["text_dark"], relief="flat", padx=16, pady=8, cursor="hand2", command=bookmark_selected).pack(side="left")

    def show_my_registrations(self):
        wrapper = tk.Frame(self.main_area, bg=self.colors["canvas_bg"], padx=28, pady=24)
        wrapper.pack(fill="both", expand=True)

        tk.Label(wrapper, text="My Event Passes", font=("Segoe UI", 18, "bold"), bg=self.colors["canvas_bg"], fg=self.colors["text_dark"]).pack(anchor="w")
        tk.Label(wrapper, text="Your confirmed campus event registrations.", font=("Segoe UI", 10), bg=self.colors["canvas_bg"], fg=self.colors["text_muted"]).pack(anchor="w", pady=(2, 16))

        card = tk.Frame(wrapper, bg="white", highlightbackground=self.colors["border"], highlightthickness=1, padx=18, pady=18)
        card.pack(fill="both", expand=True)

        tree = ttk.Treeview(card, columns=("id", "title", "date", "venue", "booked"), show="headings", height=12)
        for col, head, w in [("id", "ID", 50), ("title", "Event", 250), ("date", "Date", 120), ("venue", "Venue", 180), ("booked", "Registered On", 150)]:
            tree.heading(col, text=head)
            tree.column(col, width=w, anchor="center" if col in ("id", "date") else "w")
        tree.pack(fill="both", expand=True)

        def load_passes():
            for r in tree.get_children():
                tree.delete(r)
            for row in self.db.get_user_registrations(self.current_user["id"]):
                tree.insert("", "end", values=row)

        load_passes()

        def cancel_selected():
            sel = tree.selection()
            if not sel:
                messagebox.showwarning("Select Pass", "Select a registration to cancel.")
                return
            ev_id = tree.item(sel[0])["values"][0]
            if messagebox.askyesno("Cancel Registration", "Are you sure you want to cancel your slot?"):
                self.db.cancel_registration(self.current_user["id"], ev_id)
                load_passes()

        tk.Button(card, text="Cancel Selected Registration", font=("Segoe UI", 10, "bold"), bg=self.colors["danger"], fg="white", relief="flat", padx=14, pady=7, cursor="hand2", command=cancel_selected).pack(anchor="w", pady=(14, 0))

    def show_bookmarked_events(self):
        wrapper = tk.Frame(self.main_area, bg=self.colors["canvas_bg"], padx=28, pady=24)
        wrapper.pack(fill="both", expand=True)

        tk.Label(wrapper, text="Bookmarked Events", font=("Segoe UI", 18, "bold"), bg=self.colors["canvas_bg"], fg=self.colors["text_dark"]).pack(anchor="w", pady=(0, 14))
        all_events = [e for e in self.db.get_all_events() if e[0] in self.bookmarked_ids]

        if not all_events:
            tk.Label(wrapper, text="No bookmarked events yet. Bookmark events from 'Browse & Register'.", font=("Segoe UI", 10), bg=self.colors["canvas_bg"], fg=self.colors["text_muted"]).pack(anchor="w")
            return

        for ev_id, title, ev_date, venue, cap, taken in all_events:
            item = tk.Frame(wrapper, bg="white", highlightbackground=self.colors["border"], highlightthickness=1, padx=16, pady=12)
            item.pack(fill="x", pady=6)
            tk.Label(item, text=f"⭐ {title} — {ev_date} @ {venue} ({cap - taken} open slots)", font=("Segoe UI", 10, "bold"), bg="white").pack(side="left")

    def show_student_profile(self):
        wrapper = tk.Frame(self.main_area, bg=self.colors["canvas_bg"], padx=28, pady=24)
        wrapper.pack(fill="both", expand=True)

        tk.Label(wrapper, text="My Student Profile", font=("Segoe UI", 18, "bold"), bg=self.colors["canvas_bg"], fg=self.colors["text_dark"]).pack(anchor="w")
        tk.Label(wrapper, text="Update your personal details or change your account password.", font=("Segoe UI", 10), bg=self.colors["canvas_bg"], fg=self.colors["text_muted"]).pack(anchor="w", pady=(2, 18))

        grid = tk.Frame(wrapper, bg=self.colors["canvas_bg"])
        grid.pack(fill="both", expand=True)
        grid.columnconfigure(0, weight=2)
        grid.columnconfigure(1, weight=3)

        # Left Summary Card
        id_card = tk.Frame(grid, bg="#0f172a", padx=24, pady=24)
        id_card.grid(row=0, column=0, sticky="new", padx=(0, 20))

        tk.Label(id_card, text="VERIFIED CAMPUS PASS", font=("Segoe UI", 8, "bold"), bg="#1e293b", fg="#38bdf8", padx=10, pady=3).pack(anchor="w")

        avatar = tk.Label(
            id_card, text=self.current_user["name"][:1].upper(),
            font=("Segoe UI", 26, "bold"), bg="#2563eb", fg="white", width=3, pady=6
        )
        avatar.pack(anchor="w", pady=(18, 14))

        card_name_var = tk.StringVar(value=self.current_user["name"])
        card_email_var = tk.StringVar(value=self.current_user["email"])

        tk.Label(id_card, textvariable=card_name_var, font=("Segoe UI", 16, "bold"), bg="#0f172a", fg="white", wraplength=280, justify="left").pack(anchor="w")
        tk.Label(id_card, text=f"Student ID: {self.current_user['student_id']}", font=("Segoe UI", 10, "bold"), bg="#0f172a", fg="#94a3b8").pack(anchor="w", pady=(4, 2))
        tk.Label(id_card, textvariable=card_email_var, font=("Segoe UI", 9), bg="#0f172a", fg="#cbd5e1").pack(anchor="w")

        tk.Frame(id_card, bg="#334155", height=1).pack(fill="x", pady=16)

        reg_count = len(self.db.get_user_registrations(self.current_user["id"]))
        tk.Label(id_card, text=f"🎟️  Active Event Registrations: {reg_count}", font=("Segoe UI", 9, "bold"), bg="#0f172a", fg="#e2e8f0").pack(anchor="w", pady=2)
        tk.Label(id_card, text=f"⭐  Bookmarked Events: {len(self.bookmarked_ids)}", font=("Segoe UI", 9, "bold"), bg="#0f172a", fg="#e2e8f0").pack(anchor="w", pady=2)

        # Right Edit Form Card
        form_card = tk.Frame(grid, bg="white", highlightbackground=self.colors["border"], highlightthickness=1, padx=26, pady=24)
        form_card.grid(row=0, column=1, sticky="new")

        tk.Label(form_card, text="Edit Account Information", font=("Segoe UI", 14, "bold"), bg="white", fg=self.colors["text_dark"]).pack(anchor="w", pady=(0, 14))

        tk.Label(form_card, text="Student ID (Permanent)", font=("Segoe UI", 9, "bold"), bg="white", fg=self.colors["text_muted"]).pack(anchor="w", pady=(0, 4))
        sid_entry = tk.Entry(form_card, font=("Segoe UI", 10), bg="#e2e8f0", fg="#475569", relief="solid", bd=1)
        sid_entry.insert(0, self.current_user["student_id"])
        sid_entry.config(state="readonly")
        sid_entry.pack(fill="x", ipady=6, pady=(0, 12))

        tk.Label(form_card, text="Full Name", font=("Segoe UI", 9, "bold"), bg="white", fg=self.colors["text_dark"]).pack(anchor="w", pady=(0, 4))
        prof_name_var = tk.StringVar(value=self.current_user["name"])
        tk.Entry(form_card, textvariable=prof_name_var, font=("Segoe UI", 10), bg="#f8fafc", relief="solid", bd=1).pack(fill="x", ipady=6, pady=(0, 12))

        tk.Label(form_card, text=f"Official School Email (*{self.ALLOWED_EMAIL_DOMAIN})", font=("Segoe UI", 9, "bold"), bg="white", fg=self.colors["text_dark"]).pack(anchor="w", pady=(0, 4))
        prof_email_var = tk.StringVar(value=self.current_user["email"])
        tk.Entry(form_card, textvariable=prof_email_var, font=("Segoe UI", 10), bg="#f8fafc", relief="solid", bd=1).pack(fill="x", ipady=6, pady=(0, 12))

        tk.Label(form_card, text="New Password (Leave blank to keep current password)", font=("Segoe UI", 9, "bold"), bg="white", fg=self.colors["text_dark"]).pack(anchor="w", pady=(0, 4))
        prof_pass_var = tk.StringVar()
        tk.Entry(form_card, textvariable=prof_pass_var, show="•", font=("Segoe UI", 10), bg="#f8fafc", relief="solid", bd=1).pack(fill="x", ipady=6, pady=(0, 12))

        tk.Label(form_card, text="Confirm New Password", font=("Segoe UI", 9, "bold"), bg="white", fg=self.colors["text_dark"]).pack(anchor="w", pady=(0, 4))
        prof_confirm_var = tk.StringVar()
        tk.Entry(form_card, textvariable=prof_confirm_var, show="•", font=("Segoe UI", 10), bg="#f8fafc", relief="solid", bd=1).pack(fill="x", ipady=6, pady=(0, 16))

        def save_profile_changes():
            new_name = prof_name_var.get().strip()
            new_email = prof_email_var.get().strip().lower()
            new_pw = prof_pass_var.get().strip()
            confirm_pw = prof_confirm_var.get().strip()

            if not new_name or not new_email:
                messagebox.showwarning("Missing Information", "Full Name and School Email cannot be empty.")
                return
            if not new_email.endswith(self.ALLOWED_EMAIL_DOMAIN):
                messagebox.showwarning("Invalid Email", f"Email must end with {self.ALLOWED_EMAIL_DOMAIN}.")
                return
            if new_pw:
                if len(new_pw) < 6:
                    messagebox.showwarning("Weak Password", "New password must be at least 6 characters long.")
                    return
                if new_pw != confirm_pw:
                    messagebox.showwarning("Password Mismatch", "New password and confirmation do not match.")
                    return

            ok, msg = self.db.update_student_profile(
                self.current_user["id"], new_name, new_email, new_pw if new_pw else None
            )
            if ok:
                self.current_user["name"] = new_name
                self.current_user["email"] = new_email
                self.sidebar_name_var.set(f"👤 {new_name}")
                card_name_var.set(new_name)
                card_email_var.set(new_email)
                avatar.config(text=new_name[:1].upper())
                prof_pass_var.set("")
                prof_confirm_var.set("")
                messagebox.showinfo("Profile Updated", msg)
            else:
                messagebox.showerror("Update Failed", msg)

        tk.Button(
            form_card, text="Save Profile Changes", font=("Segoe UI", 10, "bold"),
            bg=self.colors["accent"], fg="white", activebackground=self.colors["accent_hover"],
            activeforeground="white", relief="flat", padx=18, pady=9, cursor="hand2",
            command=save_profile_changes
        ).pack(anchor="w")

    # =========================================================================
    # 4. HIDDEN ADMIN CONSOLE (ADD, EDIT, REMOVE + LIVE SEARCH)
    # =========================================================================
    def open_admin_dashboard(self):
        self.clear_window()
        self.selected_admin_event_id = None

        topbar = tk.Frame(self.root, bg="#0f172a", height=64, padx=24)
        topbar.pack(fill="x")
        topbar.pack_propagate(False)

        tk.Label(topbar, text="🛡️ EventEase | Admin Event Management Console", font=("Segoe UI", 15, "bold"), bg="#0f172a", fg="white").pack(side="left", pady=16)
        tk.Button(
            topbar, text="Sign Out to Student Login", font=("Segoe UI", 9, "bold"),
            bg="#ef4444", fg="white", relief="flat", padx=14, pady=6, cursor="hand2",
            command=lambda: self.show_auth_screen("signin")
        ).pack(side="right", pady=16)

        body = tk.Frame(self.root, bg=self.colors["canvas_bg"], padx=26, pady=22)
        body.pack(fill="both", expand=True)
        body.columnconfigure(0, weight=2)
        body.columnconfigure(1, weight=3)

        # Left Card: Add / Edit Event Form
        form_card = tk.Frame(body, bg="white", highlightbackground=self.colors["border"], highlightthickness=1, padx=22, pady=20)
        form_card.grid(row=0, column=0, sticky="nsew", padx=(0, 18))

        self.admin_form_title = tk.Label(form_card, text="Add / Edit Event", font=("Segoe UI", 14, "bold"), bg="white", fg=self.colors["text_dark"])
        self.admin_form_title.pack(anchor="w", pady=(0, 14))

        self.ev_title_var = tk.StringVar()
        self.ev_date_var = tk.StringVar()
        self.ev_venue_var = tk.StringVar()
        self.ev_cap_var = tk.StringVar()

        for lbl, var in [
            ("Event Title", self.ev_title_var),
            ("Event Date (YYYY-MM-DD)", self.ev_date_var),
            ("Venue / Location", self.ev_venue_var),
            ("Maximum Seat Capacity", self.ev_cap_var),
        ]:
            tk.Label(form_card, text=lbl, font=("Segoe UI", 9, "bold"), bg="white", fg=self.colors["text_dark"]).pack(anchor="w", pady=(0, 4))
            tk.Entry(form_card, textvariable=var, font=("Segoe UI", 10), bg="#f8fafc", relief="solid", bd=1).pack(fill="x", ipady=6, pady=(0, 12))

        btn_grid = tk.Frame(form_card, bg="white")
        btn_grid.pack(fill="x", pady=(8, 0))

        # Right Card: Events Table + Live Search Bar
        list_card = tk.Frame(body, bg="white", highlightbackground=self.colors["border"], highlightthickness=1, padx=22, pady=20)
        list_card.grid(row=0, column=1, sticky="nsew")

        header_row = tk.Frame(list_card, bg="white")
        header_row.pack(fill="x", pady=(0, 10))
        tk.Label(header_row, text="All Campus Events (Click a row to Edit or Remove)", font=("Segoe UI", 13, "bold"), bg="white", fg=self.colors["text_dark"]).pack(side="left")

        admin_count_var = tk.StringVar()
        tk.Label(header_row, textvariable=admin_count_var, font=("Segoe UI", 9, "bold"), bg="white", fg=self.colors["text_muted"]).pack(side="right")

        cols = ("id", "title", "date", "venue", "cap", "reg")
        admin_tree = ttk.Treeview(list_card, columns=cols, show="headings", height=14)
        for c, h, w in [("id", "ID", 45), ("title", "Title", 190), ("date", "Date", 100), ("venue", "Venue", 140), ("cap", "Capacity", 75), ("reg", "Booked", 70)]:
            admin_tree.heading(c, text=h)
            admin_tree.column(c, width=w, anchor="center" if c in ("id", "date", "cap", "reg") else "w")

        admin_query = {"text": ""}

        def refresh_admin_table(query=None):
            if query is not None:
                admin_query["text"] = query
            q = admin_query["text"]

            for r in admin_tree.get_children():
                admin_tree.delete(r)

            all_evs = self.db.get_all_events()
            shown = 0
            for ev in all_evs:
                ev_id, title, ev_date, venue, cap, reg = ev
                if not q or q in title.lower() or q in venue.lower() or q in ev_date.lower() or q == str(ev_id):
                    admin_tree.insert("", "end", values=ev)
                    shown += 1

            admin_count_var.set(f"{shown} / {len(all_evs)} events")

        self.create_live_search_bar(list_card, "Live search events by ID, title, venue, or date...", refresh_admin_table)
        admin_tree.pack(fill="both", expand=True)

        def clear_form():
            self.selected_admin_event_id = None
            self.ev_title_var.set("")
            self.ev_date_var.set("")
            self.ev_venue_var.set("")
            self.ev_cap_var.set("")

        def on_row_select(event):
            sel = admin_tree.selection()
            if not sel:
                return
            vals = admin_tree.item(sel[0])["values"]
            self.selected_admin_event_id = vals[0]
            self.ev_title_var.set(vals[1])
            self.ev_date_var.set(vals[2])
            self.ev_venue_var.set(vals[3])
            self.ev_cap_var.set(vals[4])

        admin_tree.bind("<<TreeviewSelect>>", on_row_select)

        def validate_event_inputs():
            title = self.ev_title_var.get().strip()
            dt = self.ev_date_var.get().strip()
            venue = self.ev_venue_var.get().strip()
            cap_str = self.ev_cap_var.get().strip()
            if not all([title, dt, venue, cap_str]):
                messagebox.showwarning("Missing Fields", "Please fill in all event fields.")
                return None
            if not cap_str.isdigit() or int(cap_str) <= 0:
                messagebox.showwarning("Invalid Capacity", "Capacity must be a positive number.")
                return None
            return title, dt, venue, int(cap_str)

        def handle_add_event():
            parsed = validate_event_inputs()
            if not parsed:
                return
            self.db.add_event(*parsed)
            refresh_admin_table()
            clear_form()
            messagebox.showinfo("Added", "New event added to the system!")

        def handle_edit_event():
            if not self.selected_admin_event_id:
                messagebox.showwarning("No Selection", "Click an event in the table on the right before editing.")
                return
            parsed = validate_event_inputs()
            if not parsed:
                return
            self.db.update_event(self.selected_admin_event_id, *parsed)
            refresh_admin_table()
            clear_form()
            messagebox.showinfo("Updated", "Event details updated!")

        def handle_remove_event():
            if not self.selected_admin_event_id:
                messagebox.showwarning("No Selection", "Click an event in the table on the right to remove it.")
                return
            if messagebox.askyesno("Confirm Delete", "Delete this event and all its student registrations?"):
                self.db.delete_event(self.selected_admin_event_id)
                refresh_admin_table()
                clear_form()
                messagebox.showinfo("Removed", "Event has been removed.")

        tk.Button(btn_grid, text="+ Add Event", font=("Segoe UI", 9, "bold"), bg=self.colors["success"], fg="white", relief="flat", pady=8, cursor="hand2", command=handle_add_event).pack(fill="x", pady=(0, 8))
        tk.Button(btn_grid, text="✎ Save Changes (Edit)", font=("Segoe UI", 9, "bold"), bg=self.colors["accent"], fg="white", relief="flat", pady=8, cursor="hand2", command=handle_edit_event).pack(fill="x", pady=(0, 8))
        tk.Button(btn_grid, text="🗑 Remove Selected Event", font=("Segoe UI", 9, "bold"), bg=self.colors["danger"], fg="white", relief="flat", pady=8, cursor="hand2", command=handle_remove_event).pack(fill="x", pady=(0, 8))
        tk.Button(btn_grid, text="Clear Form", font=("Segoe UI", 9), bg="#e2e8f0", fg=self.colors["text_dark"], relief="flat", pady=6, cursor="hand2", command=clear_form).pack(fill="x")

        refresh_admin_table("")


if __name__ == "__main__":
    root = tk.Tk()
    app = EventEaseApp(root)
    root.mainloop()