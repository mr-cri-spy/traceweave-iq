from __future__ import annotations

from datetime import timezone
from fastapi import APIRouter, Depends, Query
from fastapi.responses import HTMLResponse
from sqlalchemy import select, func
from sqlalchemy.orm import Session

from .db import get_db
from .models import Task, TaskEvent
from .security import require_tenant

router = APIRouter(tags=["dashboard"])


@router.get("/v1/dashboard/summary")
def dashboard_summary(
    limit: int = Query(default=50, ge=1, le=100),
    tenant_id: str = Depends(require_tenant),
    db: Session = Depends(get_db),
):
    """Return bounded operational metrics for the authenticated tenant only."""
    tasks = db.scalars(
        select(Task).where(Task.tenant_id == tenant_id)
        .order_by(Task.updated_at.desc()).limit(limit)
    ).all()
    total_tasks = db.scalar(select(func.count(Task.id)).where(Task.tenant_id == tenant_id)) or 0
    status_rows = db.execute(
        select(Task.status, func.count(Task.id)).where(Task.tenant_id == tenant_id)
        .group_by(Task.status)
    ).all()
    event_count = db.scalar(select(func.count(TaskEvent.id)).where(TaskEvent.tenant_id == tenant_id)) or 0
    events = db.execute(
        select(TaskEvent, Task.title).join(Task, Task.id == TaskEvent.task_id)
        .where(TaskEvent.tenant_id == tenant_id)
        .order_by(TaskEvent.occurred_at.desc()).limit(limit)
    ).all()
    # Aggregate all tenant events; the recent activity limit only controls displayed rows.
    outcome_rows = db.execute(
        select(TaskEvent.event_type, func.count(TaskEvent.id))
        .where(
            TaskEvent.tenant_id == tenant_id,
            TaskEvent.event_type.in_(
                ("outcome.reported", "outcome.verified", "tool.failed", "task.failed")
            ),
        )
        .group_by(TaskEvent.event_type)
    ).all()
    outcome_totals = {event_type: count for event_type, count in outcome_rows}
    actors = db.execute(
        select(TaskEvent.actor_type, TaskEvent.actor_id).where(TaskEvent.tenant_id == tenant_id)
        .distinct()
    ).all()
    return {
        "tenant_id": tenant_id,
        "generated_at": __import__("datetime").datetime.now(timezone.utc).isoformat(),
        "task_count": total_tasks,
        "event_count": event_count,
        "agent_count": len({(kind, actor) for kind, actor in actors if kind == "agent"}),
        "status_breakdown": {status: count for status, count in status_rows},
        "outcome_counts": {
            "reported": outcome_totals.get("outcome.reported", 0),
            "verified": outcome_totals.get("outcome.verified", 0),
            "failed": outcome_totals.get("tool.failed", 0) + outcome_totals.get("task.failed", 0),
        },
        "tasks": [{
            "id": task.id, "title": task.title, "status": task.status,
            "created_at": task.created_at.isoformat(), "updated_at": task.updated_at.isoformat(),
        } for task in tasks],
        "activity": [{
            "id": event.id, "task_id": event.task_id, "task_title": title,
            "sequence": event.sequence, "event_type": event.event_type,
            "actor_type": event.actor_type, "actor_id": event.actor_id,
            "occurred_at": event.occurred_at.isoformat(),
        } for event, title in events],
    }


