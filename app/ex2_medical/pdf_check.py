"""Reads the patient identifier printed in a lab-result PDF."""

from __future__ import annotations

import io
import re

from pypdf import PdfReader
from pypdf.errors import PdfReadError

# "Identifiant patient fictif / P01", "Identifiant patient : P02"...
PATIENT_ID = re.compile(r"Identifiant\s+patient(?:\s+\w+)?\s*[/:]\s*([A-Z]{1,3}\d{1,8})\b")


class UnreadableDocument(ValueError):
    pass


def extract_text(pdf: bytes) -> str:
    if not pdf.startswith(b"%PDF"):
        raise UnreadableDocument("not a PDF file")
    try:
        reader = PdfReader(io.BytesIO(pdf))
        return "\n".join(page.extract_text() or "" for page in reader.pages)
    except (PdfReadError, ValueError, KeyError, TypeError) as exc:
        raise UnreadableDocument(str(exc)) from exc


def patient_ids(pdf: bytes) -> set[str]:
    """Every patient identifier found in the document (normally exactly one)."""
    return set(PATIENT_ID.findall(extract_text(pdf)))
