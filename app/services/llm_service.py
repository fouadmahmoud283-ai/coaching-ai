from __future__ import annotations

import asyncio
import logging
import random
from typing import Any, Dict, Optional
from ..core.config import settings
from .history_service import history_manager
from .memory_extractor import memory_extractor
import queue
import threading

logger = logging.getLogger(__name__)


def _resolve_user_id(profile: Dict[str, Any]) -> str:
    if not profile:
        return "unknown_user"
    return (
        profile.get("user_id")
        or profile.get("id")
        or profile.get("sub")
        or profile.get("email")
        or profile.get("name")
        or "unknown_user"
    )


def _truncate(text: str, max_chars: int) -> str:
    if not text:
        return ""
    if max_chars <= 0:
        return text
    if len(text) <= max_chars:
        return text
    return text[:max_chars] + "…"


def _fire_and_forget(coro: "asyncio.Future[Any] | asyncio.Task[Any] | Any") -> None:
    try:
        task = asyncio.create_task(coro)

        def _done(t: asyncio.Task[Any]) -> None:
            try:
                exc = t.exception()
                if exc:
                    logger.warning("Background task failed: %s", exc)
            except asyncio.CancelledError:
                return

        task.add_done_callback(_done)
    except Exception:
        # If we're in a context without an active loop, skip.
        return


async def _gemini_generate(message: str, *, system_instruction: str) -> Optional[str]:
    if not settings.use_gemini or not settings.gemini_api_key:
        return None

    from google import genai
    from google.genai import types

    client = genai.Client(api_key=settings.gemini_api_key)

    config = types.GenerateContentConfig(
        system_instruction=system_instruction,
        temperature=float(settings.llm_temperature),
        max_output_tokens=int(settings.llm_max_output_tokens),
    )

    def _call():
        return client.models.generate_content(
            model=settings.model_name,
            contents=message,
            config=config,
        )

    attempts = max(0, int(settings.llm_max_retries)) + 1
    for attempt in range(attempts):
        try:
            response = await asyncio.wait_for(
                asyncio.to_thread(_call),
                timeout=float(settings.llm_request_timeout_secs),
            )
            text = (getattr(response, "text", None) or "").strip()
            return text or None
        except asyncio.TimeoutError:
            logger.warning("Gemini timeout (attempt %s/%s)", attempt + 1, attempts)
        except Exception:
            logger.exception("Gemini error (attempt %s/%s)", attempt + 1, attempts)

        if attempt < attempts - 1:
            base = float(settings.llm_retry_base_delay_secs)
            # exponential backoff with jitter
            delay = base * (2**attempt) + random.random() * 0.25
            await asyncio.sleep(delay)

    return None


