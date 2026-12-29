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
WORKFLOWS = {"rebuild":"pages.yml","telegram":"telegram.yml","backup":"backup.yml","send_story":"telegram.yml"}
# Stable markup, independent of editable headings and marketing copy.
CHECKS = [
    ("/", ['href="/read/"']),
    ("/read/", ['class="archive-head"', 'id="story-search"', 'id="story-sort"']),
    ("/admin.html", ['id="login"', 'id="operations"']),
    ("/dzen.xml", ["<rss", "<channel>"]),
]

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
        if (re.fullmatch(r"[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12}", ident) and action in {"check","rebuild","telegram","backup","send_story"}
                and 0 <= (now()-at).total_seconds() <= 3600):
            command = {"id":ident,"action":action,"requestedAt":at.isoformat()}
            if action == "send_story":
                file = data["storyFile"]["stringValue"]
                if not re.fullmatch(publisher.STORY_FILE_RE,file): return None
                command["storyFile"] = file
            return command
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
        receipt = state.get("story_receipts",{}).get(path.name)
        if receipt:
            row.update(status="published",confirmed=len(receipt.get("part_message_ids",[])),photo_confirmed=bool(receipt.get("photo_message_id")),finished_at=receipt.get("finished_at"))
        if path.stem == Path(pending.get("key","")).stem:
            row.update(status="pending",confirmed=len(pending.get("part_message_ids",[])),photo_confirmed=bool(pending.get("photo_message_id")),reserved_at=pending.get("reserved_at"),last_confirmed_at=pending.get("last_confirmed_at"),in_flight=pending.get("in_flight"))
        d=next((value for name,value in deferred.items() if Path(name).stem==path.stem),None)
        if d is not None:
            pending_d=d.get("pending") or {}
            row.update(status="deferred",confirmed=len(pending_d.get("part_message_ids",[])),photo_confirmed=bool(pending_d.get("photo_message_id")),reason=d.get("reason"))
        entries.append(row)
    return list(reversed(entries))

def probe(path, expected):
    start=time.monotonic()
    try:
        req=urllib.request.Request(BASE+path+"?health="+str(int(time.time())),headers={"User-Agent":"Dnevniki-health/1.0","Cache-Control":"no-cache"})
        with urllib.request.urlopen(req,timeout=12) as resp:
            status=resp.status
            body=resp.read(4_000_000).decode("utf-8",errors="replace")
        missing = [s for s in expected if s not in body]
        good = status == 200 and not missing
        row = {"path":path,"ok":good,"http":status,"ms":round((time.monotonic()-start)*1000)}
        if not good: row["reason"] = "markup" if status == 200 else "http"
        return row
    except urllib.error.HTTPError as e:
        return {"path":path,"ok":False,"http":e.code,"reason":"http"}
    except (OSError,ValueError):
        return {"path":path,"ok":False,"http":0,"reason":"network"}

def health():
    checks=CHECKS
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

def dispatch(workflow, inputs=None):
    # Avoid stacking work while an earlier instance is queued or running.
    for status in ("in_progress","queued","waiting","pending","requested"):
        runs=api("/actions/workflows/"+workflow+"/runs?branch=main&status="+status+"&per_page=2")
        if runs.get("total_count",0):
            if inputs: return {"result":"waiting_for_queue","workflow":workflow}
            result = {"result":"already_running","workflow":workflow,"reused":True}
            if runs["total_count"] == 1 and runs.get("workflow_runs"):
                result["run_id"] = runs["workflow_runs"][0]["id"]
            return result
    at = now().isoformat()
    api("/actions/workflows/"+workflow+"/dispatches",{"ref":"main",**({"inputs":inputs} if inputs else {})})
    return {"result":"dispatched","workflow":workflow,"dispatchedAt":at}

def reconcile_manual(data,state,command):
    old=command.get("result")
    record=state.get("manual_requests",{}).get(command["id"])
    if record and record.get("key")==command.get("storyFile"):
        command["result"]=record.get("status","not_confirmed")
        command["reason"]=record.get("reason")
    elif old in {"reserved","dispatched","running","not_confirmed","error_or_unknown"}:
        try:
            runs=api("/actions/workflows/telegram.yml/runs?branch=main&event=workflow_dispatch&per_page=50")
            title="Ручной рассказ "+command["storyFile"]+" ("+command["id"]+")"
            matches=[r for r in runs.get("workflow_runs",[]) if r.get("display_title")==title]
            if len(matches)==1:
                r=matches[0]
                command.update(run_id=r["id"],workflow="telegram.yml",run_status=r.get("status"),conclusion=r.get("conclusion"))
                command["result"]="not_confirmed" if r.get("status")=="completed" else "running"
            elif (now()-parse_time(command.get("at"))).total_seconds()>1200:
                command["result"]="not_confirmed"
        except (OSError,ValueError,KeyError,TypeError): pass
    if command.get("result") != old: event(data,"send_story",command["result"])

