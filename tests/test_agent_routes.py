import tempfile
import unittest
from pathlib import Path
from fastapi import HTTPException
from backend.agent_models import ChatRequest
from backend.models import Profile

class AgentRouteTests(unittest.TestCase):
    def test_authenticated_conversation_and_cross_user_isolation(self):
        from backend.main import create_app
        with tempfile.TemporaryDirectory() as tmp:
            app=create_app(Path(tmp)/"test.sqlite3")
            paths=app.openapi()["paths"]
            self.assertIn("authorization",[p["name"] for p in paths["/api/genie/chat"]["post"]["parameters"]])
            chat=next(r.endpoint for r in app.routes if r.path=="/api/genie/chat")
            store=app.state.store
            profile=Profile(diet="veg",city="Bengaluru",budget=500)
            a=store.authenticate(store.create_user(profile))
            b=store.authenticate(store.create_user(profile))
            reply=chat(ChatRequest(message="order something spicy under 300"),a)
            self.assertTrue(reply.confirmation_required,reply.text)
            with self.assertRaises(HTTPException) as error:
                chat(ChatRequest(message="yes",conversation_id=reply.conversation_id),b)
            self.assertEqual(error.exception.status_code,404)
            done=chat(ChatRequest(message="yes",conversation_id=reply.conversation_id),a)
            self.assertEqual(done.order.status,"PLACED")
