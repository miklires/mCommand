import os,json,urllib.request,urllib.error
A="https://api.modrinth.com/v2"
ids=dict(BadRecipeBook="rQkcchA9",ChatUtils="zGnK8V4w",ClearFiles="NkxxRw1J",Folders="T62MltfF",
         mAuction="I7GnQouP",mCases="IREfxsxp",mChat="u19ARGo7",mCommand="MC7YZm2z",
         mEvents="f24UUNJ6",mMotd="lRmgIKnn",mReports="ZRybXlNb",mReputation="ev6oKjYR")
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args): return None
def get(path,auth=True):
    h={"User-Agent":"miklires Minecraft release audit (github.com/miklires/mCommand)"}
    if auth:h["Authorization"]=os.environ["MODRINTH_TOKEN"]
    with urllib.request.build_opener(NoRedirect()).open(urllib.request.Request(A+path,headers=h),timeout=15) as f:return json.load(f)
for repo,pid in ids.items():
    try:
        p=get(f"/project/{pid}")
        assert p["source_url"].rstrip("/").removesuffix(".git").casefold()==f"https://github.com/miklires/{repo}".casefold()
        versions=get(f"/project/{pid}/version")
        try: public=get(f"/project/{pid}",False)["status"]
        except urllib.error.HTTPError as e: public=f"HTTP_{e.code}"
        data=dict(repo=repo,project=pid,slug=p["slug"],status=p["status"],requested=p["requested_status"],public=public,versions=[
            [v["id"],v["version_number"],v["game_versions"],v["loaders"],v["status"]]
            for v in versions if any(t in ["26.3","26.4","26.4.1"] for t in v["game_versions"])
        ])
        print("PROJECT "+json.dumps(data),flush=True)
    except urllib.error.HTTPError as e:
        print(f"PROJECT_ERROR {repo}: HTTP {e.code}",flush=True)
