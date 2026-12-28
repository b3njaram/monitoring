"""Server-rendered responsive Fleet workspace; no external assets."""
import html, json, re, datetime as dt
from urllib.parse import urlencode
import discovery, device_health, hardware, ssh_support, maintenance_requests

def e(x):return html.escape(str(x),quote=True)
def url(view,**kw):return "/?"+urlencode({"view":view,**kw})
def link(label,view,cls="secondary",**kw):return f'<a class="button {cls}" href="{e(url(view,**kw))}">{e(label)}</a>'
def chip(label,tone="neutral"):return f'<span class="chip {tone}">{e(label)}</span>'
SERVICE_STYLES={
    "Jobbi Music":("♫","purple"),"StreamHub":("▶","blue"),"Immich":("▧","good"),
    "Nextcloud":("☁","blue"),"Vikunja":("✓","good"),"Uptime Kuma":("♥","warning"),
    "Vaultwarden":("◇","purple"),"Soulseek":("♫","purple"),"Invidious":("▶","blue"),
    "Pi-hole":("⊘","good"),"Prowlarr":("◎","warning"),"Tailscale":("↔","blue"),
}
def service_chip(label):
    icon,tone=SERVICE_STYLES.get(label,("▪","neutral"))
    return f'<span class="chip service-tag {tone}"><span aria-hidden="true">{e(icon)}</span>{e(label)}</span>'
def form_token(csrf):return f'<input type="hidden" name="csrf" value="{e(csrf)}">'
def field(k,label,v="",kind="text",required=False,hint=""):
    return f'<label class="field"><span>{e(label)}</span><input name="{e(k)}" type="{kind}" value="{e(v)}" {"required" if required else ""}>{("<small>"+e(hint)+"</small>") if hint else ""}</label>'
def post(csrf,path,label,fields=None,cls="secondary"):
    hidden="".join(f'<input type="hidden" name="{e(k)}" value="{e(v)}">' for k,v in (fields or {}).items())
    return f'<form class="inline" method="post" action="{path}">{form_token(csrf)}{hidden}<button class="{cls}">{e(label)}</button></form>'
def host_followup(job, appliance, csrf):
    if job['state'] != 'succeeded':
        return ''
    operation, revision = job['operation'], job['target']
    if operation == 'host-status':
        summary = json.loads(job['result'])['summary'].removeprefix('Standing approval: ')
        state = re.fullmatch(r'Host update state: (staged|rolling_back|installed|rolled_back) ([a-f0-9]{40})', summary)
        if not state:
            return ''
        phase, revision = state.groups()
        next_op = 'host-activate' if phase in ('staged','rolling_back') else 'host-verify'
    elif operation == 'host-activate':
        next_op = 'host-verify'
    elif operation == 'host-prepare-rollback':
        next_op, revision = 'host-status', ''
    elif operation == 'host-verify':
        next_op = 'host-prepare-rollback'
    else:
        return ''
    if next_op != 'host-status' and not re.fullmatch('[0-9a-f]{40}',revision):
        return ''
    labels = {'host-activate':'Request restart into this revision', 'host-verify':'Verify this revision after boot',
              'host-status':'Check prepared rollback destination', 'host-prepare-rollback':'Request rollback preparation'}
    return post(csrf,'/maintenance-request',labels[next_op],
                {'id':appliance,'operation':next_op,'revision':revision})


def health(row):
    if not row:return None,"Not enrolled","neutral"
    try:
        if dt.datetime.fromisoformat(row["expires"])<=device_health.now():return None,"Credential expired","warning"
        if not row["report"]:return None,"Awaiting report","neutral"
        r=json.loads(row["report"])
        if device_health.now()-dt.datetime.fromisoformat(r["at"])>dt.timedelta(hours=1):return r,"Stale report","warning"
        if (r.get("alerts") or 0)>0 or r.get("backup") in ("stale","review","mount_unavailable") or r.get("raid") in ("degraded","review"):return r,"Needs attention","warning"
        return r,"Recent report","good"
    except (ValueError,TypeError,KeyError):return None,"Unknown","neutral"
def metric(label,value,detail="",icon="▣",tone="good"):
    return f'<div class="metric tone-{tone}"><span class="tile-icon" aria-hidden="true">{e(icon)}</span><small>{e(label)}</small><strong>{e(value)}</strong><span>{e(detail)}</span></div>'
def section_start(ident,title,icon,tone="good",extra=""):
    return f'<section id="{ident}" class="tone-{tone} {extra}"><div class="section-title"><span class="section-icon" aria-hidden="true">{e(icon)}</span><h2>{e(title)}</h2></div>'
def device_navigation():
    items=[("cross-network","Connect remotely","↗"),("remote-support","Direct SSH","⌘"),("maintenance","Maintenance","⚙"),("health","Health & reporting","♥"),("customer","Customer details","▤"),("remove","Remove appliance","−")]
    return '<nav class="device-jump" aria-label="Appliance actions">'+''.join(f'<a href="#{ident}"><span class="nav-icon" aria-hidden="true">{e(icon)}</span>{e(title)}</a>' for ident,title,icon in items)+'</nav>'

def term(remaining,r,k):
    end,n=remaining(r["sold"],r[k])
    return f"{n} days left" if n>=0 else f"Expired {-n} days ago",str(end),n
def form(db,csrf,services,row=None,draft=None,manual=None):
    defaults=discovery.settings(db)
    values=json.loads(manual["payload"]) if manual else {}
    def get(k,d=""):
        if row:return row[k]
        if k in values:return values[k]
        if draft:
            mapping={"host":"alias","release":"release","services":"services"}
            if k=="host" and draft["alias"].startswith("agent-"):return ""
            if k in mapping:return draft[mapping[k]]
        return d
    a=[f'<form method="post" action="/save" class="editor">{form_token(csrf)}<input type="hidden" name="id" value="{e(get("id"))}"><input type="hidden" name="draft_alias" value="{e(draft["alias"] if draft else values.get("draft_alias",""))}"><input type="hidden" name="form_draft" value="{e(manual["id"] if manual else "")}">']
    groups=[
        ("01","Customer & appliance","Identify the customer and their hardware.",[("client","Client name","","text",True),("location","Location","","text",True),("contact","Contact","","text",False),("serial","Serial / asset ID","","text",False),("sold","Date sold",dt.date.today().isoformat() if not draft else "","date",True)]),
        ("02","Remote access","Use a private DNS name or approved SSH alias. Never enter a password or private key.",[("host","Private SSH hostname / alias","","text",False),("ssh_user","SSH username","jobbi","text",True),("ssh_port","SSH port",22,"number",True),("key_alias","Local SSH key filename","","text",False)]),
        ("03","Coverage & software","Set the actual agreement dates and current installed version.",[("support","Free service months",defaults["support"],"number",True),("warranty","Warranty months",defaults["warranty"],"number",True),("release","Installed release","","text",False),("last_backup","Last verified backup","","date",False)])]
    for num,title,desc,fields in groups:
        a.append(f'<fieldset><legend><span class="step">{num}</span> {e(title)}</legend><p class="muted">{e(desc)}</p><div class="fields">')
        for k,label,d,kind,req in fields:a.append(field(k,label,get(k,d),kind,req))
        if num=="02":a.append(f'<label class="consent wide"><input name="consent" type="checkbox" value="yes" {"checked" if get("consent") else ""}><span>Customer has explicitly authorized remote support and update planning.</span></label>')
        a.append('</div></fieldset>')
    sale=db.execute("SELECT market,total FROM fleet_sales WHERE appliance=?",(row["id"],)).fetchone() if row else None
    market=sale["market"] if sale else values.get("sale_market","")
    price=f'{sale["total"]//100}.{sale["total"]%100:02d}' if sale else values.get("sale_price","")
    options="".join(f'<option value="{code}" {"selected" if code==market else ""}>{label}</option>' for code,label in (("","Not priced"),("MX","MXN"),("US","USD")))
    a.append(f'<fieldset><legend>Sale details</legend><p class="muted">Business creates the linked order automatically when an agreed price is entered. Leave blank if not yet priced.</p><div class="fields"><label class="field"><span>Sale currency</span><select name="sale_market">{options}</select></label><label class="field"><span>Agreed sale price</span><input type="number" name="sale_price" min="0.01" max="999999999" step="0.01" value="{e(price)}"></label></div></fieldset>')
    a.append('<fieldset><legend><span class="step">04</span> Installed services</legend><p class="muted">Select the applications actually installed on this appliance.</p><div class="service-picker">')
    for s in services:
        icon,tone=SERVICE_STYLES.get(s,("▪","neutral"))
        a.append(f'<label><span class="service-icon {tone}" aria-hidden="true">{e(icon)}</span><span>{e(s)}</span><input type="checkbox" name="services" value="{e(s)}" {"checked" if s in get("services").split(", ") else ""}></label>')
    a.append('</div><label class="field notes"><span>Support notes (no passwords)</span><textarea name="notes" rows="4">'+e(get("notes"))+'</textarea></label></fieldset>')
    save_draft='<button class="secondary save-draft" type="submit" name="intent" value="draft" formnovalidate>Save draft</button>' if not row else ""
    a.append('<div class="form-actions">'+link("Cancel","appliances")+save_draft+'<button class="primary save-appliance" type="submit">Save appliance</button></div></form>')
    return "".join(a)
