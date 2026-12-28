"""Optional actual sale terms for Business reconciliation (minor currency units)."""
from decimal import Decimal, InvalidOperation

def schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS fleet_sales(
        appliance INTEGER PRIMARY KEY REFERENCES appliances(id),
        market TEXT NOT NULL CHECK(market IN ('US','MX')),
        total INTEGER NOT NULL CHECK(total>0))""")

def parse(form):
    if 'sale_market' not in form and 'sale_price' not in form:
        return None
    market=form.get('sale_market',[''])[0].strip()
    price=form.get('sale_price',[''])[0].strip()
    if not market and not price:
        return ()
    if market not in ('US','MX') or len(price)>32:
        raise ValueError('Choose a currency and enter the agreed sale price')
    try:
        amount=Decimal(price)
        if not amount.is_finite() or amount<=0 or amount>999999999 or amount!=amount.quantize(Decimal('.01')):
            raise ValueError
    except (InvalidOperation, ValueError, OverflowError):
        raise ValueError('Enter a positive sale price with up to two decimal places')
    return market,int(amount*100)

def save(db, appliance, form):
    value=parse(form)
    if value is None:
        return
    if not value:
        db.execute('DELETE FROM fleet_sales WHERE appliance=?',(appliance,))
    else:
        db.execute('INSERT INTO fleet_sales VALUES(?,?,?) ON CONFLICT(appliance) DO UPDATE SET market=excluded.market,total=excluded.total',(appliance,*value))
