"""French replies for the doctor's WhatsApp number. Short, neutral, no medical content."""

from __future__ import annotations

from datetime import datetime

UNKNOWN_SENDER = (
    "Bonjour, ce numéro n'est pas enregistré auprès du cabinet. Merci de contacter le secrétariat."
)
SEND_PDF = (
    "Bonjour, pour recevoir votre ordonnance, envoyez ici votre résultat d'analyse au format PDF."
)
NOT_PDF = "Ce fichier n'est pas un PDF. Merci d'envoyer votre résultat d'analyse au format PDF."
UNREADABLE = "Je n'arrive pas à lire ce PDF. Pouvez-vous le renvoyer ?"
UNVERIFIABLE = (
    "Je ne trouve pas votre identifiant patient dans ce document. Aucune ordonnance n'a été "
    "envoyée ; le cabinet va vérifier."
)
MISMATCH = (
    "Ce document ne correspond pas à votre dossier patient. Aucune ordonnance n'a été envoyée. "
    "Vérifiez le fichier ou contactez le cabinet."
)
NOT_AUTHORIZED = (
    "Résultat bien reçu, merci. Votre ordonnance n'est pas encore validée par le médecin : "
    "vous la recevrez ici dès qu'elle le sera."
)
TEMPORARY_ISSUE = (
    "Résultat bien reçu, mais l'ordonnance n'a pas pu être envoyée pour le moment. "
    "Renvoyez votre résultat un peu plus tard ou contactez le cabinet."
)


def prescription_caption(doctor_name: str, patient_name: str | None) -> str:
    hello = f"Bonjour {patient_name}" if patient_name else "Bonjour"
    return (
        f"{hello}, nous avons bien reçu votre résultat d'analyse. "
        f"Voici l'ordonnance préparée pour vous — {doctor_name}."
    )


def already_sent(sent_at: datetime | None) -> str:
    if sent_at is None:
        return "Votre ordonnance est en cours d'envoi."
    return (
        f"Votre ordonnance vous a déjà été envoyée le {sent_at:%d/%m/%Y à %H:%M} (UTC), "
        "plus haut dans cette conversation."
    )
