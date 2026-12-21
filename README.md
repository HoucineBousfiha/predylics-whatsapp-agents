# Predylics — Agents WhatsApp

Test technique **Software Engineer & Agentic AI Engineer** — deux agents WhatsApp dans un seul service :

| | Exercice | Ce que fait l'agent |
|---|---|---|
| 🏗️ | **1 — PIOLET** | Prend les commandes de matériaux d'un chef de chantier (texte **et** notes vocales) : comprend la demande, pose une question si elle est ambiguë, calcule les quantités, vérifie le stock, envoie des devis numérotés (le nouveau remplace l'ancien) et réserve le stock à la validation. |
| 🩺 | **2 — Cabinet médical** | Reçoit un résultat d'analyse en PDF, identifie le patient et lui renvoie l'ordonnance autorisée par le médecin, dans la même conversation — sans doublon ni erreur de destinataire. |

**Stack :** Python 3.12 · FastAPI · Claude (Anthropic) avec outils · faster-whisper (local) · SQLAlchemy · WhatsApp via **Meta Cloud API, Infobip ou Twilio** · Docker · Cloud Run · Terraform · GitHub Actions.

---

## 📍 Où trouver chaque livrable

| Livrable demandé | Emplacement |
|---|---|
| Exercice 1 — assistant de commande PIOLET | [`app/ex1_orders/`](app/ex1_orders) — point d'entrée [`handler.py`](app/ex1_orders/handler.py) |
| Exercice 2 — envoi d'ordonnances | [`app/ex2_medical/`](app/ex2_medical) — point d'entrée [`handler.py`](app/ex2_medical/handler.py) |
| Intégration WhatsApp (webhook, signature, envoi) | [`app/whatsapp/`](app/whatsapp) — [`meta.py`](app/whatsapp/meta.py), [`infobip.py`](app/whatsapp/infobip.py), [`twilio.py`](app/whatsapp/twilio.py), [`console.py`](app/whatsapp/console.py) |
| Numéro WhatsApp configurable (Ex1) | `EX1_PHONE_NUMBER_ID` dans [`.env.example`](.env.example) |
| Numéro du médecin + ordonnances configurables (Ex2) | [`config/doctor.example.yaml`](config/doctor.example.yaml) → `config/doctor.yaml` |
| Catalogue (produits, prix, stock) | [`config/catalog.yaml`](config/catalog.yaml) |
| Ressources Google Cloud (Terraform) | [`infra/main.tf`](infra/main.tf) |
| Pipeline CI/CD (GitHub Actions) | [`.github/workflows/ci.yml`](.github/workflows/ci.yml) |
| Image de production | [`Dockerfile`](Dockerfile) |
| Tests (124 + 3 « live ») | [`tests/`](tests) |
| Simulateur WhatsApp local | [`scripts/simulate.py`](scripts/simulate.py) |
| Démarche pas à pas et journal de bord | [`PLAN.md`](PLAN.md) |
| Démo WhatsApp réelle (vidéos) | *section [Démo](#-démo)* |

> Les commandes **réellement exécutées** et les étapes **seulement proposées** sont séparées dans
> la section [✅ Testé / 📝 Proposé](#-commandes-testées-vs-étapes-proposées).

---

## 🎬 Démo

📁 **Vidéos : [dossier Google Drive](https://drive.google.com/drive/folders/1hL97-dglQmDO1oWCLhY8tK8VWMcKTVQz?usp=sharing)**

| Vidéo | Durée | Ce qu'elle montre |
|---|---|---|
| `demo-ex1-commande.mp4` — Exercice 1 (PIOLET) | 2 min 25 | Salutation → **note vocale** transcrite (« 7 m² de plaques standard ») → **Devis 1** (27,60 €) → « plutôt des hydrofuges » → **question de clarification** (HYD ou MINI) → **Devis 2 • Remplace le devis 1** (74,00 €) → « Je valide le devis 2 » → **« Votre commande est confirmée ! »** → remerciement |
| `demo-ex2-ordonnance.mp4` — Exercice 2 (médecin) | 2 min 14 | `doctor.yaml` (numéro du médecin et ordonnances configurables sans code) → demande du PDF → **bilan PDF de P01 → ordonnance-P01.pdf reçue sur WhatsApp** → remerciement → question médicale refusée (renvoi vers le cabinet) → même bilan renvoyé : **pas de doublon** → bilan d'un autre patient : **rien n'est envoyé** |

**Comment lire ces vidéos.** À gauche, le simulateur où le client écrit ; à droite, **le vrai WhatsApp du
téléphone**, qui reçoit les réponses du bot (texte et PDF) via l'API Infobip. Le compte Meta créé pour le test
est bloqué en envoi (`131031`) et le numéro d'essai Infobip ne transmet pas les messages entrants : les vidéos
utilisent donc le mode `hybrid` (entrée simulée, **sortie réelle**), décrit dans
[WhatsApp réel — option B](#whatsapp-réel--option-b--infobip-utilisé-pour-la-démo). Avec un numéro WhatsApp
débloqué, seule la variable `WHATSAPP_PROVIDER` change (`meta`, `infobip` ou `twilio`) ; le code métier est
identique.

### Pourquoi une démo « hybride » ?

L'objectif était une démo **100 % WhatsApp réel**. Quatre voies ont été essayées, dans cet ordre :

| Voie | Résultat | Constat |
|---|---|---|
| **Meta Cloud API** (fournisseur principal) | Réception ✅ · envoi ❌ | Le webhook reçoit bien les messages (signature HMAC validée), mais tout envoi échoue avec `131031 Business Account locked` : Meta exige une **vérification d'entreprise**. Je n'ai pas d'entreprise enregistrée et je n'ai pas voulu déclarer de fausses informations. |
| **Twilio** (sandbox WhatsApp) | Bloqué avant usage | Fournisseur codé et testé (signature officielle vérifiée), mais l'essai gratuit est **indisponible au Maroc** (« Trials are currently unavailable in Morocco ») : compte payant obligatoire. |
| **Infobip** (essai gratuit) | Envoi ✅ · réception ❌ | Les réponses du bot arrivent bien sur le téléphone (texte et PDF). Mais le numéro d'essai est **partagé** : le journal des messages entrants du compte reste vide, alors que l'abonnement et le mot-clé sont corrects (vérifié par API avec [`scripts/infobip_check.py`](scripts/infobip_check.py)). |
| Bibliothèques non officielles (whatsapp-web.js, Baileys…) | Écartées | Contraires aux conditions d'utilisation de WhatsApp, risque de bannissement du numéro, inutilisables en production. |

**Ce qui est réel dans les vidéos :** Claude (compréhension, outils), Whisper (note vocale), le calcul des
devis, la réservation du stock, les 5 contrôles de l'exercice 2, et **la livraison sur un vrai WhatsApp** (texte,
et PDF d'ordonnance servi par lien signé). **Ce qui est simulé :** uniquement l'arrivée du message client, envoyé
au même endpoint `/webhook`, au même format que Meta et signé HMAC comme un vrai webhook. La réception réelle
a par ailleurs été vérifiée avec Meta (webhook reçu, signature validée) et est couverte par des tests construits
sur de vrais payloads Meta. Passer en production avec un numéro débloqué = changer `WHATSAPP_PROVIDER`.

Le même parcours est reproductible sans compte Meta avec le [simulateur](#simulateur-whatsapp-local) :

```text
client > Il me faut sept mètres carrés de plaques standard
bot    > Devis 1. Plaque standard (STD), 3 pièces à 9,20 € chacune (pour couvrir 7 m²). Total à payer 27,60 €. …
client > Non, finalement cinq plaques hydrofuges grand format
bot    > Devis 2 • Remplace le devis 1. Plaque hydrofuge grand format (HYD), 5 pièces à 14,80 € chacune.
         Total à payer 74,00 €. Pour commander, écrivez ou dites « Je valide le devis 2 ». …
client > Je valide le devis 1
bot    > Le devis 1 n'est plus valable : il a été remplacé par le devis 2. …
client > Je valide le devis 2
bot    > Votre commande est confirmée ! Commande n° 1 — devis 2, total 74,00 €. …
client > Bonjour, il me faut 4 plaques hydrofuges
bot    > Souhaitez-vous des plaques hydrofuges grand format HYD (3 m², 14,80 € la plaque)
         ou compactes MINI (1,5 m², 8,90 € la plaque) ?
```
*(réponses réelles de Claude Haiku 5.5, test `uv run pytest -m live -s` ; les vidéos utilisent Claude Sonnet 5.5)*

---

## 🧭 Architecture

```mermaid
flowchart LR
    U[Client WhatsApp] -->|message, vocal, PDF| M[Meta WhatsApp Cloud API]
    M -->|webhook signé HMAC| W[POST /webhook]
    W -->|200 immédiat + dédoublonnage message.id| R{Routeur<br/>numéro destinataire}
    R -->|numéro PIOLET| E1[Ex1 — Ex1Assistant]
    R -->|numéro du médecin| E2[Ex2 — PrescriptionRelay]
    E1 -->|"« Je valide le devis N » / « Annuler »"| C[Code métier<br/>OrderService]
    E1 -->|autre demande| A[Claude + outils]
    A -->|create_quote, compute_quantity…| C
    E1 -->|note vocale| T[faster-whisper local]
    C --> DB[(SQLite / Cloud SQL)]
    E2 -->|5 contrôles + registre d'envois| DB
    E1 & E2 -->|réponse / document| P[WhatsAppProvider<br/>Meta · Infobip · Twilio · console]
    P --> M
```

### Principes de conception

1. **L'IA comprend, le code calcule.** Claude n'invente jamais un prix, une quantité ou un stock :
   il appelle des outils (`get_catalog`, `compute_quantity`, `create_quote`, `get_active_quote`, `cancel_quote`)
   qui exécutent le code métier. Les devis et confirmations envoyés sont des **gabarits** du code, au mot près.
2. **Aucune validation par l'IA.** « Je valide le devis N » et « Annuler » sont reconnus par le **code**
   ([`intents.py`](app/ex1_orders/intents.py)), sans appel au LLM. Il n'existe **pas** d'outil de confirmation.
   Les remerciements purs (« Merci, bonne journée ! ») reçoivent aussi une réponse fixe du code : en démo réelle,
   le modèle avait rechiffré une commande déjà confirmée sur un simple « merci » — corrigé et couvert par un test.
3. **Idempotence partout.** Webhook rejoué → traité une fois (`message.id` en clé primaire).
   Double validation → stock réservé une fois. Même ordonnance → envoyée une fois.
4. **Fournisseur WhatsApp interchangeable.** Une interface (`WhatsAppProvider`), quatre implémentations :
   `meta` (WhatsApp Cloud API), `infobip` et `twilio` (partenaires officiels de WhatsApp) et `console` (simulateur).
   Changement par **une** variable d'environnement, sans toucher au code métier.
5. **Configuration sans code** : `.env` (secrets, numéro PIOLET, modèle), `config/catalog.yaml`,
   `config/doctor.yaml` (rechargé à chaud).

---

## 🏗️ Exercice 1 — Assistant de commande PIOLET

| Besoin du test | Implémentation |
|---|---|
| Messages texte **et vocaux** | Vocal OGG/Opus → `faster-whisper` (modèle `small`, français, local, gratuit) avec vocabulaire métier. La réponse commence par `🎙️ J'ai compris : « … »` pour que le client puisse corriger. |
| Comprendre / gérer les ambiguïtés | Claude + prompt système français ([`prompts.py`](app/ex1_orders/prompts.py)) : **une** question courte si la demande est ambiguë (« hydrofuge » → grand format HYD ou compacte MINI ?). |
| Interroger le catalogue | Outil `get_catalog` (stock en temps réel) ; catalogue dans [`config/catalog.yaml`](config/catalog.yaml). |
| Calculer les quantités | `plaques = ⌈surface / surface d'une plaque⌉` (7 m² STD → 3 plaques). Montants en **centimes entiers** (aucune erreur d'arrondi). |
| Vérifier les stocks | À la création du devis **et à nouveau** à la validation (le stock a pu changer). Manque → Claude propose la quantité disponible ou une alternative. |
| Devis qui remplace le précédent | Un seul devis actif par client ; « Devis 2 • Remplace le devis 1 » — texte identique à l'exemple du test. Valider l'ancien devis est refusé avec renvoi vers le bon. |
| Réservation après confirmation | Une transaction : `UPDATE stock … WHERE quantité >= n` par ligne → **tout ou rien**, idempotente, sûre en concurrence (8 validations simultanées → 1 réservation, testé). |
| Numéro configurable | `EX1_PHONE_NUMBER_ID` (ID de numéro Meta). |

**Mémoire :** les 20 derniers messages par client sont rejoués à Claude (comprend « non, finalement… »).
**Pannes :** pas de clé API → seules validation/annulation fonctionnent ; erreur API → message poli ; boucle d'outils bornée à 5.

## 🩺 Exercice 2 — Résultat d'analyse → ordonnance

Rien n'est envoyé tant que **les 5 contrôles** ne sont pas passés :

| # | Contrôle | Si échec |
|---|---|---|
| 1 | Le numéro de l'expéditeur est un patient enregistré | Réponse neutre, rien n'est envoyé |
| 2 | Le message est un PDF lisible | Demande d'envoyer / renvoyer le PDF |
| 3 | **L'identifiant patient imprimé dans le PDF = celui de l'expéditeur** | Rien n'est envoyé ; l'autre patient n'est jamais contacté |
| 4 | L'ordonnance est **autorisée** par le médecin (`authorized: true`) | « pas encore validée par le médecin » |
| 5 | Cette version d'ordonnance n'a pas déjà été envoyée (registre patient + SHA-256 du PDF) | « déjà envoyée le … » ; une **nouvelle** ordonnance est envoyée |

L'ordonnance part **en document, dans la même conversation**, vers le numéro enregistré du patient.
Si l'envoi échoue, la réservation dans le registre est libérée et le prochain résultat réessaie.

**Configuration par le médecin, sans code** — `config/doctor.yaml` :
```yaml
doctor:
  name: Cabinet medical (demo)
  phone_number_id: "<ID Meta du numéro WhatsApp du médecin>"
patients:
  - patient_id: P01
    whatsapp: "+212 6XX XXX XXX"
    prescription: data/ordonnances/ordonnance-P01.pdf
    authorized: true
```
Le fichier est **relu dès qu'il change** (numéro, patients, PDF, autorisations — sans redémarrage).
Une modification invalide est **rejetée** et la dernière configuration valide reste utilisée.
En production, ce fichier et les PDF sont dans un bucket Cloud Storage monté dans le service (voir Terraform).

---

## 🚀 Démarrage rapide

Prérequis : [uv](https://docs.astral.sh/uv/) (installe Python 3.12 automatiquement).

```bash
git clone https://github.com/HoucineBousfiha/predylics-whatsapp-agents.git
cd predylics-whatsapp-agents
uv sync
cp .env.example .env                              # puis renseigner les valeurs
cp config/doctor.example.yaml config/doctor.yaml  # puis les vrais numéros des patients
uv run pytest                                     # 124 tests
```

### Simulateur WhatsApp local
Aucun compte Meta nécessaire : le fournisseur `console` enregistre les réponses au lieu de les envoyer,
et le simulateur envoie de vrais webhooks au format Meta, signés avec `WHATSAPP_APP_SECRET`.

```bash
# terminal 1 — serveur
WHATSAPP_PROVIDER=console uv run uvicorn app.main:app --reload

# terminal 2 — vous êtes le client
uv run python scripts/simulate.py                 # chef de chantier → PIOLET (Ex1)
uv run python scripts/simulate.py --doctor        # patient → médecin (Ex2)
#   dans le simulateur : du texte, /pdf samples/bilan-P01.pdf, /audio samples/voice/<fichier>, /quit
```

### WhatsApp réel — option A : Meta Cloud API (fournisseur principal)
1. Meta for Developers → application → cas d'usage WhatsApp → *API Setup* : numéro de test, **Phone number ID**, jeton.
2. Renseigner `.env` : `WHATSAPP_TOKEN`, `WHATSAPP_APP_SECRET`, `WHATSAPP_VERIFY_TOKEN`, `EX1_PHONE_NUMBER_ID`.
3. Exposer le serveur : `uv run uvicorn app.main:app` puis `ngrok http 8000`.
4. Meta → *WhatsApp > Configuration* : Callback URL `https://<id>.ngrok-free.app/webhook`, Verify token = `WHATSAPP_VERIFY_TOKEN`, abonnement au champ `messages`.
5. Pour tester avec votre numéro : l'ajouter comme destinataire du numéro de test Meta.

### WhatsApp réel — option B : Infobip (utilisé pour la démo)
1. Compte Infobip (essai gratuit) → *Guide* : envoyer le message de test, puis répondre depuis WhatsApp au
   numéro de test **+44 7860 088970** (ouvre la fenêtre de 24 h).
2. `.env` : `WHATSAPP_PROVIDER=infobip`, `INFOBIP_API_KEY`, `INFOBIP_BASE_URL`, `INFOBIP_WEBHOOK_SECRET`
   (valeur aléatoire), `EX1_PHONE_NUMBER_ID=447860088970`, `PUBLIC_BASE_URL=https://<id>.ngrok-free.app`.
3. `uv run uvicorn app.main:app` puis `ngrok http 8000`.
4. Infobip → *Developer Tools › Subscription Management* : canal **WhatsApp**, événement **Inbound message**,
   URL `https://<id>.ngrok-free.app/webhook?token=<INFOBIP_WEBHOOK_SECRET>`.

Sécurité Infobip : les webhooks Infobip ne sont pas signés ; l'URL porte un secret (`?token=`) et/ou le profil de
notification envoie une authentification HTTP Basic — les deux sont comparés en temps constant à
`INFOBIP_WEBHOOK_SECRET`. La clé API n'est envoyée qu'à l'hôte `INFOBIP_BASE_URL` (même pour télécharger un média).
Les ordonnances sont servies par les mêmes liens signés et temporaires que pour Twilio (ci-dessous).

**Mode démo `hybrid` (utilisé pour les vidéos).** Le numéro de test partagé de l'essai gratuit Infobip
**envoie** bien vers WhatsApp mais ne transmet **jamais** les messages entrants au compte (journal « inbound » vide,
abonnement et mot-clé pourtant corrects — vérifié par API avec [`scripts/infobip_check.py`](scripts/infobip_check.py)).
Le mode `WHATSAPP_PROVIDER=hybrid` contourne ce blocage sans tricher sur le reste : les messages du client sont
envoyés depuis le simulateur (même format signé que Meta, texte / note vocale / PDF), et **chaque réponse du bot
part réellement sur WhatsApp** via Infobip (texte et PDF d'ordonnance par lien signé). Tout le code métier, l'IA,
la transcription et l'envoi réel sont donc ceux de la production ; seule l'arrivée du message est simulée.
Ce mode est refusé en `prod`.
```bash
uv run python scripts/simulate.py --sender 2126XXXXXXXX          # Ex1 : réponses reçues sur votre WhatsApp
```

> L'essai Infobip n'a qu'un numéro de test : pour la démo de l'exercice 2, on le donne au médecin
> (`phone_number_id` dans `doctor.yaml`) — ce qui illustre au passage le « numéro configurable ».

### WhatsApp réel — option C : Twilio (alternative prête)
1. Compte Twilio → *Messaging › Try it out › Send a WhatsApp message* : rejoindre la sandbox
   en envoyant `join <code>` au **+1 415 523 8886** depuis WhatsApp.
2. `.env` : `WHATSAPP_PROVIDER=twilio`, `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`,
   `EX1_PHONE_NUMBER_ID=14155238886` (numéro de la sandbox, configurable), `PUBLIC_BASE_URL=https://<id>.ngrok-free.app`.
3. `uv run uvicorn app.main:app` puis `ngrok http 8000`.
4. Twilio → *Sandbox settings* → **When a message comes in** : `https://<id>.ngrok-free.app/webhook` (POST).

Sécurité Twilio : chaque webhook est vérifié par **HMAC-SHA1** (`X-Twilio-Signature`, validé contre le vecteur
de référence de Twilio). Les PDF envoyés sont servis par un **lien signé HMAC-SHA256 qui expire après 15 min**
(`/media/<jeton>`) : Twilio télécharge le fichier, personne d'autre ne peut deviner ou réutiliser le lien.

> La sandbox n'a qu'un numéro : pour la démo de l'exercice 2, on donne ce numéro au médecin
> (`phone_number_id` dans `doctor.yaml`) — ce qui illustre au passage le « numéro configurable ».

### Variables d'environnement
| Variable | Rôle |
|---|---|
| `WHATSAPP_PROVIDER` | `meta` · `infobip` · `twilio` · `hybrid` (simulateur → vrai WhatsApp) · `console` (simulateur, refusé en `prod`) |
| `INFOBIP_API_KEY`, `INFOBIP_BASE_URL`, `INFOBIP_WEBHOOK_SECRET` | Infobip : clé API, URL de base du compte, secret du webhook |
| `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN` | Twilio : identifiants |
| `PUBLIC_BASE_URL` | Adresse publique du serveur (ngrok / Cloud Run) : liens PDF signés, signature Twilio |
| `WHATSAPP_TOKEN`, `WHATSAPP_APP_SECRET`, `WHATSAPP_VERIFY_TOKEN` | Jeton d'envoi, vérification de signature, handshake du webhook |
| `EX1_PHONE_NUMBER_ID` | Numéro WhatsApp de PIOLET |
| `ANTHROPIC_API_KEY`, `LLM_MODEL` | Clé Claude ; `claude-haiku-5-5` (dev) ou `claude-sonnet-5-5` (démo) |
| `WHISPER_MODEL` | `small` par défaut ; vide = notes vocales désactivées |
| `DATABASE_URL`, `CATALOG_PATH`, `DOCTOR_CONFIG_PATH` | Base SQLAlchemy et fichiers de configuration |
| `APP_ENV` | `prod` refuse de démarrer s'il manque un secret |

---

## 🧪 Tests

```bash
uv run pytest              # 153 tests, sans réseau, sans coût (Claude simulé par un faux client scripté)
uv run pytest -m live -s   # 3 tests réels : Claude (scénario + ambiguïté) et Whisper (votre enregistrement)
```

| Fichier | Couvre |
|---|---|
| `test_ex1_orders.py` | **Le scénario exact du test**, idempotence, 8 validations concurrentes, stock, tout-ou-rien |
| `test_ex1_agent.py` | Boucle d'outils, garde-fous, mémoire, pannes, notes vocales |
| `test_ex1_intents.py` · `test_ex1_pricing.py` | « Je valide le devis n°2 », négations, arrondis, format € |
| `test_ex2.py` | Les 5 contrôles, doublons, concurrence, rechargement à chaud de `doctor.yaml` |
| `test_webhook.py` | Handshake, signature HMAC, dédoublonnage, routage, scénarios complets via webhook |
| `test_meta_provider.py` · `test_console_provider.py` | Format des requêtes Meta (texte, upload + document, média), sécurité des chemins |
| `test_infobip.py` | Secret du webhook (jeton / Basic), format des messages Infobip (texte, vocal, document, accusés), appels API, scénarios Ex1 et Ex2 via webhook Infobip |
| `test_hybrid.py` | Mode démo : entrée simulée signée, réponses envoyées pour de vrai via Infobip (texte, ordonnance), refusé en prod |
| `test_twilio.py` | Signature (vecteur officiel Twilio), formulaires, appels API, liens signés, scénarios Ex1 et Ex2 via webhook Twilio |
| `test_transcribe.py` | Décodage d'un vrai OGG/Opus (format WhatsApp), limites, chargement unique du modèle |
| `test_config.py` · `test_health.py` | Validation de la configuration, démarrage |

---

## ☁️ Infrastructure — Terraform ([`infra/main.tf`](infra/main.tf))

Paramètres : `project_id`, `region`, `image` (+ `service_name`, `ex1_phone_number_id`, `llm_model`).

| Ressource | Rôle |
|---|---|
| `google_cloud_run_v2_service.app` | Le service (webhook + agents) — **exécuté sous `google_service_account.runtime`** (`template.service_account`) |
| `google_service_account.runtime` | Identité d'exécution, moindre privilège : lit ses secrets et les fichiers du médecin, rien d'autre |
| `google_secret_manager_secret` ×4 + `secretAccessor` | Jeton WhatsApp, App Secret, verify token, clé Anthropic (valeurs ajoutées hors Terraform) |
| `google_storage_bucket.doctor_files` + `objectViewer` | `doctor.yaml` + ordonnances, versionné, privé, monté en lecture seule dans le service |
| `google_artifact_registry_repository` | Images construites par la CI |
| `google_cloud_run_v2_service_iam_member` | Accès public au webhook (sécurité : signature HMAC dans l'application) |
| *(commentaires)* | Cloud SQL PostgreSQL, Workload Identity Federation pour la CI, alertes sur les logs |

Choix notables : `cpu_idle = false` (les messages sont traités **après** la réponse 200 rapide), image en `lifecycle.ignore_changes`
(la CI déploie les images, Terraform gère le reste), modèle Whisper intégré à l'image (pas de téléchargement au démarrage).

## 🔁 CI/CD — GitHub Actions ([`.github/workflows/ci.yml`](.github/workflows/ci.yml))

```text
lint ──▶ test ──┐
                ├──▶ docker (build + test de fumée) ──▶ deploy (main uniquement, approbation, Cloud Run)
terraform ──────┘
```

| Job | Commandes | Dépend de |
|---|---|---|
| `lint` | `uv sync --frozen` · `ruff check` · `ruff format --check` | — |
| `test` | `uv run pytest` (tests live exclus) | lint |
| `terraform` | `fmt -check` · `init -backend=false` · `validate` | — |
| `docker` | `docker build` · lancement du conteneur · `curl /health` | test, terraform |
| `deploy` | auth GCP par **Workload Identity Federation** (sans clé JSON) · build + push Artifact Registry · `gcloud run deploy` · test de `/health` | docker |

**Déclencheurs :** `pull_request`, `push` sur `main`, lancement manuel. Les exécutions précédentes de la même branche sont annulées.
**Conditions d'arrêt :** tout job en échec arrête les jobs qui en dépendent ; `deploy` ne s'exécute **jamais** sur une PR,
uniquement sur `main`, après **approbation manuelle** (environnement GitHub `production`) et si les variables GCP sont définies
(sinon il apparaît comme *skipped*).

---

## ✅ Commandes testées vs 📝 étapes proposées

### ✅ Testé (exécuté, résultat constaté)
| Commande / action | Résultat |
|---|---|
| `uv sync` · `uv run pytest` | **111 passed** (macOS, Python 3.12.16) |
| `uv run ruff check .` · `uv run ruff format --check .` | OK |
| `uv run pytest -m live -s` (Claude Haiku 5.5 réel) | **2 passed** — scénario complet + question sur l'ambiguïté |
| Simulateur Ex1 (`scripts/simulate.py`) avec Claude réel | Devis 1 → Devis 2 remplace → refus devis 1 → confirmation |
| Simulateur Ex2 (`--doctor`) | Ordonnance P01 envoyée · doublon refusé · PDF d'un autre patient refusé · numéro inconnu refusé |
| `terraform -chdir=infra fmt` · `init -backend=false` · `validate` | **Success! The configuration is valid.** (Terraform 1.17.3, google 8.12.0) |
| `docker build --build-arg WHISPER_MODEL= -t predylics-whatsapp-agents .` puis `docker run` + `curl /health` | Image construite (98 s) · `{"status":"ok","version":"0.1.0"}` |
| Webhook Meta réel (réception) | Message WhatsApp reçu et signé par Meta (payload réel, anonymisé dans `tests/fixtures/`) |

### 📝 Proposé (décrit, non exécuté)
| Étape | Pourquoi |
|---|---|
| `terraform apply -var project_id=… -var image=…` | Nécessite un projet GCP avec facturation |
| `gcloud secrets versions add …` pour les 4 secrets | Idem |
| Job `deploy` (push Artifact Registry + `gcloud run deploy`) | Activé dès que `GCP_PROJECT_ID`, `GCP_WIF_PROVIDER`, `GCP_DEPLOY_SA` sont définis dans GitHub |
| Callback URL Meta → `https://<service>.run.app/webhook` | Après le déploiement |
| Cloud SQL PostgreSQL (décrit dans `infra/main.tf`) | Production multi-instances ; aucune modification de code (URL SQLAlchemy) |

---

## ⚠️ Limites connues et suites possibles

- **Meta :** le compte Meta créé pour ce test est temporairement bloqué en envoi par Meta (erreur
  `131031 Business Account locked`, vérification d'entreprise exigée) ; la réception fonctionne. Les vidéos
  utilisent donc le mode `hybrid` (entrée simulée, envoi réel via Infobip) — voir
  [Pourquoi une démo « hybride » ?](#pourquoi-une-démo--hybride--).
- **Essai Infobip :** numéro de test partagé, envoi uniquement vers des numéros vérifiés, 100 messages. En production :
  un numéro WhatsApp dédié, seule la configuration change.
- **Sandbox Twilio :** numéro partagé, chaque testeur doit d'abord envoyer `join <code>`. En production : un numéro
  WhatsApp dédié (Twilio ou Meta), seule la configuration change.
- **Base SQLite** pour la démo (une instance) ; Cloud SQL décrit pour la production.
- **Identité patient** fondée sur le numéro WhatsApp + l'identifiant imprimé dans le PDF ; en réel, ajouter une
  vérification forte (date de naissance, code envoyé par le cabinet) et la conformité santé (hébergement HDS).
- Pistes : commandes multi-produits guidées, paiement, transfert vers un humain, tableau de bord pour le médecin,
  mise en cache du prompt (coût), streaming des notes vocales longues.

## 🔐 Sécurité
- Secrets uniquement dans `.env` (ignoré par git) en local et dans Secret Manager en production.
- Chaque webhook est vérifié par **HMAC-SHA256** (`X-Hub-Signature-256`) ; la vérification du verify token est à temps constant.
- `APP_ENV=prod` refuse de démarrer sans ses secrets ou avec le fournisseur `console`.
- Conteneur non-root ; identité d'exécution à privilèges minimaux.
