"""Read-only publication inventory, bounded health repair and owner requests."""
import datetime as dt
import json
import os
import re
import subprocess
import time
import urllib.request
import urllib.error
from pathlib import Path
import telegram_post as publisher

ROOT = Path(".ops/ops-status.json")
BASE = "https://dnevniki-pamyati.github.io"
REQUEST_URL = publisher.PUBLISHING_CONFIG_URL.replace("/siteConfig/publishing", "/siteConfig/operations")
UTC = dt.timezone.utc

def now():
    return dt.datetime.now(UTC)

def parse_time(value):
    try: return dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (ValueError, AttributeError, TypeError): return dt.datetime.min.replace(tzinfo=UTC)

def get_json(url, headers=None):
    req = urllib.request.Request(url, headers=headers or {"Accept":"application/json", "Cache-Control":"no-cache"})
    with urllib.request.urlopen(req, timeout=15) as response:
        return json.load(response)

def request():
    try:
        data = get_json(REQUEST_URL)["fields"]
        ident = data["requestId"]["stringValue"]
        action = data["action"]["stringValue"]
        at = parse_time(data["updatedAt"]["timestampValue"])
        if (re.fullmatch(r"[a-f0-9-]{36}", ident) and action in {"check","rebuild","telegram","backup"}
                and 0 <= (now()-at).total_seconds() <= 3600):
            return {"id":ident,"action":action}
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return None

def inventory(state):
    used = {Path(n).stem for n in state.get("published_stories", [])}
    pending = state.get("pending") or {}
    deferred = state.get("deferred_stories") or {}
    entries = []
    stems = set()
    for path in sorted(Path("telegram_stories").glob("*"), key=lambda p:(p.stem,p.suffix!=".json"), reverse=False):
        if path.suffix not in (".json",".txt") or path.stem in stems:
            continue
        stems.add(path.stem)
        row = {"file":path.name,"title":path.stem,"status":"ready","parts":0}
        try:
            title, messages, photo, _ = publisher.story_from_file(path)
            row.update(title=title,parts=len(messages),image=bool(photo))
        except (OSError,ValueError,KeyError,TypeError):
            row["status"]="invalid"
        if path.stem in used: row["status"]="recorded"
        if path.name == pending.get("key"):
            row.update(status="pending",confirmed=len(pending.get("part_message_ids",[])))
        if path.name in deferred:
            d=deferred[path.name] or {}
            row.update(status="deferred",confirmed=len((d.get("pending") or {}).get("part_message_ids",[])))
        entries.append(row)
    return list(reversed(entries))

def probe(path, expected):
    start=time.monotonic()
    try:
        req=urllib.request.Request(BASE+path+"?health="+str(int(time.time())),headers={"User-Agent":"Dnevniki-health/1.0","Cache-Control":"no-cache"})
        with urllib.request.urlopen(req,timeout=12) as resp:
            status=resp.status
            body=resp.read(4_000_000).decode("utf-8",errors="replace")
        good=status==200 and all(s in body for s in expected)
        return {"path":path,"ok":good,"http":status,"ms":round((time.monotonic()-start)*1000)}
    except urllib.error.HTTPError as e:
        return {"path":path,"ok":False,"http":e.code}
    except (OSError,ValueError):
        return {"path":path,"ok":False,"http":0}

def health():
    checks=[("/",['href="/read/"']),("/read/",["Читать истории", "story-search"]),("/admin.html",["Кабинет автора"]),("/dzen.xml",["<rss","<channel>"])]
    result=[probe(path,expected) for path,expected in checks]
    if any(not x["ok"] for x in result):
        time.sleep(5)
        result=[probe(path,expected) if not old["ok"] else old for (path,expected),old in zip(checks,result)]
    return result

def api(path, data=None):
    repo=os.environ["GITHUB_REPOSITORY"]
    req=urllib.request.Request("https://api.github.com/repos/"+repo+path,
      data=json.dumps(data).encode() if data is not None else None,
      headers={"Authorization":"Bearer "+os.environ["GH_TOKEN"],"Accept":"application/vnd.github+json","X-GitHub-Api-Version":"2022-11-28","User-Agent":"Dnevniki-operations"})
    with urllib.request.urlopen(req,timeout=15) as resp:
        return json.load(resp) if resp.status != 204 else None

def dispatch(workflow):
    # Avoid stacking work while an earlier instance is queued or running.
    for status in ("in_progress","queued","waiting","pending"):
        runs=api("/actions/workflows/"+workflow+"/runs?branch=main&status="+status+"&per_page=1")
        if runs.get("total_count",0): return "already_running"
    api("/actions/workflows/"+workflow+"/dispatches",{"ref":"main"})
    return "dispatched"

def save(data):
    ROOT.write_text(json.dumps(data,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    subprocess.run(["git","-C",".ops","add",ROOT.name],check=True)
    if subprocess.run(["git","-C",".ops","diff","--cached","--quiet"]).returncode==0:return
    subprocess.run(["git","-C",".ops","commit","-m","Update autonomous site health and publication inventory"],check=True)
    # Only rebase the status commit; never force-push or change publication state.
    for _ in range(3):
        if subprocess.run(["git","-C",".ops","push","origin","HEAD:ops-status"]).returncode==0:return
        subprocess.run(["git","-C",".ops","pull","--rebase","origin","ops-status"],check=True)
    raise RuntimeError("Status push failed")

def event(data, action, result):
    data["events"]=(data.get("events",[])+[{"at":now().isoformat(),"action":action,"result":result}])[-40:]

def run():
    try: data=json.loads(ROOT.read_text())
    except FileNotFoundError: data={}
    state=json.loads(Path("telegram-state.json").read_text())
    data.update(checkedAt=now().isoformat(),checks=health(),queue=inventory(state))
    data["workflows"]={}
    for name in ("pages","telegram","backup"):
        try:
            latest=api("/actions/workflows/"+name+".yml/runs?branch=main&per_page=1")["workflow_runs"]
            if latest:
                r=latest[0]
                data["workflows"][name]={k:r.get(k) for k in ("status","conclusion","updated_at","id")}
        except (OSError,ValueError,KeyError):
            pass
    command=request()
    action=None
    if command and command["id"] != (data.get("lastCommand") or {}).get("id"):
        action=command["action"]
        data["lastCommand"]={**command,"at":now().isoformat(),"result":"reserved"}
    elif any(not x["ok"] for x in data["checks"]) and (now()-parse_time(data.get("lastRepairAt"))).total_seconds() >= 1800:
        action="rebuild"
    if action=="rebuild": data["lastRepairAt"]=now().isoformat()
    if action:
        event(data,action,"reserved")
        # Persist reservation before any external action. Never blindly retry ambiguous dispatch.
        save(data)
        try:
            result="checked" if action=="check" else dispatch({"rebuild":"pages.yml","telegram":"telegram.yml","backup":"backup.yml"}[action])
        except (OSError,ValueError,KeyError):
            result="error_or_unknown"
        if command and (data.get("lastCommand") or {}).get("id")==command["id"] and data["lastCommand"]["result"]=="reserved":
            data["lastCommand"]["result"]=result
        event(data,action,result)
    save(data)
    if any(not x["ok"] for x in data["checks"]):
        print("::warning::One or more public pages failed health checks. See ops-status.json.")
        if (now()-parse_time(data.get("lastRepairAt"))).total_seconds() >= 300:
            raise SystemExit("Public pages still unavailable after automatic repair.")

if __name__=="__main__": run()
