"""A small, reproducible, synthetic workbook for the local practice session."""
from datetime import date, timedelta
from io import BytesIO

from .clean_export import _xlsx


def workbook():
    prices, sales = [], []
    for n in range(14):
        day = (date(2026, 1, 5) + timedelta(days=n)).isoformat()
        for name, qty, price, refund in (("A",10,20,0),("B",10,20,0)) if n<7 else (("A",5,15,0),("B",12,20,210)):
            prices.append([day,name,qty,price,0,5])
            sales.append([f"{name}-{n}",day,name,qty,qty*price,refund,qty*5,"AUD"])
    def sheet(name, columns, values):
        return name, columns.split(), [(n,list(map(str,row)),set()) for n,row in enumerate(values,2)]

    output = BytesIO()
    _xlsx(output, [
        sheet("Pricing", "Date Product Quantity ListPrice Discount MaterialCost", prices),
        sheet("Daily", "RecordID Date Product Quantity SalesAmount RefundAmount NetVariableCost Currency", sales),
        sheet("Inventory", "LotID Product ReceivedDate AsOf OnHand UnitCost Shipped14d Currency", [
            ["L1","C","2025-10-15","2026-01-18",40,8,0,"AUD"],
            ["L2","D","2026-01-15","2026-01-18",30,7,0,"AUD"]]),
        sheet("Purchases", "CustomerID PurchaseDate ValidPurchase", [
            ["C01","2025-12-09","yes"],["C01","2026-01-17","no"],["C02","2026-01-10","yes"]]),
        sheet("Invoices", "InvoiceID DueDate InvoiceAmount PaidAmount CreditAmount Disputed Currency", [
            ["I1","2025-12-28",500,200,50,"no","AUD"],["I2","2026-01-01",120,0,0,"yes","AUD"]])
    ], numeric_by_sheet=[{2,3,4,5},{3,4,5,6},{4,5,6},set(),{2,3,4}])
    return output.getvalue()
