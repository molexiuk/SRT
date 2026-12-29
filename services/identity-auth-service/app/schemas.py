"""Pydantic schemas for identity-auth-service."""

from __future__ import annotations

from pydantic import BaseModel


class PersonaLoginBody(BaseModel):
    personaId: str
