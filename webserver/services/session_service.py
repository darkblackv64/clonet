import uuid
from datetime import datetime

from langchain_core.messages import AIMessage
from langchain_core.messages import HumanMessage


class SessionService:
    """Service for managing chat sessions and messages (in-memory MVP)."""

    def __init__(self):
        self.sessions: dict[str, dict] = {}
        self.messages: dict[str, list[dict]] = {}

    def create_session(self, title: str | None = None) -> dict:
        session_id = str(uuid.uuid4())
        now = datetime.now().isoformat()
        self.sessions[session_id] = {
            'id': session_id,
            'title': title,
            'created_at': now,
            'updated_at': None,
        }
        self.messages[session_id] = []
        return self.sessions[session_id]

    def get_or_create_session(self, session_id: str | None, message_text: str) -> str:
        if session_id and session_id in self.sessions:
            return session_id
        title = message_text[:50] + '...' if len(message_text) > 50 else message_text
        session = self.create_session(title)
        return session['id']

    def add_user_message(self, session_id: str, content: str) -> dict:
        msg = {
            'id': str(uuid.uuid4()),
            'session_id': session_id,
            'role': 'user',
            'content': content,
            'created_at': datetime.now().isoformat(),
        }
        self.messages[session_id].append(msg)
        return msg

    def add_assistant_message(self, session_id: str, content: str, **extra) -> dict:
        msg = {
            'id': str(uuid.uuid4()),
            'session_id': session_id,
            'role': 'assistant',
            'content': content,
            'created_at': datetime.now().isoformat(),
            **extra,
        }
        self.messages[session_id].append(msg)
        self.sessions[session_id]['updated_at'] = datetime.now().isoformat()
        return msg

    def get_conversation_history(self, session_id: str) -> list[HumanMessage | AIMessage]:
        history = []
        for msg in self.messages.get(session_id, [])[:-1]:
            if msg['role'] == 'user':
                history.append(HumanMessage(content=msg['content']))
            elif msg['role'] == 'assistant':
                history.append(AIMessage(content=msg['content']))
        return history

    def list_sessions(self, limit: int = 50, offset: int = 0) -> list[dict]:
        return list(self.sessions.values())[offset:offset + limit]

    def get_session(self, session_id: str) -> dict | None:
        if session_id not in self.sessions:
            return None
        return {
            **self.sessions[session_id],
            'messages': self.messages.get(session_id, []),
        }

    def delete_session(self, session_id: str) -> bool:
        if session_id not in self.sessions:
            return False
        del self.sessions[session_id]
        if session_id in self.messages:
            del self.messages[session_id]
        return True
