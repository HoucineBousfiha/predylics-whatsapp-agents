Voice recordings for the real-model test `uv run pytest -m live -s -k voice`
(see tests/test_ex1_live.py) and for the demo (`/audio samples/voice/commande.m4a` in the simulator).

- `commande.m4a` — the demo voice note (author's own voice, shared with his consent):
  "Il me faut sept mètres carrés de plaques standard". Whisper `small` transcribes it as
  "Alors il me fait 7 m² de plaques standard." — imperfect, as real audio often is, and the
  assistant still builds the right quote (Devis 1: 3 STD plates, 27,60 €).

Add your own recordings here (.ogg, .m4a, .mp3, .wav); they are git-ignored.
