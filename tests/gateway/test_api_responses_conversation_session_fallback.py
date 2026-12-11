"""A Responses ``conversation`` naming a stored session continues that session.

A client that resumes a session picked from the session list sends its session id as
``conversation``; the response store has never seen that name, so the turn must land in the
stored session instead of a new one.
"""
import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer


@pytest.mark.asyncio
async def test_unknown_conversation_naming_a_stored_session_continues_it(api, owner):
    from persistence.conversation.messages import NewMessage
    from persistence.conversation.sessions import NewSession
    from persistence.core.identity import SessionId

    sid = 'stored-chat'
    owner.persistence.sessions.create(NewSession(session_id=SessionId(sid), source='api_server'))
    for role, content in (('user', 'hi'), ('assistant', 'hello')):
        owner.persistence.messages.append(sid, NewMessage.from_live({'role': role, 'content': content}))
    sessions = []

    async def handle(event):
        from gateway.session_results import execution_result
        sessions.append(event.source.chat_id)
        execution_result.get()['result'] = {'final_response': 'again', 'messages': []}
        return 'again'
    owner.runner._handle_message = handle
    app = web.Application()
    app.router.add_post('/v1/responses', api._handle_responses)
    async with TestClient(TestServer(app)) as client:
        response = await client.post('/v1/responses', json={'input': 'next', 'conversation': sid})
        assert response.status == 200, await response.text()
    assert sessions == [sid]
