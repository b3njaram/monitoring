"""Authenticated downloadable documents from recorded terms, not fiscal invoices."""
import io
from xml.sax.saxutils import escape
import ops_data as ops

KINDS={"quote":("Quotation","Cotización"),"receipt":("Payment receipt","Recibo de pago"),"warranty":("Warranty summary","Resumen de garantía"),"acceptance":("Delivery acceptance","Aceptación de entrega")}
def render(db,p,remaining):
    from reportlab.lib import colors
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer
    kind=p.get("kind");lang=p.get("lang","en")
    if kind not in KINDS or lang not in ("en","es"):raise ValueError("Unknown document")
    oid=p.get("order","");o=ops.order(db,oid);c=ops.customer(db,o["customer_id"])
    def tr(en,es):return es if lang=="es" else en
    title=tr(*KINDS[kind]);buf=io.BytesIO();styles=getSampleStyleSheet()
    styles["Title"].textColor=colors.HexColor("#4338ca")
    flow=[Paragraph("JobbiSoft",styles["Title"]),Paragraph(title,styles["Heading1"]),Spacer(1,10)]
    def line(label,value):
        flow.append(Paragraph("<b>"+escape(str(label))+":</b> "+escape(str(value or "—")).replace("\n","<br/>"),styles["BodyText"]))
        flow.append(Spacer(1,6))
    def money(n):return f"{ops.MARKETS[o['market']]} {n/100:,.2f}"
    line(tr("Customer","Cliente"),c["name"]);line(tr("Location","Ubicación"),c["location"]);line(tr("Contact","Contacto"),c["contact"])
    line(tr("Order opened","Pedido abierto"),o["opened"])
    a=db.execute("SELECT * FROM appliances WHERE id=?",(o["appliance_id"],)).fetchone() if o["appliance_id"] else None
    if a:line(tr("Appliance","Equipo"),a["serial"])
    if kind=="receipt":
        r=db.execute("SELECT * FROM ops_payments WHERE id=? AND order_id=?",(p.get("payment",""),oid)).fetchone()
        if not r:raise ValueError("Unknown payment")
        line(tr("Payment date","Fecha de pago"),r["recorded"])
        line(tr("Payment type","Tipo de pago"),{"deposit":tr("Deposit","Anticipo"),"balance":tr("Balance payment","Pago de saldo"),"refund":tr("Refund","Reembolso")}[r["kind"]])
        line(tr("Amount","Importe"),money(r["amount"]))
    elif kind=="quote":
        line(tr("Agreed total","Total acordado"),money(o["total"]))
        line(tr("Net received to date","Neto recibido a la fecha"),money(ops.paid(db,oid)))
        line(tr("Outstanding","Saldo pendiente"),money(o["total"]-ops.paid(db,oid)))
        line(tr("Free support months","Meses de soporte gratuito"),a["support"] if a else o["months"])
    elif kind=="warranty":
        date=a["sold"] if a else o["delivered"]
        line(tr("Coverage starts","Inicio de cobertura"),date or tr("Not yet recorded","Sin registrar"))
        if date:
            end,_=remaining(date,a["support"] if a else o["months"])
            line(tr("Support ends","Fin de soporte"),end)
            if a:
                end,_=remaining(date,a["warranty"]);line(tr("Appliance warranty ends","Fin de garantía del equipo"),end)
        for w in db.execute("SELECT * FROM ops_warranties WHERE order_id=? ORDER BY component",(oid,)):
            line(w["component"],w["provider"]+" · "+w["expires"])
    else:
        line(tr("Recorded delivery date","Fecha de entrega registrada"),o["delivered"] or tr("Not yet delivered","Aún no entregado"))
        if a:line(tr("Installed services","Servicios instalados"),a["services"])
        flow.append(Spacer(1,22))
        line(tr("Customer signature","Firma del cliente"),"________________________________")
        line(tr("Date","Fecha"),"________________________________")
    if o["note"]:line(tr("Notes","Notas"),o["note"])
    flow.extend([Spacer(1,14),Paragraph(tr("Review the recorded agreement. This document is not a tax invoice.","Revisa el acuerdo registrado. Este documento no es una factura fiscal."),styles["BodyText"])])
    SimpleDocTemplate(buf,title=title,author="JobbiSoft").build(flow)
    return buf.getvalue(),"JobbiSoft-"+kind+"-"+lang+".pdf"
