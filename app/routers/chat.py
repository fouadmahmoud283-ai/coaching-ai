from fastapi import APIRouter, HTTPException, Query, Depends, Request
from app.schemas.chat import ChatRequest, ChatResponse, ChatHistoryResponse, ChatMessage, ThreadListResponse, Thread
from ..services import llm_service
from ..services.history_service import history_manager
from ..core.deps import get_current_user
from ..core.config import settings
from fastapi.responses import StreamingResponse
import asyncio
import json
import uuid
import contextlib

router = APIRouter()

@router.get('/threads', response_model=ThreadListResponse)
async def get_threads(current_user: dict = Depends(get_current_user)):
    try:
        # Production: use stable UUID. Backward compat: also query legacy email-owned threads.
        threads = history_manager.get_user_threads_any([current_user.get('id'), current_user.get('email')])
        formatted_threads = [
            Thread(
                conversation_id=t['conversation_id'],
                user_id=t['user_id'],
                title=t['title'],
                last_updated=t['last_updated']
            ) for t in threads
        ]
        return ThreadListResponse(threads=formatted_threads)
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get('/history/{conversation_id}', response_model=ChatHistoryResponse)
async def get_history(conversation_id: str, current_user: dict = Depends(get_current_user)):
    try:
        # Verify ownership
        thread = history_manager.get_thread(conversation_id)
        
        # If thread exists, verify ownership
        if thread:
            owner = thread.get('user_id')
            if owner not in {current_user.get('id'), current_user.get('email')}:
                raise HTTPException(status_code=403, detail="Not authorized to view this chat")
        # If thread doesn't exist yet, return empty history (valid for new conversations)
        else:
            return ChatHistoryResponse(messages=[])
        
        messages = history_manager.get_history(conversation_id, limit=50)

        # Convert DB format to Schema format
        # history_manager returns dicts with 'role', 'content'
        formatted_messages = [
            ChatMessage(role=msg['role'], content=msg['content'], timestamp=msg.get('timestamp')) 
            for msg in messages
        ]
        return ChatHistoryResponse(messages=formatted_messages)
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post('/chat', response_model=ChatResponse)
async def chat_endpoint(req: ChatRequest, current_user: dict = Depends(get_current_user)):
    try:
        # Generate new conversation_id if not provided
        conversation_id = req.conversation_id or str(uuid.uuid4())
        
        # Override header-based profile usage with authenticated user.
        trusted_profile = req.profile or {}
        trusted_profile['user_id'] = current_user.get('id')
        trusted_profile['email'] = current_user.get('email')
        trusted_profile.setdefault('name', current_user.get('full_name') or current_user.get('email'))

        text = await llm_service.generate_reply(req.message, trusted_profile, conversation_id)
        
        return ChatResponse(response=text, conversation_id=conversation_id)
    except HTTPException:
        raise
    except Exception as e:
        print(f"[ERROR] Chat error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post('/chat/stream')
async def chat_stream(req: ChatRequest, request: Request, current_user: dict = Depends(get_current_user)):
    try:
        conversation_id = req.conversation_id or str(uuid.uuid4())
        
        trusted_profile = req.profile or {}
        trusted_profile['user_id'] = current_user.get('id')
        trusted_profile['email'] = current_user.get('email')
        trusted_profile.setdefault('name', current_user.get('full_name') or current_user.get('email'))

        request_id = str(uuid.uuid4())

        def _sse(event: str, data: dict):
            payload = json.dumps(data, ensure_ascii=False)
            return f"event: {event}\ndata: {payload}\n\n".encode('utf-8')

        async def event_generator():
            # Immediately send init event (mobile/web-friendly)
            yield _sse('init', {'conversation_id': conversation_id, 'request_id': request_id})

            cancel = asyncio.Event()
            q: "asyncio.Queue[dict | None]" = asyncio.Queue()

            async def produce():
                try:
                    async for item in llm_service.generate_reply_stream(req.message, trusted_profile, conversation_id, cancel_event=cancel):
                        await q.put(item)
                except Exception as e:
                    await q.put({'event': 'error', 'data': {'message': 'Streaming failed'}})
                finally:
                    await q.put(None)

            producer_task = asyncio.create_task(produce())
            keepalive = float(settings.stream_keepalive_secs)

            try:
                while True:
                    if await request.is_disconnected():
                        cancel.set()
                        break

                    try:
                        item = await asyncio.wait_for(q.get(), timeout=keepalive)
                    except asyncio.TimeoutError:
                        # Keep-alive comment (SSE standard) to prevent proxy timeouts
                        yield b": ping\n\n"
                        continue

                    if item is None:
                        break

                    event = item.get('event')
                    data = item.get('data') or {}
                    if event in {'delta', 'done', 'error'}:
                        yield _sse(event, data)
                    else:
                        # Unknown event type: ignore to keep contract stable
                        continue

                    if event in {'done', 'error'}:
                        break

                    if settings.stream_chunk_delay_ms:
                        await asyncio.sleep(max(0, int(settings.stream_chunk_delay_ms)) / 1000)
            finally:
                if not producer_task.done():
                    producer_task.cancel()
                    with contextlib.suppress(Exception):
                        await producer_task

        return StreamingResponse(
            event_generator(), 
            media_type='text/event-stream',
            headers={
                'X-Content-Type-Options': 'nosniff',
                'Cache-Control': 'no-cache',
                'Connection': 'keep-alive',
                'X-Accel-Buffering': 'no',
            }
        )
    except HTTPException:
        raise
    except Exception as e:
        print(f"[ERROR] Chat stream error: {e}")
        raise HTTPException(status_code=500, detail=str(e))
