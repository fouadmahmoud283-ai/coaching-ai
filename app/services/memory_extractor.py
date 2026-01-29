from __future__ import annotations

import asyncio
import json
import logging
from typing import Any, Dict

from app.core.config import settings
from app.services.history_service import history_manager

logger = logging.getLogger(__name__)


def _extract_first_json_object(text: str) -> Dict[str, Any] | None:
    if not text:
        return None

    cleaned = text.strip()
    # Strip common markdown code fences.
    if cleaned.startswith("```"):
        cleaned = cleaned.strip("`")
        cleaned = cleaned.replace("json", "", 1).strip()

    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start == -1 or end == -1 or end <= start:
        return None
    candidate = cleaned[start : end + 1]

    try:
        obj = json.loads(candidate)
    except Exception:
        return None
    if isinstance(obj, dict):
        return obj
    return None


def _merge_profile(existing: Dict[str, Any], updates: Dict[str, Any]) -> Dict[str, Any]:
    merged = dict(existing or {})
    for key, value in (updates or {}).items():
        if value is None:
            continue
        if isinstance(value, list):
            prior = merged.get(key)
            if isinstance(prior, list):
                # Merge unique values, preserving order.
                seen: set[str] = set()
                out: list[Any] = []
                for item in prior + value:
                    marker = json.dumps(item, sort_keys=True, ensure_ascii=False)
                    if marker in seen:
                        continue
                    seen.add(marker)
                    out.append(item)
                merged[key] = out
            else:
                merged[key] = value
        else:
            merged[key] = value
    return merged


class MemoryExtractor:
    def __init__(self):
        self.client = None
        self.model_name = settings.model_name

        # Lazy import so the service can boot even if google-genai isn't installed
        # or if Gemini is disabled.
        if settings.use_gemini and settings.gemini_api_key and settings.memory_extractor_enabled:
            try:
                from google import genai  # type: ignore

                self.client = genai.Client(api_key=settings.gemini_api_key)
            except Exception:
                logger.exception("Failed to initialize Gemini client for memory extractor")
                self.client = None

    async def extract_and_update_profile(self, user_id: str, last_message: str, current_profile: Dict[str, Any]):
        """
        Analyzes the latest interaction to extract permanent user facts and updates the Long-Term Memory.
        Designed to run in the background.
        """
        if not settings.memory_extractor_enabled:
            return
        if not self.client or not user_id:
            return

        allowed_keys = settings.memory_allowed_keys_set
        instruction = f"""
You are a Memory Manager for a fitness coaching AI.

Your job: extract only NEW, durable user facts from the latest user message and return JSON updates.

Current User Profile JSON:
{json.dumps(current_profile or {}, ensure_ascii=False)}

Latest User Message:
{last_message!r}

Rules:
1) Only extract durable facts (name, age, injuries, goals, equipment, dietary preferences, etc.).
2) Ignore transient context (greetings, "I'm tired today", emotions unless persistent, etc.).
3) Output MUST be a single JSON object. No markdown. No extra keys.
4) Only use these allowed top-level keys:
    {sorted(allowed_keys)}
5) If nothing new: output {{}}.
""".strip()

        try:
            def _call():
                # Import inside call to avoid hard dependency at import time.
                try:
                    from google.genai import types  # type: ignore

                    return self.client.models.generate_content(
                        model=self.model_name,
                        contents=instruction,
                        config=types.GenerateContentConfig(
                            temperature=0.2,
                            max_output_tokens=512,
                            # If supported by the SDK/model, this improves JSON compliance.
                            response_mime_type="application/json",
                        ),
                    )
                except Exception:
                    # Fallback to a basic call if config fields differ.
                    return self.client.models.generate_content(model=self.model_name, contents=instruction)

            response = await asyncio.wait_for(
                asyncio.to_thread(_call),
                timeout=float(settings.memory_extractor_timeout_secs),
            )

            text = (getattr(response, "text", None) or "").strip()
            if not text:
                return

            new_facts = _extract_first_json_object(text) or {}
            if not isinstance(new_facts, dict) or not new_facts:
                return

            # Filter to allowed keys only.
            new_facts = {k: v for k, v in new_facts.items() if k in allowed_keys}
            if not new_facts:
                return
            
            logger.info("Memory Extractor found new facts for user_id=%s keys=%s", user_id, list(new_facts.keys()))

            # Merge with latest stored profile to reduce races.
            stored_profile = history_manager.get_profile(user_id)
            updated_profile = _merge_profile(stored_profile, new_facts)
            history_manager.upsert_profile(user_id, updated_profile)

        except asyncio.TimeoutError:
            logger.warning("Memory extraction timed out for user_id=%s", user_id)

        except Exception as e:
            logger.exception("Memory extraction failed")

memory_extractor = MemoryExtractor()
