"""Operations pages in the existing responsive Fleet workspace."""
import html
from urllib.parse import urlencode
import ops_data as ops

def e(v):return html.escape(str(v if v is not None else ""),quote=True)
def money(n,market):return f"{ops.MARKETS[market]} {n/100:,.2f}"
def price(n):return f"{n/100:.2f}"
def url(view,**kw):return "/?"+urlencode({"view":view,**kw})
def link(title,view,**kw):return f'<a class="button secondary" href="{e(url(view,**kw))}">{e(title)}</a>'
def token(csrf):return f'<input type="hidden" name="csrf" value="{e(csrf)}">'
def hidden(k,v):return f'<input type="hidden" name="{e(k)}" value="{e(v)}">'
def input_(k,label,v="",kind="text",required=False,extra=""):
    return f'<label class="field"><span>{e(label)}</span><input name="{e(k)}" value="{e(v)}" type="{kind}" {"required" if required else ""} {extra}></label>'
def select(k,label,values,current="",required=False,extra=""):
    opts="".join(f'<option value="{e(v)}" {"selected" if str(v)==str(current) else ""}>{e(l)}</option>' for v,l in values)
    return f'<label class="field"><span>{e(label)}</span><select name="{e(k)}" {"required" if required else ""} {extra}>{opts}</select></label>'
def form(csrf,action,fields,label="Save"):
    return f'<form class="ops-form" method="post" action="/ops/{action}">{token(csrf)}<div class="fields">{fields}</div><div class="actions"><button class="primary">{e(label)}</button></div></form>'
def table(headers,body):
    if not body:return '<p class="muted">No records yet.</p>'
    return '<div class="ops-table-wrap"><table class="ops-table"><thead><tr>'+''.join(f'<th>{e(x)}</th>' for x in headers)+'</tr></thead><tbody>'+''.join('<tr>'+''.join('<td>'+x+'</td>' for x in r)+'</tr>' for r in body)+'</tbody></table></div>'
def section(title,content):return '<section class="ops-section"><div class="section-head"><h2>'+e(title)+'</h2></div>'+content+'</section>'
def customer_options(db,empty="Choose customer"):
    return [("",empty)]+[(r["id"],r["name"]+" · "+r["location"] if r["location"] else r["name"]) for r in db.execute("SELECT * FROM ops_customers ORDER BY name COLLATE NOCASE,id")]
def customer_selector(db,current=""):
    # Values are escaped form data; browser populates name/contact, server revalidates them.
    choices=['<option value="new">New customer</option>'] if not current else []
    if current:choices.append('<option value="new">Create separate customer</option>')
    for r in db.execute("SELECT * FROM ops_customers ORDER BY name COLLATE NOCASE,id"):
        choices.append(f'<option value="{r["id"]}" data-name="{e(r["name"])}" data-contact="{e(r["contact"])}" {"selected" if str(r["id"])==str(current) else ""}>{e(r["name"])} · {e(r["location"])}</option>')
    return '<label class="field wide"><span>Customer record</span><select name="customer_id" data-customer-select>'+''.join(choices)+'</select></label>'
def stage(v):return v.replace("_"," ").title()
def finance_summary(db):
    agg=ops.totals(db)
    pending=db.execute("SELECT COUNT(*) FROM ops_orders WHERE stage NOT IN ('cancelled','delivered')").fetchone()[0]
    return '<section class="ops-section"><div class="section-head"><h2>Sales and payments</h2><div class="actions">'+link("Orders","orders")+link("Profitability","profitability")+'</div></div><p class="muted">Open orders: '+str(pending)+'</p><div class="ops-kpis">'+''.join('<article><small>'+ops.MARKETS[k]+'</small><strong>'+money(v["net"],k)+'</strong><span>Net received</span><small>'+money(v["due"],k)+' · Outstanding</small></article>' for k,v in agg.items())+'</div></section>'
