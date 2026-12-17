"""J.A.R.V.I.S. — Assistant de bureau visuel style Iron Man, propulsé par Gemini.

Portable sur clé USB : aucun chemin absolu, tout vit à côté de ce fichier.
Dépendance obligatoire : aucune (bibliothèque standard + tkinter).
Dépendances optionnelles (voix) : SpeechRecognition + pyttsx3 + pyaudio.
"""

import json
import math
import os
import queue
import re
import threading
import urllib.error
import urllib.request
from datetime import datetime

import tkinter as tk
from tkinter import messagebox, scrolledtext, simpledialog

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(BASE_DIR, "config.json")
DATA_DIR = os.path.join(BASE_DIR, "data")
HISTORY_PATH = os.path.join(DATA_DIR, "history.json")

GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
GEMINI_3_PREFIXES = ("gemini-3", "gemini-4")

DEFAULT_CONFIG = {
    "api_key": "",
    "model": "gemini-3.8-flash",
    "assistant_name": "J.A.R.V.I.S.",
    "user_name": "Monsieur",
    "voice_enabled": True,
    "stt_language": "fr-FR",
    "thinking_level": "medium",
    "max_output_tokens": 1024,
    "max_history_messages": 24,
    "system_prompt": (
        "Tu es {assistant_name}, l'assistant personnel de {user_name}, inspiré de "
        "l'intelligence artificielle du film Iron Man. Tu réponds en français, avec "
        "élégance, concision et une pointe d'humour britannique. Tu appelles "
        "l'utilisateur {user_name}. Si on te pose une question technique, sois précis "
        "et structuré. Commence rarement tes phrases par 'Bien sûr' et ne te présente "
        "jamais longuement."
    ),
}

THEME = {
    "bg": "#04070f",
    "panel": "#081226",
    "panel2": "#0a1730",
    "accent": "#38d6ff",
    "accent2": "#8ce9ff",
    "dim": "#134a6b",
    "text": "#d8ecff",
    "muted": "#51708f",
    "user_bubble": "#0d2f47",
    "user_fg": "#cdeaff",
    "jarvis_bubble": "#0a1526",
    "code_bg": "#050c16",
    "code_fg": "#7ee787",
    "error": "#ff5f6d",
    "busy": "#ffb347",
    "ok": "#5df2a6",
}

SPINNER_FRAMES = "⣾⣽⣻⢿⡿⣟⣯⣷"

INLINE_TOKEN_RE = re.compile(r"(\*\*.+?\*\*|`[^`\n]+?`)")


def load_config():
    config = dict(DEFAULT_CONFIG)
    if os.path.exists(CONFIG_PATH):
        try:
            with open(CONFIG_PATH, "r", encoding="utf-8") as fh:
                config.update(json.load(fh))
        except (OSError, json.JSONDecodeError):
            pass
    env_key = os.environ.get("GEMINI_API_KEY")
    if env_key and not config.get("api_key"):
        config["api_key"] = env_key
    return config


def save_config(config):
    with open(CONFIG_PATH, "w", encoding="utf-8") as fh:
        json.dump(config, fh, indent=2, ensure_ascii=False)


def build_system_prompt(config):
    return config["system_prompt"].format(
        assistant_name=config["assistant_name"],
        user_name=config["user_name"],
    )


