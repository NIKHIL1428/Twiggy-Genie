"""Socket-free assertions for web and streaming route wiring."""
import re
import tempfile
import unittest
from pathlib import Path
from fastapi.responses import FileResponse
from backend.main import create_app
from backend.agent_models import ChatRequest
from backend.models import Profile
from backend.cart import CartError

class FrontendRoutesTests(unittest.TestCase):
    def test_frontend_assets_and_routes(self):
        with tempfile.TemporaryDirectory() as tmp:
            app=create_app(Path(tmp)/"test.sqlite3")
            routes={r.path:r for r in app.routes}
            self.assertIn("/assets",routes)
            response=routes["/"].endpoint()
            self.assertIsInstance(response,FileResponse)
            self.assertTrue(Path(response.path).is_file())
            for asset in ("styles.css","design.css","stream.js","voice.js","groups.js","drawer.js","app.js","favicon.png","twiggy-logo-web.png","genie-bowl.jpg","bag.svg"):
                self.assertTrue(Path(response.path).with_name(asset).is_file())
            for path in ("/api/genie/chat/stream","/api/genie/conversations/{conversation_id}","/api/orders/{order_id}/stream","/api/groups","/api/groups/join","/api/groups/{group_id}/transfer"):
                self.assertTrue(routes[path].dependant.dependencies)
    def test_history_cannot_be_read_by_another_account(self):
        with tempfile.TemporaryDirectory() as tmp:
            app=create_app(Path(tmp)/"test.sqlite3")
            store=app.state.store
            profile=Profile(diet="veg",city="Delhi")
            owner=store.authenticate(store.create_user(profile))
            stranger=store.authenticate(store.create_user(profile))
            reply=app.state.agent.chat(owner,ChatRequest(message="show cart"))
            with self.assertRaises(CartError):
                app.state.agent.history(stranger,reply.conversation_id)

    def test_design_preserves_all_frontend_control_bindings(self):
        frontend=Path(__file__).resolve().parents[1]/"frontend"
        html=(frontend/"index.html").read_text(encoding="utf-8")
        ids=re.findall(r'\bid="([^"]+)"',html)
        self.assertEqual(len(ids),len(set(ids)))
        for script in ("app.js","groups.js"):
            js=(frontend/script).read_text(encoding="utf-8")
            self.assertFalse(set(re.findall(r'\$\("([^"]+)"\)',js))-set(ids))
        for asset in re.findall(r'(?:src|href)="/assets/([^"]+)"',html):
            self.assertTrue((frontend/asset).is_file(),asset)
        self.assertIn("mobile-nav",html)
        self.assertNotIn("Paneer Tikka Bowl",html)
