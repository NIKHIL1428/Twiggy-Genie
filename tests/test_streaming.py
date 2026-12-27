import json
import tempfile
import unittest
from pathlib import Path
from backend.agent_models import ChatRequest
from backend.models import Profile
from backend.streaming import chat_events

class StreamingTests(unittest.TestCase):
    def test_tool_trace_and_final_reply_events(self):
        from backend.main import create_app
        with tempfile.TemporaryDirectory() as tmp:
            app=create_app(Path(tmp)/"test.sqlite3")
            store=app.state.store
            user=store.authenticate(store.create_user(Profile(diet="veg",city="Bengaluru",budget=500)))
            events=[]
            for raw in chat_events(app.state.agent,user,ChatRequest(message="order something spicy under 300")):
                if raw.startswith("event:"):
                    lines=raw.splitlines()
                    events.append((lines[0][7:],json.loads(lines[1][6:])))
            self.assertEqual(events[0][0],"start")
            self.assertEqual(events[-1][0],"done")
            final=events[-1][1]
            self.assertTrue(final["confirmation_required"])
            self.assertIsInstance(final["confirmation_expires_at"],int)
            self.assertIsNone(final["order"])
            self.assertEqual("".join(data["text"] for name,data in events if name=="delta"),final["text"])
            self.assertTrue(any(name=="tool" and data["status"]=="running" for name,data in events))
            self.assertNotIn("confirmation_id",json.dumps(events))
            history=app.state.agent.history(user,final["conversation_id"])
            self.assertEqual(len(history.messages),2)
            self.assertEqual(history.confirmation_stage,1)
            self.assertEqual(history.confirmation_expires_at,final["confirmation_expires_at"])
            # A cart edit elsewhere invalidates the displayed preview as well as checkout.
            app.state.agent.facade.cart.clear(user.id)
            history=app.state.agent.history(user,final["conversation_id"])
            self.assertIsNone(history.confirmation_stage)
            self.assertIsNone(history.confirmation_expires_at)