def reconcile_command(data,state):
    """Observe a previously accepted command, never dispatch or retry it here."""
    command = data.get("lastCommand") or {}
    old = command.get("result")
    if command.get("action")=="send_story":
        reconcile_manual(data,state,command)
        return
    if old not in {"dispatched","already_running","running","reserved"}:
        return
    workflow = command.get("workflow") or WORKFLOWS.get(command.get("action"))
    if command.get("action") == "check":
        if old == "reserved":
            command["result"] = "not_confirmed"
        return
    if not workflow:
        return
    try:
        run = None
        if command.get("run_id"):
            run = api("/actions/runs/"+str(command["run_id"]))
        elif old in {"dispatched","reserved"}:
            # Recover older dispatches using a narrow time window, and only
            # link a unique workflow_dispatch candidate. Never guess among runs.
            at = parse_time(command.get("dispatchedAt") or command.get("at"))
            runs = api("/actions/workflows/"+workflow+"/runs?branch=main&event=workflow_dispatch&per_page=50")
            matches = [r for r in runs.get("workflow_runs",[]) if r.get("actor",{}).get("login") == "github-actions[bot]" and -2 <= (parse_time(r.get("created_at"))-at).total_seconds() <= 120]
            if len(matches) == 1:
                run = matches[0]
            elif (now()-at).total_seconds() > 1200:
                command["result"] = "not_confirmed"
        elif (now()-parse_time(command.get("at"))).total_seconds() > 1200:
            command["result"] = "not_confirmed"
        if run:
            command["run_id"] = run["id"]
            command["workflow"] = workflow
            command["run_status"] = run.get("status")
            command["conclusion"] = run.get("conclusion")
            command["result"] = ("success" if run.get("conclusion") == "success" else "failed") if run.get("status") == "completed" else "running"
        if command.get("result") != old:
            event(data,command["action"],command["result"])
    except (OSError, ValueError, KeyError, TypeError):
        # API temporarily unavailable. Leave status unresolved, not successful.
        pass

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
    data.update(checks=health(),queue=inventory(state))
    data["checkedAt"] = now().isoformat()
    reconcile_command(data,state)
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
    previous=data.get("lastCommand") or {}
    busy=previous.get("result") in {"reserved","dispatched","running","sending","already_running","waiting_for_queue"} and (now()-parse_time(previous.get("at"))).total_seconds()<3600
    if previous.get("result")=="waiting_for_queue":
        if (now()-parse_time(previous.get("requestedAt") or previous.get("at"))).total_seconds()>=3600:
            previous["result"]="expired"
            event(data,"send_story","expired")
        else:
            command=previous.copy()
            action="send_story"
            previous["result"]="reserved"
    elif command and command["id"] != previous.get("id") and not busy:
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
            if action=="send_story":
                target=next((r for r in data["queue"] if r["file"]==command.get("storyFile")),None)
                if not target or target["status"]!="ready":
                    outcome={"result":"rejected","reason":"Материал уже учтён, занят или отсутствует."}
                elif state.get("pending"):
                    outcome={"result":"waiting_for_queue","workflow":"telegram.yml"}
                else:
                    outcome=dispatch("telegram.yml",{"story_file":command["storyFile"],"request_id":command["id"]})
            else:
                outcome = {"result":"checked"} if action=="check" else dispatch(WORKFLOWS[action])
        except (OSError,ValueError,KeyError,TypeError):
            outcome = {"result":"error_or_unknown"}
        if command and (data.get("lastCommand") or {}).get("id")==command["id"] and data["lastCommand"]["result"]=="reserved":
            data["lastCommand"].update(outcome)
        event(data,action,outcome["result"])
    # A dispatch is not a successful execution. Reconcile only from Actions.
    reconcile_command(data,state)
    save(data)
    if any(not x["ok"] for x in data["checks"]):
        print("::warning::One or more public pages failed health checks. See ops-status.json.")
        if (now()-parse_time(data.get("lastRepairAt"))).total_seconds() >= 300:
            raise SystemExit("Public pages still unavailable after automatic repair.")

if __name__=="__main__": run()