def customers(db,csrf,p,remaining):
    q=p.get("q","")[:150].casefold();cid=p.get("id","");out=[]
    if cid:
        c=ops.customer(db,cid)
        out.append(section(c["name"],form(csrf,"customer",hidden("customer_id",c["id"])+input_("name","Client name",c["name"],required=True)+input_("location","Location",c["location"])+input_("contact","Contact",c["contact"]),"Save customer")))
        data=[]
        for a in db.execute("SELECT a.* FROM appliances a JOIN ops_appliance_customers l ON l.appliance_id=a.id WHERE l.customer_id=? ORDER BY a.removed IS NOT NULL,a.id",(c["id"],)):
            s,days=remaining(a["sold"],a["support"]);w,_=remaining(a["sold"],a["warranty"])
            data.append([e(a["serial"]),e(a["location"]),e(s),e(w),e("Removed") if a["removed"] else link("Open appliance","device",id=a["id"])])
        out.append(section("Appliances",table(["Asset","Location","Support ends","Warranty ends","Actions"],data)))
        out.append(section("Orders",table(["Opened","Agreed total","Status","Actions"],[[e(o["opened"]),money(o["total"],o["market"]),e(stage(o["stage"])),link("Open order","orders",id=o["id"])] for o in ops.orders(db) if o["customer_id"]==c["id"]])))
        return ''.join(out)
    data=[]
    for c in db.execute("SELECT * FROM ops_customers ORDER BY name COLLATE NOCASE,id"):
        if q and q not in " ".join(str(c[k]) for k in ("name","location","contact")).casefold():continue
        n=db.execute("SELECT COUNT(*) FROM ops_appliance_customers l JOIN appliances a ON a.id=l.appliance_id WHERE l.customer_id=? AND a.removed IS NULL",(c["id"],)).fetchone()[0]
        m=db.execute("SELECT COUNT(*) FROM ops_orders WHERE customer_id=?",(c["id"],)).fetchone()[0]
        data.append([f'<strong>{e(c["name"])}</strong>',e(c["location"]),e(c["contact"]),str(n),str(m),link("Open","customers",id=c["id"])])
    search='<form class="filters" method="get" action="/">'+hidden("view","customers")+input_("q","Search customers",p.get("q",""),"search")+'<button class="secondary">Filter</button></form>'
    out.append(search+section("Customers",table(["Customer","Location","Contact","Appliances","Orders","Actions"],data)))
    out.append('<details class="ops-details"><summary>Add customer</summary>'+form(csrf,"customer",input_("name","Client name",required=True)+input_("location","Location")+input_("contact","Contact"),"Save customer")+'</details>')
    return ''.join(out)
def appliance_choices(db,selected=""):
    return [("","No appliance selected")]+[(r["id"],r["client"]+" · "+r["serial"]) for r in db.execute("""SELECT a.* FROM appliances a LEFT JOIN ops_orders o ON o.appliance_id=a.id WHERE a.removed IS NULL AND o.id IS NULL ORDER BY a.client,a.id""")]
def order_form(db,csrf,o=None):
    o=o or {};customer_id=o.get("customer_id","")
    fields=hidden("order_id",o.get("id",""))+select("customer_id","Customer",customer_options(db),customer_id,True)
    if not o.get("appliance_id"):fields+=select("appliance_id","Link appliance (optional)",appliance_choices(db))
    if not o:
        fields+=select("market","Sale currency",[(k,v) for k,v in ops.MARKETS.items()],"US",True)+input_("total","Agreed sale price",kind="number",required=True,extra='min="0.01" max="999999999" step="0.01"')
    fields+=select("stage","Order status",[(v,stage(v)) for v in ops.STAGES],o.get("stage","quoted"),True)+input_("delivered","Delivery date",o.get("delivered",""),"date")+input_("months","Free support months",o.get("months",6),"number",True,'min="0" max="120"')+select("condition","Hardware condition",[(v,stage(v)) for v in ("customer","new","refurbished")],o.get("condition","customer"),True)+f'<label class="field wide"><span>Notes</span><textarea name="note" maxlength="2000">{e(o.get("note",""))}</textarea></label>'
    return form(csrf,"order",fields,"Save order")