def card(r,report,remaining):
    data,label,tone=health(report)
    support,end,n=term(remaining,r,"support")
    return f'<article class="appliance"><div class="card-head"><div class="device-icon" aria-hidden="true">▣</div><div class="grow"><h3>{e(r["client"])}</h3><p>{e(r["location"])} · {e(r["serial"] or "No asset ID")}</p></div>{chip(label,tone)}</div><div class="card-facts"><div><small>Support</small><strong>{e(support)}</strong><span>{e(end)}</span></div><div><small>Release</small><strong>{e((data or {}).get("release",r["release"])[:12] or "Unknown")}</strong></div><div><small>Storage free</small><strong>{e(str(data["free_percent"])+"%" if data and data.get("free_percent") is not None else "—")}</strong></div></div><div class="chips">{"".join(service_chip(s) for s in r["services"].split(", ") if s)}</div><div class="actions">{link("Open","device","primary",id=r["id"])}{link("Edit","edit",id=r["id"])}</div></article>'
def inventory_overview(rows,reports,remaining):
    output=['<div class="overview-table"><table><thead><tr><th>Appliances</th><th>Health status</th><th>Support</th><th>Release</th><th>Storage free</th><th>Actions</th></tr></thead><tbody>']
    for r in rows:
        data,label,tone=health(reports.get(r["id"]))
        support,end,_=term(remaining,r,"support")
        free=str(data["free_percent"])+"%" if data and data.get("free_percent") is not None else "—"
        output.append(f'<tr><td><strong>{e(r["client"])}</strong><small>{e(r["location"])} · {e(r["serial"] or "No asset ID")}</small><details><summary>Installed services</summary><div class="chips">{"".join(service_chip(x) for x in r["services"].split(", ") if x)}</div></details></td><td>{chip(label,tone)}</td><td>{e(support)}<small>{e(end)}</small></td><td>{e((data or {}).get("release",r["release"])[:12] or "Unknown")}</td><td>{e(free)}</td><td><div class="actions">{link("Open","device","primary",id=r["id"])}{link("Edit","edit",id=r["id"])}</div></td></tr>')
    return "".join(output)+"</tbody></table></div>"

def fleet_health_overview(stats):
    counts=[(label,sum(tone==key for _,_,tone in stats),key) for label,key in (("Recent report","good"),("Needs attention","warning"),("Not reporting","neutral"))]
    total=len(stats)
    bars=''.join(f'<div class="health-count"><div><span>{e(label)}</span><strong>{count}</strong></div><progress class="health-{key}" value="{count}" max="{max(total,1)}" aria-label="{e(label)}"></progress></div>' for label,count,key in counts)
    good=sum(tone=='good' for _,_,tone in stats)
    warn=sum(tone=='warning' for _,_,tone in stats)
    known=len(stats)>0
    good_pct=100*good/max(total,1)
    known_pct=100*(good+warn)/max(total,1)
    return '<section class="health-overview"><h2>Health &amp; reporting</h2><div class="health-visual"><div class="fleet-ring" role="img" aria-label="'+e(f'{good} recent, {warn} need attention, {total-good-warn} not reporting')+'" data-good-end="'+str(good_pct)+'" data-warn-end="'+str(known_pct)+'"><div><strong>'+str(total)+'</strong><small>Appliances</small></div></div><div class="health-legend">'+bars+'</div></div></section>'

def update_link(label="Update appliances",cls="primary",**params):
    return f'<a class="button {cls}" href="{e(url("overview",updates=1,**params))}#appliance-updates">{e(label)}</a>'

