import os,json,urllib.request
API="https://api.modrinth.com/v2"
ids=[
    ("mCases","IREfxsxp","w0swe3ln","nQdgIa3f","1.0.2-paper26.4-beta.1"),
    ("mReports","ZRybXlNb","19n4tUaa","L9tNTCkV","1.1.2-paper26.4-beta.1"),
]
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args): return None
def api(path, patch=None):
    h={"User-Agent":"miklires release compatibility audit (github.com/miklires/mCommand)",
       "Authorization":os.environ["MODRINTH_TOKEN"],"Content-Type":"application/json"}
    req=urllib.request.Request(API+path,headers=h,data=json.dumps(patch).encode() if patch is not None else None,
                               method="PATCH" if patch is not None else "GET")
    with urllib.request.build_opener(NoRedirect()).open(req,timeout=20) as f:
        return None if patch is not None else json.load(f)
for repo,pid,wrong,right,num in ids:
    a=api(f"/version/{wrong}"); b=api(f"/version/{right}")
    assert a["project_id"]==b["project_id"]==pid and a["version_number"]==b["version_number"]==num
    assert a["game_versions"]==["26.3"] and set(a["loaders"])=={"paper","purpur","folia"}
    assert b["game_versions"]==["26.4"] and b["loaders"]==["paper"] and b["version_type"]=="beta" and b["status"]=="listed"
    assert a["status"] in ["listed","archived"]
    if a["status"]=="listed":
        api(f"/version/{wrong}",{"status":"archived"})
    assert api(f"/version/{wrong}")["status"]=="archived"
    assert api(f"/version/{right}")["status"]=="listed"
    print(f"CORRECTED {repo} archived {wrong}, retained {right}",flush=True)
