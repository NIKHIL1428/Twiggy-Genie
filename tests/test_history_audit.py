import io
import shutil
import subprocess
import tempfile
import unittest
import zipfile
from pathlib import Path

from scripts.audit_history import audit,path_rule,scan_bytes,scan_blob,REVIEWED_BINARY_ASSETS

class HistoryAuditTests(unittest.TestCase):
    def test_secret_patterns_and_safe_example(self):
        # Deliberately invalid synthetic shape; assemble to avoid embedding a token.
        token=b"gsk_"+b"x"*50
        self.assertIn("groq_key",scan_bytes(token))
        self.assertEqual(scan_bytes(b"LLM_API_KEY=\n"),set())
        self.assertEqual(scan_bytes(b"fake-local-test-key"),set())
        self.assertIsNone(path_rule(".env.example"))
        self.assertEqual(path_rule("old/.env.production"),"private_environment_file")
        self.assertEqual(path_rule("old/twiggy.sqlite3"),"sensitive_file_type")

    def test_office_members_scanned_without_extraction(self):
        memory=io.BytesIO()
        with zipfile.ZipFile(memory,"w") as z:
            z.writestr("word/document.xml",b"<t>"+b"gsk_"+b"A"*40+b"</t>")
        self.assertIn("groq_key",scan_blob(memory.getvalue(),"brief.docx"))

    def test_only_exact_reviewed_image_blobs_skip_binary_review(self):
        root=Path(__file__).resolve().parents[1]
        for path in REVIEWED_BINARY_ASSETS:
            data=(root/path).read_bytes()
            self.assertEqual(scan_blob(data,path),set())
            self.assertIn("binary_requires_review",scan_blob(data,"unknown.png"))
            self.assertIn("binary_requires_review",scan_blob(data+b"changed",path))
            self.assertIn("groq_key",scan_blob(data+b"gsk_"+b"A"*40,path))

    @unittest.skipUnless(shutil.which("git"),"Git required")
    def test_deleted_secret_and_file_found_in_earlier_snapshot(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo=Path(tmp)
            def git(*args):
                subprocess.run(["git","-C",tmp,"-c","user.name=Audit Fixture","-c",
                    "user.email=audit@example.invalid",*args],check=True,
                    stdout=subprocess.PIPE,stderr=subprocess.PIPE)
            git("init")
            (repo/".env").write_bytes(b"LLM_API_KEY="+b"gsk_"+b"Z"*45)
            git("add",".env")
            git("commit","-m","synthetic fixture")
            git("rm",".env")
            (repo/"README.md").write_text("clean",encoding="utf-8")
            git("add","README.md")
            git("commit","-m","remove synthetic fixture")
            result=audit(repo,require_commits=2)
            self.assertEqual(result["commits"],2)
            rules={x[0] for x in result["findings"]}
            self.assertIn("groq_key",rules)
            self.assertIn("private_environment_file",rules)
            with self.assertRaises(RuntimeError):
                audit(repo,require_commits=3)
