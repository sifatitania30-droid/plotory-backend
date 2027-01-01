
import json
import httpx

from google import genai
from google.genai import types
from app.config import settings


_client = None

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"


def client():
    global _client

    if _client is None:
        _client = genai.Client(
            api_key=settings.gemini_api_key
        )

    return _client


def _should_fallback(error: Exception) -> bool:
    """Hanya fallback untuk gangguan sementara Gemini."""

    if isinstance(error, httpx.TransportError):
        return True

    status_code = (
        getattr(error, "code", None)
        or getattr(error, "status_code", None)
    )

    return status_code in (408, 429, 500, 502, 503, 504)


def _generate_with_gemini(
    system: str,
    prompt: str,
    temperature: float,
    json_mode: bool = False
) -> str:

    config = types.GenerateContentConfig(
        system_instruction=system,
        temperature=temperature,
        **(
            {"response_mime_type": "application/json"}
            if json_mode else {}
        )
    )

    response = client().models.generate_content(
        model=settings.gemini_model,
        contents=prompt,
        config=config
    )

    return response.text or ""


def _generate_with_groq(
    system: str,
    prompt: str,
    temperature: float,
    json_mode: bool = False
) -> str:

    if not settings.groq_api_key:
        raise RuntimeError(
            "Groq API key belum dikonfigurasi."
        )

    payload = {
        "model": settings.groq_model,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": prompt}
        ],
        "temperature": temperature
    }

    if json_mode:
        payload["response_format"] = {
            "type": "json_object"
        }

    response = httpx.post(
        GROQ_URL,
        headers={
            "Authorization": f"Bearer {settings.groq_api_key}",
            "Content-Type": "application/json"
        },
        json=payload,
        timeout=60.0
    )

    response.raise_for_status()

    data = response.json()

    return data["choices"][0]["message"]["content"] or ""


def generate_agent_with_groq(messages: list, tools: list) -> dict:
    if not settings.groq_api_key:
        raise RuntimeError(
            "Groq API key belum dikonfigurasi."
        )

    response = httpx.post(
        GROQ_URL,
        headers={
            "Authorization": f"Bearer {settings.groq_api_key}",
            "Content-Type": "application/json"
        },
        json={
            "model": settings.groq_model,
            "messages": messages,
            "tools": tools,
            "tool_choice": "auto",
            "temperature": 0.4
        },
        timeout=60.0
    )
    response.raise_for_status()
    message = response.json()["choices"][0]["message"]

    calls = []
    for call in message.get("tool_calls", []):
        function = call["function"]
        calls.append({
            "id": call["id"],
            "name": function["name"],
            "args": json.loads(function.get("arguments") or "{}")
        })

    return {
        "message": message,
        "text": message.get("content") or "",
        "function_calls": calls
    }


def _generate(
    system: str,
    prompt: str,
    temperature: float,
    json_mode: bool = False
) -> str:

    try:
        return _generate_with_gemini(
            system,
            prompt,
            temperature,
            json_mode
        )

    except Exception as gemini_error:

        if not _should_fallback(gemini_error):
            raise

        print(
            "Gemini mengalami gangguan sementara. "
            "Mencoba Groq sebagai fallback."
        )

        try:
            return _generate_with_groq(
                system,
                prompt,
                temperature,
                json_mode
            )

        except Exception as groq_error:
            raise RuntimeError(
                "Gemini dan Groq tidak dapat memproses "
                "permintaan. Periksa ketersediaan layanan "
                "dan kuota API."
            ) from groq_error


def generate_text(
    system: str,
    prompt: str,
    temperature: float = 0.7
) -> str:

    return _generate(
        system,
        prompt,
        temperature
    )


def generate_json(
    system: str,
    prompt: str,
    temperature: float = 0.3
) -> dict:

    response = _generate(
        system,
        prompt,
        temperature,
        json_mode=True
    )

    try:
        return json.loads(response)

    except (TypeError, json.JSONDecodeError):
        raise ValueError(
            "Respons AI bukan JSON yang valid, coba ulangi"
        )
