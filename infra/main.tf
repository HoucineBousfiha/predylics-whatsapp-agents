# =============================================================================
# Google Cloud architecture — Predylics WhatsApp agents
#
#   Meta WhatsApp Cloud API ──HTTPS webhook (HMAC-signed)──▶ Cloud Run "app"
#                                                               │ runs as SA "runtime"
#             ┌──────────────────────────┬──────────────────────┼─────────────────────┐
#             ▼                          ▼                      ▼                     ▼
#     Secret Manager             Cloud Storage bucket     Artifact Registry      (Cloud SQL —
#  (WhatsApp token, App      (doctor.yaml + prescription   (container images,     described below)
#   Secret, verify token,     PDFs, mounted read-only at    pushed by CI)
#   Anthropic key)            /mnt/doctor: the doctor edits
#                             files, no code change)
#
# Apply:  terraform -chdir=infra init
#         terraform -chdir=infra apply -var project_id=<id> -var image=<region>-docker.pkg.dev/<id>/apps/app:<tag>
# =============================================================================

terraform {
  required_version = ">= 1.6"
  required_providers {
    google = {
      source  = "hashicorp/google"
      version = ">= 6.0"
    }
  }
  # Proposed for a team: remote state in a GCS bucket
  # backend "gcs" { bucket = "<project>-tfstate" prefix = "predylics-whatsapp-agents" }
}

# ----------------------------------------------------------------------------- parameters

variable "project_id" {
  description = "Google Cloud project ID"
  type        = string
}

variable "region" {
  description = "Region for Cloud Run, Artifact Registry and the bucket"
  type        = string
  default     = "europe-west1"
}

variable "image" {
  description = "Container image to deploy (built and pushed by CI)"
  type        = string
}

variable "service_name" {
  description = "Cloud Run service name"
  type        = string
  default     = "predylics-whatsapp-agents"
}

variable "ex1_phone_number_id" {
  description = "PIOLET WhatsApp business number (Meta phone number ID) — configurable"
  type        = string
  default     = ""
}

variable "llm_model" {
  description = "Claude model used by the Ex1 agent"
  type        = string
  default     = "claude-sonnet-5-5"
}

provider "google" {
  project = var.project_id
  region  = var.region
}

locals {
  # Secret Manager secret id => environment variable read by app/config.py
  secrets = {
    "whatsapp-token"        = "WHATSAPP_TOKEN"
    "whatsapp-app-secret"   = "WHATSAPP_APP_SECRET"
    "whatsapp-verify-token" = "WHATSAPP_VERIFY_TOKEN"
    "anthropic-api-key"     = "ANTHROPIC_API_KEY"
  }
  doctor_mount = "/mnt/doctor"
}

# ----------------------------------------------------------------------------- APIs

resource "google_project_service" "apis" {
  for_each = toset([
    "run.googleapis.com",
    "secretmanager.googleapis.com",
    "artifactregistry.googleapis.com",
    "storage.googleapis.com",
    "iam.googleapis.com",
  ])
  service            = each.value
  disable_on_destroy = false
}

# ----------------------------------------------------------------------------- runtime identity

# The identity the application runs as. Least privilege: it can only read its own secrets
# and the doctor's files — nothing else in the project.
resource "google_service_account" "runtime" {
  account_id   = "whatsapp-agents-runtime"
  display_name = "Runtime identity of the WhatsApp agents (Cloud Run)"
}

# ----------------------------------------------------------------------------- secrets

# Values are added out of band, never in Terraform state:
#   printf '%s' "$VALUE" | gcloud secrets versions add whatsapp-token --data-file=-
resource "google_secret_manager_secret" "app" {
  for_each  = local.secrets
  secret_id = each.key
  replication {
    auto {}
  }
  depends_on = [google_project_service.apis]
}

resource "google_secret_manager_secret_iam_member" "runtime_access" {
  for_each  = google_secret_manager_secret.app
  secret_id = each.value.id
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:${google_service_account.runtime.email}"
}

# ----------------------------------------------------------------------------- doctor's files (Ex2)

# doctor.yaml + prescription PDFs. The doctor (or the clinic's admin) uploads/replaces files
# here; the app re-reads doctor.yaml when it changes — no redeploy, no code change.
resource "google_storage_bucket" "doctor_files" {
  name                        = "${var.project_id}-doctor-files"
  location                    = var.region
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"
  versioning {
    enabled = true # every prescription version is kept
  }
  depends_on = [google_project_service.apis]
}

resource "google_storage_bucket_iam_member" "runtime_reads_doctor_files" {
  bucket = google_storage_bucket.doctor_files.name
  role   = "roles/storage.objectViewer"
  member = "serviceAccount:${google_service_account.runtime.email}"
}

# ----------------------------------------------------------------------------- images

resource "google_artifact_registry_repository" "images" {
  repository_id = "apps"
  location      = var.region
  format        = "DOCKER"
  description   = "Container images built by GitHub Actions"
  depends_on    = [google_project_service.apis]
}

# ----------------------------------------------------------------------------- application service

