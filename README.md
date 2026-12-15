# StudyPilot AI

Application d'apprentissage **React + Django**, avec Groq comme moteur IA
exclusif. Les cours et résultats sont liés au compte de l'étudiant ; aucune
requête du navigateur n'est envoyée directement à Groq.

## Démarrage local

Prérequis : Python 3.12+, Node.js 20+ et une clé Groq valide.

**OCR local (PDF scannés/images, gratuit)** : les pages sans couche texte
sont reconnues automatiquement avec Tesseract (limité aux pages qui en ont
besoin, en parallèle), en français, anglais et arabe selon la langue du
cours. Installation système :

```bash
sudo apt-get install -y tesseract-ocr tesseract-ocr-fra tesseract-ocr-eng tesseract-ocr-ara poppler-utils
```

Emplacements non standards : `TESSERACT_CMD` (chemin du binaire) et
`TESSDATA_PREFIX` (dossier des données). Les pages illisibles sont
signalées explicitement dans le texte du cours — jamais inventées.

Depuis la racine du dépôt, `./start.sh` démarre tout (worker backend,
Django sur le port 8000 et Vite sur le port 5173) et installe
automatiquement les dépendances manquantes sur un checkout propre
(virtualenv `backend/.venv` + `pip install`, puis `npm ci` dans
`frontend/`). Sans `backend/.env`, l'application démarre en mode
démonstration.

Installation manuelle équivalente :

```bash
cd backend
python -m venv .venv
.venv/bin/pip install -r requirements.txt
```

Modifiez **`backend/.env`** (déjà présent et ignoré par Git), ou copiez
`backend/.env.example` vers `backend/.env` si nécessaire :

```dotenv
GROQ_MODEL=identifiant-d-un-modele-disponible-avec-mode-json
GROQ_BASE_URL=https://api.groq.com/openai/v1
GROQ_MAX_COURSE_CHARS=10000
# Dedicated key per AI feature (backend only; empty = feature unavailable,
# no fallback to another feature's key or to a shared key):
GROQ_API_KEY_COURSE_ANALYSIS=
GROQ_API_KEY_QUIZ_GENERATION=
GROQ_API_KEY_CORRECTIVE_PRACTICE=
GROQ_API_KEY_AI_TUTOR=
GROQ_API_KEY_KNOWLEDGE_DNA=
GROQ_API_KEY_MISTAKE_DETECTIVE=
GROQ_API_KEY_TEACH_BACK=
GROQ_API_KEY_EXAM_RESCUE=
GROQ_API_KEY_STUDY_PLAN=
GROQ_API_KEY_RECOMMENDATIONS=
GROQ_API_KEY_QUIZ_EXPLANATION=
GROQ_API_KEY_WEAKNESSES=
GROQ_API_KEY_FOLLOW_UPS=
GROQ_API_KEY_OFFLINE_STUDY_PACK=
```

> Chaque fonctionnalité IA utilise **exclusivement** sa propre clé : files
> d'attente, cooldowns de rate-limit et concurrence sont indépendants par
> fonctionnalité, sans contournement des limites Groq au niveau organisation.
> Un ordonnanceur central suit les buckets partagés de l'organisation
> (en-têtes `x-ratelimit-*`) dans un état persistant en base
> (`AiQuotaState`, par modèle), partagé entre processus web, workers et
> redémarrages, avec des réservations atomiques en une seule requête
> UPDATE conditionnelle : les requêtes interactives (tuteur, teach-back,
> explications) sont prioritaires, une réserve de tokens
> (`AI_INTERACTIVE_TOKEN_RESERVE`, défaut 2500) protège les tâches de fond
> (analyse PDF, gros quiz), qui se mettent en pause et reprennent
> automatiquement selon les délais réels du fournisseur
> (`AI_SCHEDULER_WAIT_SECONDS`, `AI_BACKGROUND_MAX_WAIT_SECONDS`).
> Le modèle peut être surchargé par fonctionnalité via
> `GROQ_MODEL_<FONCTIONNALITE>` (vide = `GROQ_MODEL` partagé).
> Les connaissances restent partagées : le contexte d'apprentissage stocké en
> base (contenu extrait, sections, concepts, maîtrise, erreurs, résultats)
> est réutilisé par toutes les fonctionnalités, chacune avec sa propre clé.

Choisissez un modèle de chat **actif dans votre catalogue Groq** et compatible
avec `response_format: {"type":"json_object"}`. Le modèle se configure **une
seule fois** dans `.env` ; aucun modèle n'est imposé dans le code. Ne mettez
jamais la clé dans `frontend/`, Git, une requête web ou un journal. Redémarrez
Django après toute modification de `.env`.

Dans le dossier `backend` :

```bash
.venv/bin/python manage.py test
.venv/bin/python manage.py test_groq
./start_dev.sh
```

