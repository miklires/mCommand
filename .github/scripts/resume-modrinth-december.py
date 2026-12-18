"""Re-try only the 12 tested, exact GitHub releases from 2026-12-18."""
import hashlib
import io
import json
import os
import re
import sys
import urllib.error
import urllib.request
import uuid
import zipfile
from pathlib import Path

OWNER = "miklires"
MOD_API = "https://api.modrinth.com/v2"
GH_API = "https://api.github.com"
UA = {"User-Agent": "miklires/mCommand-december-modrinth-publisher (github.com/miklires/mCommand)"}
DRY = "--verify-github" in sys.argv
rows = json.loads(Path(__file__).with_name("modrinth-release-2026-12-18.json").read_text())


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def request(url, headers=None, body=None, raw=False):
    req = urllib.request.Request(url, data=body, headers={**UA, **(headers or {})})
    opener = urllib.request.build_opener(NoRedirect()) if headers and "Authorization" in headers else urllib.request.build_opener()
    with opener.open(req, timeout=40) as response:
        payload = response.read(32 * 1024 * 1024 + 1)
    if len(payload) > 32 * 1024 * 1024:
        raise ValueError("Unexpected response size")
    return payload if raw else json.loads(payload)


def github(path):
    token = os.environ.get("GH_TOKEN")
    return request(GH_API + path, {"Authorization": f"Bearer {token}"} if token else {})


def release(row):
    repo, version = row["repo"], row["version"]
    root = f"/repos/{OWNER}/{repo}"
    tag = "v" + version
    git_ref = github(f"{root}/git/ref/tags/{tag}")["object"]
    if git_ref["sha"] != row["commit"] or git_ref["type"] != "commit":
        raise ValueError("Release tag does not point to the verified commit")
    item = github(f"{root}/releases/tags/{tag}")
    if item["draft"] or item["prerelease"] != (row["type"] == "beta"):
        raise ValueError("Unexpected release status")
    asset, = [a for a in item["assets"] if a["name"] == row["asset"]]
    expected_url = f"https://github.com/{OWNER}/{repo}/releases/download/{tag}/{row['asset']}"
    if asset["browser_download_url"] != expected_url:
        raise ValueError("Unexpected GitHub asset URL")
    jar = request(expected_url, raw=True)
    if "sha256:" + hashlib.sha256(jar).hexdigest() != asset.get("digest"):
        raise ValueError("GitHub asset checksum mismatch")
    with zipfile.ZipFile(io.BytesIO(jar)) as z:
        if z.testzip():
            raise ValueError("Corrupt JAR")
        if row["type"] == "beta":
            mod = json.loads(z.read("fabric.mod.json"))
            if mod["version"] != version or mod["depends"]["minecraft"] != row["game"]:
                raise ValueError("Fabric metadata does not match the release")
        else:
            text = z.read("plugin.yml").decode()
            if not re.search(r"^version:\s*['\"]?" + re.escape(version) + r"['\"]?\s*$", text, re.M):
                raise ValueError("Plugin metadata does not match the release")
    return item, jar


def source(project):
    return (project.get("source_url") or "").rstrip("/").removesuffix(".git").casefold()


def multipart(meta, name, jar):
    sep = uuid.uuid4().hex
    start = f"--{sep}\r\n"
    body = (start + 'Content-Disposition: form-data; name="data"\r\n'
            'Content-Type: application/json\r\n\r\n').encode()
    body += json.dumps(meta, ensure_ascii=False).encode() + b"\r\n"
    body += (start + f'Content-Disposition: form-data; name="primary"; filename="{name}"\r\n'
             "Content-Type: application/java-archive\r\n\r\n").encode()
    body += jar + f"\r\n--{sep}--\r\n".encode()
    return body, f"multipart/form-data; boundary={sep}"


if not DRY:
    token = os.environ.get("MODRINTH_TOKEN", "")
    if not token:
        sys.exit("Set the mCommand Actions secret MODRINTH_TOKEN before running this workflow")
    auth = {"Authorization": token}
    projects = request(f"{MOD_API}/user/{OWNER}/projects", auth)
    fabric_api = request(f"{MOD_API}/project/fabric-api")["id"]
failures = []
for row in rows:
    repo = row["repo"]
    try:
        item, jar = release(row)
        if DRY:
            print(f"{repo}: GitHub release and JAR verified", flush=True)
            continue
        repo_url = f"https://github.com/{OWNER}/{repo}".casefold()
        matching = [p for p in projects if source(p) == repo_url]
        verified = [p for p in matching if row["modrinth_id"] in (None, p["id"])]
        if len(verified) != 1:
            raise ValueError("Unexpected or inaccessible Modrinth project; no new listing created")
        project, = verified
        route = f"{MOD_API}/project/{project['id']}/version"
        versions = request(route + "?include_changelog=false", auth)
        previous_match = [v for v in versions if v["version_number"] == row["version"]]
        if previous_match:
            version, = previous_match
            hashes = [f["hashes"].get("sha512") for f in version["files"]]
            if hashlib.sha512(jar).hexdigest() not in hashes:
                raise ValueError("Existing version has a different file; left unchanged")
            if version["version_type"] != row["type"] or row["game"] not in version["game_versions"]:
                raise ValueError("Existing version has different metadata; left unchanged")
            print(f"{repo}: already uploaded ({version['id']})", flush=True)
            continue
        if row["type"] == "beta":
            loaders, dependencies = ["fabric"], [{"project_id": fabric_api, "dependency_type": "required"}]
        else:
            prior = next(v for v in versions if row["game"] in v["game_versions"])
            loaders, dependencies = prior["loaders"], prior["dependencies"]
        meta = dict(name=item["name"], version_number=row["version"], changelog=item["body"] or "",
                    game_versions=[row["game"]], version_type=row["type"], loaders=loaders,
                    featured=False, project_id=project["id"], file_parts=["primary"],
                    primary_file="primary", dependencies=dependencies)
        body, content_type = multipart(meta, row["asset"], jar)
        uploaded = request(f"{MOD_API}/version", {**auth, "Content-Type": content_type}, body)
        assert uploaded["project_id"] == project["id"] and uploaded["version_number"] == row["version"]
        print(f"{repo}: uploaded to {project['slug']} as {uploaded['id']} (project {project['status']})", flush=True)
    except (ValueError, KeyError, StopIteration, urllib.error.URLError, AssertionError, zipfile.BadZipFile) as exc:
        # Do not log request headers, tokens, private project details, or remote response bodies.
        summary = f"HTTP {exc.code}" if isinstance(exc, urllib.error.HTTPError) else (
            str(exc) if isinstance(exc, ValueError) and str(exc).startswith(("Unexpected", "Release tag", "GitHub", "Fabric", "Plugin", "Existing", "Corrupt")) else type(exc).__name__)
        failures.append(repo)
        print(f"{repo}: skipped ({summary})", flush=True)
if failures:
    sys.exit("Not uploaded or not verified: " + ", ".join(failures))
