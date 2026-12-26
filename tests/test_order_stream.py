import json
import tempfile
import unittest
from pathlib import Path
from backend.main import create_app
from backend.agent_models import ChatRequest
from backend.models import Profile
from backend.order_stream import order_events

def frames(stream):
    for raw in stream:
        if raw.startswith("event:"):
            rows=raw.splitlines()
            yield rows[0][7:],json.loads(rows[1][6:])

class OrderStreamTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.app=create_app(Path(tmp.name)/"db.sqlite3")
        self.store=self.app.state.store
        self.token=self.store.create_user(Profile(city="Bengaluru",diet="veg",budget=500))
        self.user=self.store.authenticate(self.token)
        agent=self.app.state.agent
        initial=agent.chat(self.user,ChatRequest(message="order spicy food under 300"))
        self.reply=agent.chat(self.user,ChatRequest(message="yes",conversation_id=initial.conversation_id))
        self.order=self.reply.order
        self.now=self.order.placed_at
        self.app.state.orders.clock=lambda:self.now

    def sleep(self,n):
        self.now+=n

    def feed(self,user_id=None,authorized=None,**kwargs):
        return frames(order_events(self.app.state.orders,user_id or self.user.id,self.order.order_id,
                     authorized or (lambda:True),sleep=self.sleep,**kwargs))

    def test_all_transitions_terminal_and_history(self):
        events=list(self.feed(interval=5))
        self.assertEqual([d["status"] for name,d in events if name=="order"],
                         ["PLACED","ACCEPTED","PREPARING","OUT_FOR_DELIVERY","DELIVERED"])
        self.assertEqual(events[-1][0],"done")
        self.assertEqual(self.app.state.agent.history(self.user,self.reply.conversation_id).last_order.status,"DELIVERED")
        self.assertNotIn("snapshot",json.dumps(events))

    def test_cross_user_access_has_no_order_events(self):
        other=self.store.authenticate(self.store.create_user(self.user.profile))
        events=list(self.feed(user_id=other.id))
        self.assertEqual(len(events),1)
        self.assertEqual(events[0][1]["code"],"order_not_found")

    def test_revocation_during_stream(self):
        stream=self.feed(authorized=lambda:self.store.authenticate(self.token) is not None)
        self.assertEqual(next(stream)[0],"order")
        self.store.revoke(self.token)
        self.assertEqual(next(stream)[1]["code"],"unauthorized")
        self.assertEqual(list(stream),[])

    def test_cancel_and_timeout(self):
        stream=self.feed(max_checks=1)
        self.assertEqual(next(stream)[0],"order")
        self.assertEqual(next(stream)[0],"timeout")
        self.app.state.orders.cancel(self.user.id,self.order.order_id)
        events=list(self.feed())
        self.assertEqual(events[0][1]["status"],"CANCELLED")
        self.assertEqual(events[-1][0],"done")