**Important :** `start_dev.sh` applique les migrations et lance **Django +
le worker d'analyse** dans le même terminal. Si vous préférez démarrer Django
avec `manage.py runserver`, ouvrez aussi un autre terminal dans `backend` et
lancez `.venv/bin/python manage.py process_ai_jobs` ; sans ce worker, les
documents longs restent en attente. Un seul worker à la fois avec SQLite.
Après un redémarrage, il reprend les sections déjà enregistrées.

Dans un **deuxième terminal**, depuis la racine du dépôt :

```bash
cd frontend
npm install
npm run dev
```

Ouvrez **http://127.0.0.1:5173**. Vite transfère `/api` à Django ; les
sessions et jetons CSRF restent sur la même origine du navigateur. Pour
vérifier l'interface : `cd frontend && npm test && npm run build`.

`test_groq` effectue quelques vraies requêtes uniquement si une clé est
configurée : authentification, modèle, JSON, chat et résumé. Pour tester
aussi quiz et tutor en anglais, français et arabe, lancer
`manage.py test_groq --full` : les requêtes sont espacées par défaut de
10 secondes afin de préserver le quota. Aucun test ne révèle la clé.
Sans clé, `/api/status/` annonce le **mode démonstration** et les fonctions IA
renvoient une erreur claire : aucune fausse réponse n'est créée.

## Parcours étudiant

1. **Créer un compte / se connecter** - Inscription avec username (3-50 chars)
   et mot de passe (validé par Django). Connexion avec CSRF protection.

2. **Compléter l'accueil** - Objectifs d'apprentissage, langues (en/fr/ar),
   matières d'intérêt et temps d'étude quotidien. Ces préférences sont
   stockées dans le profil élève et utilisées pour les plans de study et
   les réponses IA.

3. **Ajouter un cours** - Deux options :
   - **Upload PDF** : Jusqu'à 20 Mo, 500 pages, 1 million de caractères extraits.
     Les cours lourds sont analysés section par section en arrière-plan.
   - **Coller du texte** : Coller le contenu du cours directement. Limite
     d'1 million de caractères, aussi traité par sections.

4. **Monitorer l'analyse** - La progression apparaît dans le tableau de bord.
   Le worker Django traite les sections et met à jour l'état du cours.
   Des notifications indiquent quand l'analyse est prête.

5. **Ouvrir le cours** - Accéder au espace de travail du cours avec :
   - Résumé global et concepts clés
   - Notes de révision automatiques
   - Quiz d'entraînement (généré par IA)
   - Tuteur IA pour poser des questions sur le matériel

6. **Générer un quiz** - L'IA crée des questions à choix multiples basées
   sur le contenu du cours. Nombre configurable (5, 10, 20, 30, 50 ou
   personnalisé de 1 à 50), difficulté (facile/moyen/difficile/mixte) et
   couverture (cours entier, concepts choisis, points faibles). Les lots
   de 5 questions sont générés en arrière-plan au-delà de 5 questions,
   avec progression visible ; les questions sont uniques, leurs réponses
   sont notées côté serveur et le score XP est attribué une seule fois
   par quiz.

7. **Utiliser le tuteur** - Poser des questions sur le cours ; les réponses
   incluent de vrais extraits du matériel avec citations authentiques.

8. **Rechercher dans le contenu** - Trouver des concepts, notes, questions de
   quiz ou conversations de tuteur à travers tous les cours sauvegardés.

9. **Plan d'étude** - Obtenir des étapes personnalisées basées sur les
   résultats de quiz, les objectifs et le temps d'étude disponible.

10. **Statistiques et récompenses** - Voir XP, niveau, séries, badges gagnés
    et historique des quiz. Tous dérivés d'activités réelles.

11. **Exporter des rapports** - PDFs de résumé, de notes, de quiz, de résultats
    et d'analytique. Tous générés depuis l'activité d'apprentissage réelle.

12. **Changer de langue** - Basculer entre anglais, français et arabe. L'arabe
    s'affiche en écriture de droite à gauche (RTL) avec mise en page adaptée.

13. **Déconnexion** - Déconnexion propre qui nettoie la session.

## Fonctionnalités Techniques

### Architecture
- **React + Vite** pour l'interface utilisateur
- **Django + SQLite** pour le backend (développement)
- **Groq** comme fournisseur IA exclusif (toutes les requêtes passent par le serveur)
- Authentification par session Django avec protection CSRF

### Design System
- 10+ largeurs de viewport supportées (320px - 1920px, mobile-first)
- Système de design unifié avec tokens de couleur, typographie, espacement
- Compatibilité arabe RTL avec règles `[dir=rtl]`
- 2 préréglages de langue: anglais, français, arabe
- Indicateur de focus visible, contraste des couleurs conforme WCAG 2.2 AA

### Sécurité
- Mot de passe haché par Django (validated par `validate_password`)
- Protection CSRF sur toutes les requêtes POST
- Validation côté serveur de toutes les entrées
- Isolation des données par utilisateur (chaque élève ne voit que ses propres cours)
- Téléchargement de PDF sécurisé avec validation de contenu
- Clés API Groq jamais exposées dans le navigateur ou les logs
- Développement avec `DEBUG=false` en production

