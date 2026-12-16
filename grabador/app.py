"""Interfaz gráfica (tkinter, incluida en Python: no requiere instalación)."""

from __future__ import annotations

import copy
import os
import queue
import subprocess
import sys
import threading
import tkinter as tk
import traceback
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from tkinter.scrolledtext import ScrolledText

from . import __version__
from . import providers
from .config import Config
from .pipeline import new_meeting_folder, process, process_existing_file
from .transcriber import format_time

NO_MIC = "(sin micrófono)"
NO_SUMMARY = "Ninguno (solo transcribir)"
WHISPER_MODELS = ["tiny", "base", "small", "medium", "large-v3", "large-v3-turbo"]


def open_folder(path: Path) -> None:
    if sys.platform == "win32":
        os.startfile(str(path))  # noqa: S606
    else:
        subprocess.Popen(["xdg-open", str(path)])


class SettingsDialog(tk.Toplevel):
    def __init__(self, master: "App"):
        super().__init__(master.root)
        self.app = master
        self.cfg = master.cfg
        self.title("Configuración")
        self.resizable(False, False)
        self.transient(master.root)
        frm = ttk.Frame(self, padding=12)
        frm.grid(sticky="nsew")
        self.vars: dict[str, tk.Variable] = {}
        row = 0

        def add(label, key, widget_factory, var):
            nonlocal row
            ttk.Label(frm, text=label).grid(row=row, column=0, sticky="w", pady=3, padx=(0, 8))
            w = widget_factory(var)
            w.grid(row=row, column=1, sticky="ew", pady=3)
            if key:
                self.vars[key] = var
            row += 1
            return w

        entry = lambda var: ttk.Entry(frm, textvariable=var, width=48)  # noqa: E731

        ttk.Label(frm, text="Resumen", font=("Segoe UI", 10, "bold")).grid(row=row, column=0, sticky="w"); row += 1
        # Proveedor de IA: los campos de clave, modelo y URL cambian según el elegido
        self.plist = providers.all_providers(self.cfg)
        self.labels = [p.label for p in self.plist] + [NO_SUMMARY]
        self.edits: dict[str, dict[str, str]] = {}  # cambios sin guardar por proveedor
        self.current = self.cfg.provider
        current_label = next((p.label for p in self.plist if p.id == self.current), NO_SUMMARY)
        self.provider_var = tk.StringVar(value=current_label)
        combo = add("Proveedor de IA", None,
                    lambda v: ttk.Combobox(frm, textvariable=v, values=self.labels, state="readonly", width=46),
                    self.provider_var)
        combo.bind("<<ComboboxSelected>>", lambda e: self._switch_provider())
        self.key_var, self.model_var, self.url_var = tk.StringVar(), tk.StringVar(), tk.StringVar()
        self.key_entry = add("Clave API", None, lambda v: ttk.Entry(frm, textvariable=v, width=48, show="•"), self.key_var)
        self.model_entry = add("Modelo", None, entry, self.model_var)
        self.url_entry = add("URL base", None, entry, self.url_var)
        self.help_label = ttk.Label(frm, text="", foreground="#555", wraplength=380, justify="left")
        self.help_label.grid(row=row, column=1, sticky="w"); row += 1
        test_row = ttk.Frame(frm)
        test_row.grid(row=row, column=1, sticky="w", pady=(2, 4)); row += 1
        self.test_btn = ttk.Button(test_row, text="Probar conexión", command=self._test)
        self.test_btn.pack(side="left")
        self.test_label = ttk.Label(test_row, text="", wraplength=280)
        self.test_label.pack(side="left", padx=8)
        self._load_provider_fields()
        add("Idioma del resumen", "summary_language", entry, tk.StringVar(value=self.cfg.summary_language))

        ttk.Label(frm, text="Transcripción (local)", font=("Segoe UI", 10, "bold")).grid(row=row, column=0, sticky="w", pady=(10, 0)); row += 1
        add("Modelo Whisper", "whisper_model",
            lambda v: ttk.Combobox(frm, textvariable=v, values=WHISPER_MODELS), tk.StringVar(value=self.cfg.whisper_model))
        add("Idioma de la reunión", "language", entry, tk.StringVar(value=self.cfg.language))
        add("Carpeta de modelos", "whisper_model_dir", entry, tk.StringVar(value=self.cfg.whisper_model_dir))
        add("Separar hablantes", "separate_speakers",
            lambda v: ttk.Checkbutton(frm, variable=v, text="Micrófono = yo, sistema = otros"),
            tk.BooleanVar(value=self.cfg.separate_speakers))
        add("Mi nombre", "my_name", entry, tk.StringVar(value=self.cfg.my_name))
        add("Nombre del resto", "others_name", entry, tk.StringVar(value=self.cfg.others_name))

        ttk.Label(frm, text="Archivos", font=("Segoe UI", 10, "bold")).grid(row=row, column=0, sticky="w", pady=(10, 0)); row += 1
        add("Carpeta de reuniones", "output_dir", entry, tk.StringVar(value=self.cfg.output_dir))
        add("Conservar audio", "keep_audio",
            lambda v: ttk.Checkbutton(frm, variable=v, text="Guardar los WAV tras procesar"),
            tk.BooleanVar(value=self.cfg.keep_audio))

        btns = ttk.Frame(frm)
        btns.grid(row=row, column=0, columnspan=2, sticky="e", pady=(12, 0))
        ttk.Button(btns, text="Cancelar", command=self.destroy).pack(side="right", padx=4)
        ttk.Button(btns, text="Guardar", command=self.save).pack(side="right")
        self.grab_set()

    def _provider_by_label(self, label: str) -> str:
        return next((p.id for p in self.plist if p.label == label), providers.NONE_ID)

    def _stash(self) -> None:
        if self.current != providers.NONE_ID:
            self.edits[self.current] = {"key": self.key_var.get().strip(), "model": self.model_var.get().strip(),
                                        "url": self.url_var.get().strip()}

    def _load_provider_fields(self) -> None:
        pid = self.current
        self.test_label.configure(text="")
        if pid == providers.NONE_ID:
            for var in (self.key_var, self.model_var, self.url_var):
                var.set("")
            for w in (self.key_entry, self.model_entry, self.url_entry, self.test_btn):
                w.configure(state="disabled")
            self.help_label.configure(text="Solo se guarda la transcripción, sin resumen.")
            return
        p = providers.resolve(self.cfg, pid)
        saved = self.edits.get(pid)
        self.key_var.set(saved["key"] if saved else providers.get_api_key(p))
        self.model_var.set(saved["model"] if saved else p.model)
        self.url_var.set(saved["url"] if saved else p.base_url)
        for w in (self.key_entry, self.model_entry, self.url_entry, self.test_btn):
            w.configure(state="normal")
        where = "Local: el texto no sale del ordenador." if p.local else "Nube: se envía el texto de la transcripción (no el audio)."
        key_note = "" if p.needs_key else " La clave es opcional."
        url_note = " Vacía = URL oficial de Anthropic." if p.kind == "anthropic" else ""
        self.help_label.configure(text=f"{where}{key_note}{url_note}\n{p.help}")

    def _switch_provider(self) -> None:
        self._stash()
        self.current = self._provider_by_label(self.provider_var.get())
        self._load_provider_fields()

    def _apply_provider_edits(self, cfg: Config) -> None:
        """Pasa a cfg el modelo/URL de cada proveedor tocado (solo si difieren del valor por defecto)."""
        self._stash()
        cfg.provider = self.current
        cfg.models = dict(cfg.models or {})
        cfg.base_urls = dict(cfg.base_urls or {})
        for pid, e in self.edits.items():
            default = providers.get_provider(pid, cfg)
            for store, value, dflt in ((cfg.models, e["model"], default.model),
                                       (cfg.base_urls, e["url"], default.base_url)):
                if value and value != dflt:
                    store[pid] = value
                else:
                    store.pop(pid, None)

    def _test(self) -> None:
        trial = copy.deepcopy(self.cfg)  # se prueba sin tocar la configuración hasta pulsar Guardar
        self._apply_provider_edits(trial)
        pid, key = self.current, self.key_var.get()
        self.test_btn.configure(state="disabled")
        self.test_label.configure(text="Probando…", foreground="")

        result: list[tuple[str, str]] = []

        def worker() -> None:
            try:
                answer = providers.check_connection(trial, pid, key)
                result.append((f"Funciona. Respuesta: {answer}", "#1a7f37"))
            except Exception as exc:  # noqa: BLE001
                result.append((f"Error: {exc}", "#b42318"))

        def poll() -> None:  # tkinter no es seguro entre hilos: se consulta desde el hilo de la ventana
            if not self.winfo_exists():
                return
            if not result:
                self.after(150, poll)
                return
            msg, color = result[0]
            self.test_label.configure(text=msg, foreground=color)
            self.test_btn.configure(state="normal")

        threading.Thread(target=worker, daemon=True).start()
        self.after(150, poll)

    def save(self) -> None:
        for key, var in self.vars.items():
            value = var.get()
            setattr(self.cfg, key, value.strip() if isinstance(value, str) else value)
        self._apply_provider_edits(self.cfg)
        for pid, e in self.edits.items():
            p = providers.get_provider(pid, self.cfg)
            if os.environ.get(p.env_var):
                continue  # la clave viene de una variable de entorno: no se toca
            try:
                if e["key"] != providers.get_api_key(p):
                    providers.set_api_key(p, e["key"])
            except Exception as exc:  # noqa: BLE001
                messagebox.showwarning("Clave API", f"No se pudo guardar la clave de {p.label} en el Administrador de "
                                       f"credenciales:\n{exc}\nPuedes definir la variable de entorno {p.env_var} en su lugar.",
                                       parent=self)
        self.cfg.save()
        self.destroy()


