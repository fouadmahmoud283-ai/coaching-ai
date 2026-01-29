import pytest
import asyncio

from app.routers.health import health
from app.routers.chat import chat_endpoint
from app.schemas.chat import ChatRequest


def test_health():
    r = health()
    assert r == {"status": "ok"}


@pytest.mark.asyncio
async def test_chat_mocked(mocker):
    # Mock the LLM service to return a predictable reply
    mocked = mocker.patch('app.services.llm_service.generate_reply', return_value='mocked reply')

    req = ChatRequest(message='hello', profile={'name': 'Alice'})
    fake_user = {
        'id': 'test-user-id',
        'email': 'alice@example.com',
        'full_name': 'Alice',
        'hashed_password': 'x',
        'is_active': 1,
    }
    resp = await chat_endpoint(req, current_user=fake_user)
    assert resp.response == 'mocked reply'
    mocked.assert_called_once()
