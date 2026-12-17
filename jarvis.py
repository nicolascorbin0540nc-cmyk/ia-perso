"""J.A.R.V.I.S. — Assistant de bureau style Iron Man, propulsé par Gemini.

Portable sur clé USB : aucun chemin absolu, tout vit à côté de ce fichier.
Dépendance obligatoire : aucune (bibliothèque standard + tkinter).
Dépendances optionnelles (voix) : SpeechRecognition + pyttsx3 + pyaudio.
"""

import json
import os
import queue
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
                return None, "Je n'ai rien entendu, {name} reste à l'écoute."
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
        self.messages = []
        self.history = self._load_history()
        self.voice = VoiceEngine(self.config_data.get("stt_language", "fr-FR"))
        self.listening = False
        self.busy = False
        self.response_queue = queue.Queue()

        self.title(self.config_data["assistant_name"])
        self.geometry("780x640")
        self.minsize(560, 460)
        self.configure(bg="#060b18")

        self._build_style()
        self._build_ui()
        self._restore_history()
        self._boot_sequence()

        if not self.config_data.get("api_key"):
            self.after(300, self._ask_api_key)

        self.after(80, self._poll_queues)
        self.after(1000, self._tick_clock)
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    # ------------------------------------------------------------------ UI

    def _build_style(self):
        self.colors = {
            "bg": "#060b18",
            "panel": "#0a1226",
            "accent": "#38d6ff",
            "accent_dim": "#1a5f7f",
            "text": "#dbeeff",
            "muted": "#5f7f9f",
            "error": "#ff5f6d",
            "busy": "#ffb347",
        }
        self.font_mono = ("Consolas", 10)
        self.font_ui = ("Segoe UI", 10)
        self.font_ui_bold = ("Segoe UI", 10, "bold")
        self.font_title = ("Consolas", 16, "bold")

    def _build_ui(self):
        header = tk.Frame(self, bg=self.colors["panel"], height=52)
        header.pack(fill="x")
        header.pack_propagate(False)

        tk.Label(
            header,
            text="⬡ " + self.config_data["assistant_name"],
            font=self.font_title,
            fg=self.colors["accent"],
            bg=self.colors["panel"],
        ).pack(side="left", padx=16)

        self.clock_label = tk.Label(
            header, text="", font=self.font_mono,
            fg=self.colors["muted"], bg=self.colors["panel"],
        )
        self.clock_label.pack(side="right", padx=16)

        self.status_dot = tk.Label(
            header, text="●", font=("Segoe UI", 12),
            fg=self.colors["accent"], bg=self.colors["panel"],
        )
        self.status_dot.pack(side="right", padx=4)
        self.status_label = tk.Label(
            header, text="En ligne", font=self.font_ui,
            fg=self.colors["muted"], bg=self.colors["panel"],
        )
        self.status_label.pack(side="right")

        self.chat = scrolledtext.ScrolledText(
            self, wrap="word", state="disabled", bg=self.colors["bg"],
            fg=self.colors["text"], font=self.font_mono, bd=0,
            padx=18, pady=14, insertbackground=self.colors["accent"],
        )
        self.chat.pack(fill="both", expand=True, padx=12, pady=(10, 6))
        self.chat.tag_configure("user", foreground=self.colors["accent"], font=self.font_ui_bold)
        self.chat.tag_configure("jarvis", foreground=self.colors["text"], font=self.font_ui)
        self.chat.tag_configure("meta", foreground=self.colors["muted"], font=("Segoe UI", 8))
        self.chat.tag_configure("error", foreground=self.colors["error"], font=self.font_ui)

        input_bar = tk.Frame(self, bg=self.colors["panel"])
        input_bar.pack(fill="x", padx=12, pady=(0, 12))

        self.entry = tk.Entry(
            input_bar, bg=self.colors["bg"], fg=self.colors["text"],
            insertbackground=self.colors["accent"], font=self.font_ui,
            relief="flat", bd=8,
        )
        self.entry.pack(side="left", fill="x", expand=True, padx=(8, 6), pady=8)
        self.entry.bind("<Return>", self._on_send)
        self.entry.focus_set()

        self.mic_button = tk.Button(
            input_bar, text="🎤", font=("Segoe UI", 12), width=3,
            bg=self.colors["bg"], fg=self.colors["accent"],
            activebackground=self.colors["bg"], activeforeground="#ffffff",
            relief="flat", bd=0, command=self._on_mic, cursor="hand2",
        )
        self.mic_button.pack(side="left", padx=(0, 6), pady=6)
        if not self.voice.stt_available:
            self.mic_button.configure(state="disabled", fg=self.colors["muted"])

        send_button = tk.Button(
            input_bar, text="ENVOYER", font=self.font_ui_bold, width=10,
            bg=self.colors["accent_dim"], fg=self.colors["text"],
            activebackground=self.colors["accent"], activeforeground="#04121e",
            relief="flat", bd=0, command=self._on_send, cursor="hand2",
        )
        send_button.pack(side="left", padx=(0, 8), pady=6)

        footer = tk.Frame(self, bg=self.colors["bg"])
        footer.pack(fill="x", padx=12, pady=(0, 8))
        tk.Button(
            footer, text="↺ Nouvelle conversation", font=("Segoe UI", 8),
            bg=self.colors["bg"], fg=self.colors["muted"],
            activebackground=self.colors["bg"], activeforeground=self.colors["accent"],
            relief="flat", bd=0, cursor="hand2", command=self._reset_conversation,
        ).pack(side="left")
        tk.Button(
            footer, text="⚙ Clé API / modèle", font=("Segoe UI", 8),
            bg=self.colors["bg"], fg=self.colors["muted"],
            activebackground=self.colors["bg"], activeforeground=self.colors["accent"],
            relief="flat", bd=0, cursor="hand2", command=self._ask_api_key,
        ).pack(side="right")

    # ------------------------------------------------------------ messages

    def _append(self, text, tag):
        self.chat.configure(state="normal")
        self.chat.insert("end", text + "\n\n", tag)
        self.chat.configure(state="disabled")
        self.chat.see("end")

    def _stamp(self):
        return datetime.now().strftime("%H:%M")

    def _boot_sequence(self):
        self._append(
            f"[{self._stamp()}] {self.config_data['assistant_name']} initialisé — "
            f"tous les systèmes sont nominaux.",
            "meta",
        )
        voice_state = "voix active" if (self.voice.stt_available or self.voice.tts_available) else "voix non installée (voir README)"
        self._append(
            f"Bonjour {self.config_data['user_name']}. Comment puis-je vous aider ? "
            f"({voice_state})",
            "jarvis",
        )

    def _restore_history(self):
        for message in self.history:
            tag = "user" if message["role"] == "user" else "jarvis"
            prefix = "Vous" if message["role"] == "user" else self.config_data["assistant_name"]
            self._append(f"{prefix} · {message['ts']} — {message['text']}", tag)

    def _set_busy(self, busy, label=None):
        self.busy = busy
        if busy:
            self.status_dot.configure(fg=self.colors["busy"])
            self.status_label.configure(text=label or "Traitement…", fg=self.colors["busy"])
        else:
            self.status_dot.configure(fg=self.colors["accent"])
            self.status_label.configure(text="En ligne", fg=self.colors["muted"])

    def _tick_clock(self):
        self.clock_label.configure(text=datetime.now().strftime("%d/%m/%Y  %H:%M:%S"))
        self.after(1000, self._tick_clock)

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
        self.history = []
        self.messages = []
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

        self._append(f"Vous · {self._stamp()} — {text}", "user")
        self.history.append({"role": "user", "text": text, "ts": self._stamp()})
        self._dispatch_request()

    def _on_mic(self):
        if self.listening or self.busy or not self.voice.stt_available:
            return
        self.listening = True
        self.mic_button.configure(fg=self.colors["busy"])
        self._set_busy(True, "🎤 À l'écoute…")

        def worker():
            text, error = self.voice.transcribe()
            self.listening = False
            self.response_queue.put(("listen", (text, error)))

        threading.Thread(target=worker, daemon=True).start()

    def _dispatch_request(self):
        self._set_busy(True, "Calcul de la réponse…")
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

    def _poll_queues(self):
        try:
            while True:
                kind, payload = self.response_queue.get_nowait()
                if kind == "listen":
                    self.mic_button.configure(fg=self.colors["accent"])
                    text, error = payload
                    if error:
                        self._append(f"[{self._stamp()}] {error}", "meta")
                    elif text:
                        self.entry.delete(0, "end")
                        self.entry.insert(0, text)
                        self._on_send()
                elif kind == "reply":
                    self._append(
                        f"{self.config_data['assistant_name']} · {self._stamp()} — {payload}",
                        "jarvis",
                    )
                    self.history.append(
                        {"role": "model", "text": payload, "ts": self._stamp()}
                    )
                    self._save_history()
                    self._set_busy(False)
                    if self.config_data.get("voice_enabled") and self.voice.tts_available:
                        self.voice.speak(payload)
                elif kind == "error":
                    self._append(f"[{self._stamp()}] {payload}", "error")
                    self._set_busy(False)
        except queue.Empty:
            pass
        self.after(80, self._poll_queues)

    def _on_close(self):
        self._save_history()
        self.destroy()


def main():
    app = JarvisApp()
    app.mainloop()


if __name__ == "__main__":
    main()
