import json
import httpx
from django.conf import settings
from django.views.decorators.csrf import csrf_exempt
from django.http import JsonResponse
from django.views.decorators.http import require_POST
from users.models import User


# ─── LLM wrapper ──────────────────────────────────────────────────────────────

def call_mistral(prompt: str, system: str = "") -> str:
    """
    Supports two backends:
      - 'ollama'  → local Ollama server running mistral
      - 'api'     → Mistral cloud API (mistral-large-latest etc.)
    """
    backend = settings.MISTRAL_BACKEND

    if backend == "ollama":
        url = f"{settings.OLLAMA_BASE_URL}/api/chat"
        payload = {
            "model": settings.OLLAMA_MODEL,
            "stream": False,
            "messages": [
                *([ {"role": "system", "content": system} ] if system else []),
                {"role": "user", "content": prompt},
            ],
        }
        with httpx.Client(timeout=120) as client:
            resp = client.post(url, json=payload)
            resp.raise_for_status()
            data = resp.json()
            return data["message"]["content"]

    elif backend == "api":
        url = "https://api.mistral.ai/v1/chat/completions"
        headers = {
            "Authorization": f"Bearer {settings.MISTRAL_API_KEY}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": settings.MISTRAL_API_MODEL,
            "messages": [
                *([ {"role": "system", "content": system} ] if system else []),
                {"role": "user", "content": prompt},
            ],
        }
        with httpx.Client(timeout=120) as client:
            resp = client.post(url, json=payload, headers=headers)
            resp.raise_for_status()
            data = resp.json()
            return data["choices"][0]["message"]["content"]

    raise ValueError(f"Unknown MISTRAL_BACKEND: {backend}")


SYSTEM_PROMPT = (
    "You are a helpful, concise assistant available via Discord. "
    "Keep answers clear and under 1800 characters when possible."
)


# ─── Bot API auth middleware ───────────────────────────────────────────────────

def bot_auth(view_func):
    """Decorator: only allow requests with the correct X-Bot-API-Key header."""
    def wrapper(request, *args, **kwargs):
        key = request.headers.get("X-Bot-API-Key", "")
        if key != settings.BOT_API_KEY:
            return JsonResponse({"status": "error", "detail": "Unauthorized"}, status=401)
        return view_func(request, *args, **kwargs)
    return wrapper


# ─── Views ────────────────────────────────────────────────────────────────────

@csrf_exempt
@require_POST
@bot_auth
def chat_endpoint(request):
    """
    POST /api/chat/
    Body: { discord_id, username, message }
    Returns: { status, reply, credits_left, total_credits }
    """
    try:
        body       = json.loads(request.body)
        discord_id = body.get("discord_id", "").strip()
        username   = body.get("username", "").strip()
        message    = body.get("message", "").strip()
    except (json.JSONDecodeError, AttributeError):
        return JsonResponse({"status": "error", "detail": "Invalid JSON"}, status=400)

    if not discord_id or not message:
        return JsonResponse({"status": "error", "detail": "Missing fields"}, status=400)

    # Get or create user keyed by Discord ID
    user, _ = User.objects.get_or_create(
        discord_id=discord_id,
        defaults={
            "username":          f"discord_{discord_id}",
            "discord_username":  username,
            "credits_left":      settings.FREE_CREDITS,
            "total_credits":     settings.FREE_CREDITS,
        },
    )

    if not user.has_credits():
        return JsonResponse({
            "status":        "no_credits",
            "credits_left":  0,
            "total_credits": user.total_credits,
            "plan":          user.plan,
        })

    # Deduct credit before calling LLM (pessimistic deduction)
    user.deduct_credit()

    try:
        reply = call_mistral(message, system=SYSTEM_PROMPT)
    except Exception as e:
        # Refund on LLM failure
        user.credits_left += settings.CREDITS_PER_MSG
        user.save(update_fields=["credits_left"])
        return JsonResponse({"status": "error", "detail": f"LLM error: {str(e)}"}, status=502)

    return JsonResponse({
        "status":        "ok",
        "reply":         reply,
        "credits_left":  user.credits_left,
        "total_credits": user.total_credits,
        "plan":          user.plan,
    })


@csrf_exempt
@require_POST
@bot_auth
def credits_endpoint(request):
    """
    POST /api/credits/
    Body: { discord_id, username }
    """
    try:
        body       = json.loads(request.body)
        discord_id = body.get("discord_id", "").strip()
        username   = body.get("username", "").strip()
    except (json.JSONDecodeError, AttributeError):
        return JsonResponse({"status": "error", "detail": "Invalid JSON"}, status=400)

    user, _ = User.objects.get_or_create(
        discord_id=discord_id,
        defaults={
            "username":         f"discord_{discord_id}",
            "discord_username": username,
            "credits_left":     settings.FREE_CREDITS,
            "total_credits":    settings.FREE_CREDITS,
        },
    )

    return JsonResponse({
        "status":        "ok",
        "credits_left":  user.credits_left,
        "total_credits": user.total_credits,
        "plan":          user.plan,
    })
