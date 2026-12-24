"""Shared canonical vital label mapping for extraction and analytics."""

from __future__ import annotations

VITAL_DISPLAY = {
    "age": "Age",
    "gender": "Gender",
    "job": "Job",
    "work": "Work",
    "school": "School",
    "education": "Education",
    "religion": "Religion",
    "politics": "Politics",
    "ethnicity": "Ethnicity",
    "height": "Height",
    "relationship": "Relationship type",
    "relationship type": "Relationship type",
    "relationship status": "Relationship type",
    "children": "Children",
    "family plans": "Family plans",
    "pets": "Pets",
    "drinking": "Drinking",
    "smoking": "Smoking",
    "drugs": "Drugs",
    "languages": "Languages",
    "languages spoken": "Languages Spoken",
    "sexual orientation": "Sexual orientation",
    "sexuality": "Sexuality",
    "looking for": "Looking for",
    "dating intentions": "Dating intentions",
    "hometown": "Hometown",
    "lives in": "Lives in",
    "location": "Location",
    "from": "From",
    "star sign": "Star sign",
    "zodiac": "Star sign",
    "zodiac sign": "Zodiac Sign",
    "vices": "Vices",
    "marijuana": "Marijuana",
}

# Analytics dimensions merge display-label variants that describe the same trait.
VITAL_CANONICAL_ALIASES = {
    "Sexual orientation": "Sexuality",
    "Star sign": "Zodiac Sign",
    "Languages": "Languages Spoken",
    "Lives in": "Location",
    "From": "Hometown",
    "Work": "Job",
}


def canonical_vital_label(label: str) -> str | None:
    """Return the canonical analytics label for a raw vital label, or None."""
    key = " ".join(label.casefold().split())
    if not key:
        return None
    display = VITAL_DISPLAY.get(key)
    if display is None:
        return None
    return VITAL_CANONICAL_ALIASES.get(display, display)
