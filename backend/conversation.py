"""Durable, user-scoped agent conversation state."""
from dataclasses import dataclass
import json
import time
import uuid
from .store import Store

@dataclass
class Conversation:
    id: str
    revision: int
    state: dict

class ConversationRepository:
    def __init__(self,store: Store):
        self.store=store
        with store.connection() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS conversations (
                    id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    revision INTEGER NOT NULL DEFAULT 0,
                    state TEXT NOT NULL DEFAULT '{}',
                    updated_at INTEGER NOT NULL
                );
                CREATE INDEX IF NOT EXISTS conversation_owner ON conversations(user_id);
            """)

    def open(self,user_id:str,conversation_id:str|None=None) -> Conversation:
        with self.store.connection() as db:
            if conversation_id is None:
                conversation_id=str(uuid.uuid4())
                db.execute("INSERT INTO conversations(id,user_id,updated_at) VALUES(?,?,?)",
                           (conversation_id,user_id,int(time.time())))
                return Conversation(conversation_id,0,{})
            row=db.execute("SELECT * FROM conversations WHERE id=? AND user_id=?",
                           (conversation_id,user_id)).fetchone()
            if row is None:
                raise KeyError("Conversation not found")
            return Conversation(row["id"],row["revision"],json.loads(row["state"]))

    def save(self,user_id:str,conversation:Conversation,state:dict):
        with self.store.connection() as db:
            updated=db.execute("""UPDATE conversations SET state=?,revision=revision+1,updated_at=?
                 WHERE id=? AND user_id=? AND revision=?""",
                (json.dumps(state,ensure_ascii=False),int(time.time()),conversation.id,user_id,conversation.revision))
            if updated.rowcount!=1:
                raise RuntimeError("Conversation was modified concurrently")
