"""Read-only repository history audit. Report rules/objects, never secret values.

Scans every unique reachable blob and commit message, plus paths in every
reachable snapshot. Office ZIP members are inspected without extracting files.
Complements (does not replace) a dedicated entropy/pattern scanner and review.
"""
import argparse
import io
import hashlib
import re
import subprocess
import sys
import zipfile
from pathlib import Path

PATTERNS={
    "groq_key":rb"\bgsk_[A-Za-z0-9]{30,}\b",
    "openai_key":rb"\bsk-(?:proj-|svcacct-)?[A-Za-z0-9_-]{30,}\b",
    "github_token":rb"\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,})\b",
    "aws_access_key":rb"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b",
    "private_key":rb"-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY-----",
    "google_api_key":rb"\bAIza[0-9A-Za-z_-]{35}\b",
    "slack_token":rb"\bxox[baprs]-[A-Za-z0-9-]{15,}\b",
    "credential_url":rb"(?i)\b(?:postgres(?:ql)?|mysql|mongodb(?:\+srv)?|redis)://[^\s:/@]+:[^\s/@]+@",
}
COMPILED={rule:re.compile(pattern) for rule,pattern in PATTERNS.items()}
MAX_BLOB=25*1024*1024
MAX_OFFICE_UNPACKED=40*1024*1024

# Reviewed supplied Figma artwork only: exact path and SHA-256, not an
# extension-wide exemption. Still scan raw bytes for all credential patterns.
# PNG chunks contained only image/header/color/physical-size data; JPEG
# contained JFIF/image tables and ended at EOI. See SECURITY.md.
REVIEWED_BINARY_ASSETS={
    "frontend/favicon.png":"e83dfb12d209c2da1390e424398f81e745992339073f7e6ef38ae8b5aea1b522",
    "frontend/twiggy-logo-web.png":"3c45c2a2e216f755d6550b927d2c6b0a718ac875eb042883f7cbeed0adc96af8",
    "frontend/genie-bowl.jpg":"96ad51330a07ad40ff9ea120af1380bb393d7e2a803612c31242957464dc8c75",
}

def path_rule(path):
    name=path.replace(chr(92),"/").rsplit("/",1)[-1].lower()
    if name==".env" or (name.startswith(".env.") and name!=".env.example"):
        return "private_environment_file"
    if (name.endswith((".sqlite",".sqlite3",".db",".pem",".p12",".pfx",".key",".kdbx"))
        or name.endswith((".sqlite3-wal",".sqlite3-shm",".db-wal",".db-shm"))
        or name in {"id_rsa","id_ed25519","credentials.json","service-account.json"}):
        return "sensitive_file_type"
    return None

def scan_bytes(data):
    findings={name for name,pattern in COMPILED.items() if pattern.search(data)}
    if data.startswith(b"SQLite format 3\x00"):
        findings.add("embedded_sqlite_database")
    return findings

def scan_blob(data,path):
    results=scan_bytes(data)
    if zipfile.is_zipfile(io.BytesIO(data)):
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                if sum(i.file_size for i in archive.infolist())>MAX_OFFICE_UNPACKED:
                    return results|{"archive_too_large_to_review"}
                for member in archive.infolist():
                    if not member.is_dir():
                        # No extraction, filenames or raw bytes in output.
                        contents=archive.read(member)
                        results.update(scan_bytes(contents))
                        if zipfile.is_zipfile(io.BytesIO(contents)):
                            results.add("nested_archive_requires_review")
                        elif b"\x00" in contents[:4096] and not member.filename.lower().endswith((".png",".jpg",".jpeg",".gif")):
                            results.add("embedded_binary_requires_review")
        except (OSError,ValueError,RuntimeError,zipfile.BadZipFile,NotImplementedError):
            results.add("archive_requires_review")
    elif b"\x00" in data[:4096] and not data.startswith(b"SQLite format 3\x00"):
        if REVIEWED_BINARY_ASSETS.get(path)!=hashlib.sha256(data).hexdigest():
            results.add("binary_requires_review")
    return results

def git(repo,*args):
    # Never print subprocess stderr: it may contain filenames or source content.
    return subprocess.run(["git","-C",str(repo),*args],check=True,stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE).stdout

def audit(repo,require_commits=1):
    if git(repo,"rev-parse","--is-shallow-repository").strip()!=b"false":
        raise RuntimeError("Shallow clone: full-history scan refused")
    commits=git(repo,"rev-list","--all").decode("ascii").splitlines()
    if len(commits)<require_commits:
        raise RuntimeError("History shorter than required minimum")
    seen_blobs=set()
    seen_paths=set()
    findings=set()
    for commit in commits:
        # Includes the complete commit object (message and metadata).
        for rule in scan_bytes(git(repo,"cat-file","commit",commit)):
            findings.add((rule,commit,"commit"))
        for entry in git(repo,"ls-tree","-r","-z",commit).split(b"\x00"):
            if not entry:
                continue
            meta,path_raw=entry.split(b"\t",1)
            _,kind,oid_raw=meta.split()
            oid=oid_raw.decode("ascii")
            path=path_raw.decode("utf-8",errors="replace")
            marker=(oid,path)
            if marker not in seen_paths:
                seen_paths.add(marker)
                rule=path_rule(path)
                if rule:
                    findings.add((rule,oid,"path"))
                for rule in scan_bytes(path_raw):
                    findings.add((rule,oid,"path"))
            if kind!=b"blob":
                findings.add(("non_blob_tree_entry_requires_review",oid,"tree"))
                continue
            if oid in seen_blobs:
                continue
            seen_blobs.add(oid)
            size=int(git(repo,"cat-file","-s",oid))
            if size>MAX_BLOB:
                findings.add(("blob_too_large_to_review",oid,"blob"))
                continue
            for rule in scan_blob(git(repo,"cat-file","blob",oid),path):
                findings.add((rule,oid,"blob"))
    return {"commits":len(commits),"unique_blobs":len(seen_blobs),
            "findings":sorted(findings)}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--repo",type=Path,default=Path.cwd())
    p.add_argument("--require-commits",type=int,default=1)
    args=p.parse_args()
    try:
        report=audit(args.repo,args.require_commits)
    except (RuntimeError,subprocess.CalledProcessError,OSError,ValueError) as exc:
        print("AUDIT INCOMPLETE:",str(exc) if isinstance(exc,RuntimeError) else type(exc).__name__)
        return 2
    print(f"Reachable commits: {report['commits']}; unique blobs: {report['unique_blobs']}")
    for rule,oid,kind in report["findings"]:
        print(f"REVIEW: rule={rule} object={oid} kind={kind}")
    print(f"Historical audit findings: {len(report['findings'])}")
    return 1 if report["findings"] else 0

if __name__=="__main__":
    sys.exit(main())
