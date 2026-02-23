# Guide d'utilisation complet — Assistant IA Personnel (Français)

Ce guide couvre toutes les étapes nécessaires pour faire fonctionner l'assistant vocal, du zéro
à une conversation voix opérationnelle. Il inclut les trois modes de déploiement : **Python local**,
**Docker Compose** et **VPS avec Dokploy**.

---

## Table des matières

1. [Comment ça fonctionne (vue d'ensemble)](#1-comment-ça-fonctionne-vue-densemble)
2. [Prérequis](#2-prérequis)
3. [Étape 1 — Télécharger les modèles](#3-étape-1--télécharger-les-modèles)
4. [Étape 2 — Installer les binaires](#4-étape-2--installer-les-binaires)
5. [Étape 3 — Configurer LiveKit](#5-étape-3--configurer-livekit)
6. [Runtime A — Agent Python local (développement)](#6-runtime-a--agent-python-local-développement)
7. [Runtime B — Docker Compose (recommandé)](#7-runtime-b--docker-compose-recommandé)
8. [Mode offline (0 cloud, 100% local)](#8-mode-offline-0-cloud-100-local)
9. [Mode Mistral](#9-mode-mistral)
10. [Interface web](#10-interface-web)
11. [Bot Telegram](#11-bot-telegram)
12. [Capacités agentiques (outils & MCP)](#12-capacités-agentiques-outils--mcp)
13. [Mémoire et ingestion de documents](#13-mémoire-et-ingestion-de-documents)
14. [Référence complète des variables d'environnement](#14-référence-complète-des-variables-denvironnement)
15. [Déploiement VPS avec Dokploy](#15-déploiement-vps-avec-dokploy)
16. [Sauvegarde et maintenance](#16-sauvegarde-et-maintenance)
17. [Dépannage](#17-dépannage)

---

## 1. Comment ça fonctionne (vue d'ensemble)

Avant de commencer, voici ce qui se passe quand vous parlez à l'assistant :

```
Votre voix
  → LiveKit (transport WebRTC)
    → Silero VAD (détecte le début/fin de parole)
      → whisper.cpp (transcrit la parole en texte)
        → LLM (OpenAI, Mistral ou llama.cpp — génère une réponse)
          → Piper TTS (convertit la réponse en audio)
            → LiveKit (renvoie l'audio vers vous)
```

Pour le chat texte et Telegram, le flux est différent :

```
Navigateur / Telegram
  → POST /api/chat ou /api/telegram/message
    → LightRAG (récupère le contexte mémorisé)
      → LLM (génère une réponse)
        → Réponse JSON / push Telegram
```

### Tableau des 7 services Docker

| Service | Rôle | Port | Dépend de |
|---------|------|------|-----------|
| `postgres` | Base de données (mémoire + historique) | 5432 | — |
| `whisper` | Serveur STT (whisper.cpp) | 8080 | — |
| `agent` | Worker LiveKit (voix) | — | postgres, whisper |
| `api` | API REST FastAPI | 8000 | postgres, whisper |
| `frontend` | Interface web (nginx) | 3000 | api |
| `telegram` | Bot Grammy.js | 8001 | api |
| `llama` | LLM local (offline uniquement) | 8081 | — |

En Docker Compose, tous ces services démarrent automatiquement dans les conteneurs.

---

## 2. Prérequis

### Requis sur tous les runtimes

- **macOS Apple Silicon (M1/M2/M3)** OU **Linux x86_64 (Ubuntu 22.04+)**
  - macOS bénéficie de l'accélération Metal GPU pour whisper.cpp et llama.cpp
- **12 GB d'espace disque minimum** (modèles + images Docker)
- **Git** et **curl** (pré-installés sur macOS et Ubuntu)
- **Homebrew** (macOS) — installer depuis [brew.sh](https://brew.sh) si absent

### Pour le runtime Python local

- Python 3.11 ou supérieur :
  ```bash
  brew install python@3.11   # macOS
  # ou
  sudo apt install python3.11 python3.11-venv   # Ubuntu
  ```

### Pour Docker Compose (recommandé)

- **Docker Desktop** (macOS) ou **Docker Engine + Docker Compose** (Linux)
  - macOS : télécharger depuis [docker.com](https://www.docker.com/products/docker-desktop/)
  - Linux : `curl -fsSL https://get.docker.com | sh`
- **Allouer au moins 4 GB de RAM à Docker Desktop** (Docker Desktop → Settings → Resources)
- S'assurer que Docker Desktop est **en cours d'exécution** avant de continuer

### Services externes

- **LiveKit** — cloud ([livekit.io](https://livekit.io)) OU local (`brew install livekit`)
- **Clé API OpenAI** (mode `online`) OU **Clé API Mistral** (mode `mistral`)
  - Les deux sont des API cloud payantes au token utilisé
- **Token Telegram** via `@BotFather` (optionnel — uniquement pour le bot Telegram)

---

## 3. Étape 1 — Télécharger les modèles

L'assistant a besoin de plusieurs fichiers de modèles. Tous vont dans le dossier `models/` à la
racine du projet. **Ce dossier est partagé par tous les runtimes** (local et Docker).

```bash
# Créer le dossier models s'il n'existe pas
mkdir -p models
```

### 3.1 Modèle Whisper (STT — reconnaissance vocale)

Ce modèle est chargé par le serveur whisper.cpp. La variante `large-q5_0` offre le meilleur
équilibre qualité/vitesse sur Apple Silicon.

```bash
curl -L -o models/ggml-large-q5_0.bin \
  "https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-large-q5_0.bin"
```

> **Machine moins puissante ?** Utilisez le modèle `medium` (~1,5 GB → ~470 MB) :
> ```bash
> curl -L -o models/ggml-medium.bin \
>   "https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-medium.bin"
> ```
> Puis configurez `WHISPER_MODEL=models/ggml-medium.bin` dans votre `.env`.

### 3.2 Modèle Piper (TTS — synthèse vocale)

Piper nécessite **deux fichiers** pour chaque voix : le modèle (`.onnx`) et le fichier de
configuration (`.onnx.json`). Les deux doivent être présents — l'un sans l'autre provoque un
audio haché ou robotique.

```bash
curl -L -o models/en_US-lessac-medium.onnx \
  "https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/lessac/medium/en_US-lessac-medium.onnx"

curl -L -o models/en_US-lessac-medium.onnx.json \
  "https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/lessac/medium/en_US-lessac-medium.onnx.json"
```

> **Autre voix ?** Parcourez les voix disponibles sur [rhasspy/piper-voices](https://huggingface.co/rhasspy/piper-voices).
> Téléchargez la paire `.onnx` + `.onnx.json` de la voix choisie dans `models/`, puis mettez à
> jour `PIPER_MODEL` dans votre `.env`.

### 3.3 Modèle LLM (mode offline uniquement)

Nécessaire uniquement si vous souhaitez fonctionner **sans internet** (`MODE=offline`). Ignorez
cette section pour le mode online ou mistral.

Téléchargez n'importe quel modèle au format GGUF. Mistral 7B est un bon point de départ :

```bash
# Exemple — Mistral 7B Q4_K_M (4,1 GB)
curl -L -o models/model.gguf \
  "https://huggingface.co/TheBloke/Mistral-7B-Instruct-v0.2-GGUF/resolve/main/mistral-7b-instruct-v0.2.Q4_K_M.gguf"
```

> Le fichier doit s'appeler `model.gguf` OU vous devez mettre à jour la variable `LLAMA_MODEL`
> dans `docker-compose.yml` (Docker) ou passer `--model` au démarrage de `llama-server`
> manuellement.

### Structure finale du dossier `models/`

```
models/
├── ggml-large-q5_0.bin            ← modèle STT whisper
├── en_US-lessac-medium.onnx       ← modèle TTS piper
├── en_US-lessac-medium.onnx.json  ← config TTS piper (obligatoire !)
└── model.gguf                     ← modèle LLM (mode offline uniquement)
```

---

## 4. Étape 2 — Installer les binaires

> **Utilisateurs Docker Compose : ignorez cette section.** Les Dockerfiles compilent
> `whisper-server` et `llama-server` depuis les sources automatiquement. Le binaire Piper est
> également intégré dans le conteneur agent.

Pour le runtime local Python, vous avez besoin de deux binaires sur votre machine.

### 4.1 whisper-server

#### macOS (Apple Silicon — avec accélération Metal)

```bash
# Cloner et compiler
git clone https://github.com/ggml-org/whisper.cpp
cd whisper.cpp
cmake -B build -DWHISPER_BUILD_SERVER=ON -DWHISPER_METAL=ON
cmake --build build -j$(sysctl -n hw.logicalcpu)

# Copier le binaire dans le PATH
sudo cp build/bin/whisper-server /usr/local/bin/whisper-server
cd ..
```

#### Linux (x86_64 — sans Metal)

```bash
git clone https://github.com/ggml-org/whisper.cpp
cd whisper.cpp
cmake -B build -DWHISPER_BUILD_SERVER=ON
cmake --build build -j$(nproc)

sudo cp build/bin/whisper-server /usr/local/bin/whisper-server
cd ..
```

Vérifier que ça fonctionne :
```bash
whisper-server --help
```

### 4.2 Piper TTS (binaire pré-compilé)

Pas de compilation nécessaire — téléchargez directement le binaire pré-compilé :

#### macOS Apple Silicon (aarch64)

```bash
curl -L -o /tmp/piper.tar.gz \
  "https://github.com/rhasspy/piper/releases/download/2023.11.14-2/piper_macos_aarch64.tar.gz"
tar -xzf /tmp/piper.tar.gz -C /tmp
sudo cp /tmp/piper/piper /usr/local/bin/piper
chmod +x /usr/local/bin/piper
```

#### Linux x86_64

```bash
curl -L -o /tmp/piper.tar.gz \
  "https://github.com/rhasspy/piper/releases/download/2023.11.14-2/piper_linux_x86_64.tar.gz"
tar -xzf /tmp/piper.tar.gz -C /tmp
sudo cp /tmp/piper/piper /usr/local/bin/piper
chmod +x /usr/local/bin/piper
```

Vérifier que ça fonctionne :
```bash
echo "Bonjour" | piper --model models/en_US-lessac-medium.onnx --output-raw | head -c 100
```

> Vous devriez voir des caractères binaires illisibles — c'est l'audio PCM brut. Piper fonctionne.

### 4.3 llama-server (mode offline uniquement)

#### macOS (avec Metal)

```bash
git clone https://github.com/ggml-org/llama.cpp
cd llama.cpp
cmake -B build -DCMAKE_BUILD_TYPE=Release -DLLAMA_METAL=ON
cmake --build build -j$(sysctl -n hw.logicalcpu)

sudo cp build/bin/llama-server /usr/local/bin/llama-server
cd ..
```

#### Linux (sans Metal)

```bash
git clone https://github.com/ggml-org/llama.cpp
cd llama.cpp
cmake -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build -j$(nproc)

sudo cp build/bin/llama-server /usr/local/bin/llama-server
cd ..
```

---

## 5. Étape 3 — Configurer LiveKit

L'agent se connecte à une room LiveKit pour recevoir l'audio de votre microphone et renvoyer la
voix synthétisée. Vous avez besoin d'un serveur LiveKit.

### Option A — LiveKit Cloud (le plus simple, compte requis)

1. S'inscrire sur [cloud.livekit.io](https://cloud.livekit.io)
2. Créer un projet — vous obtenez une URL WebSocket, une clé API et un secret
3. Copier ces valeurs dans votre `.env` :
   ```dotenv
   LIVEKIT_URL=wss://votre-projet.livekit.cloud
   LIVEKIT_API_KEY=APIxxxxxxxxxx
   LIVEKIT_API_SECRET=votre_secret
   ```

> **Gratuit** jusqu'à 100 participants/mois. Aucun serveur à gérer.

### Option B — Serveur local dev (aucun compte nécessaire)

```bash
# Installation (macOS)
brew install livekit

# Démarrage (utilise les identifiants par défaut : key=devkey, secret=secret)
livekit-server --dev
```

Ce serveur écoute sur `ws://localhost:7880`. Le fichier `.env.example` est préconfiguré pour cette
option.

> ⚠️ **Attention :** En production (VPS), utilisez `wss://` (WebSocket sécurisé). Le protocole
> `ws://` non chiffré est refusé par les navigateurs pour les connexions WebRTC en contexte HTTPS.

---

## 6. Runtime A — Agent Python local (développement)

Ce mode offre les meilleures performances sur Apple Silicon grâce à l'accélération Metal.

### 6.1 Créer et activer un environnement virtuel

```bash
python3 -m venv .venv
source .venv/bin/activate
```

### 6.2 Installer les dépendances Python

```bash
pip install -r requirements.txt
```

Ceci installe LiveKit Agents, Silero VAD (avec PyTorch), le SDK OpenAI, aiohttp, et toutes les
dépendances.

> Le premier téléchargement peut prendre quelques minutes car PyTorch est volumineux (~300 MB).

### 6.3 Configurer l'environnement

```bash
cp .env.example .env
```

Ouvrir `.env` et renseigner les valeurs requises :

```dotenv
MODE=online                           # garder "online" pour commencer
LIVEKIT_URL=ws://localhost:7880       # ou votre URL LiveKit Cloud
LIVEKIT_API_KEY=devkey
LIVEKIT_API_SECRET=secret

OPENAI_API_KEY=sk-...                 # coller votre clé OpenAI ici

PIPER_BINARY=piper                    # ou chemin absolu : /usr/local/bin/piper
PIPER_MODEL=models/en_US-lessac-medium.onnx

WHISPER_URL=http://localhost:8080
WHISPER_MODEL=models/ggml-large-q5_0.bin
```

Laisser le reste par défaut pour l'instant.

### 6.4 Démarrer les services (5 terminaux séparés)

**Terminal 1 — Serveur LiveKit dev :**
```bash
livekit-server --dev
```

Sortie attendue :
```
INFO LiveKit server starting
INFO Listening on :7880 (WebSocket)
```

**Terminal 2 — Serveur whisper.cpp :**
```bash
whisper-server -m models/ggml-large-q5_0.bin --host 0.0.0.0 --port 8080
```

> Attendre la ligne `server listening at 0.0.0.0:8080` avant de continuer.

**Terminal 3 — L'agent :**
```bash
source .venv/bin/activate
python -m server.agent start
```

Sortie attendue :
```
INFO [server.agent] Agent starting (mode=online)
INFO [server.vad] Loading Silero VAD
INFO [server.tts] Piper process started (pid=12345)
INFO [server.agent] Session started, generating greeting
```

**Terminal 4 — L'API REST :**
```bash
source .venv/bin/activate
uvicorn server.api:app --reload --host 0.0.0.0 --port 8000
```

**Terminal 5 — Le frontend (développement) :**
```bash
cd frontend
bun install
bun dev
```

Ouvrir `http://localhost:5173` dans le navigateur.

> Le serveur Vite redirige automatiquement les requêtes `/api/` vers `localhost:8000`
> (configuré dans `vite.config.ts`).

---

## 7. Runtime B — Docker Compose (recommandé)

Docker Compose lance tous les services dans des conteneurs — plus besoin d'installer
`whisper-server`, `llama-server` ou de gérer les dépendances système. Le dossier `models/`
de votre machine est **monté en volume read-only** dans les conteneurs.

### 7.1 Configurer le fichier `.env`

```bash
cp .env.example .env
```

Renseigner les valeurs minimales dans `.env` :

```dotenv
MODE=online
LIVEKIT_URL=wss://votre-projet.livekit.cloud   # ou ws://host.docker.internal:7880 pour LiveKit local
LIVEKIT_API_KEY=votre_cle
LIVEKIT_API_SECRET=votre_secret
OPENAI_API_KEY=sk-...
POSTGRES_PASSWORD=un-mot-de-passe-fort
```

> **LiveKit local avec Docker :** Si vous lancez `livekit-server --dev` sur votre Mac et voulez
> que les conteneurs Docker s'y connectent, utilisez `ws://host.docker.internal:7880`. Le
> hostname spécial `host.docker.internal` résout vers votre Mac depuis l'intérieur des conteneurs.

> **Note :** Vous n'avez pas besoin de définir `WHISPER_URL` ou `LLAMA_URL` — Docker Compose les
> écrase automatiquement pour utiliser les noms de conteneurs (`http://whisper:8080`,
> `http://llama:8081`).

### 7.2 Premier build (compilation des images)

Cette étape compile whisper.cpp et l'environnement Python. Elle ne s'exécute qu'une seule fois
(ou quand vous modifiez un Dockerfile).

```bash
docker compose build
```

> Ce build peut prendre **10–20 minutes** lors du premier lancement car il compile whisper.cpp
> depuis les sources. Les exécutions suivantes sont rapides grâce au cache de couches Docker.

### 7.3 Démarrer les services

```bash
docker compose up
```

Ou en arrière-plan :
```bash
docker compose up -d
```

Docker Compose va :
1. Démarrer le conteneur `postgres` et attendre que son healthcheck soit OK
2. Démarrer le conteneur `whisper` et attendre que son healthcheck soit OK
3. Démarrer `agent` et `api` (qui dépendent des deux précédents)
4. Démarrer `frontend` (qui dépend de `api`)
5. Démarrer `telegram` si `TELEGRAM_BOT_TOKEN` est défini

### 7.4 Vérifier la santé des services

```bash
docker compose ps
```

Tous les services doivent afficher `healthy` ou `running` :
```
NAME         STATUS          PORTS
postgres     healthy         0.0.0.0:5432->5432/tcp
whisper      healthy         0.0.0.0:8080->8080/tcp
agent        running         —
api          healthy         0.0.0.0:8000->8000/tcp
frontend     running         0.0.0.0:3000->80/tcp
telegram     running         0.0.0.0:8001->8001/tcp
```

### 7.5 Accès aux services

| Service | URL locale |
|---------|-----------|
| Interface web | `http://localhost:3000` |
| API REST | `http://localhost:8000` |
| Health check | `http://localhost:8000/api/health` |
| Whisper STT | `http://localhost:8080` |
| PostgreSQL | `localhost:5432` |

### 7.6 Arrêt

```bash
# Arrêt simple (les données PostgreSQL et LightRAG persistent via les volumes Docker)
docker compose down

# Arrêt + suppression des volumes (ATTENTION : efface toute la mémoire et l'historique)
docker compose down -v
```

---

## 8. Mode offline (0 cloud, 100% local)

Le mode offline remplace l'API OpenAI par un serveur llama.cpp local. Tous les autres
composants (Silero VAD, whisper.cpp, Piper) tournent déjà localement — en mode offline,
**aucune donnée ne quitte votre machine**.

### Ce qui change en mode offline

| Composant | Mode online | Mode offline |
|-----------|-------------|--------------|
| LLM | API OpenAI | llama.cpp (`/v1/chat/completions`) |
| STT | whisper.cpp (local) | whisper.cpp (local) — inchangé |
| TTS | Piper (local) | Piper (local) — inchangé |
| VAD | Silero (local) | Silero (local) — inchangé |

### Mode offline — Python local

```bash
# Terminal 1 — LiveKit
livekit-server --dev

# Terminal 2 — whisper-server
whisper-server -m models/ggml-large-q5_0.bin --host 0.0.0.0 --port 8080

# Terminal 3 — llama-server
llama-server -m models/model.gguf --host 0.0.0.0 --port 8081 --ctx-size 4096

# Terminal 4 — Agent
source .venv/bin/activate
MODE=offline python -m server.agent start
```

Ou définir `MODE=offline` dans `.env` de manière permanente.

### Mode offline — Docker Compose

```bash
# S'assurer que MODE=offline est dans .env
docker compose --profile offline up
```

Le service `llama` a un **temps de démarrage plus long** (jusqu'à 60 secondes) car il charge
un grand modèle en mémoire. Le conteneur `agent` attend automatiquement qu'il soit prêt.

> ⚠️ **Attention :** Le mode offline sur VPS CPU-only n'est pas recommandé — la latence peut
> atteindre 10–30 secondes par token. Préférez `MODE=online` ou `MODE=mistral` sur VPS.

---

## 9. Mode Mistral

Le mode Mistral utilise [Mistral AI](https://mistral.ai) comme LLM au lieu d'OpenAI. C'est
une **API cloud** — aucun téléchargement de modèle, aucun binaire supplémentaire, aucun GPU
requis. L'API Mistral est compatible OpenAI, l'agent utilise le même code avec un endpoint
et une clé différents.

### Pourquoi Mistral ?

- **Coût** : Les modèles Mistral sont généralement moins chers que GPT-4
- **Vitesse** : Mistral Small et Medium ont une faible latence, adaptée à la voix
- **Confidentialité** : Alternative si vous ne souhaitez pas envoyer des données à OpenAI
- **Ancrage EU / RGPD** : Mistral est une entreprise française, données hébergées en Europe

### Modèles disponibles

| Nom du modèle | Vitesse | Qualité | Recommandé pour |
|---------------|---------|---------|-----------------|
| `mistral-small-latest` | Rapide | Bonne | Assistant vocal général (recommandé) |
| `mistral-medium-latest` | Moyen | Meilleure | Conversations plus nuancées |
| `mistral-large-latest` | Plus lent | Meilleure | Raisonnement complexe |

### Configuration

1. **Obtenir une clé API Mistral** — s'inscrire sur [console.mistral.ai](https://console.mistral.ai),
   aller dans **API Keys**, créer une nouvelle clé.

2. **Mettre à jour `.env`** :
   ```dotenv
   MODE=mistral
   MISTRAL_API_KEY=votre-cle-mistral-ici
   MISTRAL_MODEL=mistral-small-latest
   ```

   Vous n'avez **pas** besoin de `OPENAI_API_KEY` en mode Mistral.

3. **Démarrer l'agent normalement** — aucun autre changement :
   ```bash
   # Python local
   python -m server.agent start

   # Docker Compose (Mistral est une API cloud — pas de conteneur supplémentaire)
   docker compose up
   ```

   Vérifier dans les logs :
   ```
   INFO [server.agent] Agent starting (mode=mistral)
   INFO [server.llm] LLM mode: mistral (mistral-small-latest)
   ```

> **Note :** Contrairement au mode offline, le mode Mistral nécessite une connexion internet.
> Il évite uniquement OpenAI.

---

## 10. Interface web

### 10.1 Accès

| Mode | URL |
|------|-----|
| Docker Compose | `http://localhost:3000` |
| Développement (bun dev) | `http://localhost:5173` |
| Production VPS | `https://frontend.votre-domaine.com` |

### 10.2 Chat texte

- Saisir un message dans la zone de texte en bas de l'écran
- Appuyer sur **Entrée** ou cliquer le bouton d'envoi
- La réponse s'affiche en markdown (titres, listes, code, etc.)
- Chaque échange est sauvegardé automatiquement dans PostgreSQL + LightRAG

### 10.3 Gestion des sessions

- **Créer une session** : cliquer le bouton **+** dans la sidebar gauche
- **Changer de session** : cliquer sur le nom de session dans la sidebar
- **Effacer une session** : cliquer l'icône poubelle à côté du nom de session
- Chaque session maintient son propre contexte mémorisé

### 10.4 Mode sombre

- Cliquer le bouton soleil/lune en haut à droite pour basculer entre mode clair et sombre

### 10.5 Conversation vocale

1. Cliquer le **bouton microphone** dans l'interface
2. Le navigateur demande l'**autorisation d'accès au microphone** — accepter
3. Attendre l'indicateur **"Agent connected"** (point vert) — indique que l'agent LiveKit est prêt
4. **Parler** — le VAD Silero détecte automatiquement quand vous parlez/vous taisez
5. **Couper la parole** (barge-in) — parlez pendant que l'agent parle pour l'interrompre
6. **Déconnecter** — cliquer le bouton X pour fermer la connexion vocale

### 10.6 Ingérer un document via l'interface web

Utiliser curl ou Postman (pas encore dans l'UI) :

```bash
# Ingérer un fichier PDF
curl -X POST http://localhost:8000/api/ingest \
  -F "file=@mon-document.pdf"

# Ingérer une URL
curl -X POST "http://localhost:8000/api/ingest?url=https://exemple.com/article"
```

Le document est indexé en arrière-plan dans LightRAG et sera utilisé dans les conversations
suivantes pour enrichir le contexte.

---

## 11. Bot Telegram

### 11.1 Créer le bot via @BotFather

```
1. Ouvrir Telegram, chercher @BotFather
2. Envoyer la commande /newbot
3. Choisir un nom d'affichage (ex : "Mon Assistant IA")
4. Choisir un username unique se terminant par "bot" (ex : "monassistant_bot")
5. BotFather renvoie le token : 123456789:ABCdefGHIjklMNO...
6. Copier ce token
```

### 11.2 Configurer `.env`

```dotenv
TELEGRAM_BOT_TOKEN=123456789:ABCdefGHIjklMNO...
```

### 11.3 Démarrer le service Telegram

```bash
# Docker Compose (démarre automatiquement si TELEGRAM_BOT_TOKEN est défini)
docker compose up telegram

# Vérifier les logs
docker compose logs -f telegram
```

Sortie attendue :
```
INFO Bot started, listening for messages
INFO Push server listening on :8001
```

### 11.4 Commandes disponibles dans le bot

| Commande | Description |
|----------|-------------|
| `/start` | Initialise le bot et affiche un message de bienvenue |
| `/clear` | Efface l'historique de conversation de la session Telegram |

### 11.5 Envoyer un message texte

Envoyer n'importe quel texte au bot → l'API reçoit le message → LLM génère une réponse → la
réponse est poussée automatiquement vers votre chat Telegram.

### 11.6 Envoyer un message vocal

Envoyer un message vocal dans Telegram :
1. Telegram envoie le fichier audio au bot
2. Le bot le transmet à `/api/transcribe` (whisper.cpp)
3. Le texte transcrit est envoyé à `/api/telegram/message`
4. La réponse LLM est renvoyée dans le chat Telegram

### 11.7 Architecture du flux Telegram

```
Utilisateur (Telegram)
  → Grammy.js bot (:8001)
    → POST /api/telegram/message (FastAPI :8000)
      → LightRAG (contexte mémorisé)
        → LLM (génère la réponse)
          → POST /push → Grammy.js bot
            → Telegram API → Utilisateur
```

---

## 12. Capacités agentiques (outils & MCP)

### 12.1 Outils intégrés

L'agent dispose d'outils qu'il invoque automatiquement selon la question posée :

| Outil | Ce qu'il fait | Exemple de question |
|-------|--------------|---------------------|
| `get_current_datetime` | Retourne la date et heure UTC courante | "Quelle heure est-il ?" / "Quel jour sommes-nous ?" |
| `web_search` | Recherche DuckDuckGo (JSON, sans publicités) | "Cherche les dernières news sur l'IA" |
| `calculate` | Évalue une expression mathématique (AST sécurisé) | "Combien font 1024 * 768 / 3 ?" |
| `browse_url` | Navigation web avec Playwright (headless) | "Résume le contenu de https://..." |
| `extract_page_data` | Extraction de données CSS depuis une page | "Extrais les titres H1 de https://..." |

Ces outils sont enregistrés automatiquement — aucune configuration nécessaire.

### 12.2 Connecter un serveur MCP

MCP (Model Context Protocol) permet d'étendre l'agent avec des outils externes. Pour connecter
un serveur MCP :

1. Démarrer le serveur MCP externe (ex : serveur HTTP sur `http://mon-mcp:3000`)

2. Ajouter son URL dans `.env` :
   ```dotenv
   MCP_SERVER_URLS=http://mon-mcp:3000
   ```

   Pour plusieurs serveurs (séparés par des virgules) :
   ```dotenv
   MCP_SERVER_URLS=http://mcp1:3000,http://mcp2:4000
   ```

3. Redémarrer l'agent — les outils MCP sont chargés automatiquement au démarrage :
   ```bash
   docker compose restart agent
   ```

---

## 13. Mémoire et ingestion de documents

### 13.1 Fonctionnement de LightRAG

L'assistant utilise **LightRAG** pour sa mémoire à long terme : un graphe de connaissances
combinant une base vectorielle (pour la similarité sémantique) et un graphe de relations entre
entités (Apache AGE dans PostgreSQL). Concrètement :

- Chaque message est indexé → les éléments importants sont extraits et reliés dans le graphe
- Lors d'une question, LightRAG récupère le contexte le plus pertinent (hybride vecteur + graphe)
- Si PostgreSQL n'est pas disponible, LightRAG bascule sur un stockage fichier local (`./lightrag_data`)

### 13.2 Ingérer un fichier PDF

```bash
curl -X POST http://localhost:8000/api/ingest \
  -F "file=@mon-document.pdf"
```

Formats supportés : **PDF**, **TXT**, **MD**.

### 13.3 Ingérer une URL

```bash
curl -X POST "http://localhost:8000/api/ingest?url=https://exemple.com/article"
```

L'ingestion s'exécute en arrière-plan. La réponse immédiate confirme la mise en queue :
```json
{"status": "queued", "source": "https://exemple.com/article"}
```

### 13.4 Consulter l'historique de conversation

```bash
curl "http://localhost:8000/api/history?session_id=default&limit=20"
```

Remplacer `default` par l'identifiant de session voulu. La réponse est une liste de messages
avec rôles (`user` / `assistant`) et horodatages.

### 13.5 Effacer une session

```bash
curl -X DELETE http://localhost:8000/api/history/default
```

Ceci efface l'historique en mémoire **et** dans PostgreSQL pour la session `default`.

### 13.6 Persistance des données

- **Redémarrer les conteneurs** ne perd pas la mémoire — les données PostgreSQL et LightRAG
  sont stockées dans des **volumes Docker nommés** (`postgres_data`, `lightrag_data`)
- **`docker compose down`** (sans `-v`) conserve les volumes
- **`docker compose down -v`** supprime définitivement tous les volumes

---

## 14. Référence complète des variables d'environnement

Copier `.env.example` vers `.env` et modifier selon vos besoins.

### Agent & Mode

| Variable | Défaut | Requis | Description |
|----------|--------|--------|-------------|
| `MODE` | `online` | Oui | `online` (OpenAI) / `mistral` (Mistral AI) / `offline` (llama.cpp) |

### LiveKit

| Variable | Défaut | Requis | Description |
|----------|--------|--------|-------------|
| `LIVEKIT_URL` | `ws://localhost:7880` | Oui | URL WebSocket du serveur LiveKit |
| `LIVEKIT_API_KEY` | `devkey` | Oui | Clé API LiveKit |
| `LIVEKIT_API_SECRET` | `secret` | Oui | Secret API LiveKit |

### LLM — OpenAI (mode online)

| Variable | Défaut | Requis | Description |
|----------|--------|--------|-------------|
| `OPENAI_API_KEY` | — | Mode online | Clé API OpenAI (depuis platform.openai.com) |
| `LLM_MODEL` | `gpt-4o-mini` | Non | Modèle OpenAI (`gpt-4o`, `gpt-4o-mini`, etc.) |

### LLM — Mistral (mode mistral)

| Variable | Défaut | Requis | Description |
|----------|--------|--------|-------------|
| `MISTRAL_API_KEY` | — | Mode mistral | Clé API Mistral (depuis console.mistral.ai) |
| `MISTRAL_MODEL` | `mistral-small-latest` | Non | Modèle Mistral à utiliser |

### LLM — llama.cpp (mode offline)

| Variable | Défaut | Requis | Description |
|----------|--------|--------|-------------|
| `LLAMA_URL` | `http://localhost:8081` | Mode offline | URL du serveur llama.cpp |

### STT — Whisper

| Variable | Défaut | Requis | Description |
|----------|--------|--------|-------------|
| `WHISPER_URL` | `http://localhost:8080` | Non | URL du serveur whisper.cpp |
| `WHISPER_MODEL` | `models/ggml-large-q5_0.bin` | Non | Chemin vers le fichier de modèle Whisper |

### TTS — Piper

| Variable | Défaut | Requis | Description |
|----------|--------|--------|-------------|
| `PIPER_BINARY` | `piper` | Non | Chemin vers le binaire Piper |
| `PIPER_MODEL` | `models/en_US-lessac-medium.onnx` | Non | Chemin vers le fichier `.onnx` du modèle Piper |

### Mémoire / Contexte

| Variable | Défaut | Requis | Description |
|----------|--------|--------|-------------|
| `MAX_CONTEXT` | `4096` | Non | Nombre maximum de tokens à conserver en mémoire de conversation |
| `SILENCE_THRESHOLD_MS` | `400` | Non | Millisecondes de silence déclenchant la fin de parole (VAD) |

### PostgreSQL

| Variable | Défaut | Requis | Description |
|----------|--------|--------|-------------|
| `POSTGRES_HOST` | `localhost` | Non | Hôte PostgreSQL (Docker : `postgres`) |
| `POSTGRES_PORT` | `5432` | Non | Port PostgreSQL |
| `POSTGRES_USER` | `voiceagent` | Non | Nom d'utilisateur PostgreSQL |
| `POSTGRES_PASSWORD` | `changeme` | **En prod** | Mot de passe PostgreSQL — changer en production ! |
| `POSTGRES_DB` | `voiceagent` | Non | Nom de la base de données |

### LightRAG

| Variable | Défaut | Requis | Description |
|----------|--------|--------|-------------|
| `LIGHTRAG_WORKING_DIR` | `./lightrag_data` | Non | Dossier de stockage LightRAG (fallback fichier) |
| `EMBEDDING_MODEL` | `sentence-transformers/all-MiniLM-L6-v2` | Non | Modèle d'embeddings (local ou OpenAI) |
| `EMBEDDING_DIM` | `384` | Non | Dimension des vecteurs (`384` local, `1536` OpenAI) |

### API

| Variable | Défaut | Requis | Description |
|----------|--------|--------|-------------|
| `API_HOST` | `0.0.0.0` | Non | Interface d'écoute de l'API FastAPI |
| `API_PORT` | `8000` | Non | Port de l'API FastAPI |

### Telegram

| Variable | Défaut | Requis | Description |
|----------|--------|--------|-------------|
| `TELEGRAM_BOT_TOKEN` | — | Bot Telegram | Token obtenu via @BotFather |
| `TELEGRAM_PUSH_URL` | `http://telegram:8001` | Non | URL interne du service de push Telegram |

### MCP

| Variable | Défaut | Requis | Description |
|----------|--------|--------|-------------|
| `MCP_SERVER_URLS` | — | Non | URLs de serveurs MCP séparées par des virgules |

### Frontend (variables de build Vite)

| Variable | Défaut | Requis | Description |
|----------|--------|--------|-------------|
| `VITE_API_URL` | `http://localhost:8000` | **En prod** | URL de l'API (intégrée au build frontend) |
| `VITE_LIVEKIT_URL` | `ws://localhost:7880` | **En prod** | URL LiveKit (intégrée au build frontend) |

> ⚠️ **Attention :** `VITE_API_URL` et `VITE_LIVEKIT_URL` sont **intégrées dans le code
> JavaScript au moment du build**. En production, elles doivent pointer sur vos vrais domaines
> HTTPS/WSS avant le premier `docker compose build`.

---

## 15. Déploiement VPS avec Dokploy

### 15.1 Spécifications VPS recommandées

```
┌─────────────────────────────────────────────────────────────┐
│ Configuration MINIMALE (usage personnel léger)              │
│   CPU     : 4 vCPU x86_64                                  │
│   RAM     : 8 GB                                            │
│   Disque  : 60 GB SSD                                       │
│   Réseau  : 100 Mbps                                        │
│   Coût    : ~9–25 €/mois                                    │
│   Exemple : Hetzner CX32, OVH B2-15                        │
├─────────────────────────────────────────────────────────────┤
│ Configuration RECOMMANDÉE (usage quotidien + LightRAG)      │
│   CPU     : 8 vCPU                                          │
│   RAM     : 16 GB                                           │
│   Disque  : 100 GB SSD NVMe                                 │
│   Réseau  : 200 Mbps                                        │
│   Coût    : ~30–50 €/mois                                   │
│   Exemple : Hetzner CCX23, Scaleway DEV1-XL                │
├─────────────────────────────────────────────────────────────┤
│ Configuration MODE OFFLINE (llama.cpp CPU sur VPS)          │
│   ⚠️  Déconseillé — latence ~10–30 s/token CPU-only        │
│   Préférer MODE=online ou MODE=mistral sur VPS              │
│   Si nécessaire : 32 GB RAM, 8 vCPU, 150 GB                │
└─────────────────────────────────────────────────────────────┘
```

### Fournisseurs recommandés

| Fournisseur | Région | RGPD | VPS recommandé | Prix indicatif |
|-------------|--------|------|----------------|----------------|
| Hetzner Cloud | EU (DE/FI) | Oui | CX32 (4 vCPU, 8 GB) | ~9 €/mois |
| OVHcloud | FR/EU | Oui | B2-15 (4 vCPU, 15 GB) | ~20 €/mois |
| Scaleway | FR | Oui | DEV1-XL (4 vCPU, 12 GB) | ~22 €/mois |
| DigitalOcean | US/EU | Partiel | Droplet 4 vCPU 8 GB | ~28 $/mois |
| Vultr | US/EU | Partiel | High Freq 4 vCPU 8 GB | ~24 $/mois |

### 15.2 Préparer le serveur (Ubuntu 22.04 LTS)

```bash
# Connexion SSH initiale
ssh root@votre-ip

# Mise à jour du système
apt update && apt upgrade -y

# Créer un utilisateur non-root
adduser deploy
usermod -aG sudo deploy

# Copier votre clé SSH pour l'utilisateur deploy
mkdir -p /home/deploy/.ssh
cp ~/.ssh/authorized_keys /home/deploy/.ssh/
chown -R deploy:deploy /home/deploy/.ssh
chmod 700 /home/deploy/.ssh
chmod 600 /home/deploy/.ssh/authorized_keys

# Se connecter désormais avec l'utilisateur deploy
ssh deploy@votre-ip
```

### 15.3 Installer Dokploy

```bash
# Commande officielle (installe Docker + Dokploy en une seule commande)
curl -sSL https://dokploy.com/install.sh | sh
```

- Dokploy installe automatiquement Docker et démarre son panneau de contrôle
- Le panneau Dokploy écoute sur le **port 3000** du VPS
- Accéder à : `http://votre-ip:3000`
- Créer le compte administrateur lors du premier accès (email + mot de passe)

### 15.4 Configurer le DNS

Chez votre registrar ou hébergeur DNS, ajouter les enregistrements A suivants :

```
frontend.votre-domaine.com   A   votre-ip
api.votre-domaine.com        A   votre-ip
```

> **Note :** Dokploy utilise Traefik comme reverse proxy. Les certificats TLS Let's Encrypt
> sont gérés **automatiquement** — aucune configuration manuelle nécessaire.

### 15.5 Transférer les modèles sur le VPS

Depuis votre machine locale, copier le dossier `models/` sur le VPS :

```bash
# Créer le dossier de destination sur le VPS
ssh deploy@votre-ip "mkdir -p /opt/voice-agent/models"

# Transférer les modèles (rsync avec barre de progression)
rsync -avz --progress models/ deploy@votre-ip:/opt/voice-agent/models/
```

Vérifier que les fichiers sont bien présents sur le VPS :
```bash
ssh deploy@votre-ip "ls -lh /opt/voice-agent/models/"
```

### 15.6 Créer le projet dans Dokploy

1. Ouvrir `http://votre-ip:3000` → Se connecter avec votre compte admin
2. Cliquer **Projects** → **New Project** → Saisir un nom (ex : "voice-agent")
3. Dans le projet, cliquer **Add Service** → **Docker Compose**
4. Connecter votre dépôt Git :
   - Cliquer **Connect GitHub** ou **Connect GitLab** pour l'authentification OAuth
   - OU saisir l'URL du repo directement si le repo est public
5. Choisir la **branche** : `main`
6. Spécifier le **fichier Compose** : `docker-compose.yml`

### 15.7 Configurer les variables d'environnement dans Dokploy

Dans l'onglet **Environment** du service, saisir toutes les variables :

```
MODE=online
LIVEKIT_URL=wss://votre-projet.livekit.cloud
LIVEKIT_API_KEY=APIxxxxxxxxxxxxxxxxx
LIVEKIT_API_SECRET=xxxxxxxxxxxxxxxxxxxxxxxxx
OPENAI_API_KEY=sk-...
POSTGRES_PASSWORD=un-mot-de-passe-tres-fort-ici
VITE_API_URL=https://api.votre-domaine.com
VITE_LIVEKIT_URL=wss://votre-projet.livekit.cloud
TELEGRAM_BOT_TOKEN=123456789:ABCdef...
```

> ⚠️ **Attention :** `VITE_API_URL` et `VITE_LIVEKIT_URL` sont intégrées au code JavaScript
> **au moment du build**. Si vous les changez après le premier build, vous devez rebuilder le
> service frontend (bouton **Rebuild** dans Dokploy).

### 15.8 Monter le dossier models comme volume

Dans Dokploy → onglet **Volumes** du service → **Add Volume** :

| Champ | Valeur |
|-------|--------|
| Source (hôte) | `/opt/voice-agent/models` |
| Destination (conteneur) — service `agent` | `/app/models` |
| Destination (conteneur) — service `api` | `/app/models` |
| Destination (conteneur) — service `whisper` | `/models` |
| Destination (conteneur) — service `llama` | `/models` |
| Mode | `Read-only` |

### 15.9 Configurer les domaines dans Dokploy

Pour chaque service exposé, aller dans l'onglet **Domains** :

| Service | Domaine | TLS |
|---------|---------|-----|
| `frontend` | `frontend.votre-domaine.com` | Let's Encrypt (automatique) |
| `api` | `api.votre-domaine.com` | Let's Encrypt (automatique) |
| `telegram` | *(pas de domaine public — interne uniquement)* | — |
| `postgres` | *(pas de domaine — interne uniquement)* | — |

### 15.10 Déployer

1. Cliquer **Deploy** dans le panneau Dokploy
2. Suivre les **logs de build en temps réel** dans l'onglet Deployments
3. Premier build : **10–20 minutes** (compilation whisper.cpp depuis les sources)
4. Une fois le déploiement terminé, vérifier :
   ```bash
   curl https://api.votre-domaine.com/api/health
   ```
   Réponse attendue :
   ```json
   {"status": "ok", "timestamp": "2026-02-22T10:00:00+00:00"}
   ```
5. Ouvrir `https://frontend.votre-domaine.com` dans le navigateur

### 15.11 Configurer LiveKit pour la production

#### Option A — LiveKit Cloud (recommandée)

- Utiliser `wss://votre-projet.livekit.cloud` comme `LIVEKIT_URL`
- WebRTC fonctionne depuis n'importe quelle IP client, sans configuration réseau
- Gratuit jusqu'à 100 participants/mois ([livekit.io](https://livekit.io))

#### Option B — LiveKit self-hosted sur le VPS

```bash
# Sur le VPS
docker run -d --name livekit \
  -p 7880:7880 \
  -p 7881:7881/tcp \
  -p 7882:7882/udp \
  livekit/livekit-server --dev
```

- Nécessite l'ouverture des ports UDP (7882) dans le pare-feu VPS
- Plus complexe à configurer pour WebRTC derrière NAT/firewall
- Utiliser `wss://votre-ip:7880` comme `LIVEKIT_URL` (avec certificat)

---

## 16. Sauvegarde et maintenance

### 16.1 Sauvegarder la base de données PostgreSQL

```bash
# Dump complet de la base
docker exec postgres pg_dump -U voiceagent voiceagent > backup-$(date +%Y%m%d).sql

# Vérifier que le dump est valide
wc -l backup-$(date +%Y%m%d).sql
```

### 16.2 Sauvegarder les données LightRAG

```bash
docker run --rm \
  -v voice-agent_lightrag_data:/data \
  -v $(pwd):/backup \
  alpine tar czf /backup/lightrag-$(date +%Y%m%d).tar.gz /data
```

### 16.3 Mettre à jour le projet

```bash
# Tirer les dernières modifications
git pull

# Rebuilder et redémarrer
docker compose up --build -d
```

### 16.4 Surveiller les logs en temps réel

```bash
# Logs de l'agent (LLM, VAD, TTS)
docker compose logs -f agent

# Logs de l'API (requêtes REST, erreurs)
docker compose logs -f api

# Logs de tous les services
docker compose logs -f
```

### 16.5 Redémarrer un service sans downtime

```bash
# Redémarrer uniquement l'API
docker compose restart api

# Redémarrer uniquement l'agent (ex : après modification de .env)
docker compose restart agent
```

### 16.6 Vérifier l'utilisation des ressources

```bash
# Statistiques CPU/RAM des conteneurs en temps réel
docker stats

# Espace disque utilisé par les volumes Docker
docker system df -v
```

---

## 17. Dépannage

### "whisper-server: command not found"

Le binaire `whisper-server` n'est pas dans le PATH. Solutions :
```bash
# Option 1 : lancer avec le chemin complet
/chemin/vers/whisper.cpp/build/bin/whisper-server -m models/ggml-large-q5_0.bin --port 8080

# Option 2 : copier dans /usr/local/bin
sudo cp /chemin/vers/whisper.cpp/build/bin/whisper-server /usr/local/bin/
```

### "piper: command not found"

Le binaire Piper n'est pas dans le PATH. Définir le chemin absolu dans `.env` :
```dotenv
PIPER_BINARY=/Users/votrenom/Downloads/piper/piper
```

### "Connection refused" au démarrage de l'agent

Le serveur whisper n'est pas lancé ou n'écoute pas sur le port 8080. Vérifier :
```bash
curl http://localhost:8080/health
```
Si la commande échoue, démarrer whisper-server en premier.

### Docker : service 'whisper' failed to be healthy

Le fichier modèle Whisper est manquant ou mal nommé. Vérifier :
```bash
ls -lh models/
```
Le fichier `ggml-large-q5_0.bin` doit exister. Si vous avez téléchargé un modèle différent,
mettre à jour `WHISPER_MODEL` dans `docker-compose.yml`.

### Docker build très lent ou échoue

Docker compile whisper.cpp depuis les sources, ce qui prend plusieurs minutes.
Si le build échoue :
- Vérifier que Docker Desktop a au moins **4 GB de RAM** alloués
  (Docker Desktop → Settings → Resources → Memory)
- Essayer un build sans cache :
  ```bash
  docker compose build --no-cache
  ```

### L'agent démarre mais ne répond pas

1. Vérifier qu'un client a rejoint la room LiveKit — l'agent n'est actif qu'en présence d'un participant
2. Consulter les logs de l'agent :
   ```bash
   docker compose logs -f agent
   ```
3. Vérifier que `OPENAI_API_KEY` est valide et a des crédits (mode online)

### Mode Mistral ne répond pas

1. Vérifier que `MODE=mistral` est dans `.env`
2. Vérifier que `MISTRAL_API_KEY` est défini — obtenir sur [console.mistral.ai](https://console.mistral.ai)
3. Vérifier dans les logs la ligne `LLM mode: mistral` — si elle affiche `online`, le `.env` n'est pas chargé correctement
4. Le mode Mistral nécessite une connexion internet

### Chat texte retourne 502

Le service `api` n'est pas encore "healthy" ou l'appel LLM a échoué. Vérifier :
```bash
docker compose logs api | tail -20
curl http://localhost:8000/api/health
```

### Bot Telegram silencieux

1. Vérifier que `TELEGRAM_BOT_TOKEN` est valide (créer un nouveau token avec @BotFather si besoin)
2. Consulter les logs :
   ```bash
   docker compose logs telegram
   ```
3. Vérifier que le service `api` est healthy (le bot Telegram dépend de l'API)

### Frontend vide ou erreur 404

`VITE_API_URL` est mal configuré — cette variable est **intégrée au build**. Corriger sa valeur
dans `.env` ou les variables Dokploy puis **rebuilder le frontend** :
```bash
docker compose up --build frontend
```

### PostgreSQL connection refused

Le conteneur `postgres` n'est pas encore "healthy". Attendre 20–30 secondes puis réessayer.
Vérifier son état :
```bash
docker compose ps postgres
docker compose logs postgres | tail -10
```

### Audio haché ou robotique

Le fichier `.onnx.json` est manquant dans `models/`. Vérifier :
```bash
ls -lh models/*.onnx*
```
Les deux fichiers `en_US-lessac-medium.onnx` et `en_US-lessac-medium.onnx.json` doivent
être présents. Télécharger le `.onnx.json` si absent (section 3.2).

### Barge-in inefficace (l'agent parle par-dessus vous)

Baisser le seuil de détection VAD dans `.env` :
```dotenv
SILENCE_THRESHOLD_MS=250
```
Redémarrer l'agent après modification :
```bash
docker compose restart agent
```

### Erreur "VITE_API_URL must be set" au build

Cette variable est requise en production. S'assurer qu'elle est définie avant le build :
```bash
# Dans .env
VITE_API_URL=https://api.votre-domaine.com

# Puis rebuilder
docker compose build frontend
```