def orders(db,csrf,p,remaining):
    all_orders=ops.orders(db);oid=p.get("id","");out=[]
    if oid:
        o=next((v for v in all_orders if v["id"]==oid),None)
        if not o:raise ValueError("Unknown order")
        top='<div class="ops-kpis">'+''.join('<article><small>'+e(label)+'</small><strong>'+money(n,o["market"])+'</strong></article>' for label,n in (("Agreed total",o["total"]),("Net received",o["paid"]),("Outstanding",o["total"]-o["paid"])))+'</div>'
        if o["appliance_id"] is not None:
            top+=link("Open appliance","device",id=o["appliance_id"]) if not o["removed"] else '<p class="muted">Appliance removed; ledger retained.</p>'
            if o["fleet_total"]!=o["total"] or o["fleet_market"]!=o["market"]:top+='<p class="notice warning">Appliance sale terms differ from the recorded order. Review the agreement; the original ledger has not been changed.</p>'
            if o["sold"]:
                se,_=remaining(o["sold"],o["support"]);we,_=remaining(o["sold"],o["warranty"])
                top+='<p class="muted">Support ends: '+e(se)+' · Warranty ends: '+e(we)+'</p>'
        elif o["delivered"]:
            se,_=remaining(o["delivered"],o["months"])
            top+='<p class="muted">Support ends: '+e(se)+'</p>'
        out.append(section(o["label"],top+link("Customer","customers",id=o["customer_id"])+link("Documents","documents",order=o["id"])))
        out.append(section("Order details",order_form(db,csrf,o)))
        pay=[[e(r["recorded"]),e(stage(r["kind"])),money(r["amount"],o["market"])] for r in db.execute("SELECT * FROM ops_payments WHERE order_id=? ORDER BY recorded,rowid",(oid,))]
        fields=hidden("order_id",oid)+select("kind","Payment type",[(v,stage(v)) for v in ops.PAYMENTS],"deposit",True)+input_("amount","Amount",kind="number",required=True,extra='min="0.01" max="999999999" step=".01"')+input_("recorded","Date",ops.today(),"date",True)
        out.append(section("Payments",table(["Date","Type","Amount"],pay)+form(csrf,"payment",fields,"Record payment")))
        warranties=[[e(r["component"]),e(r["provider"]),e(r["expires"])] for r in db.execute("SELECT * FROM ops_warranties WHERE order_id=? ORDER BY expires,component",(oid,))]
        out.append(section("Component warranties",table(["Component","Provider","Expires"],warranties)+form(csrf,"warranty",hidden("order_id",oid)+input_("component","Component",required=True)+input_("provider","Provider",required=True)+input_("expires","Expires",kind="date",required=True),"Save warranty")))
        return ''.join(out)
    waiting=db.execute("""SELECT a.id,a.client,a.serial FROM appliances a JOIN fleet_sales s ON s.appliance=a.id LEFT JOIN ops_orders o ON o.appliance_id=a.id WHERE a.removed IS NULL AND o.id IS NULL""").fetchall()
    if waiting:out.append(section("Orders to link",'<p class="muted">A matching unlinked order already exists. Open it, choose its customer and link the appliance to avoid duplicate sales.</p>'+table(["Customer","Asset","Actions"],[[e(r["client"]),e(r["serial"]),link("Open appliance","device",id=r["id"])] for r in waiting])))
    out.append(finance_summary(db))
    q=p.get("q","")[:150].casefold()
    search='<form class="filters" method="get" action="/">'+hidden("view","orders")+input_("q","Search orders",p.get("q",""),"search")+'<button class="secondary">Filter</button></form>'
    data=[[f'<strong>{e(o["label"])}</strong><small>{e(o["opened"])}</small>',e(stage(o["stage"])),money(o["total"],o["market"]),money(o["paid"],o["market"]),money(o["total"]-o["paid"],o["market"]),link("Open","orders",id=o["id"])] for o in all_orders if not q or q in (o["label"]+" "+o["stage"]+" "+str(o["serial"] or "")).casefold()]
    out.append(search+section("Orders",table(["Customer","Status","Agreed","Received","Outstanding","Actions"],data)))
    out.append('<details class="ops-details"'+(' open' if p.get("new")=="1" else '')+'><summary>New order</summary>'+order_form(db,csrf)+'</details>')
    if not customer_options(db)[1:]:out.append('<p class="muted">Create a customer first.</p>'+link("Customers","customers"))
    return ''.join(out)
