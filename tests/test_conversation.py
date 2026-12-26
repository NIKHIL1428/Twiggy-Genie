import tempfile
import unittest
from pathlib import Path
from backend.conversation import ConversationRepository
from backend.models import Profile
from backend.store import Store

class ConversationTests(unittest.TestCase):
    def test_owner_and_optimistic_revision(self):
        with tempfile.TemporaryDirectory() as tmp:
            store=Store(Path(tmp)/"test.sqlite3")
            repo=ConversationRepository(store)
            profile=Profile(diet="veg",city="Delhi")
            a=store.authenticate(store.create_user(profile)).id
            b=store.authenticate(store.create_user(profile)).id
            conv=repo.open(a)
            with self.assertRaises(KeyError):
                repo.open(b,conv.id)
            repo.save(a,conv,{"messages":[{"role":"user","text":"hello"}]})
            current=repo.open(a,conv.id)
            self.assertEqual(current.revision,1)
            self.assertEqual(current.state["messages"][0]["text"],"hello")
            with self.assertRaises(RuntimeError):
                repo.save(a,conv,{})