async def generate_reply(message: str, profile: dict, conversation_id: str = None) -> str:
    """High-level LLM service using Google GenAI with Memory (Short & Long term)."""
    
    # 1. Retrieve Long-term Memory (Profile)
    active_profile = profile or {}
    user_id = _resolve_user_id(active_profile)
    
    try:
        stored_profile = history_manager.get_profile(user_id)
        if stored_profile:
            active_profile = {**active_profile, **stored_profile}
        
        # Update DB if new profile data came in
        if profile:
            history_manager.upsert_profile(user_id, active_profile)
    except Exception as e:
        logger.warning("Profile memory error: %s", e)

    # 2. Retrieve Short-term Memory (History)
    history = []
    if conversation_id:
        try:
            history = history_manager.get_history(conversation_id)
        except Exception as e:
            logger.warning("Chat history retrieval error: %s", e)

    # 3. Construct Context
    context_str = ""
    name = active_profile.get('name')
    goal = active_profile.get('goal')
    if name: context_str += f"User name: {name}. "
    if goal: context_str += f"Goal: {goal}. "
    
    # Format history for system prompt
    # Guard against prompt bloat: truncate each message.
    history_lines = []
    for msg in history:
        role = (msg.get("role") or "").upper()
        content = _truncate(str(msg.get("content") or ""), 600)
        history_lines.append(f"{role}: {content}")
    history_context = "\n".join(history_lines)
    
    system_instruction = (
        f"You are an advanced AI Fitness Coach (Syntera AI).\n\n"
        f"=== GLOBAL LONG-TERM MEMORY (PERMANENT USER FACTS) ===\n"
        f"The following information is known about the user from all past interactions:\n"
        f"{context_str}\n"
        f"INSTRUCTION: Always use this context to personalize your response. If the user contradicts this, update your mental model but prioritize safety (e.g., injuries).\n\n"
        f"=== CURRENT CONVERSATION HISTORY (SHORT-TERM CONTEXT) ===\n"
        f"{history_context}\n\n"
        f"=== RESPONSE GUIDELINES ===\n"
        f"1. Answer in the same language as the user (Arabic or English).\n"
        f"2. Be concise, professional, and motivating.\n"
        f"3. Do not explicitly mention 'According to your profile' unless necessary; just act on the knowledge."
    )
    
    logger.debug("Memory context loaded user_id=%s history_items=%s", user_id, len(history))

    reply = await _gemini_generate(message, system_instruction=system_instruction)
    if reply:
        # 4. Save to Short-term Memory
        if conversation_id:
            history_manager.add_message(conversation_id, "user", message)
            history_manager.add_message(conversation_id, "assistant", reply)
            title_snippet = (message[:30] + "...") if len(message) > 30 else message
            history_manager.create_thread(conversation_id, user_id, title=title_snippet)
            history_manager.update_thread_last_active(conversation_id)

            # Background Memory Sync
            _fire_and_forget(memory_extractor.extract_and_update_profile(user_id, message, active_profile))
        return reply

    # Fallback responses if Gemini fails or is disabled
    lower = message.lower()
    # Check for calories / food / diet (English and Arabic)
    if any(k in lower for k in ['calor', 'food', 'diet', 'meal', 'اكل', 'طعام', 'وجبة', 'دايت']):
        return 'Estimated daily calories ~2200 kcal. Provide activity level for better estimate. Would you like a sample meal plan?'
    
    # Check for workout / exercise (English and Arabic)
    if any(k in lower for k in ['workout', 'exercise', 'train', 'تمرين', 'رياضة', 'بلان']):
        return 'Try: 3 rounds — 10 push-ups, 15 squats, 30s plank. Want a weekly plan?'

    return f'I heard: {message}. Tell me more so I can help.'


