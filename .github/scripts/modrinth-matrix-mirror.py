import hashlib,io,json,os,re,sys,urllib.request,urllib.error,uuid,zipfile
from pathlib import Path
MA="https://api.modrinth.com/v2"
GA="https://api.github.com"
UA={"User-Agent":"miklires exact-version Minecraft publisher (github.com/miklires/mCommand)"}
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args): return None
def get(url, headers=None, data=None, binary=False):
    request=urllib.request.Request(url,headers={**UA,**(headers or {})},data=data)
    client=urllib.request.build_opener(NoRedirect()) if headers and "Authorization" in headers else urllib.request.build_opener()
    with client.open(request,timeout=40) as fd:
        b=fd.read(32*1024*1024+1)
    if len(b)>32*1024*1024: raise ValueError("oversized")
    return b if binary else json.loads(b)
def form(meta, name, jar):
    bound=uuid.uuid4().hex
    start=f"--{bound}\r\n"
    buf=(start+'Content-Disposition: form-data; name="data"\r\nContent-Type: application/json\r\n\r\n').encode()
    buf+=json.dumps(meta).encode()+b"\r\n"
    buf+=(start+f'Content-Disposition: form-data; name="primary"; filename="{name}"\r\nContent-Type: application/java-archive\r\n\r\n').encode()
    return (buf+jar+f"\r\n--{bound}--\r\n".encode(),f"multipart/form-data; boundary={bound}")
def verify(v,r, digest):
    assert v["project_id"]==r["pid"] and v["version_number"]==r["version"]
    assert v["version_type"]=="beta" and v["status"]=="listed" and v["featured"]==False
    assert v["game_versions"]==[r["game"]] and v["loaders"]==[r["loader"]]
    assert any(f["primary"] and f["hashes"]["sha512"]==digest for f in v["files"])
auth={"Authorization":os.environ["MODRINTH_TOKEN"]}
gha={"Authorization":"Bearer "+os.environ["GH_TOKEN"]}
versions=get(MA+"/tag/game_version")
rows=json.loads(Path(__file__).with_name("exact-release-matrix.json").read_text())
assert len({(r["repo"],r["version"]) for r in rows})==len(rows)>0 and len(rows)<=12
errors=[]
for r in rows:
    repo, tag, asset, pid, game, loader, ver=(r[k] for k in ("repo","tag","asset","pid","game","loader","version"))
    try:
        assert (game,loader) in {("26.4","fabric"),("26.4.1","paper")}
        assert any(x["version"]==game and x["version_type"]=="release" for x in versions)
        assert re.fullmatch(r"[a-zA-Z0-9._+-]+",tag) and re.fullmatch(r"[a-zA-Z0-9._+-]+\.jar",asset)
        p=get(f"{MA}/project/{pid}",auth)
        assert p["source_url"].rstrip("/").removesuffix(".git").casefold()==f"https://github.com/miklires/{repo}".casefold()
        state=p["status"]
        if state not in ("approved","unlisted","processing"):
            print(f"HOLD {repo} {game} {loader} project={state}; no version or project changes",flush=True)
            continue
        if repo=="Folders": assert state=="unlisted" or (state=="processing" and p["requested_status"]=="unlisted")
        if state!="processing":
            established=get(f"{MA}/project/{pid}")
            assert established["status"]==state and established["id"]==pid
        else:
            assert loader=="fabric" and p["requested_status"] in ("approved","unlisted")
        root=f"{GA}/repos/miklires/{repo}"
        ref=get(f"{root}/git/ref/tags/{tag}",gha)["object"]
        assert ref["type"]=="commit" and ref["sha"]==r["commit"]
        rel=get(f"{root}/releases/tags/{tag}",gha)
        assert rel["prerelease"] and not rel["draft"] and rel["tag_name"]==tag
        a,=[a for a in rel["assets"] if a["name"]==asset]
        dest=f"https://github.com/miklires/{repo}/releases/download/{tag}/{asset}"
        assert a["browser_download_url"]==dest and a["digest"]==r["digest"]
        b=get(dest,binary=True)
        assert "sha256:"+hashlib.sha256(b).hexdigest()==r["digest"]
        with zipfile.ZipFile(io.BytesIO(b)) as z:
            assert z.testzip() is None
            if loader=="fabric":
                j=json.loads(z.read("fabric.mod.json"))
                assert j["version"]==ver and j["depends"]["minecraft"]==game
            else:
                y=z.read("plugin.yml").decode()
                assert re.search(r"^version:\s*['\"]?"+re.escape(ver)+r"['\"]?\s*$",y,re.M)
                assert re.search(r"^api-version:\s*['\"]?"+re.escape(game)+r"['\"]?\s*$",y,re.M)
                assert "folia-supported: true" not in y
        digest=hashlib.sha512(b).hexdigest()
        existing=get(f"{MA}/project/{pid}/version",auth)
        matching=[v for v in existing if v["version_number"]==ver and v["status"] in ["listed","unlisted"]]
        if matching:
            v,=matching
        else:
            prev,=[v for v in existing if v["version_number"]==r["base_version"] and r["base_game"] in v["game_versions"]]
            meta=dict(name=rel["name"],version_number=ver,changelog=rel["body"] or "",game_versions=[game],loaders=[loader],
                      version_type="beta",featured=False,project_id=pid,file_parts=["primary"],primary_file="primary",
                      dependencies=prev["dependencies"])
            body,ctype=form(meta,asset,b)
            v=get(MA+"/version",{**auth,"Content-Type":ctype},body)
        after=get(f"{MA}/project/{pid}",auth)
        assert after["requested_status"]==p["requested_status"]
        if after["status"]=="processing":
            verified=get(f"{MA}/version/{v['id']}",auth)
            verify(verified,r,digest)
            try:
                get(f"{MA}/version/{v['id']}")
            except urllib.error.HTTPError as e:
                if e.code not in (403,404): raise
            else:
                raise ValueError("Unexpected public visibility for project in review")
            print(f"STAGED {repo} {game} {loader} {after['status']} {v['id']}",flush=True)
        else:
            assert after["status"] in ("approved","unlisted")
            if repo=="Folders": assert after["status"]=="unlisted"
            got=get(f"{MA}/version/{v['id']}")
            verify(got,r,digest)
            kind="mod" if loader=="fabric" else "plugin"
            print(f"VERIFIED {repo} {game} {loader} {after['status']} https://modrinth.com/{kind}/{p['slug']}/version/{v['id']}",flush=True)
    except (ValueError,KeyError,urllib.error.URLError,AssertionError,zipfile.BadZipFile) as e:
        errors.append(repo)
        detail=f"HTTP {e.code}" if isinstance(e,urllib.error.HTTPError) else type(e).__name__
        print(f"FAILED {repo} {game} {loader}: {detail}",flush=True)
if errors: sys.exit("Not fully verified: "+", ".join(errors))

