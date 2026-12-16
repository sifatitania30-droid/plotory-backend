
import json

from google import genai
from google.genai import types

from app.config import settings


_client = None


def client():
    global _client

    if _client is None:
        _client = genai.Client(
            api_key=settings.gemini_api_key
        )

    return _client


def generate_text(
    system: str,
    prompt: str,
    temperature: float = 0.7
) -> str:

    resp = client().models.generate_content(
        model=settings.gemini_model,
        contents=prompt,
        config=types.GenerateContentConfig(
            system_instruction=system,
            temperature=temperature
        )
    )

    return resp.text or ''


def generate_json(
    system: str,
    prompt: str,
    temperature: float = 0.3
) -> dict:

    resp = client().models.generate_content(
        model=settings.gemini_model,
        contents=prompt,
        config=types.GenerateContentConfig(
            system_instruction=system,
            temperature=temperature,
            response_mime_type='application/json'
        )
    )

    try:
        return json.loads(resp.text)

    except (TypeError, json.JSONDecodeError):
        raise ValueError(
            'Respons AI bukan JSON yang valid, coba ulangi'
        )