resource "google_cloud_run_v2_service" "app" {
  name                = var.service_name
  location            = var.region
  ingress             = "INGRESS_TRAFFIC_ALL" # Meta must reach the webhook
  deletion_protection = false

  template {
    # >>> the link between the service and its runtime identity <<<
    service_account = google_service_account.runtime.email

    execution_environment            = "EXECUTION_ENVIRONMENT_GEN2" # required for the GCS volume
    max_instance_request_concurrency = 20
    timeout                          = "60s"

    scaling {
      min_instance_count = 1 # webhook answers fast, Whisper model stays loaded
      max_instance_count = 1 # SQLite demo database: single writer (see Cloud SQL below)
    }

    volumes {
      name = "doctor-files"
      gcs {
        bucket    = google_storage_bucket.doctor_files.name
        read_only = true
      }
    }

    containers {
      image = var.image

      ports {
        container_port = 8080
      }

      resources {
        limits = {
          cpu    = "2"
          memory = "2Gi"
        }
        cpu_idle          = false # CPU stays allocated: messages are processed AFTER the fast 200
        startup_cpu_boost = true
      }

      env {
        name  = "APP_ENV"
        value = "prod" # refuses to start if a secret is missing
      }
      env {
        name  = "WHATSAPP_PROVIDER"
        value = "meta"
      }
      env {
        name  = "EX1_PHONE_NUMBER_ID"
        value = var.ex1_phone_number_id
      }
      env {
        name  = "LLM_MODEL"
        value = var.llm_model
      }
      env {
        name  = "WHISPER_MODEL"
        value = "small" # baked into the image by the Dockerfile
      }
      env {
        name  = "DOCTOR_CONFIG_PATH"
        value = "${local.doctor_mount}/doctor.yaml"
      }
      env {
        name  = "DATABASE_URL"
        value = "sqlite:////tmp/app.db" # demo only — see Cloud SQL below
      }

      dynamic "env" {
        for_each = local.secrets
        content {
          name = env.value
          value_source {
            secret_key_ref {
              secret  = google_secret_manager_secret.app[env.key].secret_id
              version = "latest"
            }
          }
        }
      }

      volume_mounts {
        name       = "doctor-files"
        mount_path = local.doctor_mount
      }

      startup_probe {
        http_get {
          path = "/health"
        }
        period_seconds    = 5
        failure_threshold = 24
      }
      liveness_probe {
        http_get {
          path = "/health"
        }
        period_seconds = 30
      }
    }
  }

  lifecycle {
    # CI deploys new images with `gcloud run deploy --image`; Terraform owns everything else.
    ignore_changes = [template[0].containers[0].image, client, client_version]
  }

  depends_on = [
    google_project_service.apis,
    google_secret_manager_secret_iam_member.runtime_access,
    google_storage_bucket_iam_member.runtime_reads_doctor_files,
  ]
}

# Public endpoint: Meta's servers call the webhook. Security is in the app:
# HMAC signature (X-Hub-Signature-256) on every POST, verify token on the GET handshake.
resource "google_cloud_run_v2_service_iam_member" "public_webhook" {
  name     = google_cloud_run_v2_service.app.name
  location = google_cloud_run_v2_service.app.location
  role     = "roles/run.invoker"
  member   = "allUsers"
}

output "service_url" {
  value = google_cloud_run_v2_service.app.uri
}

output "webhook_url" {
  description = "Paste into Meta > WhatsApp > Configuration > Callback URL"
  value       = "${google_cloud_run_v2_service.app.uri}/webhook"
}

output "doctor_files_bucket" {
  value = google_storage_bucket.doctor_files.name
}

# =============================================================================
# Described, not provisioned (role and dependencies)
# =============================================================================
#
# Cloud SQL for PostgreSQL — production database
#   Role: durable stock, quotes, orders, deliveries; lets Cloud Run scale above 1 instance.
#   Resources: google_sql_database_instance (POSTGRES_16, private IP) + google_sql_database
#              + google_sql_user (password in Secret Manager "database-url").
#   Depends on: sqladmin API; runtime SA gets roles/cloudsql.client; the service gets a
#   Cloud SQL volume / connector and DATABASE_URL from the secret; max_instance_count can grow.
#   App change: none (SQLAlchemy URL) + add the `psycopg` driver.
#
# CI/CD identity — Workload Identity Federation (no JSON key in GitHub)
#   Resources: google_iam_workload_identity_pool "github" + provider (issuer
#   https://token.actions.githubusercontent.com, condition on the repository),
#   google_service_account "deployer".
#   Depends on: deployer gets roles/run.developer, roles/artifactregistry.writer and
#   roles/iam.serviceAccountUser on the runtime SA; the pool gets
#   roles/iam.workloadIdentityUser on the deployer for this repository only.
#   Used by .github/workflows/ci.yml (job "deploy").
#
# Observability
#   Cloud Logging receives the app's structured logs (delivery failures such as 131031,
#   ex2 MISMATCH warnings). Proposed: google_monitoring_alert_policy on log-based metrics
#   "delivery FAILED" and "ex2: MISMATCH" → email notification channel.