def _blend(c1, c2, t):
    a = [int(c1[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(c2[i:i + 2], 16) for i in (1, 3, 5)]
    mix = [round(x + (y - x) * t) for x, y in zip(a, b)]
    return "#%02x%02x%02x" % tuple(mix)


def _parse_inline(line):
    out = []
    for part in INLINE_TOKEN_RE.split(line):
        if not part:
            continue
        if part.startswith("**") and part.endswith("**") and len(part) > 4:
            out.append((part[2:-2], "bold"))
        elif part.startswith("`") and part.endswith("`") and len(part) > 2:
            out.append((part[1:-1], "code"))
        else:
            out.append((part, None))
    return out


def parse_segments(text):
    """Découpe une réponse en segments (texte, style) pour l'affichage HUD."""
    segments = []
    in_code = False
    code_buf = []
    for line in text.split("\n"):
        stripped = line.strip()
        if stripped.startswith("```"):
            if in_code:
                segments.append(("\n".join(code_buf), "codeblock"))
                code_buf = []
            in_code = not in_code
            continue
        if in_code:
            code_buf.append(line)
            continue
        if not stripped:
            segments.append(("\n", None))
            continue
        if stripped.startswith(("# ", "## ", "### ")):
            segments.append((stripped.lstrip("# "), "heading"))
        elif stripped.startswith(("- ", "* ", "• ")):
            segments.append(("•  " + stripped[2:].lstrip("* "), "bullet"))
        else:
            segments.extend(_parse_inline(stripped))
        segments.append(("\n", None))
    if code_buf:
        segments.append(("\n".join(code_buf), "codeblock"))
    return segments


def _gemini_request(api_key, model, payload):
    request = urllib.request.Request(
        GEMINI_URL.format(model=model),
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "x-goog-api-key": api_key,
        },
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=90) as response:
        return json.loads(response.read().decode("utf-8"))


def call_gemini(api_key, model, system_prompt, messages, max_tokens, thinking_level=None):
    contents = [
        {
            "role": "user" if m["role"] == "user" else "model",
            "parts": [{"text": m["text"]}],
        }
        for m in messages
    ]
    payload = {
        "contents": contents,
        "systemInstruction": {"parts": [{"text": system_prompt}]},
        "generationConfig": {"maxOutputTokens": max_tokens},
    }
    if thinking_level and model.startswith(GEMINI_3_PREFIXES):
        payload["generationConfig"]["thinkingConfig"] = {"thinkingLevel": thinking_level}
    try:
        data = _gemini_request(api_key, model, payload)
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        try:
            message = json.loads(detail)["error"]["message"]
        except (json.JSONDecodeError, KeyError):
            message = detail[:300]
        if exc.code == 400 and "thinking" in detail.lower() and payload["generationConfig"].pop("thinkingConfig", None):
            data = _gemini_request(api_key, model, payload)
        else:
            raise RuntimeError(f"Erreur API Gemini ({exc.code}) : {message}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(
            f"Connexion impossible à l'API Gemini : {exc.reason}"
        ) from exc

    try:
        parts = data["candidates"][0]["content"]["parts"]
        text = "".join(part.get("text", "") for part in parts).strip()
    except (KeyError, IndexError):
        text = ""
    if not text:
        raise RuntimeError("Gemini a renvoyé une réponse vide.")
    return text


class VoiceEngine:
    """Voix optionnelle : se dégrade silencieusement si les modules manquent."""

    def __init__(self, stt_language="fr-FR"):
        self.stt_language = stt_language
        self._tts_lock = threading.Lock()
        self._stt = None
        self._tts = None
        try:
            import speech_recognition  # noqa: F401
            self._stt = speech_recognition
        except ImportError:
            pass
        try:
            import pyttsx3  # noqa: F401
            self._tts = pyttsx3
        except ImportError:
            pass

    @property
    def stt_available(self):
        return self._stt is not None

    @property
    def tts_available(self):
        return self._tts is not None

    def transcribe(self, timeout=7, phrase_limit=15):
        if not self.stt_available:
            return None, "Module SpeechRecognition non installé."
        recognizer = self._stt.Recognizer()
        try:
            microphone = self._stt.Microphone()
        except (OSError, AttributeError):
            return None, "Aucun microphone détecté."
        with microphone as source:
            recognizer.adjust_for_ambient_noise(source, duration=0.4)
            try:
                audio = recognizer.listen(
                    source, timeout=timeout, phrase_time_limit=phrase_limit
                )
            except Exception:
                return None, "Je n'ai rien entendu, je reste à l'écoute."
        try:
            return recognizer.recognize_google(audio, language=self.stt_language), None
        except Exception:
            return None, "Je n'ai pas compris la phrase."

    def speak(self, text):
        if not self.tts_available or not text:
            return

        def worker():
            with self._tts_lock:
                try:
                    engine = self._tts.init()
                    engine.setProperty("rate", 175)
                    engine.say(text)
                    engine.runAndWait()
                    engine.stop()
                except Exception:
                    pass

        threading.Thread(target=worker, daemon=True).start()


class JarvisApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.config_data = load_config()
        self.history = self._load_history()
        self.voice = VoiceEngine(self.config_data.get("stt_language", "fr-FR"))
        self.listening = False
        self.busy = False
        self.response_queue = queue.Queue()
        self._type_gen = 0
        self._spinner_i = 0
        self._angle = 0.0
        self._phase = 0.0
        self._speed = 4.0

        self.title(self.config_data["assistant_name"])
        self.geometry("880x680")
        self.minsize(640, 520)
        self.configure(bg=THEME["bg"])

        self._build_ui()
        self._restore_history()
        self._boot_sequence()

        if not self.config_data.get("api_key"):
            self.after(400, self._ask_api_key)

        self.after(60, self._poll_queues)
        self.after(40, self._animate_reactor)
        self.after(1000, self._tick_clock)
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    # ------------------------------------------------------------ interface

    def _build_ui(self):
        header = tk.Frame(self, bg=THEME["panel"], height=76)
        header.pack(fill="x")
        header.pack_propagate(False)

        self.reactor = tk.Canvas(
            header, width=84, height=84, bg=THEME["panel"], highlightthickness=0
        )
        self.reactor.pack(side="left", padx=(14, 8), pady=4)
        self.reactor.create_oval(6, 6, 78, 78, outline=THEME["dim"], width=2)
        self.reactor.create_oval(22, 22, 62, 62, outline=THEME["dim"], width=1)
        self._arc1 = self.reactor.create_arc(
            4, 4, 80, 80, start=0, extent=110, style="arc",
            outline=THEME["accent"], width=3,
        )
        self._arc2 = self.reactor.create_arc(
            12, 12, 72, 72, start=180, extent=70, style="arc",
            outline=THEME["busy"], width=2,
        )
        self._arc3 = self.reactor.create_arc(
            26, 26, 58, 58, start=90, extent=140, style="arc",
            outline=THEME["accent2"], width=2,
        )
        self._core = self.reactor.create_oval(
            36, 36, 48, 48, fill=THEME["dim"], outline=THEME["accent2"], width=1
        )

        title_box = tk.Frame(header, bg=THEME["panel"])
        title_box.pack(side="left", pady=10)
        tk.Label(
            title_box, text=self.config_data["assistant_name"],
            font=("Consolas", 20, "bold"), fg=THEME["accent"], bg=THEME["panel"],
        ).pack(anchor="w")
        tk.Label(
            title_box, text="SYSTÈME D'ASSISTANCE PERSONNELLE",
            font=("Consolas", 7), fg=THEME["muted"], bg=THEME["panel"],
        ).pack(anchor="w")

        self.clock_label = tk.Label(
            header, text="", font=("Consolas", 10),
            fg=THEME["muted"], bg=THEME["panel"],
        )
        self.clock_label.pack(side="right", padx=16)

        status_box = tk.Frame(header, bg=THEME["panel"])
        status_box.pack(side="right")
        self.status_dot = tk.Label(
            status_box, text="●", font=("Segoe UI", 12),
            fg=THEME["accent"], bg=THEME["panel"],
        )
        self.status_dot.pack(side="left")
        self.status_label = tk.Label(
            status_box, text="EN LIGNE", font=("Consolas", 9, "bold"),
            fg=THEME["muted"], bg=THEME["panel"],
        )
        self.status_label.pack(side="left", padx=(4, 12))

        self.chat = scrolledtext.ScrolledText(
            self, wrap="word", state="disabled", bg=THEME["bg"],
            fg=THEME["text"], font=("Segoe UI", 10), bd=0,
            padx=16, pady=12, insertbackground=THEME["accent"],
            selectbackground=THEME["dim"],
        )
        self.chat.pack(fill="both", expand=True, padx=14, pady=(12, 4))
        self._build_chat_tags()

        self.think_label = tk.Label(
            self, text="", font=("Consolas", 10, "bold"),
            fg=THEME["accent"], bg=THEME["bg"], anchor="w",
        )
        self.think_label.pack(fill="x", padx=20, pady=(0, 2))

        input_bar = tk.Frame(self, bg=THEME["panel"])
        input_bar.pack(fill="x", padx=14, pady=(0, 4))

        self.entry = tk.Entry(
            input_bar, bg=THEME["panel2"], fg=THEME["text"],
            insertbackground=THEME["accent"], font=("Segoe UI", 11),
            relief="flat", bd=9,
        )
        self.entry.pack(side="left", fill="x", expand=True, padx=(10, 6), pady=10)
        self.entry.bind("<Return>", self._on_send)
        self.entry.focus_set()

        self.mic_button = tk.Button(
            input_bar, text="🎤", font=("Segoe UI", 13), width=3,
            bg=THEME["panel2"], fg=THEME["accent"],
            activebackground=THEME["panel2"], activeforeground="#ffffff",
            relief="flat", bd=0, command=self._on_mic, cursor="hand2",
        )
        self.mic_button.pack(side="left", padx=(0, 6), pady=8)
        if not self.voice.stt_available:
            self.mic_button.configure(state="disabled", fg=THEME["muted"])

        self.send_button = tk.Button(
            input_bar, text="ENVOYER ▸", font=("Consolas", 10, "bold"), width=12,
            bg=THEME["dim"], fg=THEME["text"],
            activebackground=THEME["accent"], activeforeground="#04121e",
            relief="flat", bd=0, command=self._on_send, cursor="hand2",
        )
        self.send_button.pack(side="left", padx=(0, 10), pady=8)
        self._hover(self.send_button, THEME["accent"], THEME["dim"], "#04121e", THEME["text"])
        self._hover(self.mic_button, THEME["panel2"], THEME["panel2"], "#ffffff", THEME["accent"])

        footer = tk.Frame(self, bg=THEME["bg"])
        footer.pack(fill="x", padx=14, pady=(0, 10))
        reset_button = tk.Button(
            footer, text="↺  NOUVELLE CONVERSATION", font=("Consolas", 8),
            bg=THEME["bg"], fg=THEME["muted"],
            activebackground=THEME["bg"], activeforeground=THEME["accent"],
            relief="flat", bd=0, cursor="hand2", command=self._reset_conversation,
        )
        reset_button.pack(side="left")
        self._hover(reset_button, THEME["bg"], THEME["bg"], THEME["accent"], THEME["muted"])
        settings_button = tk.Button(
            footer, text="⚙  CLÉ API / MODÈLE", font=("Consolas", 8),
            bg=THEME["bg"], fg=THEME["muted"],
            activebackground=THEME["bg"], activeforeground=THEME["accent"],
            relief="flat", bd=0, cursor="hand2", command=self._ask_api_key,
        )
        settings_button.pack(side="right")
        self._hover(settings_button, THEME["bg"], THEME["bg"], THEME["accent"], THEME["muted"])

    def _build_chat_tags(self):
        c = self.chat
        c.tag_configure("sender_user", foreground="#8fb8d8", font=("Segoe UI", 8, "bold"), spacing1=12)
        c.tag_configure("sender_jarvis", foreground=THEME["accent"], font=("Segoe UI", 8, "bold"), spacing1=12)
        c.tag_configure(
            "bubble_user", background=THEME["user_bubble"], foreground=THEME["user_fg"],
            lmargin1=90, lmargin2=90, rmargin=20, spacing1=1, spacing3=1,
            font=("Segoe UI", 10),
        )
        c.tag_configure(
            "bubble_jarvis", background=THEME["jarvis_bubble"], foreground=THEME["text"],
            lmargin1=20, lmargin2=20, rmargin=90, spacing1=1, spacing3=1,
            font=("Segoe UI", 10),
        )
        c.tag_configure("bold", foreground=THEME["accent2"], font=("Segoe UI", 10, "bold"))
        c.tag_configure("code", background=THEME["code_bg"], foreground=THEME["code_fg"], font=("Consolas", 9))
        c.tag_configure(
            "codeblock", background=THEME["code_bg"], foreground=THEME["code_fg"],
            font=("Consolas", 9), lmargin1=40, lmargin2=40, rmargin=110, spacing1=4, spacing3=4,
        )
        c.tag_configure("heading", foreground="#cfe9ff", font=("Segoe UI", 12, "bold"), spacing1=6)
        c.tag_configure("meta", foreground=THEME["muted"], font=("Consolas", 8), spacing1=4)
        c.tag_configure("error", foreground=THEME["error"], font=("Segoe UI", 10))

    def _hover(self, widget, enter_bg, leave_bg, enter_fg, leave_fg):
        widget.bind("<Enter>", lambda e: widget.configure(bg=enter_bg, fg=enter_fg))
        widget.bind("<Leave>", lambda e: widget.configure(bg=leave_bg, fg=leave_fg))

    # ----------------------------------------------------------- animations

    def _animate_reactor(self):
        self._angle = (self._angle + self._speed) % 360
        self.reactor.itemconfigure(self._arc1, start=self._angle)
        self.reactor.itemconfigure(self._arc2, start=180 - self._angle * 1.6)
        self.reactor.itemconfigure(self._arc3, start=90 + self._angle * 2.3)
        self._phase += 0.12 * (2.2 if self.busy else 1.0)
        pulse = (math.sin(self._phase) + 1) / 2
        self.reactor.itemconfigure(self._core, fill=_blend("#123a55", THEME["accent"], pulse))
        if self.listening:
            self.mic_button.configure(
                fg=THEME["busy"] if int(self._phase * 4) % 2 else "#ffffff"
            )
        self.after(40, self._animate_reactor)

    def _tick_clock(self):
        self.clock_label.configure(text=datetime.now().strftime("%d/%m/%Y — %H:%M:%S"))
        self.after(1000, self._tick_clock)

    def _animate_thinking(self):
        if not self.busy:
            return
        self._spinner_i = (self._spinner_i + 1) % len(SPINNER_FRAMES)
        self.think_label.configure(
            text=f"{SPINNER_FRAMES[self._spinner_i]}  {self.config_data['assistant_name']} analyse votre demande…"
        )
        self.after(110, self._animate_thinking)

    def _set_busy(self, busy, label="TRAITEMENT"):
        self.busy = busy
        self._speed = 10.0 if busy else (7.0 if self.listening else 4.0)
        if busy:
            self.status_dot.configure(fg=THEME["busy"])
            self.status_label.configure(text=label, fg=THEME["busy"])
            self._animate_thinking()
        else:
            self.think_label.configure(text="")
            self.status_dot.configure(fg=THEME["accent"])
            self.status_label.configure(text="EN LIGNE", fg=THEME["muted"])
            if self.listening:
                self.mic_button.configure(fg=THEME["accent"])

    # ------------------------------------------------------------- messages

    def _chat_enabled(self):
        return str(self.chat.cget("state")) != "disabled"

    def _insert_segments(self, segments, bubble, sender=None):
        self.chat.configure(state="normal")
        if sender:
            self.chat.insert("end", sender + "\n", f"sender_{'user' if bubble == 'bubble_user' else 'jarvis'}")
        for text, style in segments:
            tags = (bubble, style) if style else bubble
            self.chat.insert("end", text, tags)
        self.chat.insert("end", "\n")
        self.chat.configure(state="disabled")
        self.chat.see("end")

    def _meta(self, text):
        self.chat.configure(state="normal")
        self.chat.insert("end", text + "\n", "meta")
        self.chat.configure(state="disabled")
        self.chat.see("end")

    def _render_message(self, role, text, instant=True):
        if role == "user":
            bubble, sender = "bubble_user", f"VOUS · {self._stamp()}"
        else:
            bubble, sender = "bubble_jarvis", f"{self.config_data['assistant_name']} · {self._stamp()}"
        segments = [(text, None)] if instant else parse_segments(text)
        self._insert_segments(segments, bubble, sender)

    def _boot_sequence(self):
        voice_state = "OK" if (self.voice.stt_available or self.voice.tts_available) else "NON INSTALLÉ"
        lines = [
            "INITIALISATION DU NOYAU ................ OK",
            "LIAISON GEMINI [" + self.config_data["model"] + "] ......... OK",
            "MODULES VOCAUX [micro/voix] ........... " + voice_state,
            f"Bonjour {self.config_data['user_name']}. Tous les systèmes sont nominaux.",
        ]
        for i, line in enumerate(lines):
            self.after(350 * (i + 1), lambda l=line, last=(i == len(lines) - 1): (
                self._render_message("model", l) if last else self._meta("▸ " + l)
            ))

    def _stamp(self):
        return datetime.now().strftime("%H:%M")

    # ---------------------------------------------------------- historique

    def _load_history(self):
        try:
            with open(HISTORY_PATH, "r", encoding="utf-8") as fh:
                return json.load(fh)
        except (OSError, json.JSONDecodeError):
            return []

    def _save_history(self):
        os.makedirs(DATA_DIR, exist_ok=True)
        limit = max(2, int(self.config_data.get("max_history_messages", 24))) * 2
        try:
            with open(HISTORY_PATH, "w", encoding="utf-8") as fh:
                json.dump(self.history[-limit:], fh, ensure_ascii=False, indent=2)
        except OSError:
            pass

    def _reset_conversation(self):
        self._type_gen += 1
        self.history = []
        self._save_history()
        self.chat.configure(state="normal")
        self.chat.delete("1.0", "end")
        self.chat.configure(state="disabled")
        self._boot_sequence()

    # ------------------------------------------------------------- actions

    def _ask_api_key(self):
        key = simpledialog.askstring(
            "Configuration",
            "Clé API Gemini (obtenue sur aistudio.google.com/apikey).\n"
            "Elle sera enregistrée dans config.json, à côté de l'application.",
            initialvalue=self.config_data.get("api_key", ""),
            show="•",
            parent=self,
        )
        if key is None:
            return
        key = key.strip()
        if key:
            self.config_data["api_key"] = key
            try:
                save_config(self.config_data)
            except OSError:
                messagebox.showwarning(
                    "Attention",
                    "Impossible d'écrire config.json ; la clé ne sera pas conservée.",
                    parent=self,
                )

    def _on_send(self, event=None):
        text = self.entry.get().strip()
        if not text or self.busy:
            return "break"
        self.entry.delete(0, "end")

        if text.lower() in {"/clear", "/reset"}:
            self._reset_conversation()
            return "break"
        if text.lower() in {"/quit", "/quitter"}:
            self._on_close()
            return "break"

        self._render_message("user", text)
        self.history.append({"role": "user", "text": text, "ts": self._stamp()})
        self._dispatch_request()

    def _on_mic(self):
        if self.listening or self.busy or not self.voice.stt_available:
            return
        self.listening = True
        self._set_busy(False)
        self._speed = 7.0
        self._set_busy(True, "🎤 ÉCOUTE")

        def worker():
            text, error = self.voice.transcribe()
            self.listening = False
            self.response_queue.put(("listen", (text, error)))

        threading.Thread(target=worker, daemon=True).start()

    def _dispatch_request(self):
        self._set_busy(True, "CALCUL")
        limit = max(2, int(self.config_data.get("max_history_messages", 24)))
        context = [
            {"role": m["role"], "text": m["text"]}
            for m in self.history[-limit:]
        ]

        def worker():
            try:
                reply = call_gemini(
                    self.config_data["api_key"],
                    self.config_data["model"],
                    build_system_prompt(self.config_data),
                    context,
                    int(self.config_data.get("max_output_tokens", 1024)),
                    self.config_data.get("thinking_level"),
                )
                self.response_queue.put(("reply", reply))
            except Exception as exc:
                self.response_queue.put(("error", str(exc)))

        threading.Thread(target=worker, daemon=True).start()

    def _typewrite(self, reply):
        segments = parse_segments(reply)
        gen = self._type_gen
        bubble = "bubble_jarvis"
        state = {"si": 0, "ci": 0}

        self.chat.configure(state="normal")
        self.chat.insert("end", f"{self.config_data['assistant_name']} · {self._stamp()}\n", "sender_jarvis")
        self.chat.configure(state="disabled")

        def tick():
            if gen != self._type_gen:
                return
            if state["si"] >= len(segments):
                self.chat.configure(state="normal")
                self.chat.insert("end", "\n")
                self.chat.configure(state="disabled")
                self.chat.see("end")
                self._set_busy(False)
                return
            text, style = segments[state["si"]]
            tags = (bubble, style) if style else bubble
            chunk = text[state["ci"]:state["ci"] + 5]
            self.chat.configure(state="normal")
            self.chat.insert("end", chunk, tags)
            self.chat.configure(state="disabled")
            self.chat.see("end")
            state["ci"] += 5
            if state["ci"] >= len(text):
                state["si"] += 1
                state["ci"] = 0
            self.after(12, tick)

        tick()

    def _poll_queues(self):
        try:
            while True:
                kind, payload = self.response_queue.get_nowait()
                if kind == "listen":
                    self._set_busy(False)
                    text, error = payload
                    if error:
                        self._meta("▸ " + error)
                    elif text:
                        self.entry.delete(0, "end")
                        self.entry.insert(0, text)
                        self._on_send()
                elif kind == "reply":
                    self.history.append(
                        {"role": "model", "text": payload, "ts": self._stamp()}
                    )
                    self._save_history()
                    if self.config_data.get("voice_enabled") and self.voice.tts_available:
                        self.voice.speak(payload)
                    self._typewrite(payload)
                elif kind == "error":
                    self.chat.configure(state="normal")
                    self.chat.insert("end", f"⚠  {payload}\n\n", "error")
                    self.chat.configure(state="disabled")
                    self.chat.see("end")
                    self._set_busy(False)
        except queue.Empty:
            pass
        self.after(60, self._poll_queues)

    def _restore_history(self):
        for message in self.history:
            self._render_message(message["role"], message["text"])

    def _on_close(self):
        self._type_gen += 1
        self._save_history()
        self.destroy()


def main():
    app = JarvisApp()
    app.mainloop()


if __name__ == "__main__":
    main()