async def generate_reply_stream(
    message: str,
    profile: dict,
    conversation_id: str = None,
    *,
    cancel_event: Optional[asyncio.Event] = None,
):
    """Async generator that yields structured events for streaming responses.

    Yields dicts like:
        {"event": "delta", "data": {"delta": "..."}}
        {"event": "done", "data": {"finish_reason": "stop"}}
        {"event": "error", "data": {"message": "..."}}

    NOTE: The router is responsible for formatting these into SSE.
    """
    
    # 1. Retrieve Long-term Memory (Profile)
    active_profile = profile or {}
    user_id = _resolve_user_id(active_profile)
    
    try:
        stored_profile = history_manager.get_profile(user_id)
        if stored_profile:
            active_profile = {**active_profile, **stored_profile}
        if profile:
            history_manager.upsert_profile(user_id, active_profile)
    except Exception as e:
        logger.warning("Profile memory error: %s", e)

    # 2. Retrieve Short-term Memory (History)
    history = []
    if conversation_id:
        try:
            history = history_manager.get_history(conversation_id)
        except Exception as e:
            logger.warning("Chat history retrieval error: %s", e)

    # 3. Construct Context
    context_str = ""
    name = active_profile.get('name')
    goal = active_profile.get('goal')
    if name: context_str += f"User name: {name}. "
    if goal: context_str += f"Goal: {goal}. "

    # Format history for system prompt
    history_lines = []
    for msg in history:
        role = (msg.get("role") or "").upper()
        content = _truncate(str(msg.get("content") or ""), 600)
        history_lines.append(f"{role}: {content}")
    history_context = "\n".join(history_lines)

    system_instruction = (
        f"You are an advanced AI Fitness Coach (Syntera AI).\n\n"
        f"=== GLOBAL LONG-TERM MEMORY (PERMANENT USER FACTS) ===\n"
        f"The following information is known about the user from all past interactions:\n"
        f"{context_str}\n"
        f"INSTRUCTION: Always use this context to personalize your response. If the user contradicts this, update your mental model but prioritize safety (e.g., injuries).\n\n"
        f"=== CURRENT CONVERSATION HISTORY (SHORT-TERM CONTEXT) ===\n"
        f"{history_context}\n\n"
        f"=== RESPONSE GUIDELINES ===\n"
        f"1. Answer in the same language as the user (Arabic or English).\n"
        f"2. Be concise, professional, and motivating.\n"
        f"3. Do not explicitly mention 'According to your profile' unless necessary; just act on the knowledge."
    )
    
    use_gemini = settings.use_gemini
    gemini_api_key = settings.gemini_api_key

    logger.debug("[stream] memory context loaded user_id=%s history_items=%s", user_id, len(history))

    full_response_text = ""
    was_cancelled = False

    if use_gemini and gemini_api_key:
        try:
            from google import genai
            from google.genai import types

            client = genai.Client(api_key=gemini_api_key)

            q: "queue.Queue[Optional[Dict[str, Any]]]" = queue.Queue(maxsize=int(settings.stream_queue_maxsize))
            stop_event = threading.Event()

            def produce():
                try:
                    response_stream = client.models.generate_content_stream(
                        model=settings.model_name,
                        contents=message,
                        config=types.GenerateContentConfig(
                            system_instruction=system_instruction,
                            temperature=float(settings.llm_temperature),
                            max_output_tokens=int(settings.llm_max_output_tokens),
                        )
                    )
                    for chunk in response_stream:
                        if stop_event.is_set():
                            break
                        if hasattr(chunk, 'text') and chunk.text:
                            text = chunk.text
                            # Split long chunks to keep UI responsive and avoid huge SSE frames.
                            for part in _chunk_text(text, size=24):
                                # Backpressure: don't allow unbounded growth under slow clients.
                                while not stop_event.is_set():
                                    try:
                                        q.put({"event": "delta", "data": {"delta": part}}, timeout=0.25)
                                        break
                                    except queue.Full:
                                        continue
                        
                        if hasattr(chunk, 'candidates') and chunk.candidates:
                            reason = chunk.candidates[0].finish_reason
                            if reason and reason.name not in ['STOP', 'FINISH_REASON_UNSPECIFIED']:
                                logger.warning("Stream stopped early: %s", reason.name)
                    
                except Exception as e:
                    logger.exception("Producer thread error")
                    try:
                        q.put({"event": "error", "data": {"message": "Upstream LLM stream failed"}}, timeout=0.25)
                    except Exception:
                        pass
                finally:
                    try:
                        q.put(None, timeout=0.25)  # Sentinel to stop
                    except Exception:
                        pass

            threading.Thread(target=produce, daemon=True).start()

            while True:
                if cancel_event and cancel_event.is_set():
                    stop_event.set()
                    was_cancelled = True
                    break
                item = await asyncio.to_thread(q.get)
                if item is None:
                    break
                if item.get("event") == "error":
                    yield item
                    stop_event.set()
                    was_cancelled = True
                    break
                if item.get("event") == "delta":
                    delta = item.get("data", {}).get("delta") or ""
                    if delta:
                        full_response_text += delta
                    yield item
            
            # 4. Save to Short-term Memory (after successful stream)
            if conversation_id and full_response_text and not was_cancelled:
                history_manager.add_message(conversation_id, "user", message)
                history_manager.add_message(conversation_id, "assistant", full_response_text)
                title_snippet = (message[:30] + '...') if len(message) > 30 else message
                history_manager.create_thread(conversation_id, user_id, title=title_snippet)
                history_manager.update_thread_last_active(conversation_id)
                _fire_and_forget(memory_extractor.extract_and_update_profile(user_id, message, active_profile))
            yield {"event": "done", "data": {"finish_reason": "cancelled" if was_cancelled else "stop"}}
            return

        except Exception as e:
            logger.exception("Gemini streaming setup error")

    # Fallback to non-streaming logic
    full = await generate_reply(message, active_profile, conversation_id)
    # Note generate_reply already saves to history, so we don't need to save again here if fallback hits
    # But if we called it directly, we just yield the chunks
    for chunk in _chunk_text(full):
        yield {"event": "delta", "data": {"delta": chunk}}
        if settings.stream_chunk_delay_ms:
            await asyncio.sleep(max(0, int(settings.stream_chunk_delay_ms)) / 1000)
    yield {"event": "done", "data": {"finish_reason": "fallback"}}


def _chunk_text(text: str, size: int = 8):
    """Yield text in small chunks (default ~8 chars) to make streaming feel responsive.

    We split on words when possible but will emit smaller chunks so the frontend
    can append tokens frequently and create a typing effect when the real LLM
    streaming is not available.
    """
    if not text:
        return
    words = text.split(' ')
    buf = ''
    for w in words:
        if len(buf) + len(w) + 1 > size and buf:
            yield buf + ' '
            buf = w
        else:
            if buf:
                buf += ' ' + w
            else:
                buf = w
    if buf:
        yield buf
