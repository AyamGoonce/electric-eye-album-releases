"""GitHub private-repository transport for runtime state; never logs tokens."""
import argparse
import base64
from hashlib import sha256
import json
import os
import re
from datetime import datetime, timedelta, timezone
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from uuid import uuid4

from engine.remote_state import publish, recover, rollback
from engine.state_archive import MAX_ARCHIVE


class _SafeRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        old, new = urlsplit(req.full_url), urlsplit(newurl)
        if new.scheme != "https" or not new.hostname or not (new.hostname == "github.com" or new.hostname.endswith(".githubusercontent.com")):
            raise ValueError("Untrusted asset redirect")
        redirected = super().redirect_request(req, fp, code, msg, headers, newurl)
        if redirected and old.hostname != new.hostname:
            redirected.remove_header("Authorization")
        return redirected


class GitHubState:
    def __init__(self, repository, token):
        if not isinstance(repository, str) or not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repository):
            raise ValueError("Invalid repository name")
        if not isinstance(token, str) or not token.strip() or "\n" in token:
            raise ValueError("Missing GitHub credential")
        self.repo, self._token = repository, token
        self.opener = build_opener(_SafeRedirect())

    def _request(self, method, url, *, data=None, accept="application/vnd.github+json", content_type="application/json", limit=2_000_000):
        host = urlsplit(url).hostname
        if urlsplit(url).scheme != "https" or host not in {"api.github.com", "uploads.github.com"}:
            raise ValueError("Invalid GitHub API endpoint")
        request = Request(url, data=data, method=method, headers={"Authorization": "Bearer " + self._token,
            "Accept": accept, "Content-Type": content_type, "User-Agent": "ElectricEyeRuntimeState/1.0",
            "X-GitHub-Api-Version": "2022-11-28"})
        try:
            with self.opener.open(request, timeout=60) as response:
                payload = response.read(limit + 1)
                if len(payload) > limit: raise ValueError("Remote response too large")
                return payload
        except HTTPError as exc:
            # Do not echo server bodies, URLs, credentials or signed redirects.
            if exc.code == 404: raise FileNotFoundError("GitHub object not found") from None
            if exc.code in {409, 422}: raise ValueError("GitHub state conflict") from None
            raise RuntimeError("GitHub API request failed: HTTP " + str(exc.code)) from None
        except (URLError, TimeoutError, OSError):
            raise RuntimeError("GitHub transport failed") from None

    def _url(self, path): return "https://api.github.com/repos/" + self.repo + path
    def _json(self, method, path, value=None):
        data = None if value is None else json.dumps(value, separators=(",", ":")).encode()
        payload = self._request(method, self._url(path), data=data)
        return json.loads(payload) if payload else None

    def private(self):
        result = self._json("GET", "")
        return result.get("private") is True and result.get("visibility") == "private" and result.get("full_name", "").casefold() == self.repo.casefold()

    def _require_private(self):
        if not self.private(): raise ValueError("Remote repository is not verified private")

    def pointer(self):
        self._require_private()
        try:
            result = self._json("GET", "/contents/runtime-state/current.json")
        except FileNotFoundError:
            return None, None
        if result.get("encoding") != "base64" or not isinstance(result.get("sha"), str):
            raise ValueError("Invalid remote pointer envelope")
        return json.loads(base64.b64decode(result["content"], validate=False)), result["sha"]

    def create(self, generation, digest, payload):
        self._require_private()
        if sha256(payload).hexdigest() != digest or len(payload) > MAX_ARCHIVE: raise ValueError("Invalid upload")
        tag = "runtime-" + uuid4().hex
        release = self._json("POST", "/releases", {"tag_name": tag, "name": tag, "draft": True})
        release_id = release.get("id")
        if not isinstance(release_id, int) or isinstance(release_id, bool) or release_id < 1:
            raise ValueError("Invalid release identity")
        self._require_private()
        name = "runtime-" + digest + ".zip"
        endpoint = "https://uploads.github.com/repos/" + self.repo + "/releases/" + str(release_id) + "/assets?name=" + quote(name)
        asset = json.loads(self._request("POST", endpoint, data=payload, content_type="application/zip"))
        if asset.get("name") != name or asset.get("state") != "uploaded": raise ValueError("Incomplete remote upload")
        return {"generation": generation, "sha256": digest, "release_id": release_id, "asset_id": asset.get("id")}

    def download(self, record):
        self._require_private()
        return self._request("GET", self._url("/releases/assets/" + str(record["asset_id"])),
                             accept="application/octet-stream", limit=MAX_ARCHIVE)

    def advance(self, pointer, *, expected_version):
        self._require_private()
        body = {"message": "Advance private runtime state", "content": base64.b64encode((json.dumps(pointer, sort_keys=True) + "\n").encode()).decode()}
        if expected_version is not None: body["sha"] = expected_version
        self._json("PUT", "/contents/runtime-state/current.json", body)

    def delete(self, record):
        self._require_private()
        release = self._json("GET", "/releases/" + str(record["release_id"]))
        assets = release.get("assets") or []
        if (release.get("id") != record["release_id"] or release.get("draft") is not True or
                not re.fullmatch(r"runtime-[a-f0-9]{32}", release.get("tag_name") or "") or
                len(assets) != 1 or assets[0].get("id") != record["asset_id"] or
                assets[0].get("name") != "runtime-" + record["sha256"] + ".zip"):
            raise ValueError("Refusing to delete an unexpected release")
        self._require_private()
        self._json("DELETE", "/releases/" + str(record["release_id"]))

    def orphan_report(self, *, now=None, min_age_hours=24, max_pages=10):
        """List old unreferenced drafts without deleting concurrent uploads."""
        from engine.remote_state import _validate_pointer
        if not isinstance(min_age_hours, int) or isinstance(min_age_hours, bool) or min_age_hours < 24 or not 1 <= max_pages <= 10:
            raise ValueError("Invalid orphan audit limits")
        now = now or datetime.now(timezone.utc)
        if now.tzinfo is None: raise ValueError("Invalid audit timestamp")
        pointer, version = self.pointer()
        if pointer is not None: _validate_pointer(pointer)
        protected = {item["release_id"] for item in (pointer or {}).get("generations", [])}
        candidates = []
        complete = False
        for page in range(1, max_pages + 1):
            self._require_private()
            releases = self._json("GET", "/releases?per_page=100&page=" + str(page))
            if not isinstance(releases, list): raise ValueError("Invalid release listing")
            for release in releases:
                rid, tag = release.get("id"), release.get("tag_name")
                if (not isinstance(rid, int) or isinstance(rid, bool) or rid < 1 or rid in protected or
                        release.get("draft") is not True or not isinstance(tag, str) or not re.fullmatch(r"runtime-[a-f0-9]{32}", tag)):
                    continue
                try:
                    created = datetime.fromisoformat(release["created_at"].replace("Z", "+00:00"))
                    if created.tzinfo is None or now - created < timedelta(hours=min_age_hours): continue
                except (KeyError, ValueError, TypeError, AttributeError):
                    continue
                assets = release.get("assets")
                if not isinstance(assets, list) or len(assets) > 1:
                    continue
                if assets and (not isinstance(assets[0], dict) or not re.fullmatch(r"runtime-[a-f0-9]{64}\.zip", assets[0].get("name") or "")):
                    continue
                candidates.append({"release_id": rid, "created_at": created.isoformat(), "asset_count": len(assets)})
            if len(releases) < 100:
                complete = True
                break
        _, after = self.pointer()
        if version != after: raise ValueError("Remote pointer changed during orphan audit")
        return {"candidates": candidates, "complete": complete,
                "note": "Read-only report; do not delete while any writer could be active."}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("publish", "recover", "rollback", "status", "orphan-report"))
    parser.add_argument("--repository", required=True)
    parser.add_argument("--root")
    parser.add_argument("--generation")
    parser.add_argument("--expected-version", help="Pointer SHA from status, or 'absent' for initial promotion")
    args = parser.parse_args(argv)
    if os.environ.get("EE_STATE_RETENTION_APPROVED") != "1":
        raise ValueError("Set EE_STATE_RETENTION_APPROVED=1 only after source-retention permission is established")
    remote = GitHubState(args.repository, os.environ.get("EE_STATE_TOKEN", ""))
    if args.operation == "status":
        if not remote.private(): raise ValueError("Remote repository is not verified private")
        pointer, version = remote.pointer()
        result = {"pointer": pointer, "version": version}
    elif args.operation == "orphan-report":
        result = remote.orphan_report()
    elif args.operation == "recover":
        if not args.root: parser.error("recover requires --root")
        result = recover(remote, args.root, consent=True, generation=args.generation)
    else:
        if not args.generation or not args.expected_version: parser.error("generation and expected-version are required")
        version = None if args.expected_version == "absent" else args.expected_version
        if args.operation == "rollback": result = rollback(remote, args.generation, consent=True, expected_version=version)
        else:
            if not args.root: parser.error("publish requires --root")
            try:
                policy = json.loads(os.environ.get("EE_STATE_RETENTION_POLICY", ""))
            except json.JSONDecodeError as exc:
                raise ValueError("Missing or invalid EE_STATE_RETENTION_POLICY") from exc
            result = publish(remote, args.root, args.generation, consent=True, expected_version=version, retention_policy=policy)
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__": main()