def update_panel(db,csrf,params,rows,reports,remaining):
    candidates=maintenance_requests.update_candidates(db)
    by_id={r["id"]:r for r in rows}
    ready=sum(c["eligible"] for c in candidates)
    body=[f'<section class="update-panel" id="appliance-updates"><div class="section-head"><h2>Appliances</h2><span class="chip good">{ready} <span>ready</span></span></div>']
    if all(re.fullmatch(r"[0-9]{1,10}",params.get(k,"")) for k in ("queued","skipped")):
        body.append(f'<div class="notice" role="status"><strong>{e(params["queued"])} <span>queued</span> · {e(params["skipped"])} <span>skipped</span></strong><p class="muted">Queued requests are not completed installations.</p></div>')
    if candidates:
        body.append('<form id="bulk-update-form" method="post" action="/bulk-update">'+form_token(csrf)+'<div class="actions update-actions"><button type="submit" class="secondary" name="scope" value="selected" '+('disabled' if not ready else '')+'>Update selected</button><button type="submit" class="primary" name="scope" value="all" '+('disabled' if not ready else '')+'>Update all</button></div><p class="muted">Update all includes every currently eligible appliance, even if unchecked. Unavailable appliances are skipped.</p><div class="update-list">')
        for c in candidates:
            rid=c["id"]
            r=by_id.get(rid)
            data,health_label,health_tone=health(reports.get(rid))
            checked=c["eligible"] and str(rid)==params.get("id")
            serial=r["serial"] if r else ""
            body.append(f'<article class="update-appliance" data-appliance="{rid}"><input id="update-appliance-{rid}" type="checkbox" name="appliance" value="{rid}" {"checked" if checked else ""} {"disabled" if not c["eligible"] else ""}><label class="update-client" for="update-appliance-{rid}"><strong>{e(c["client"])}</strong><small>{e(c["location"])}'+(f' · {e(serial)}' if serial else '')+'</small></label><div class="update-status">'+chip(c["eligibility"],"good" if c["eligible"] else "warning")+(chip(health_label,health_tone) if health_label!=c["eligibility"] else "")+'</div><div class="actions update-row-actions">'+link("Open","device","primary",id=rid)+link("Edit","edit",id=rid)+'</div>')
            if r:
                support,end,_=term(remaining,r,"support")
                release=(data or {}).get("release",r["release"])[:12] or "Unknown"
                free=str(data["free_percent"])+"%" if data and data.get("free_percent") is not None else "—"
                body.append('<details class="appliance-details"><summary>Appliance details</summary><div class="update-facts">'+
                    f'<div><small>Support</small><strong>{e(support)}</strong><span>{e(end)}</span></div>'+
                    f'<div><small>Release</small><strong>{e(release)}</strong></div>'+
                    f'<div><small>Storage free</small><strong>{e(free)}</strong></div></div>'+
                    '<small>Installed services</small><div class="chips">'+''.join(service_chip(x) for x in r["services"].split(", ") if x)+'</div></details>')
            body.append('</article>')
        body.append('</div><details class="update-help"><summary>How updates work</summary><p class="muted">Each appliance checks and installs its latest compatible approved application updates. Local owner approval may be required. Requests expire after 30 minutes if not claimed.</p></details></form>')
    else:
        body.append('<div class="empty"><div class="empty-icon" aria-hidden="true">◇</div><h3>Your fleet starts here</h3><p>Discover an authorized appliance over SSH, or add your first customer manually.</p>'+link("Add first appliance","add","primary")+'</div>')
    body.append('<div class="update-history" id="appliance-update-activity"><div class="section-head"><h3>Update activity</h3>'+update_link("Refresh status","secondary")+'</div>')
    jobs=maintenance_requests.update_history(db)
    if not jobs:body.append('<p class="muted">No update requests yet.</p>')
    for job in jobs:
        state=job["display_state"]
        tone="good" if state=="succeeded" else "danger" if state in ("failed","rejected") else "warning" if state in ("pending","unknown","expired") else "neutral"
        title={"vendor-update":"Application updates","package-update":"Approved release","check-updates":"Check for updates"}[job["operation"]]
        body.append(f'<article class="request-card"><div class="history"><div><strong>{e(job["client"])}</strong><p><span>{e(title)}</span> · {e(job["target"] or "—")}</p></div>{chip(state.title(),tone)}</div><p class="muted">{e(job["created"])}</p>')
        if job["result"]:body.append('<p>'+e(json.loads(job["result"])["summary"])+'</p>')
        if state=="pending":body.append(post(csrf,"/bulk-update-cancel","Cancel request",{"id":job["appliance"],"request":job["id"]}))
        body.append('</article>')
    return "".join(body)+"</div></section>"