class App:
    def __init__(self):
        self.cfg = Config.load()
        self.root = tk.Tk()
        self.root.title(f"Grabador IA de reuniones {__version__}")
        self.root.geometry("820x640")
        self.root.minsize(640, 480)
        self.events: queue.Queue = queue.Queue()
        self.recorder = None
        self.last_folder: Path | None = None
        self.busy = False
        self.loopbacks, self.mics = [], []
        self._build()
        self.refresh_devices()
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)
        self.root.after(100, self._poll)

    # ---------- UI ----------
    def _build(self) -> None:
        main = ttk.Frame(self.root, padding=12)
        main.pack(fill="both", expand=True)

        dev = ttk.LabelFrame(main, text="Audio", padding=8)
        dev.pack(fill="x")
        dev.columnconfigure(1, weight=1)
        ttk.Label(dev, text="Sonido del sistema:").grid(row=0, column=0, sticky="w")
        self.loop_var = tk.StringVar()
        self.loop_combo = ttk.Combobox(dev, textvariable=self.loop_var, state="readonly")
        self.loop_combo.grid(row=0, column=1, sticky="ew", padx=6)
        self.loop_level = ttk.Progressbar(dev, length=120, maximum=1.0)
        self.loop_level.grid(row=0, column=2)
        ttk.Label(dev, text="Micrófono:").grid(row=1, column=0, sticky="w", pady=(6, 0))
        self.mic_var = tk.StringVar()
        self.mic_combo = ttk.Combobox(dev, textvariable=self.mic_var, state="readonly")
        self.mic_combo.grid(row=1, column=1, sticky="ew", padx=6, pady=(6, 0))
        self.mic_level = ttk.Progressbar(dev, length=120, maximum=1.0)
        self.mic_level.grid(row=1, column=2, pady=(6, 0))
        ttk.Button(dev, text="↻", width=3, command=self.refresh_devices).grid(row=0, column=3, padx=(6, 0))

        ctl = ttk.Frame(main, padding=(0, 10))
        ctl.pack(fill="x")
        self.rec_btn = ttk.Button(ctl, text="●  Grabar reunión", command=self.toggle_record, width=26)
        self.rec_btn.pack(side="left")
        self.timer = ttk.Label(ctl, text="00:00:00", font=("Consolas", 16))
        self.timer.pack(side="left", padx=14)
        ttk.Button(ctl, text="Configuración…", command=lambda: SettingsDialog(self)).pack(side="right")
        ttk.Button(ctl, text="Procesar archivo…", command=self.process_file).pack(side="right", padx=6)
        self.folder_btn = ttk.Button(ctl, text="Abrir carpeta", command=self.open_last, state="disabled")
        self.folder_btn.pack(side="right")

        self.progress = ttk.Progressbar(main, maximum=1.0)
        self.progress.pack(fill="x")
        self.status = ttk.Label(main, text="Listo. Pulsa «Grabar» al empezar la reunión.")
        self.status.pack(fill="x", pady=(4, 8))

        self.output = ScrolledText(main, wrap="word", font=("Segoe UI", 10))
        self.output.pack(fill="both", expand=True)
        self.output.insert("1.0", "Aquí aparecerá el resumen con los próximos pasos.\n\n"
                                  "Consejo: usa auriculares para que tu micrófono no capte también a los demás.")
        self.output.configure(state="disabled")

    def set_output(self, text: str) -> None:
        self.output.configure(state="normal")
        self.output.delete("1.0", "end")
        self.output.insert("1.0", text)
        self.output.configure(state="disabled")

    def set_status(self, frac: float | None, msg: str) -> None:
        self.events.put(("status", frac, msg))

    # ---------- dispositivos ----------
    def refresh_devices(self) -> None:
        try:
            from .recorder import list_devices

            self.loopbacks, self.mics, dloop, dmic = list_devices()
        except Exception as exc:
            self.status.configure(text=f"No se pudieron listar los dispositivos de audio: {exc}")
            return
        self.loop_combo["values"] = [d.name for d in self.loopbacks]
        self.mic_combo["values"] = [NO_MIC] + [d.name for d in self.mics]
        names = [d.name for d in self.loopbacks]
        self.loop_var.set(self.cfg.loopback_device if self.cfg.loopback_device in names else (dloop.name if dloop else ""))
        mic_names = [d.name for d in self.mics]
        if not self.cfg.record_mic:
            self.mic_var.set(NO_MIC)
        elif self.cfg.mic_device in mic_names:
            self.mic_var.set(self.cfg.mic_device)
        else:
            self.mic_var.set(dmic.name if dmic else NO_MIC)

    # ---------- grabación ----------
    def toggle_record(self) -> None:
        if self.recorder is None:
            self.start_record()
        else:
            self.stop_record()

    def start_record(self) -> None:
        if self.busy:
            return
        from .recorder import Recorder, find_device

        loop = find_device(self.loopbacks, self.loop_var.get(), None)
        if loop is None:
            messagebox.showerror("Audio", "No hay ningún dispositivo de salida para grabar.")
            return
        mic = None if self.mic_var.get() == NO_MIC else find_device(self.mics, self.mic_var.get(), None)
        self.cfg.loopback_device = loop.name
        self.cfg.record_mic = mic is not None
        self.cfg.mic_device = mic.name if mic else self.cfg.mic_device
        self.cfg.save()
        folder = new_meeting_folder(self.cfg)
        try:
            self.recorder = Recorder(folder, loop, mic)
            self.recorder.start()
        except Exception as exc:
            self.recorder = None
            messagebox.showerror("Audio", f"No se pudo empezar a grabar:\n{exc}")
            return
        self.last_folder = folder
        self.folder_btn.configure(state="normal")
        self.rec_btn.configure(text="■  Detener y resumir")
        self.loop_combo.configure(state="disabled")
        self.mic_combo.configure(state="disabled")
        self.status.configure(text=f"Grabando en {folder}")
        self._tick()

    def _tick(self) -> None:
        if self.recorder is None:
            return
        self.timer.configure(text=format_time(self.recorder.elapsed))
        sys_level, mic_level = self.recorder.levels
        self.loop_level["value"] = min(1.0, sys_level * 5)
        self.mic_level["value"] = min(1.0, mic_level * 5)
        self.root.after(200, self._tick)

    def stop_record(self) -> None:
        recorder, self.recorder = self.recorder, None
        self.rec_btn.configure(text="●  Grabar reunión")
        self.loop_combo.configure(state="readonly")
        self.mic_combo.configure(state="readonly")
        self.loop_level["value"] = self.mic_level["value"] = 0
        try:
            rec = recorder.stop()
        except Exception as exc:
            messagebox.showerror("Audio", f"Error al cerrar la grabación:\n{exc}")
            return
        self.run_background(lambda: self._process_recording(rec))

    def _process_recording(self, rec):
        result = process(rec.folder, self.cfg, rec.mixed_wav, rec.system_wav, rec.mic_wav, self.set_status)
        if not self.cfg.keep_audio:
            for p in (rec.system_wav, rec.mic_wav, rec.mixed_wav):
                if p and p.exists():
                    p.unlink()
        return result

    def process_file(self) -> None:
        if self.busy or self.recorder is not None:
            return
        path = filedialog.askopenfilename(
            title="Elige una grabación",
            filetypes=[("Audio o vídeo", "*.wav *.mp3 *.m4a *.mp4 *.ogg *.webm *.flac"), ("Todos", "*.*")],
        )
        if path:
            self.run_background(lambda: process_existing_file(Path(path), self.cfg, self.set_status))

    def run_background(self, fn) -> None:
        self.busy = True
        self.rec_btn.configure(state="disabled")

        def worker():
            try:
                self.events.put(("done", fn()))
            except Exception as exc:
                traceback.print_exc()
                self.events.put(("error", exc))

        threading.Thread(target=worker, daemon=True).start()

    def _poll(self) -> None:
        try:
            while True:
                event = self.events.get_nowait()
                kind = event[0]
                if kind == "status":
                    _, frac, msg = event
                    if frac is not None:
                        self.progress["value"] = frac
                    self.status.configure(text=msg)
                elif kind == "done":
                    result = event[1]
                    self.busy = False
                    self.rec_btn.configure(state="normal")
                    self.last_folder = result.folder
                    self.folder_btn.configure(state="normal")
                    self.progress["value"] = 1.0
                    text = result.summary or result.transcript_path.read_text(encoding="utf-8")
                    self.set_output(text)
                    self.status.configure(text=f"Guardado en {result.folder}")
                elif kind == "error":
                    self.busy = False
                    self.rec_btn.configure(state="normal")
                    self.progress["value"] = 0
                    self.status.configure(text="Error al procesar. El audio sigue guardado en la carpeta de la reunión.")
                    messagebox.showerror("Error", str(event[1]))
        except queue.Empty:
            pass
        self.root.after(100, self._poll)

    def open_last(self) -> None:
        if self.last_folder:
            open_folder(self.last_folder)

    def on_close(self) -> None:
        if self.recorder is not None:
            if not messagebox.askyesno("Salir", "Hay una grabación en curso. ¿Detenerla y salir sin resumir?"):
                return
            try:
                self.recorder.stop()
            except Exception:
                pass
        self.root.destroy()

    def run(self) -> None:
        self.root.mainloop()


def main() -> None:
    App().run()