DASHBOARD_HTML = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>AgenTrellis IQ · Agent dashboard</title>
<style>
:root{color-scheme:dark;--bg:#0b1020;--panel:#131b30;--line:#26334e;--muted:#91a0bb;--text:#edf2ff;--accent:#8b9cff}
*{box-sizing:border-box}body{margin:0;background:radial-gradient(ellipse at top,#17264a 0,#0b1020 55%);color:var(--text);font:15px/1.5 Inter,ui-sans-serif,system-ui,sans-serif}
main{max-width:1180px;margin:auto;padding:36px 22px}header{display:flex;justify-content:space-between;align-items:center;gap:16px;flex-wrap:wrap}
h1{font-size:26px;margin:0;letter-spacing:-.04em}h2{font-size:16px;margin:0 0 16px}.sub,.muted{color:var(--muted)}
.connect{display:flex;gap:8px;flex-wrap:wrap;margin:24px 0}.connect input{min-width:260px;flex:1;background:#0d1528;color:var(--text);border:1px solid var(--line);border-radius:10px;padding:12px}
button{background:var(--accent);color:#081020;border:0;border-radius:10px;padding:11px 18px;font-weight:700;cursor:pointer}
.grid{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:14px}.panel,.stat{background:linear-gradient(145deg,#17213a,#11192c);border:1px solid var(--line);border-radius:16px;padding:18px}
.stat strong{display:block;font-size:28px;letter-spacing:-.04em}.stat span{color:var(--muted);font-size:13px}
.columns{display:grid;grid-template-columns:1.1fr .9fr;gap:14px;margin-top:14px}.tablewrap{overflow:auto}table{width:100%;border-collapse:collapse;font-size:13px}th,td{text-align:left;padding:10px 8px;border-bottom:1px solid var(--line);white-space:nowrap}th{color:var(--muted);font-weight:600}
.pill{display:inline-block;border:1px solid #344466;border-radius:20px;padding:2px 8px;color:#c5d0ff;font-size:12px}
#message{min-height:22px;color:var(--muted)}.empty{padding:22px 0;color:var(--muted)}
@media(max-width:800px){.grid{grid-template-columns:repeat(2,minmax(0,1fr))}.columns{grid-template-columns:1fr}}
@media(max-width:440px){main{padding:22px 14px}.grid{gap:8px}.stat,.panel{padding:13px}.stat strong{font-size:23px}}
</style></head><body><main>
<header><div><h1>AgenTrellis IQ</h1><div class="sub">Agent operations · tenant workspace</div></div><div class="pill" id="connection">Disconnected</div></header>
<div class="connect"><input id="token" type="password" autocomplete="off" placeholder="Paste API bearer key" aria-label="API bearer key"><button id="connect">Connect</button></div>
<div id="message" role="status">Your key stays in this page's memory and is not saved to browser storage.</div>
<section class="grid" aria-label="Key metrics">
<div class="stat"><span>Tasks</span><strong id="tasks">—</strong></div><div class="stat"><span>Events</span><strong id="events">—</strong></div>
<div class="stat"><span>Agents</span><strong id="agents">—</strong></div><div class="stat"><span>Verified outcomes</span><strong id="verified">—</strong></div>
</section>
<section class="columns">
<div class="panel"><h2>Recent task activity</h2><div class="tablewrap"><table><thead><tr><th>Event</th><th>Task</th><th>Actor</th><th>Time</th></tr></thead><tbody id="activity"></tbody></table></div><div id="activityEmpty" class="empty">Connect to load activity.</div></div>
<div class="panel"><h2>Tasks</h2><div class="tablewrap"><table><thead><tr><th>Task</th><th>Status</th><th>Updated</th></tr></thead><tbody id="taskRows"></tbody></table></div><div id="taskEmpty" class="empty">No task data yet.</div></div>
</section></main>
<script>
(() => {
 let bearer = "";
 const el = id => document.getElementById(id);
 const addCell = (row, value) => { const cell=document.createElement("td"); cell.textContent=String(value ?? "—"); row.appendChild(cell); };
 const stamp = value => value ? new Date(value).toLocaleString() : "—";
 async function load() {
   el("message").textContent="Loading tenant summary…";
   try {
     const response=await fetch("/v1/dashboard/summary",{headers:{Authorization:"Bearer "+bearer}});
     if(!response.ok) throw new Error(response.status===401?"Invalid or expired API key.":"Dashboard request failed ("+response.status+").");
     const data=await response.json();
     el("tasks").textContent=data.task_count; el("events").textContent=data.event_count;
     el("agents").textContent=data.agent_count; el("verified").textContent=data.outcome_counts.verified;
     el("activity").replaceChildren(); el("taskRows").replaceChildren();
     for(const item of data.activity) {
       const row=document.createElement("tr"); addCell(row,item.event_type); addCell(row,item.task_title);
       addCell(row,item.actor_id); addCell(row,stamp(item.occurred_at)); el("activity").appendChild(row);
     }
     for(const item of data.tasks) {
       const row=document.createElement("tr"); addCell(row,item.title); addCell(row,item.status);
       addCell(row,stamp(item.updated_at)); el("taskRows").appendChild(row);
     }
     el("activityEmpty").hidden=data.activity.length>0; el("taskEmpty").hidden=data.tasks.length>0;
     el("connection").textContent="Connected · "+data.tenant_id; el("message").textContent="Updated "+stamp(data.generated_at);
   } catch(error) { el("connection").textContent="Disconnected"; el("message").textContent=error.message; }
 }
 el("connect").addEventListener("click",()=>{bearer=el("token").value.trim(); if(bearer) load();});
 el("token").addEventListener("keydown",event=>{if(event.key==="Enter") el("connect").click();});
})();
</script></body></html>"""


@router.get("/dashboard", response_class=HTMLResponse, include_in_schema=False)
def dashboard_page():
    return HTMLResponse(DASHBOARD_HTML)