def render(db,csrf,services,remaining,ssh_command,view="overview",params=None):
    params=params or {}
    if view=="rollouts":view="overview";params={**params,"updates":"1"}
    rows=list(db.execute("SELECT * FROM appliances WHERE removed IS NULL ORDER BY client COLLATE NOCASE"))
    reports={r["appliance"]:r for r in db.execute("SELECT * FROM device_health")}
    agents={r["appliance"]:r for r in db.execute("SELECT * FROM fleet_agents WHERE appliance IS NOT NULL")}
    for aid,agent in agents.items():
        if not agent["revoked"]:reports[aid]=agent
    drafts=list(db.execute("SELECT * FROM discovered WHERE state='draft' ORDER BY seen DESC"))
    latest=discovery.latest(db)
    active=sum(remaining(r["sold"],r["support"])[1]>=0 for r in rows)
    stats=[health(reports.get(r["id"])) for r in rows]
    updates=sum(bool(d and d.get("updates")=="review_available") for d,_,_ in stats)
    attention=sum(t=="warning" for _,_,t in stats)
    nav=[("overview","Overview","◈"),("appliances","Appliances","▣"),("discovery","Discovery","◎"),("hardware","Hardware","▦"),("settings","Settings","⚙")]
    nav_icons={'overview': '<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" width="16" height="16" fill="currentColor" aria-hidden="true" class="remixicon "><path d="M19 21H5C4.44772 21 4 20.5523 4 20V11L1 11L11.3273 1.6115C11.7087 1.26475 12.2913 1.26475 12.6727 1.6115L23 11L20 11V20C20 20.5523 19.5523 21 19 21ZM6 19H18V9.15745L12 3.7029L6 9.15745V19Z"></path></svg>', 'appliances': '<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" width="16" height="16" fill="currentColor" aria-hidden="true" class="remixicon "><path d="M5 11H19V5H5V11ZM21 4V20C21 20.5523 20.5523 21 20 21H4C3.44772 21 3 20.5523 3 20V4C3 3.44772 3.44772 3 4 3H20C20.5523 3 21 3.44772 21 4ZM19 13H5V19H19V13ZM7 15H10V17H7V15ZM7 7H10V9H7V7Z"></path></svg>', 'discovery': '<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" width="16" height="16" fill="currentColor" aria-hidden="true" class="remixicon "><path d="M12.5065 3.62326L11.4835 5.39501C8.57378 4.51629 5.96968 4.94531 5.07207 6.50001C3.89477 8.53915 5.86239 12.1524 9.75027 14.3971C13.6382 16.6418 17.7512 16.5392 18.9285 14.5C19.8261 12.9453 18.8956 10.4756 16.6797 8.39501L17.7026 6.62326C20.7847 9.33196 22.1654 12.8934 20.6605 15.5C18.8003 18.7221 13.4717 18.8551 8.75027 16.1292C4.0289 13.4033 1.47976 8.72208 3.34002 5.50001C4.84492 2.89344 8.61964 2.30849 12.5065 3.62326ZM15.8842 1.77277L17.6163 2.77277L12.6163 11.433L10.8842 10.433L15.8842 1.77277ZM6.73233 20H17.0003V22H5.01761C4.94008 22.0014 4.86194 21.9938 4.78481 21.9768C4.77025 21.9735 4.7558 21.97 4.74147 21.9662C4.6589 21.944 4.57784 21.9108 4.50028 21.866C4.47106 21.8492 4.44301 21.831 4.41616 21.8118C4.30161 21.7292 4.20524 21.623 4.1342 21.5003C4.06328 21.3772 4.01939 21.2404 4.00518 21.0997C4.00446 21.0924 4.00381 21.085 4.00325 21.0777C3.98786 20.883 4.02924 20.6819 4.13425 20.5L6.38425 16.6029L8.1163 17.6029L6.73233 20Z"></path></svg>', 'hardware': '<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" width="16" height="16" fill="currentColor" aria-hidden="true" class="remixicon "><path d="M4.50772 2.87597C4.57028 2.37554 4.99568 2 5.5 2H18.5C19.0043 2 19.4297 2.37554 19.4923 2.87597L20.9923 14.876C20.9974 14.9171 21 14.9585 21 15V21C21 21.5523 20.5523 22 20 22H4C3.44772 22 3 21.5523 3 21V15C3 14.9585 3.00258 14.9171 3.00772 14.876L4.50772 2.87597ZM6.38278 4L5.13278 14H18.8672L17.6172 4H6.38278ZM19 16H5V20H19V16ZM15 17H17V19H15V17ZM13 17H11V19H13V17Z"></path></svg>', 'rollouts': '<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" width="16" height="16" fill="currentColor" aria-hidden="true" class="remixicon "><path d="M12 12.5858L16.2426 16.8284L14.8284 18.2426L13 16.415V22H11V16.413L9.17157 18.2426L7.75736 16.8284L12 12.5858ZM12 2C15.5934 2 18.5544 4.70761 18.9541 8.19395C21.2858 8.83154 23 10.9656 23 13.5C23 16.3688 20.8036 18.7246 18.0006 18.9776L18.0009 16.9644C19.6966 16.7214 21 15.2629 21 13.5C21 11.567 19.433 10 17.5 10C17.2912 10 17.0867 10.0183 16.8887 10.054C16.9616 9.7142 17 9.36158 17 9C17 6.23858 14.7614 4 12 4C9.23858 4 7 6.23858 7 9C7 9.36158 7.03838 9.7142 7.11205 10.0533C6.91331 10.0183 6.70879 10 6.5 10C4.567 10 3 11.567 3 13.5C3 15.2003 4.21241 16.6174 5.81986 16.934L6.00005 16.9646L6.00039 18.9776C3.19696 18.7252 1 16.3692 1 13.5C1 10.9656 2.71424 8.83154 5.04648 8.19411C5.44561 4.70761 8.40661 2 12 2Z"></path></svg>', 'settings': '<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" width="16" height="16" fill="currentColor" aria-hidden="true" class="remixicon "><path d="M2.21232 14.0601C1.91928 12.6755 1.93115 11.2743 2.21316 9.94038C3.32308 10.0711 4.29187 9.7035 4.60865 8.93871C4.92544 8.17392 4.50032 7.22896 3.62307 6.53655C4.3669 5.3939 5.34931 4.39471 6.53554 3.62289C7.228 4.50059 8.17324 4.92601 8.93822 4.60914C9.7032 4.29227 10.0708 3.32308 9.93979 2.21281C11.3243 1.91977 12.7255 1.93164 14.0595 2.21364C13.9288 3.32356 14.2964 4.29235 15.0612 4.60914C15.8259 4.92593 16.7709 4.5008 17.4633 3.62356C18.606 4.36739 19.6052 5.3498 20.377 6.53602C19.4993 7.22849 19.0739 8.17373 19.3907 8.93871C19.7076 9.70369 20.6768 10.0713 21.7871 9.94028C22.0801 11.3248 22.0682 12.726 21.7862 14.06C20.6763 13.9293 19.7075 14.2969 19.3907 15.0616C19.0739 15.8264 19.4991 16.7714 20.3763 17.4638C19.6325 18.6064 18.6501 19.6056 17.4638 20.3775C16.7714 19.4998 15.8261 19.0743 15.0612 19.3912C14.2962 19.7081 13.9286 20.6773 14.0596 21.7875C12.675 22.0806 11.2738 22.0687 9.93989 21.7867C10.0706 20.6768 9.70301 19.708 8.93822 19.3912C8.17343 19.0744 7.22848 19.4995 6.53606 20.3768C5.39341 19.633 4.39422 18.6506 3.62241 17.4643C4.5001 16.7719 4.92552 15.8266 4.60865 15.0616C4.29179 14.2967 3.32259 13.9291 2.21232 14.0601ZM3.99975 12.2104C5.09956 12.5148 6.00718 13.2117 6.45641 14.2963C6.90564 15.3808 6.75667 16.5154 6.19421 17.5083C6.29077 17.61 6.38998 17.7092 6.49173 17.8056C7.4846 17.2432 8.61912 17.0943 9.70359 17.5435C10.7881 17.9927 11.485 18.9002 11.7894 19.9999C11.9295 20.0037 12.0697 20.0038 12.2099 20.0001C12.5143 18.9003 13.2112 17.9927 14.2958 17.5435C15.3803 17.0942 16.5149 17.2432 17.5078 17.8057C17.6096 17.7091 17.7087 17.6099 17.8051 17.5081C17.2427 16.5153 17.0938 15.3807 17.543 14.2963C17.9922 13.2118 18.8997 12.5149 19.9994 12.2105C20.0032 12.0704 20.0033 11.9301 19.9996 11.7899C18.8998 11.4856 17.9922 10.7886 17.543 9.70407C17.0937 8.61953 17.2427 7.48494 17.8052 6.49204C17.7086 6.39031 17.6094 6.2912 17.5076 6.19479C16.5148 6.75717 15.3803 6.9061 14.2958 6.4569C13.2113 6.0077 12.5144 5.10016 12.21 4.00044C12.0699 3.99666 11.9297 3.99659 11.7894 4.00024C11.4851 5.10005 10.7881 6.00767 9.70359 6.4569C8.61904 6.90613 7.48446 6.75715 6.49155 6.1947C6.38982 6.29126 6.29071 6.39047 6.19431 6.49222C6.75668 7.48509 6.90561 8.61961 6.45641 9.70407C6.00721 10.7885 5.09967 11.4855 3.99995 11.7899C3.99617 11.93 3.9961 12.0702 3.99975 12.2104ZM11.9997 15.0002C10.3428 15.0002 8.99969 13.657 8.99969 12.0002C8.99969 10.3433 10.3428 9.00018 11.9997 9.00018C13.6565 9.00018 14.9997 10.3433 14.9997 12.0002C14.9997 13.657 13.6565 15.0002 11.9997 15.0002ZM11.9997 13.0002C12.552 13.0002 12.9997 12.5525 12.9997 12.0002C12.9997 11.4479 12.552 11.0002 11.9997 11.0002C11.4474 11.0002 10.9997 11.4479 10.9997 12.0002C10.9997 12.5525 11.4474 13.0002 11.9997 13.0002Z"></path></svg>'}
    current="appliances" if view in ("device","edit","add") else view
    body=['<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>JobbiSoft Fleet</title><link rel="stylesheet" href="/fleet.css"><script src="/fleet.js" defer></script></head><body><div class="shell"><aside class="sidebar"><a class="brand" href="/"><span class="logo">J</span><span>JobbiSoft<strong>Fleet</strong></span></a><nav aria-label="Main navigation">']
    for key,label,icon in nav:
        if key=='overview':body.append('<div class="nav-group-label">Operations</div>')
        if key=='hardware':body.append('<div class="nav-group-label">Tools</div>')
        body.append(f'<a href="{e(url(key))}" {"aria-current=page" if key==current else ""}><span class="nav-icon" aria-hidden="true">{nav_icons[key]}</span>{label}</a>')
    body.append('</nav><div class="sidebar-foot"><span class="dot"></span> Private technician workspace</div></aside><main><header class="top"><div class="fleet-location"><strong>JobbiSoft Fleet</strong><span aria-hidden="true">/</span><span>'+e(next((label for key,label,_ in nav if key==current),"Appliances"))+'</span></div><div class="top-right"><span class="private"><span class="dot"></span> Private access</span><button type="button" id="theme-toggle" class="secondary" aria-label="Change appearance">Appearance: Auto</button></div></header>')
    def heading(k,title,desc,actions=""):
        body.append(f'<div class="heading"><div><div class="eyebrow">{e(k)}</div><h1>{e(title)}</h1><p>{e(desc)}</p></div><div class="actions">{actions}</div></div>')
    def empty(title,desc,action=""):
        body.append(f'<div class="empty"><div class="empty-icon">◇</div><h3>{e(title)}</h3><p>{e(desc)}</p>{action}</div>')
    def legacy_updates():
        body.append('<details id="advanced-release-requests" class="legacy-updates"'+(' open' if params.get("advanced")=="1" else '')+'><summary>Advanced release requests</summary>')
        body.append(section_start('plan','Plan an exact release','↗','purple')+'<p class="muted">Planning only. No update has been installed by this action.</p><form method="post" action="/queue" class="filters">'+form_token(csrf)+field("release","Approved release tag","","text",True)+'<label class="field"><span>Appliance scope</span><select name="target"><option value="">All eligible appliances</option>')
        for r in rows:
            if r["consent"] and r["host"] and remaining(r["sold"],r["support"])[1]>=0:body.append(f'<option value="{r["id"]}">{e(r["client"])}</option>')
        body.append('</select></label><button class="primary">Plan release</button></form></section><section><h2>Release history</h2>')
        plans=list(db.execute("""SELECT rollout.*,appliances.client,CASE WHEN maintenance_requests.state='pending' AND maintenance_requests.expires<=?
                                      THEN 'expired' ELSE maintenance_requests.state END AS verification_state,
                                 maintenance_requests.available,maintenance_requests.result,
                                 CASE WHEN install.state='pending' AND install.expires<=? THEN 'expired'
                                      ELSE install.state END AS installation_state,
                                 install.result AS installation_result
                                 FROM rollout JOIN appliances ON appliances.id=rollout.appliance
                                 LEFT JOIN maintenance_requests ON maintenance_requests.id=rollout.verification
                                 LEFT JOIN maintenance_requests AS install ON install.id=rollout.installation
                                 WHERE appliances.removed IS NULL ORDER BY rollout.id DESC""",
                              (dt.datetime.now(dt.timezone.utc).isoformat(),)*2))
        if not plans:empty("No release plans","Choose an approved release to create a plan.")
        if any(r['status']=='planned' and re.fullmatch('[0-9a-f]{40}',r['release']) and
               r['verification_state'] not in ('pending','claimed','succeeded') for r in plans):
            body.append('<form id="verify-selected" method="post" action="/verify-rollout" class="filters">'+form_token(csrf)+
                        '<label class="field"><span>Verify after (UTC, optional)</span><input type="datetime-local" name="scheduled"></label>'+
                        '<button class="primary">Request verification for selected plans</button></form>')

        if any(r['status']=='planned' and maintenance_requests.PACKAGE_TAG.fullmatch(r['release'])
               and r['installation_state'] not in ('pending','claimed','succeeded') for r in plans):
            body.append('<form id="install-selected" method="post" action="/install-rollout" class="filters">'+form_token(csrf)+
                        '<label class="field"><span>Install after (UTC, optional)</span><input type="datetime-local" name="scheduled"></label>'+
                        '<button class="primary">Request installation for selected plans</button></form>')
        for r in plans:
            body.append(f'<div class="history"><div><strong>{e(r["client"])}</strong><p>{e(r["release"])} · {e(r["created"])}</p></div>{chip(r["status"])}</div>')
            installed=r['installation_state']
            if installed:
                result=json.loads(r['installation_result'])['summary'] if r['installation_result'] else ''
                body.append('<p>Installation: '+e(installed)+((' · '+e(result)) if result else '')+'</p>')
            if r['status']=='planned' and maintenance_requests.PACKAGE_TAG.fullmatch(r['release']) and installed not in ('pending','claimed','succeeded'):
                body.append(f'<label><input type="checkbox" name="id" value="{r["id"]}" form="install-selected"> Select installation for {e(r["client"])}</label>')
            state=r['verification_state']
            if state:
                result=json.loads(r['result'])['summary'] if r['result'] else ''
                body.append('<p>Verification: '+e(state)+((' · '+e(r['available'])) if r['available'] else '')+
                            ((' · '+e(result)) if result else '')+'</p>')
            if r['status']=='planned' and state not in ('claimed','succeeded') and installed not in ('claimed','succeeded'):
                if re.fullmatch('[0-9a-f]{40}',r['release']) and state!='pending':
                    body.append(f'<label><input type="checkbox" name="id" value="{r["id"]}" form="verify-selected"> Select verification for {e(r["client"])}</label>')
                body.append(post(csrf,"/cancel-rollout","Cancel",{"id":r["id"]}))
        body.append('</section>')
        body.append("</details>")
    if view=="overview":
        heading("FLEET / OVERVIEW","Your fleet at a glance","Manage appliances, customer coverage and software releases.",update_link()+link("Discover appliances","discovery")+link("+ Add appliance","add","primary"))
        body.append('<div class="metrics">'+metric("Registered appliances",len(rows),f"{len(drafts)} discovery drafts","▣","blue")+metric("Active support plans",active,"Based on sale date","✓","good")+metric("Updates reported",updates,"From received health reports","↗","purple")+metric("Needs attention",attention,"Warnings or stale reports","!","warning" if attention else "good")+'</div>')
        body.append('<div class="overview-insights">'+fleet_health_overview(stats)+'<section class="overview-workflows"><div><h2>Discovery activity</h2><p class="muted">'+e((latest["state"]+" · "+latest["created"]) if latest else "No discovery scan yet")+'</p>'+link("Open discovery","discovery")+'</div><div><h2>Software updates</h2><p class="muted">Request the latest compatible updates for your appliances.</p><a class="button secondary" href="#appliance-update-activity">Update activity</a></div></section></div>')
        body.append(update_panel(db,csrf,params,rows,reports,remaining))
        legacy_updates()
    elif view=="appliances":
        heading("FLEET / INVENTORY","Appliances","Search your customer inventory and manage individual servers.",link("+ Add appliance","add","primary"))
        q=params.get("q","")[:150].strip();status=params.get("status","all")
        body.append(f'<form class="filters" method="get" action="/"><input type="hidden" name="view" value="appliances"><label class="field"><span>Search inventory</span><input name="q" value="{e(q)}" placeholder="Client, location, hostname or asset ID"></label><label class="field"><span>Health status</span><select name="status">')
        for v,l in [("all","All appliances"),("good","Recent report"),("warning","Needs attention"),("neutral","Not reporting")]:body.append(f'<option value="{v}" {"selected" if status==v else ""}>{l}</option>')
        body.append('</select></label><button class="secondary">Filter</button></form>')
        manual=list(db.execute("SELECT * FROM registration_drafts ORDER BY updated DESC"))
        if manual:
            body.append('<section><h2>Registration drafts</h2><p class="muted">Incomplete records are not counted as sold appliances or eligible for updates.</p>')
            for d in manual:
                p=json.loads(d["payload"]);body.append(f'<div class="history"><div><strong>{e(p.get("client") or p.get("host") or "Untitled draft")}</strong><p>{e(d["updated"])}</p></div>{link("Resume","add",form_draft=d["id"])}{post(csrf,"/discard-draft","Discard",{"id":d["id"]})}</div>')
            body.append("</section>")
        filtered=[r for r in rows if (not q or q.casefold() in " ".join(str(r[k]) for k in ("client","location","host","serial")).casefold()) and (status=="all" or health(reports.get(r["id"]))[2]==status)]
        body.append(f'<p class="muted">{len(filtered)} of {len(rows)} appliances</p>')
        if filtered:body.append('<section class="inventory-panel inventory-full"><div class="section-head"><h2>Customer inventory</h2></div>'+inventory_overview(filtered,reports,remaining)+'</section><div class="cards inventory-cards">'+"".join(card(r,reports.get(r["id"]),remaining) for r in filtered)+'</div>')
        else:empty("No matching appliances","Try another filter or add an appliance.",link("Add appliance","add"))
    elif view in ("add","edit"):
        row=next((r for r in rows if str(r["id"])==params.get("id")),None)
        draft=next((r for r in drafts if r["alias"]==params.get("draft")),None)
        if view=="edit" and not row:raise ValueError("Unknown appliance")
        heading("FLEET / INVENTORY","Edit appliance" if row else "Add appliance","Complete the four sections. Discovery drafts stay separate until you save the customer record.",link("Back to inventory","appliances"))
        manual=db.execute("SELECT * FROM registration_drafts WHERE id=?",(params["form_draft"],)).fetchone() if params.get("form_draft") and view=="add" else None
        if params.get("form_draft") and not manual:raise ValueError("Unknown registration draft")
        body.append(form(db,csrf,services,row,draft,manual))
    elif view=="device":
        r=next((r for r in rows if str(r["id"])==params.get("id")),None)
        if not r:raise ValueError("Unknown appliance")
        data,label,tone=health(reports.get(r["id"]))
        heading("FLEET / APPLIANCE",r["client"],r["location"]+" · "+(r["host"] or "No SSH host"),link("Edit appliance","edit",id=r["id"])+link("Back","appliances"))
        s,se,_=term(remaining,r,"support");w,we,_=term(remaining,r,"warranty")
        body.append('<div class="metrics">'+metric("Free support",s,se,"✓","good" if remaining(r["sold"],r["support"])[1]>=0 else "warning")+metric("Warranty",w,we,"◇","blue" if remaining(r["sold"],r["warranty"])[1]>=0 else "warning")+metric("Health",label,(data or {}).get("at","No report"),"♥","good" if tone=="good" else "warning" if tone=="warning" else "blue")+metric("Release",(data or {}).get("release",r["release"])[:12] or "Unknown","","↗","purple")+'</div>')
        body.append(device_navigation())
        body.append(section_start('cross-network','Cross-network SSH support','↗','good')+'<p class="muted">Set up once. With the owner’s remote administrator authorization, connect whenever maintenance is needed. Temporary diagnostics remain optional.</p>')
        agent=agents.get(r["id"]);cfg=ssh_support.settings()
        if not cfg:body.append('<p class="notice warning"><strong>Relay not configured.</strong> Configure the SSH relay on Fleet first.</p>')
        elif not agent or agent["revoked"] or not r["consent"]:body.append('<p class="notice warning"><strong>Action required:</strong> enroll the appliance and authorize customer support.</p>'+link("Open discovery","discovery")+link("Edit appliance","edit",id=r["id"]))
        else:
            assignment=db.execute("SELECT * FROM ssh_assignments WHERE agent=?",(agent["id"],)).fetchone()
            current=ssh_support.active(db,agent["id"]);cmd=ssh_support.command(db,agent["id"])
            known=ssh_support.known_hosts(db,agent["id"])
            quick=bool(db.execute("SELECT 1 FROM ssh_quick WHERE agent=?",(agent["id"],)).fetchone())
            import guided_ssh
            job=guided_ssh.row(db,agent['id'])
            phase=job['phase'] if job else 'none'
            instructions={
                'none':'Request setup, then ask the owner to open Owner Tools → SSH support → Guided setup.',
                'requested':'Waiting for owner: Check guided setup, then approve sending public keys.',
                'prepared':'Mac mini relay is preparing the assignment. Refresh after the worker runs. If this remains for more than a minute, check the guided relay worker.',
                'assigned':'Owner: check guided setup again and approve configuration. Keys are checked automatically.',
                'configured':'Relay configuration complete. The appliance must report an active connection before Fleet can display an SSH command.',
                'denied':'Owner declined setup. Nothing was opened. Only request again with the owner’s permission.'}
            if current and current['mode']=='admin':instructions[phase]='Ready for remote administrator maintenance.'
            elif phase=='configured' and current:instructions[phase]='A temporary diagnostic session is reported. Administrator access requires a current administrator report.'
            body.append('<div class="ssh-quick"><h3>Guided SSH setup</h3>'+chip('Administrator online' if current and current['mode']=='admin' else 'Setup complete · awaiting connection' if phase=='configured' and not current else phase.replace('_',' ').title(),'good' if current and current['mode']=='admin' else 'warning' if phase=='configured' and not current else 'good' if phase=='configured' else 'warning')+'<p>'+e(instructions[phase])+'</p>')
            if params.get('_guided_error'):body.append('<p class="notice warning">'+e(params['_guided_error'])+'</p>')
            if job and job['assignment']:
                import base64,hashlib
                d=json.loads(job['assignment'])
                fingerprints=[]
                for keyname in ('relay_host_key','appliance_host_key','technician_key'):
                    raw=base64.b64decode(d[keyname].split()[1])
                    fingerprints.append(keyname+': SHA256:'+base64.b64encode(hashlib.sha256(raw).digest()).decode().rstrip('='))
                body.append('<details><summary>Technical key details (optional)</summary><p>'+e(d['relay'])+' · port '+e(d['forward_port'])+'</p><pre>'+e('\n'.join(fingerprints))+'</pre></details>')
            if job and job['message']:body.append('<p class="notice warning">'+e(job['message'])+'</p>')
            if not current and phase in ('none','denied','prepared'):
                body.append(post(csrf,'/guided-ssh-setup','Retry relay setup' if phase=='prepared' else 'Set up SSH support',{'id':r['id']},cls='primary'))
            body.append(link('Refresh setup status','device',id=r['id']))
            if current and current['mode']=='admin':
                body.append('<p class="notice good"><strong>Remote administrator access authorized.</strong> No new owner approval needed. Reachability is checked on connection.</p>')
                if phase=='configured' and job['local_key']:
                    connect='sudo jobbi-connect '+agent['id']
                    body.append('<p class="muted">On your Mac mini terminal:</p><code id="admin-connect">'+e(connect)+'</code><button type="button" class="primary copy-command" data-copy="admin-connect">Copy administrator SSH command</button>')
            elif phase=='configured' and job['local_key'] and current:
                body.append('<p class="notice good">Temporary diagnostic access reported; reachability not yet verified.</p>')
                body.append(post(csrf,'/guided-ssh-test','Test diagnostic connection',{'id':r['id']},cls='primary'))
            if phase=='configured' and not job['local_key']:
                body.append('<p class="muted">This configuration uses the technician key on the original workstation. Once an administrator connection is reported, Fleet will display the command for that workstation.</p>')
            if job and job['test'] and not (current and current['mode']=='admin'):body.append('<p role="status">'+e(job['test'])+'</p>')
            body.append('</div>')
            if not job and quick:body.append('<p class="chip">Existing relay assignment registered</p>')
            if not job and not current:body.append('<details><summary>Legacy workstation setup</summary><code id="quick-ssh-enroll">python3 quick_ssh.py --appliance USER@APPLIANCE_LAN_IP --relay USER@RELAY_HOST</code><button type="button" class="secondary copy-command" data-copy="quick-ssh-enroll">Copy legacy command</button></details>')
            if known:body.append('<details><summary>Verified public host keys</summary><pre>'+e(known)+'</pre></details>')
            if not current:body.append('<details><summary>Advanced: manual provisioning</summary><form method="post" action="/ssh-import" class="filters">'+form_token(csrf)+f'<input type="hidden" name="id" value="{r["id"]}"><label class="field"><span>Public assignment JSON from dedicated relay</span><textarea name="assignment" required maxlength="4096"></textarea></label><button class="primary">Import provisioned assignment</button></form></details>')
            if current and cmd and quick and not (job and job['local_key']):
                quick_cmd='ssh '+('-t ' if current['mode']=='admin' else '')+'-F ~/.ssh/jobbi-support/'+agent['id']+'/config jobbi-'+agent['id']+(' sudo -n -i' if current['mode']=='admin' else '')
                body.append('<p class="muted">On the workstation used for quick setup:</p><code id="quick-ssh-connect">'+e(quick_cmd)+'</code><button type="button" class="primary copy-command" data-copy="quick-ssh-connect">Copy SSH command</button>')
            if current and cmd and not quick and not (job and job['local_key']):
                if current['mode']=='admin':cmd=cmd.replace('ssh ','ssh -t ',1)+' sudo -n -i'
                body.append('<p class="notice good"><strong>Access authorized.</strong> Latest access heartbeat valid until '+e(current["expires"])+'. Reachability is not yet verified.</p><code id="reverse-ssh-command">'+e(cmd)+'</code><button type="button" class="secondary copy-command" data-copy="reverse-ssh-command">Copy relay SSH command</button>')
            elif not current:body.append('<div class="notice warning ssh-recovery"><strong>No active relay connection reported</strong><ol><li>Open the appliance’s Owner Tools → Remote access.</li><li>If administrator access is already authorized, reconnect the relay. Do not revoke access or repeat setup.</li><li>Wait for the appliance to report a connection, then refresh Fleet.</li></ol><p>If the worker remains offline, check its systemd journal on the appliance. Older host revisions may need a signed management update before reporting administrator access.</p></div><details><summary>Advanced: manual listener assignment</summary><form method="post" action="/ssh-assignment" class="filters">'+form_token(csrf)+f'<input type="hidden" name="id" value="{r["id"]}"><label class="field"><span>Provisioned relay listener port</span><input type="number" name="port" min="20000" max="59999" required value="{e(assignment["forward_port"] if assignment else "")}"></label><label class="field"><span>Dedicated support account</span><input name="user" required value="{e(assignment["support_user"] if assignment else "support")}"></label><button class="secondary">Save relay assignment</button></form></details>')
        if agent:
            events=db.execute('SELECT event,at FROM ssh_events WHERE agent=? ORDER BY id DESC LIMIT 12',(agent['id'],)).fetchall()
            body.append('<details><summary>Recent SSH access activity</summary>')
            if not events:body.append('<p class="muted">No activity recorded yet.</p>')
            for event in events:body.append('<p><strong>'+e(event['event'].replace('_',' ').capitalize())+'</strong> · '+e(event['at'])+'</p>')
            body.append('<p class="muted">Connection requests and exit status from the Mac mini helper, and appliance access reports. Not a transcript of commands or proof of all direct SSH logins.</p></details>')
        if cfg and agent and not agent['revoked'] and r['consent'] and ssh_support.active(db,agent['id']) and ssh_support.known_hosts(db,agent['id']) and ssh_support.transport()=='cloudflare':
            access=ssh_support.active(db,agent['id'])
            if access['mode']=='admin' and job and job['local_key']:
                deploy='sudo jobbi-deploy '+agent['id']+' --help'
                body.append('<details><summary>Signed management updates</summary><p>From the Mac mini, deliver a signed package using the existing appliance key. No assignment JSON or workstation required. Stage first, then use guarded activation during a maintenance window.</p><code id="host-update-help">'+e(deploy)+'</code><button type="button" class="secondary copy-command" data-copy="host-update-help">Copy deployment help command</button><p>After connecting, use <code>sudo jobbi-maintain status</code> for application updates and recovery.</p></details>')
            else:
                body.append('<details><summary>Advanced: signed host updates</summary><p>Use the workstation that owns the technician key for this assignment.</p><code id="host-update-dialog">python3 host_update_gui.py</code><button type="button" class="secondary copy-command" data-copy="host-update-dialog">Copy dialog launch command</button></details>')
        body.append('</section>')
        body.append(section_start('remote-support','Direct LAN SSH (optional)','⌘','blue')+'<p class="muted">This separate connection is for an explicitly configured LAN or direct SSH host. Cross-network relay access does not require it.</p>')
        direct=bool(r["consent"] and r["host"])
        if direct:
            body.append('<details><summary>Direct SSH command</summary><code id="ssh-command">'+e(ssh_command(r))+'</code><div class="actions"><button type="button" class="secondary copy-command" data-copy="ssh-command">Copy SSH command</button>')
            if r["host"].startswith("jobbi-client-"):body.append(post(csrf,"/scan","Run SSH discovery check",{"target":r["host"]}))
            body.append('</div></details>')
        else:body.append('<p class="muted"><strong>Not configured.</strong> Use Cross-network SSH support above.</p>')
        if r["id"] in agents:
            agent=agents[r["id"]]
            body.append(chip("Management agent revoked" if agent["revoked"] else "Outbound management agent enrolled","warning" if agent["revoked"] else "good"))
            if not agent["revoked"]:
                body.append('<details><summary>Manage enrollment</summary><p class="muted">Revoking the agent withdraws its enrollment; it is not a way to reconnect SSH.</p>'+post(csrf,"/agent-revoke","Revoke agent",{"agent":agent["id"]},cls="danger")+'</details>')
        body.append('</section>')
        body.append(section_start('maintenance','Remote maintenance requests','⚙','purple')+'<p class="muted">Owner Tools runs permitted routine requests under a current customer grant. Other requests require individual approval. Customers can revoke the grant at any time. Requests expire 30 minutes after becoming available.</p>')
        if agent and not agent["revoked"] and r["consent"]:
            body.append('<div class="actions">'+update_link("Update appliance",id=r["id"])+'</div>')
            body.append('<form method="post" action="/maintenance-request" class="filters maintenance-form">'+form_token(csrf)+f'<input type="hidden" name="id" value="{r["id"]}"><label class="field"><span>Operation</span><select name="operation">'+''.join('<option value="'+e(op)+'">'+e(op.replace('-',' ').title())+'</option>' for op in sorted(maintenance_requests.OPERATIONS))+'</select></label><label class="field"><span>Target application or service</span><select name="target"><option value="">Not applicable</option><optgroup label="Services">'+''.join('<option>'+e(x)+'</option>' for x in sorted(maintenance_requests.SERVICES))+'</optgroup><optgroup label="Application groups">'+''.join('<option>'+e(x)+'</option>' for x in sorted(maintenance_requests.GROUPS))+'</optgroup></select></label><label class="field"><span>Exact revision or package tag</span><input name="revision" maxlength="40"></label><label class="field"><span>Schedule for later (UTC, optional)</span><input type="datetime-local" name="scheduled"></label><button class="primary">Request maintenance</button></form>')
            history=maintenance_requests.history(db,agent["id"])
            latest_host=next((job["id"] for job in history if job["operation"].startswith("host-")),None)
            outstanding=any(job["state"] in ("pending","claimed") for job in history)
            body.append('<div class="maintenance-history"><h3>Request history</h3>')
            if not history:body.append('<p class="muted">No maintenance requests yet.</p>')
            for job in history:
                state=job["state"]
                state_tone="good" if state=="succeeded" else "danger" if state in ("failed","rejected") else "warning" if state in ("pending","unknown","expired") else "blue"
                body.append('<article class="request-card"><div class="history"><strong>'+e(job["operation"].replace("-"," ").title())+'</strong>'+chip(state.title(),state_tone)+'</div><p>'+e(job["target"] or "No specific target")+'</p><p class="muted">Available '+e(job["available"] or job["created"])+'</p>'+('<p>'+e(json.loads(job["result"])["summary"])+'</p>' if job["result"] else ''))
                if job["id"]==latest_host and not outstanding:
                    body.append(host_followup(job,r["id"],csrf))
                if job["state"]=="pending":body.append('<form method="post" action="/maintenance-cancel">'+form_token(csrf)+f'<input type="hidden" name="id" value="{r["id"]}"><input type="hidden" name="request" value="{e(job["id"])}"><button class="secondary">Cancel request</button></form>')
                body.append("</article>")
            body.append("</div>")
        else:body.append('<p class="notice warning">Customer support authorization and enrollment required.</p>')
        body.append('</section>'+section_start('health','Health & reporting','♥','good')+chip(label,tone)+'<p>'+e(device_health.summary(reports.get(r["id"])))+'</p><p class="muted">Last manually verified backup: '+e(r["last_backup"] or "Unknown")+'</p><form class="reporting" method="post" action="/reporting">'+form_token(csrf)+f'<input type="hidden" name="id" value="{r["id"]}"><label class="consent"><input type="checkbox" name="health_consent" value="yes"><span>Customer explicitly authorizes health reporting</span></label><div class="actions"><button name="action" value="issue" class="primary">Issue / rotate token</button><button name="action" value="revoke" class="danger">Revoke reporting</button></div></form></section>'+section_start('customer','Customer details','▤','blue')+'<p>'+e(r["contact"] or "No contact recorded")+'</p><div class="chips">'+"".join(service_chip(s) for s in r["services"].split(", ") if s)+'</div><p class="notes-text">'+e(r["notes"] or "No notes yet.")+'</p></section>')
        body.append(section_start('remove','Remove appliance','−','danger','danger-zone')+'<p class="muted">Remove from active Fleet, revoke reporting and agent credentials, release Fleet SSH reservations, and cancel pending maintenance and updates. Historical records remain private. This does not remove files or services on the appliance or revoke keys on a separate SSH relay; revoke relay access separately if configured.</p><form method="post" action="/remove-appliance">'+form_token(csrf)+f'<input type="hidden" name="id" value="{r["id"]}"><label class="field"><span>Type REMOVE to confirm</span><input name="confirm" required pattern="REMOVE" autocomplete="off"></label><button class="danger">Remove appliance</button></form></section>')
    elif view=="hardware":
        heading("FLEET / PROCUREMENT","Hardware sourcing","Search previous Jobbi hardware reports and request fresh supplier listings.")
        body.append('<nav class="device-jump" aria-label="Hardware workflow"><a href="#match-quote"><span class="nav-icon" aria-hidden="true">1</span> Match quote</a><a href="#find-hardware"><span class="nav-icon" aria-hidden="true">2</span> Find hardware</a><a href="#saved-listings"><span class="nav-icon" aria-hidden="true">3</span> Saved listings</a><a href="#final-quote"><span class="nav-icon" aria-hidden="true">4</span> Final quote</a></nav>')
        body.append(hardware.render(db,csrf,params,params.get('_quote_match')))
    elif view=="discovery":
        heading("FLEET / DISCOVERY","Discover appliances","Find customer-approved SSH aliases using the Mac Mini host worker.",post(csrf,"/scan","Scan reachable appliances",cls="primary") if not latest or latest["state"] not in ("queued","running") else link("Refresh status","discovery"))
        body.append(section_start('enroll','Enroll a customer appliance','+','good')+'<p>Generate a single-use invitation for an appliance on any network. The customer explicitly enables the outbound agent. No SSH or shared Tailscale account is required.</p>'+post(csrf,"/invite","Generate enrollment code",cls="primary")+'</section>')
        if latest:body.append('<section><div class="section-head"><h2>Latest scan</h2>'+chip(latest["state"],"good" if latest["state"]=="completed" else "warning" if latest["state"]=="failed" else "neutral")+'</div><p>'+e(latest["detail"] or "Waiting for the host worker.")+'</p><p class="muted">'+e(latest["created"])+'</p></section>')
        body.append('<section><h2>Discovered drafts</h2><p class="muted">Only devices with a JobbiSoft release signature appear here. No customer information or authorization is assumed.</p>')
        if not drafts:empty("No unassigned appliances","Set up the host discovery worker and approved SSH aliases, then run a scan.",link("Discovery setup","settings"))
        else:
            body.append('<div class="cards">')
            for d in drafts:body.append(f'<article class="appliance"><div class="card-head"><div class="device-icon" aria-hidden="true">▣</div><div class="grow"><h3>{e(d["hostname"])}</h3><p>{e(d["alias"])}</p></div>{chip("Draft")}</div><p>Release: {e(d["release"][:12])}</p><div class="chips">{"".join(service_chip(x) for x in d["services"].split(", ") if x)}</div><p class="muted">Last discovered {e(d["seen"])}</p><div class="actions">{link("Complete customer record","add","primary",draft=d["alias"])}{post(csrf,"/agent-revoke","Revoke agent",{"agent":d["alias"][6:]}) if d["alias"].startswith("agent-") else post(csrf,"/dismiss","Dismiss",{"alias":d["alias"]})}</div></article>')
            body.append('</div>')
        body.append('</section>')
    elif view=="settings":
        heading("FLEET / CONFIGURATION","Settings","Set default customer coverage and configure private discovery.")
        d=discovery.settings(db)
        body.append('<section><h2>Coverage defaults</h2><p class="muted">Applied to new customer records only.</p><form method="post" action="/settings" class="filters">'+form_token(csrf)+field("support","Free support months",d["support"],"number",True)+field("warranty","Warranty months",d["warranty"],"number",True)+'<button class="primary">Save defaults</button></form></section><section><h2>SSH discovery worker</h2><p>Runs on your Mac Mini outside Docker, using its existing trusted SSH keys. Only explicit <code>jobbi-client-*</code> aliases in the approved inventory are scanned. No subnet scanning or automatic trust of unknown host keys.</p><p class="muted">Install using the repository instructions. Discovery never grants customer support authorization.</p></section><section><h2>Private access & reporting</h2><p>Keep the administrator site on your restricted Tailscale route. Issue reporting tokens on individual appliance pages. Customer devices must not have access to this administration site.</p></section>')
    else:raise ValueError("Unknown page")
    body.append('<footer>JobbiSoft Fleet · Private infrastructure management</footer></main></div></body></html>')
    return "".join(body)