### Pages de l'application
- **Authentification** : Connexion, inscription, écran d'accueil
- **Onboarding** : Objectifs, matières, langue, routine d'étude
- **Dashboard** : Vue d'ensemble avec stats, cours récents, réalisations, sélecteur de langue
- **Bibliothèque de cours** : Ajouter et visualiser ses cours
- **Détail du cours** : Résumé, notes, quiz, tuteur IA, onglet Knowledge DNA (concepts/prérequis/maîtrise basée sur preuves)
- **Quiz** : Génération, réponse, soumission, résultats, action "Understand my mistake" (hypothèse de misconception, source du cours)
- **Tuteur** : Mode AI Tutor / Teach Back (feedback provisoire ancré dans le cours)
- **Recherche** : Recherche globale à travers tout le contenu
- **Plan d'étude** : Plan régulier / mode Exam Rescue (date d'examen, fuseau horaire, temps disponible, tâches)
- **Centre d'export** : Rapports PDF + sauvegarde locale d'un pack d'étude hors ligne (sur cet appareil)
- **Préférences** : Objectifs, langue, matières, temps d'étude, gestion du stockage hors ligne

### Statut des fonctionnalités adaptatives (Phase H)
- **Knowledge DNA / Mistake Detective / Teach Back / Exam Rescue / Offline Study Pack** : interfaces intégrées dans l'application active et endpoints backend présents.
- **Offline** : cache applicatif sûr (service worker shell-only dans `frontend/public/service-worker.js`, limité aux GET same-origin hors `/api/` — aucune réponse API privée, d'authentification ou de requête non-GET n'est mise en cache), pack d'étude local chiffré AES-GCM (PBKDF2, `frontend/src/offline.js`), file d'attente IndexedDB chiffrée des tentatives hors ligne, et endpoint serveur authentifié de synchronisation/idempotence (`/api/offline/sync/`) avec correction côté serveur. Limites restantes : pas de relecture hors ligne complète depuis IndexedDB pour tous les contenus, pas de preuve navigateur complète en émulation réseau.
- **Vérification** : tests frontend/backend automatisés passent; une validation E2E navigateur complète hors ligne n'est pas encore prouvée.

### Tests

```bash
# Frontend
cd frontend
npm test        # ✓ 32/32 tests passent (14 originaux + 5 UI fonctionnalités + 2 chiffrement hors ligne + 11 politique de cache du service worker)
npm run build   # ✓ Build réussi

# Backend
cd backend
.venv/bin/python manage.py test    # ✓ 88/88 tests passent (dont clés par fonctionnalité, ordonnanceur de quotas partagé en base, quiz dynamiques, annulation/reprise et contexte partagé)
.venv/bin/python manage.py check   # ✓ Aucune erreur
DJANGO_DEBUG=false DJANGO_SECRET_KEY='<secret-long>' DJANGO_ALLOWED_HOSTS=localhost DJANGO_SESSION_COOKIE_SECURE=true DJANGO_CSRF_COOKIE_SECURE=true DJANGO_SECURE_SSL_REDIRECT=true DJANGO_SECURE_HSTS_SECONDS=3600 DJANGO_SECURE_HSTS_INCLUDE_SUBDOMAINS=true DJANGO_SECURE_HSTS_PRELOAD=true .venv/bin/python manage.py check --deploy  # ✓ Vérifications déploiement (avec variables prod)
```

## Production déployée (2026-12-14)

| Service | Adresse |
|---|---|
| Application (Vercel Hobby) | https://studypilot-ai-dusky-chi.vercel.app/ |
| Backend (Render Free, web + worker) | https://studypilot-api-mc6v.onrender.com |
| Base + stockage (Supabase Free) | projet `StudyPilot-AI` (`vpgzjmlrtfqktuvjcakj`), bucket privé `course-uploads` |

- **Branche unique : `main`** (source de vérité du dépôt). Vercel
  (Production Branch = `main`) et Render (Deployment Branch = `main`,
  autoDeploy) redéploient automatiquement chaque push sur `main`. Tous les
  correctifs et déploiements se font directement sur `main` ; ne pas créer
  de branches annexes (les anciennes `ui/ux-premium-polish` et `bisect-*`
  ont été supprimées après migration vérifiée).
- La base de production est **neuve et vide** : seules les migrations de
  schéma y ont été appliquées — aucune donnée locale (SQLite, comptes,
  cours, fichiers) n'a été importée. Le développement local reste sur
  SQLite (`DJANGO_USE_POSTGRES` non défini) et les deux bases sont
  totalement indépendantes.
- Détails complets (architecture, vérifications réelles en Chrome, limites
  connues) : voir [`DEPLOYMENT_REPORT.md`](DEPLOYMENT_REPORT.md).