# J.A.R.V.I.S. — Assistant de bureau IA (Gemini)

Assistant de bureau dans le style de JARVIS (Iron Man) : interface sombre et
cyan, horloge, séquence de démarrage, conversations persistantes, et voix
optionnelle (micro + synthèse). Il fonctionne avec votre clé API Gemini et
**tient entièrement sur une clé USB**.

## Caractéristiques

- 🖥️ **Interface HUD style Iron Man** : réacteur « arc » animé qui pulse et
  accélère pendant le traitement, bulles de conversation, réponses affichées
  en machine à écrire, séquence de démarrage animée, horloge et statut en temps
  réel, mise en forme des réponses (titres, gras, listes, blocs de code)
- 💬 Chat avec Gemini API (modèle configurable, historique de conversation)
- 🎙️ Dictée vocale (module optionnel SpeechRecognition)
- 🔊 Réponses parlées (module optionnel pyttsx3, hors-ligne sous Windows)
- 🧠 Mémoire persistante : l'historique est sauvegardé dans `data/history.json`
- 🔑 Clé API enregistrée dans `config.json` (ou variable d'environnement `GEMINI_API_KEY`)
- 📦 Zéro dépendance obligatoire : Python 3.10+ suffit (tkinter inclus)

## Obtenir une clé API Gemini

1. Rendez-vous sur <https://aistudio.google.com/apikey>
2. Cliquez sur « Create API key » et copiez la clé.
3. Au premier lancement, l'assistant vous la demandera ; elle sera enregistrée
   dans `config.json`. Vous pouvez aussi la coller directement dans ce fichier
   (champ `api_key`) ou définir la variable d'environnement `GEMINI_API_KEY`.

## Installation sur une clé USB

1. Copiez **tout ce dossier** sur la clé USB (ex. `E:\JARVIS\`).
2. Installez [Python 3.10+](https://www.python.org/downloads/) sur chaque
   ordinateur utilisé, en cochant **« Add python.exe to PATH »**. Python n'a pas
   besoin d'être sur la clé : seule l'application l'est.
3. Lancez :
   - **Windows** : double-clic sur `start.bat`
   - **Linux / macOS** : `./start.sh`
4. Au premier lancement, collez votre clé API Gemini.

Tout (config, historique, réglages) est stocké à côté de l'application, donc
sur la clé : vous retrouvez votre assistant tel quel sur n'importe quel PC.

## La voix (optionnel)

Sans ces modules, l'assistant reste 100 % fonctionnel au clavier.

- **Windows** : double-clic sur `install_voice.bat`
- **Linux / macOS** : `./install_voice.sh` (Linux : ajoutez aussi
  `sudo apt install portaudio19-dev` si l'installation de `pyaudio` échoue)

- 🎤 bouton micro (ou dictée) → votre phrase est transcrite puis envoyée
- Les réponses sont lues à voix haute si `voice_enabled` est `true`

## Utilisation

| Commande | Effet |
|---|---|
| `Entrée` ou bouton ENVOYER | Envoyer le message |
| `🎤` | Dicter un message au micro |
| `/clear` | Nouvelle conversation (efface l'historique) |
| `/quit` | Quitter |

## Configuration (`config.json`)

| Champ | Rôle |
|---|---|
| `api_key` | Votre clé API Gemini |
| `model` | Modèle Gemini (`gemini-3.8-flash`, `gemini-3.6-flash`, …) |
| `assistant_name` / `user_name` | Noms utilisés dans l'interface et le prompt |
| `voice_enabled` | Lecture vocale des réponses |
| `stt_language` | Langue de reconnaissance vocale (`fr-FR`) |
| `thinking_level` | Niveau de raisonnement des modèles Gemini 3+ (`low`, `medium`, `high`) |
| `max_history_messages` | Nombre de messages envoyés comme contexte |
| `system_prompt` | Personnalité de l'assistant |

## Sécurité

⚠️ La clé API est stockée en clair dans `config.json` sur la clé USB.
N'ouvrez pas cette clé à d'autres personnes et pensez à révoquer la clé sur
AI Studio si vous perdez la clé USB. Vous pouvez aussi ne pas enregistrer la
clé et la passer via la variable d'environnement `GEMINI_API_KEY` à chaque
session.

## Dépannage

- **« Python est introuvable »** : réinstallez Python en cochant « Add to PATH ».
- **Le micro est grisé** : installez les modules vocaux (`install_voice.bat`).
- **Erreur 400/403 API** : clé invalide ou quota épuisé — vérifiez la clé sur
  AI Studio.
- **Pas de connexion** : Gemini est un service en ligne, Internet est requis.

## Modèles Gemini 3 et plus

Par défaut, l'assistant utilise **`gemini-3.8-flash`**. Avec les modèles
Gemini 3+, Google a retiré les paramètres d'échantillonnage `temperature`,
`top_p` et `top_k` : le réglage pertinent est désormais le **niveau de
raisonnement** (`thinking_level` : `low` pour la rapidité, `medium` par défaut,
`high` pour les tâches complexes). Les anciens modèles comme `gemini-2.0-flash`
restent utilisables — dans ce cas le `thinking_level` est simplement ignoré.
