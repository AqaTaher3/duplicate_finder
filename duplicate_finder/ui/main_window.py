from __future__ import annotations
import os, queue, subprocess, sys, threading, tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from duplicate_finder.core import (Cancelled, DuplicateScanner, PriorityResolver,
                                   delete_empty_folders, move_to_backup, restore_moves,
                                   verify_before_move, build_transfer_report,
                                   format_transfer_report, save_transfer_report)
from duplicate_finder.models import DuplicateGroup, ScanResult
from duplicate_finder.services import AppConfig, HashCache
from .settings_dialog import SettingsDialog

class MainWindow(tk.Tk):
    def __init__(self):
        super().__init__()
        self.cfg = AppConfig.load()
        self.title("Duplicate Finder 2.0")
        self.geometry(self.cfg.window_geometry)
        self.minsize(900, 600)
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.events: queue.Queue = queue.Queue()
        self.cancel_event = threading.Event()
        self.row_paths: dict[str, str] = {}
        self.last_moves: list[tuple[str, str]] = []
        self.result: ScanResult | None = None
        self.last_scan_roots: list[str] = []
        self.last_priority_folders: list[str] = []
        self.active_tree: ttk.Treeview | None = None
        self._build(); self.after(100, self._poll)

    def _build(self):
        outer = ttk.Frame(self, padding=10); outer.pack(fill="both", expand=True)
        header = ttk.Frame(outer)
        header.pack(fill="x", pady=(0, 8))
        ttk.Label(header, text="Duplicate Finder   2.0", font=("Segoe UI", 15, "bold")).pack(side="left")
        self.summary = tk.StringVar(value="پوشه‌ها را انتخاب کنید")
        ttk.Label(header, textvariable=self.summary).pack(side="left", padx=18)
        self.dark = tk.BooleanVar(value=self.cfg.dark)
        self.media = tk.BooleanVar(value=self.cfg.media)
        ttk.Checkbutton(header, text="تم تیره", variable=self.dark, command=self.theme).pack(side="right")
        ttk.Checkbutton(header, text="عکس و ویدئوی مشابه", variable=self.media).pack(side="right")
        top = ttk.LabelFrame(outer, text="پوشه‌های اسکن", padding=8); top.pack(fill="x")
        self.folder_list = tk.Listbox(top, height=4, selectmode="extended")
        self.folder_list.pack(side="left", fill="x", expand=True)
        for p in self.cfg.scan_folders: self.folder_list.insert("end", p)
        buttons = ttk.Frame(top); buttons.pack(side="left", padx=8)
        ttk.Button(buttons, text="افزودن", command=self.add_folder).pack(fill="x", pady=2)
        ttk.Button(buttons, text="حذف", command=self.remove_folder).pack(fill="x", pady=2)
        ttk.Button(buttons, text="پاک‌کردن", command=lambda: self.folder_list.delete(0, "end")).pack(fill="x", pady=2)

        special = ttk.LabelFrame(outer, text="پوشه‌های ویژه", padding=8); special.pack(fill="x", pady=8)
        self.keep_var = tk.StringVar(value=self.cfg.keep_folder)
        self.priority_var = tk.StringVar(value=next(iter(self.cfg.priority_folders), ""))
        self.destination_var = tk.StringVar(value=self.cfg.transfer_folder)
        self._folder_row(special, 0, "Keep (محافظت مطلق)", self.keep_var)
        self._folder_row(special, 1, "PriorityFolder (انتقال زودتر)", self.priority_var)
        self._folder_row(special, 2, "مقصد انتقال فایل‌های تکراری", self.destination_var)

        self.live = tk.BooleanVar(value=False)
        self.live_count = 0
        self.scanning = False
        ttk.Checkbutton(special, text="انتقال فوری تکراری‌های PriorityFolder هنگام اسکن",
                        variable=self.live).grid(row=3, column=1, sticky="w")
        self.special = special
        commands = ttk.Frame(outer); commands.pack(fill="x", pady=(0, 8))
        self.scan_btn = ttk.Button(commands, text="شروع اسکن", command=self.start_scan); self.scan_btn.pack(side="left")
        self.cancel_btn = ttk.Button(commands, text="توقف", state="disabled", command=self.cancel_scan); self.cancel_btn.pack(side="left", padx=5)
        ttk.Button(commands, text="انتخاب خودکار", command=self.select_auto).pack(side="left", padx=5)
        ttk.Button(commands, text="انتخاب نیازمند تأیید", command=self.select_manual).pack(side="left", padx=5)
        ttk.Button(commands, text="انتقال به پشتیبان", command=self.remove_selected).pack(side="left", padx=5)
        self.undo_btn = ttk.Button(commands, text="بازگردانی آخرین عملیات", command=self.undo, state="disabled"); self.undo_btn.pack(side="left", padx=5)
        ttk.Button(commands, text="تنظیمات", command=lambda: SettingsDialog(self, self.cfg)).pack(side="right")
        self.similar_var = tk.BooleanVar(value=self.cfg.detect_similar_names)
        ttk.Checkbutton(commands, text="نام‌های مشابه", variable=self.similar_var).pack(side="right", padx=8)

        self.progress = ttk.Progressbar(outer, maximum=100); self.progress.pack(fill="x")
        self.status = tk.StringVar(value="آماده")
        ttk.Label(outer, textvariable=self.status).pack(anchor="w", pady=4)
        self.notebook = notebook = ttk.Notebook(outer); notebook.pack(fill="both", expand=True)
        exact_tab = ttk.Frame(notebook); similar_tab = ttk.Frame(notebook); log_tab = ttk.Frame(notebook)
        notebook.add(exact_tab, text="تکراری دقیق"); notebook.add(similar_tab, text="نام مشابه"); notebook.add(log_tab, text="گزارش")
        self.exact_tree = self._tree(exact_tab); self.similar_tree = self._tree(similar_tab)
        visual_tab = ttk.Frame(notebook)
        notebook.insert(2, visual_tab, text="رسانهٔ مشابه")
        self.media_tree = self._tree(visual_tab)
        self.trees = (self.exact_tree, self.similar_tree, self.media_tree)
        self.log = tk.Text(log_tab, wrap="word", state="disabled"); self.log.pack(fill="both", expand=True)
        bottom = ttk.Frame(outer); bottom.pack(fill="x", pady=(8, 0))
        ttk.Button(bottom, text="پیش‌نمایش", command=self.preview).pack(side="left")
        ttk.Button(bottom, text="Excel", command=self.export).pack(side="left", padx=5)
        self.theme()
        ttk.Button(bottom, text="بازکردن فایل", command=self.open_selected).pack(side="left")
        ttk.Button(bottom, text="بازکردن پوشه", command=self.open_parent).pack(side="left", padx=5)
        ttk.Button(bottom, text="حذف پوشه‌های خالی", command=self.remove_empty).pack(side="right")
        ttk.Button(bottom, text="پاک‌کردن کش هش", command=self.clear_cache).pack(side="right", padx=5)

    def theme(self):
        self.cfg.dark = dark = self.dark.get()
        style = ttk.Style(self)
        style.theme_use("clam")
        bg, panel, fg = ("#101827", "#203149", "#eef6ff") if dark else ("#eef3fa", "#ffffff", "#142940")
        self.configure(bg=bg)
        style.configure(".", background=bg, foreground=fg, fieldbackground=panel)
        style.configure("Treeview", background=panel, rowheight=27)
        style.configure("Treeview.Heading", background=bg, foreground=fg)
        style.configure("TProgressbar", background="#0f988e", troughcolor=panel)
        style.configure("TEntry", foreground=fg, fieldbackground=panel, insertcolor=fg)
        for key in ("TButton", "TCheckbutton", "TNotebook.Tab", "Treeview", "Treeview.Heading"):
            state = "selected" if key in ("TNotebook.Tab", "Treeview") else "active"
            style.map(key, background=[(state, "#126a92")], foreground=[("disabled", "#8796a8"), (state, "white")])
        for widget in (self.folder_list, self.log):
            widget.configure(bg=panel, fg=fg)
        colors = ("#153f39", "#532d40", "#493e25") if dark else ("#e9f7ec", "#ffe3e3", "#fff6e0")
        for tree in self.trees:
            for tag, color in zip(("keep", "auto", "manual"), colors):
                tree.tag_configure(tag, background=color)

    def preview(self):
        paths = self.selected_paths()
        if not paths:
            return messagebox.showinfo("پیش‌نمایش", "یک فایل انتخاب کنید.")
        path = Path(paths[0])
        try:
            from duplicate_finder.core.media import thumbnail, IMAGES, VIDEOS
            win = tk.Toplevel(self)
            win.title(path.name)
            ttk.Label(win, text=f"{path}  •  {self.fmt_size(path.stat().st_size)}",
                      wraplength=680, padding=12).pack()
            if path.suffix.lower() in IMAGES | VIDEOS:
                win.photo = tk.PhotoImage(data=thumbnail(str(path)))
                ttk.Label(win, image=win.photo).pack()
            elif path.suffix.lower() in {".txt", ".md", ".csv", ".log", ".py", ".json"}:
                with path.open(encoding="utf-8", errors="replace") as stream:
                    ttk.Label(win, text=stream.read(1600), wraplength=640).pack()
        except Exception as exc:
            messagebox.showerror("پیش‌نمایش", str(exc))

    def export(self):
        if not self.result:
            return messagebox.showinfo("Excel", "ابتدا اسکن کنید.")
        path = filedialog.asksaveasfilename(defaultextension=".xlsx", filetypes=[("Excel", "*.xlsx")])
        if path:
            try:
                from duplicate_finder.services.report import export_excel
                export_excel(self.result, path)
                self.status.set(f"گزارش ذخیره شد — {path}")
            except Exception as exc:
                messagebox.showerror("Excel", str(exc))

    def _folder_row(self, parent, row, label, variable):
        ttk.Label(parent, text=label, width=29).grid(row=row, column=0, sticky="w", pady=3)
        ttk.Entry(parent, textvariable=variable).grid(row=row, column=1, sticky="ew", pady=3)
        ttk.Button(parent, text="انتخاب", command=lambda v=variable: self.pick_special(v)).grid(row=row, column=2, padx=4)
        ttk.Button(parent, text="×", width=3, command=lambda v=variable: v.set("")).grid(row=row, column=3)
        parent.columnconfigure(1, weight=1)

    def _tree(self, parent):
        cols = ("status", "name", "size", "priority", "path")
        tree = ttk.Treeview(parent, columns=cols, show="tree headings", selectmode="extended")
        tree.heading("#0", text="گروه"); widths = (145, 220, 100, 80, 600)
        labels = ("وضعیت", "نام", "حجم", "اولویت", "مسیر")
        for col, label, width in zip(cols, labels, widths): tree.heading(col, text=label); tree.column(col, width=width, anchor="w")
        scroll = ttk.Scrollbar(parent, command=tree.yview)
        scroll.pack(side="right", fill="y")
        tree.configure(yscrollcommand=scroll.set)
        tree.column("#0", width=70); tree.pack(fill="both", expand=True)
        tree.bind("<Double-1>", lambda _e: self.preview())
        tree.bind("<Button-1>", lambda _e, t=tree: self._mark_active(t), add="+")
        tree.bind("<FocusIn>", lambda _e, t=tree: self._mark_active(t), add="+")
        return tree

    def add_folder(self):
        p = filedialog.askdirectory(parent=self)
        if p and p not in self.folder_list.get(0, "end"): self.folder_list.insert("end", p)
    def remove_folder(self):
        for i in reversed(self.folder_list.curselection()): self.folder_list.delete(i)
    def priority_folders(self) -> list[str]:
        value = self.priority_var.get().strip()
        return [value] if value else []

    def destination(self, roots):
        value = self.destination_var.get().strip()
        if value:
            path = Path(value).expanduser()
            if not path.is_absolute():
                raise ValueError("مسیر کامل پوشهٔ مقصد را وارد کنید.")
        else:
            path = Path(roots[0]) / self.cfg.backup_folder_name
        path = path.resolve()
        if any(Path(root).resolve().is_relative_to(path) for root in roots):
            raise ValueError("مقصد نمی‌تواند خود پوشهٔ اسکن یا والد آن باشد.")
        if path.exists() and not path.is_dir():
            raise ValueError("مسیر مقصد به یک فایل اشاره می‌کند.")
        return path

    def pick_special(self, variable):
        p = filedialog.askdirectory(parent=self)
        if p: variable.set(p)

    def start_scan(self):
        roots = list(self.folder_list.get(0, "end"))
        if not roots:
            return messagebox.showwarning(
                "پوشه",
                "حداقل یک پوشه برای اسکن انتخاب کن.",
            )

        try:
            destination = self.destination(roots)
        except (ValueError, OSError, RuntimeError) as exc:
            return messagebox.showwarning("مقصد انتقال", str(exc))
        live = self.live.get()
        if live:
            priority = self.priority_var.get().strip()
            folder = Path(priority).resolve()
            if (not priority or not folder.is_dir() or folder.is_relative_to(destination)
                    or not any(folder.is_relative_to(Path(r).resolve()) for r in roots)):
                return messagebox.showwarning("PriorityFolder", "پوشهٔ اولویت را در مسیر اسکن و بیرون مقصد انتخاب کنید.")
            keep = self.keep_var.get().strip()
            if keep and (not Path(keep).is_dir() or folder.is_relative_to(Path(keep).resolve())):
                return messagebox.showwarning("Keep", "مسیر Keep نامعتبر است یا پوشهٔ اولویت را شامل می‌شود.")
            if not messagebox.askyesno("انتقال فوری",
                    f"نسخه‌های تکراری دقیق از این پوشه و زیرپوشه‌هایش هنگام اسکن منتقل شوند؟\n{folder}\n"
                    f"مقصد: {destination}\nاگر همهٔ نسخه‌ها در پوشهٔ اولویت باشند یکی می‌ماند.\n"
                    "توقف، انتقال‌های انجام‌شده را برنمی‌گرداند. بازگردانی در همین نشست در دسترس است.",
                    default="no"):
                return
        self.scanning = True
        self.live_count = 0
        self.undo_btn.config(state="disabled")
        for widget in self.special.winfo_children():
            widget.state(["disabled"])
        self.last_scan_roots = roots.copy()
        self.last_priority_folders = self.priority_folders()
        self.cancel_event.clear()
        self.scan_btn.config(state="disabled")
        self.cancel_btn.config(state="normal")
        self.progress["value"] = 0; self._clear(); self.status.set("شروع اسکن...")
        self.cfg.media = self.media.get()
        args = (roots, self.keep_var.get().strip(), self.last_priority_folders, self.similar_var.get(), self.cfg.media, destination, live)
        threading.Thread(target=self._scan_worker, args=args, daemon=True).start()

    def _scan_worker(self, roots, keep, priority, names, media, destination, live=False):
        try:
            scanner = DuplicateScanner(roots, keep_folder=keep, priority_folders=priority,
                excluded_folders=[*self.cfg.excluded_folders, str(destination)], excluded_extensions=self.cfg.excluded_extensions,
                min_size=self.cfg.min_size_bytes, workers=self.cfg.workers, algorithm=self.cfg.hash_algorithm,
                include_hidden=self.cfg.include_hidden, backup_name=self.cfg.backup_folder_name,
                progress=lambda p,m: self.events.put(("progress",p,m)), cancel_event=self.cancel_event)
            result = scanner.scan(names, self.cfg.similar_name_threshold, media,
                                  live_destination=destination if live else None,
                                  on_move=lambda pair: self.events.put(("moved", pair)),
                                  on_log=lambda text: self.events.put(("log", text)))
            self.events.put(("done", result))
        except Cancelled: self.events.put(("cancelled",))
        except Exception as exc: self.events.put(("error", str(exc)))

    def cancel_scan(self): self.cancel_event.set(); self.status.set("در حال توقف امن...")
    def _poll(self):
        try:
            while True:
                event = self.events.get_nowait()
                if event[0] == "progress": self.progress["value"] = event[1]; self.status.set(event[2])
                elif event[0] == "moved":
                    if not self.live_count:
                        self.last_moves = []
                    self.last_moves.append(event[1])
                    self.live_count += 1
                    self.summary.set(f"منتقل شد: {self.live_count:,}")
                elif event[0] == "log":
                    self._log(event[1])
                elif event[0] == "done": self._show(event[1]); self._idle()
                elif event[0] == "cancelled": self.status.set("اسکن متوقف شد"); self._idle()
                elif event[0] == "error": messagebox.showerror("خطا", event[1]); self._idle()
        except queue.Empty: pass
        self.after(100, self._poll)
    def _idle(self):
        self.scanning = False
        for widget in self.special.winfo_children():
            widget.state(["!disabled"])
        self.scan_btn.config(state="normal")
        self.cancel_btn.config(state="disabled")
        self.undo_btn.config(state="normal" if self.last_moves else "disabled")
        if self.live_count:
            self.summary.set(f"منتقل شد: {self.live_count:,}  •  بازگردانی در همین نشست")

    def _clear(self):
        self.result = None
        self.summary.set("")
        self.row_paths.clear(); self.active_tree = None
        for tree in self.trees:
            for item in tree.get_children(): tree.delete(item)
        self.log.config(state="normal"); self.log.delete("1.0", "end"); self.log.config(state="disabled")

    def _show(self, result: ScanResult):
        self.result = result; self._fill(self.exact_tree, result.duplicate_groups); self._fill(self.similar_tree, result.similar_groups)
        self._fill(self.media_tree, result.media_groups)
        self.summary.set(f"{result.scanned_files:,} فایل  •  {len(result.media_groups):,} گروه رسانه  •  {result.elapsed_seconds:.1f} ثانیه")
        auto = sum(len(g.auto_removals) for g in result.duplicate_groups)
        manual = sum(len(g.manual_removals) for g in result.duplicate_groups)
        reclaim = sum(sum(x.size for x in g.suggested_removals) for g in result.duplicate_groups)
        self.status.set(f"{len(result.duplicate_groups):,} گروه دقیق | {len(result.similar_groups):,} مشابه | "
                        f"خودکار: {auto:,} | نیازمند تأیید: {manual:,} | قابل آزادسازی: {self.fmt_size(reclaim)}")
        self._log(f"فایل‌ها: {result.scanned_files:,}\nکاندیدها: {result.candidate_files:,}\nکش: {result.cache_hits:,}\nزمان: {result.elapsed_seconds:.2f} ثانیه\nخطاها: {len(result.errors):,}")
        if result.errors: self._log("\n".join(result.errors[:500]))

    def _fill(self, tree, groups: list[DuplicateGroup]):
        count = len(self.last_priority_folders)
        for index, group in enumerate(groups, 1):
            parent = tree.insert("", "end", text=f"#{index}", values=("", f"{len(group.files)} فایل", self.fmt_size(group.files[0].size), "", ""))
            keeper = group.keeper.path
            auto = {f.path for f in group.auto_removals}
            manual = {f.path for f in group.manual_removals}
            for info in group.files:
                label = PriorityResolver.rank_label(info.priority, count)
                if not group.exact:
                    status, tag = "فقط بررسی", "manual"
                elif info.protected:
                    status, tag = "Keep — محافظت‌شده", "keep"
                elif info.path in auto:
                    status, tag = "انتقال خودکار", "auto"
                elif info.path in manual:
                    status, tag = ("نیازمند تأیید" if group.exact else "بررسی"), "manual"
                elif info.path == keeper:
                    status, tag = "نگه‌دار", "keep"
                else:
                    status, tag = "—", "keep"
                iid = tree.insert(parent, "end", iid=f"file-{len(self.row_paths)}", values=(status, Path(info.path).name, self.fmt_size(info.size), label, info.path), tags=(tag,))
                self.row_paths[iid] = info.path
            tree.item(parent, open=True)
    def _active_tree(self):
        index = self.notebook.index("current")
        return self.trees[index] if index < len(self.trees) else None

    def _mark_active(self, tree):
        """یک درخت فعال می\u200cشود و انتخاب درخت دیگر پاک می\u200cشود تا انتخاب کهنه نماند."""
        if self.active_tree is tree:
            return
        self.active_tree = tree
        for other in self.trees:
            if other is not tree:
                other.selection_remove(*other.selection())

    def selected_paths(self):
        tree = self._active_tree()
        if tree is None: return []
        return [self.row_paths[i] for i in tree.selection() if i in self.row_paths]
    def _select_paths(self, paths: set[str]):
        self.notebook.select(0)
        self._mark_active(self.exact_tree)
        ids = [iid for iid, p in self.row_paths.items() if p in paths and self.exact_tree.exists(iid)]
        self.exact_tree.selection_set(ids)
        if ids:
            self.exact_tree.focus(ids[0]); self.exact_tree.see(ids[0])
        return len(ids)

    def select_auto(self):
        """نسخه‌های داخل priority_folders و مواردی که قانون keep تکلیفشان را روشن کرده."""
        if not self.result: return
        paths = {f.path for group in self.result.duplicate_groups for f in group.auto_removals}
        count = self._select_paths(paths)
        self.status.set(f"{count:,} فایل با انتقال خودکار انتخاب شد")

    def select_manual(self):
        """نسخه‌های تکراری در جاهای دیگر که انتخابشان با کاربر است."""
        if not self.result: return
        paths = {f.path for group in self.result.duplicate_groups for f in group.manual_removals}
        count = self._select_paths(paths)
        self.status.set(f"{count:,} فایل نیازمند تأیید انتخاب شد")

    def remove_selected(self):
        paths = self.selected_paths()
        if not paths:
            return messagebox.showinfo(
                "انتخاب",
                "فایلی انتخاب نشده است.",
            )

        resolver = PriorityResolver(
            self.keep_var.get(),
            self.priority_folders(),
        )

        protected = [path for path in paths if resolver.is_protected(path)]
        if protected:
            return messagebox.showwarning(
                "Keep",
                "فایل‌های داخل Keep محافظت شده‌اند و منتقل نمی‌شوند.",
            )

        if self._active_tree() is not self.exact_tree:
            return messagebox.showwarning("انتقال", "انتقال فقط از تب تکراری دقیق مجاز است.")

        emptied = self._groups_left_empty(set(paths))
        if emptied:
            preview = "\n".join(emptied[:5])
            return messagebox.showerror(
                "همهٔ نسخه‌ها انتخاب شده",
                f"در {len(emptied)} گروه، تمام نسخه‌های فایل انتخاب شده‌اند.\n"
                f"حداقل یک نسخه باید باقی بماند. نمونه:\n\n{preview}",
            )

        try:
            destination = self.destination(self.last_scan_roots)
            for group in self.result.duplicate_groups:
                if any(Path(item.path).is_relative_to(destination) for item in group.files):
                    raise ValueError("مقصد جدید شامل نتایج اسکن است. دوباره اسکن کنید.")
        except (ValueError, OSError, RuntimeError) as exc:
            return messagebox.showwarning("مقصد انتقال", str(exc))

        self.status.set("در حال تأیید تکراری بودن با هش تازه...")
        self.update_idletasks()
        groups = self.result.duplicate_groups if self.result else []
        verified = {}
        problems = verify_before_move(paths, groups, self.cfg.hash_algorithm, verified=verified)
        self.status.set("آماده")
        if problems:
            preview = "\n".join(f"• {Path(p).name} — {why}" for p, why in problems[:6])
            if not messagebox.askyesno(
                "تأیید نشد",
                f"{len(problems)} فایل از {len(paths)} فایل انتخاب\u200cشده تأیید نشدند:\n\n{preview}\n\n"
                "این فایل\u200cها منتقل نخواهند شد. با بقیه ادامه می\u200cدهی؟",
            ):
                return
            blocked = {p for p, _ in problems}
            paths = [p for p in paths if p not in blocked]
            if not paths:
                return messagebox.showinfo("انتقال", "فایلی برای انتقال باقی نماند.")

        if not messagebox.askyesno(
            "تأیید",
            f"{len(paths)} فایل به پوشه پشتیبان منتقل شود؟\n\n"
            f"مقصد نهایی انتقال:\n{destination}",
        ):
            return

        try:
            moved, errors = move_to_backup(paths, str(destination.parent), destination.name, resolver)
        except OSError as exc:
            return messagebox.showerror("مقصد انتقال", str(exc))
        if moved:
            try:
                HashCache().forget([original for original, _ in moved])
            except Exception as exc:
                self._log(f"پاک\u200cسازی کش ناموفق: {exc}")
        if moved: self.last_moves = moved
        self.undo_btn.config(state="normal" if self.last_moves else "disabled")

        report_note = ""
        if moved and self.result:
            rows = build_transfer_report(moved, self.result.duplicate_groups, verified=verified)
            text = format_transfer_report(rows)
            self._log(text)
            try:
                report_dir = destination
                report_path = save_transfer_report(text, report_dir)
                self._log(f"مسیر گزارش انتقال: {report_path}")
                report_note = f"\n\nگزارش کامل ذخیره شد در:\n{report_path}"
            except Exception as exc:
                self._log(f"ذخیرهٔ گزارش ناموفق: {exc}")

        messagebox.showinfo("نتیجه", f"{len(moved)} فایل منتقل شد.\nخطا: {len(errors)}{report_note}")
        if errors: self._log("\n".join(errors))
        if moved:
            self._invalidate()

    def _invalidate(self):
        self.result = None
        self.row_paths.clear()
        for tree in self.trees:
            tree.delete(*tree.get_children())
        self.summary.set("برای به‌روزرسانی نتایج دوباره اسکن کنید")

    def _groups_left_empty(self, selected: set[str]) -> list[str]:
        """گروه‌هایی که با این انتخاب هیچ نسخه‌ای از فایل باقی نمی‌ماند."""
        if not self.result:
            return []
        blocked = []
        for group in self.result.duplicate_groups:
            if not any(f.path in selected for f in group.files):
                continue
            if not group.survivors(selected):
                blocked.append(Path(group.files[0].path).name)
        return blocked

    def undo(self):
        if not self.last_moves: return
        restored, errors = restore_moves(self.last_moves)
        self.last_moves = [(src, dst) for src, dst in self.last_moves if os.path.lexists(dst)]
        if not self.last_moves:
            self.undo_btn.config(state="disabled")
        if restored:
            self._invalidate()
        if errors:
            self._log("\n".join(errors))
        messagebox.showinfo("بازگردانی", f"{restored} فایل بازگردانده شد.\nخطا: {len(errors)}")
    def remove_empty(self):
        if self.scanning: return
        roots = list(self.folder_list.get(0, "end")) or self.last_scan_roots
        if not roots:
            return messagebox.showwarning(
                "پوشه",
                "هیچ پوشه‌ای برای بررسی انتخاب نشده است.",
            )

        n = delete_empty_folders(
            roots,
            self.cfg.backup_folder_name,
            self.destination_var.get().strip(),
        )
        messagebox.showinfo(
            "پوشه‌های خالی",
            f"{n} پوشه خالی حذف شد.",
        )

    def clear_cache(self):
        """کل کش هش را خالی می\u200cکند تا اسکن بعدی همه چیز را از نو بخواند."""
        if not messagebox.askyesno(
            "کش هش",
            "کل کش هش پاک شود؟\n"
            "اسکن بعدی کندتر خواهد بود چون همهٔ فایل\u200cها دوباره هش می\u200cشوند.",
        ):
            return
        try:
            count = HashCache().clear()
        except Exception as exc:
            return messagebox.showerror("کش هش", str(exc))
        messagebox.showinfo("کش هش", f"{count:,} رکورد پاک شد.")

    def open_selected(self):
        paths = self.selected_paths()
        if paths: self._open(paths[0])
    def open_parent(self):
        paths = self.selected_paths()
        if paths: self._open(str(Path(paths[0]).parent))
    @staticmethod
    def _open(path):
        try:
            if os.name == "nt": os.startfile(path)
            elif sys.platform == "darwin": subprocess.Popen(["open", path])
            else: subprocess.Popen(["xdg-open", path])
        except Exception as exc: messagebox.showerror("بازکردن", str(exc))

    def _log(self, text):
        follow = self.log.yview()[1] >= .999
        self.log.config(state="normal")
        self.log.insert("end", text + "\n")
        if follow:
            self.log.see("end")
        self.log.config(state="disabled")
    @staticmethod
    def fmt_size(value):
        for unit in ("B", "KB", "MB", "GB", "TB"):
            if value < 1024: return f"{value:.1f} {unit}"
            value /= 1024
        return f"{value:.1f} PB"
    def close(self):
        if self.scanning and self.live.get():
            self.cancel_scan()
            self.status.set("در حال توقف امن… پس از توقف می‌توانید برنامه را ببندید.")
            return
        self.cancel_event.set(); self.cfg.scan_folders = list(self.folder_list.get(0, "end")); self.cfg.keep_folder = self.keep_var.get()
        self.cfg.transfer_folder = self.destination_var.get().strip()
        self.cfg.priority_folders = self.priority_folders(); self.cfg.detect_similar_names = self.similar_var.get(); self.cfg.window_geometry = self.geometry(); self.cfg.save(); self.destroy()