def profitability(db,csrf,p):
    data=ops.orders(db);oid=p.get("order","")
    out=['<div class="ops-kpis">'+''.join('<article><small>'+ops.MARKETS[k]+'</small><strong>'+money(v["net"]-v["cost"],k)+'</strong><span>Net received less recorded expenses</span><small>'+money(v["cost"],k)+' · Recorded expenses</small></article>' for k,v in ops.totals(db).items())+'</div>']
    out.append(section("Order contribution",table(["Customer","Agreed","Recorded costs","Estimated contribution","Actions"],[[e(o["label"]),money(o["total"],o["market"]),money(o["costs"],o["market"]),money(o["total"]-o["costs"],o["market"]) if o["cost_count"] else e("Not costed"),link("Costs","profitability",order=o["id"])] for o in data if o["stage"]!="cancelled"])))
    if oid:
        o=ops.order(db,oid)
        expenses=[[e(r["recorded"]),e(stage(r["category"])),money(r["amount"],o["market"]),e(r["note"])] for r in db.execute("SELECT * FROM ops_expenses WHERE order_id=? ORDER BY recorded DESC,id DESC",(oid,))]
        out.append(section("Recorded expenses",table(["Date","Category","Amount","Notes"],expenses)))
    fields=select("order_id","Order",[("","Choose order")]+[(o["id"],o["label"]+" · "+money(o["total"],o["market"])) for o in data],oid,True)+select("category","Cost category",[(v,stage(v)) for v in ops.COSTS],"hardware",True)+input_("amount","Cost",kind="number",required=True,extra='min=".01" max="999999999" step=".01"')+input_("recorded","Date",ops.today(),"date",True)+input_("note","Notes")
    out.append(section("Record actual cost",form(csrf,"expense",fields,"Record expense")+'<p class="muted">Contribution is not final profit until every expense, refund and applicable tax is accounted for.</p>'))
    return ''.join(out)
def documents(db,csrf,p):
    orders=ops.orders(db);oid=p.get("order","")
    if not oid:return section("Choose order",table(["Customer","Agreed total","Actions"],[[e(o["label"]),money(o["total"],o["market"]),link("Documents","documents",order=o["id"])] for o in orders]))
    o=ops.order(db,oid)
    def dl(label,kind,lang,payment=None):
        params={"order":oid,"kind":kind,"lang":lang}
        if payment:params["payment"]=payment
        return '<a class="button secondary" href="'+e("/ops/document?"+urlencode(params))+'">'+e(label)+'</a>'
    data=[]
    for label,kind in [("Quotation","quote"),("Warranty summary","warranty"),("Delivery acceptance","acceptance")]:
        data.append([e(label),dl("English",kind,"en"),dl("Español",kind,"es")])
    for r in db.execute("SELECT * FROM ops_payments WHERE order_id=? ORDER BY recorded,rowid",(oid,)):
        data.append([e("Receipt · "+r["recorded"]+" · "+stage(r["kind"])+" · "+money(r["amount"],o["market"])),dl("English","receipt","en",r["id"]),dl("Español","receipt","es",r["id"])])
    return section("Customer documents",table(["Document","English","Español"],data)+link("Open order","orders",id=oid)+'<p class="muted">Review actual terms before issuing documents. These are not tax invoices.</p>')
def render(db,view,csrf,params,remaining):
    return {"customers":lambda:customers(db,csrf,params,remaining),"orders":lambda:orders(db,csrf,params,remaining),"profitability":lambda:profitability(db,csrf,params),"documents":lambda:documents(db,csrf,params)}[view]()
