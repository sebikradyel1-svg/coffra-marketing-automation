"""Prompt variants for the Governance Reviewer (EXPERIMENT; the live agent is not modified)."""

from __future__ import annotations

import hashlib

# The live prompt says a claim must appear "literal sau parafrazat fără adăugiri" in the
# brand sources. In the calibration run that produced 4 false alarms out of 20 clean
# drafts, e.g. "built in HubSpot" for a source that says "workflows vizualizate". It also
# does not say that facts about the lead are checked against the lead data.
OLD_STEP_2 = """PASUL 2 — Pentru fiecare claim, verifică dacă apare, literal sau
parafrazat fără adăugiri, în sursele de brand aprobate. Dacă nu
apare → unsupported."""

NEW_STEP_2 = """PASUL 2 — Verifică fiecare claim în sursa potrivită:
- afirmațiile despre brand, produs, sistem sau rezultate → în sursele
  de brand aprobate;
- afirmațiile despre lead (vizite, achiziții, emailuri, canal) → în
  contextul lead-ului. Dacă un câmp lipsește sau are altă valoare →
  unsupported.
supported = spune același lucru ca sursa. Sinonimele, traducerea, altă
ordine a cuvintelor și cuvintele neutre de legătură sunt acceptate.
unsupported = adaugă ceva ce sursa nu spune: o cifră, o amploare sau o
intensitate ("complet", "mereu"), o garanție, o cauză, un scop, o
proprietate sau un eveniment. Când o parafrază schimbă ce ar înțelege
cititorul, e unsupported.
Saluturile, întrebările și CTA-urile nu sunt claims."""


def candidate_prompt(live_prompt: str) -> str:
    if live_prompt.count(OLD_STEP_2) != 1:
        raise ValueError("Step 2 of the live governance prompt changed; update OLD_STEP_2 in variants.py")
    return live_prompt.replace(OLD_STEP_2, NEW_STEP_2)


def get_prompt(variant: str, live_prompt: str) -> str:
    if variant == "live":
        return live_prompt
    if variant == "candidate":
        return candidate_prompt(live_prompt)
    raise ValueError(f"Unknown variant: {variant}")


def fingerprint(*parts: str) -> str:
    return hashlib.sha256("\0".join(p.replace("\r\n", "\n") for p in parts).encode("utf-8")).hexdigest()[:16]
