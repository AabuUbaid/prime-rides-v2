import io
from decimal import Decimal

from django.db.models import Q, Sum
from django.utils import timezone
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from finance.models import BankLoan, CashDeal, CashReceipt
from inventory.models import Car, VehicleDocument
from progression.models import Progression
from quotes.models import Quote


COLUMNS = [
    # (Header, Width, GroupKey)
    ("Pur Date", 13, "purchase"),
    ("Supplier", 18, "purchase"),
    ("Chasis No:", 22, "purchase"),
    ("Vehicle", 24, "purchase"),
    ("Model", 9, "purchase"),
    ("Invoice", 11, "purchase"),
    ("Hayaza", 14, "purchase"),
    ("Pur Amount", 15, "cost"),
    ("Direct Exp", 14, "cost"),
    ("Land Cost", 15, "cost"),
    ("Seller", 18, "deal"),
    ("Customer", 20, "deal"),
    ("Bank", 16, "deal"),
    ("Adv (Credit)", 15, "cashflow"),
    ("Cust Exp", 14, "cashflow"),
    ("Revenue", 15, "cashflow"),
    ("Reg : Date", 13, "sale"),
    ("Selling Price", 15, "sale"),
    ("Bal", 15, "sale"),
    ("Cust No :", 18, "meta"),
    ("Due", 12, "meta"),
]

# Distinct header & subtle zebra/tint colors per logical group
GROUP_STYLES = {
    "purchase": {"header": "1E3A8A", "tint": "EFF6FF"},  # Navy / Light Blue
    "cost": {"header": "B45309", "tint": "FFFBEB"},      # Amber / Light Amber
    "deal": {"header": "4338CA", "tint": "EEF2FF"},      # Indigo / Light Indigo
    "cashflow": {"header": "0F766E", "tint": "F0FDFA"},  # Teal / Light Teal
    "sale": {"header": "15803D", "tint": "F0FDF4"},      # Emerald / Light Green
    "meta": {"header": "475569", "tint": "F8FAFC"},      # Slate / Light Slate
}


def _net_receipts_for_quote(quote):
    if quote is None:
        return Decimal("0.00"), Decimal("0.00")

    receipts = (
        CashReceipt.objects
        .filter(quote=quote)
        .select_related("reversal_of")
    )

    received = Decimal("0.00")
    company_exp = Decimal("0.00")

    for r in receipts:
        if r.reversal_of_id:
            if r.reversal_of.direction == CashReceipt.Direction.CUSTOMER_PAYMENT:
                received -= r.amount
            elif r.reversal_of.direction == CashReceipt.Direction.COMPANY_ON_BEHALF:
                company_exp -= r.amount
            continue

        if r.direction == CashReceipt.Direction.CUSTOMER_PAYMENT:
            received += r.amount
        elif r.direction == CashReceipt.Direction.COMPANY_ON_BEHALF:
            company_exp += r.amount

    return received, company_exp


def generate_master_report_excel(*, date_from, date_to, start_dt, end_dt, branch_id=None):
    wb = Workbook()
    ws = wb.active
    ws.title = "Master Report"

    thin = Side(border_style="thin", color="CBD5E1")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    header_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
    data_font = Font(name="Calibri", size=10, color="0F172A")
    bold_font = Font(name="Calibri", size=10, bold=True, color="0F172A")

    # ---------------------------------------------------------
    # Header Row
    # ---------------------------------------------------------
    ws.row_dimensions[1].height = 28
    for col_idx, (title, width, group) in enumerate(COLUMNS, start=1):
        cell = ws.cell(row=1, column=col_idx, value=title)
        cell.font = header_font
        cell.fill = PatternFill("solid", fgColor=GROUP_STYLES[group]["header"])
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = border
        ws.column_dimensions[get_column_letter(col_idx)].width = width

    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:{get_column_letter(len(COLUMNS))}1"

    # ---------------------------------------------------------
    # Query Completed Progressions in Period
    # ---------------------------------------------------------
    progressions = (
        Progression.objects
        .select_related(
            "quote",
            "quote__car",
            "quote__customer",
            "quote__salesperson",
            "quote__emi_sheet",
            "quote__emi_sheet__car",
            "bank_loan",
            "bank_loan__car",
            "cash_deal",
            "cash_deal__car",
        )
        .filter(
            status=Progression.Status.COMPLETED,
            completed_at__gte=start_dt,
            completed_at__lt=end_dt,
        )
        .order_by("completed_at")
    )

    if branch_id not in (None, ""):
        progressions = progressions.filter(
            Q(source_type="finance", bank_loan__car__branch_id=branch_id)
            | Q(source_type="cash", cash_deal__car__branch_id=branch_id)
        )

    today = timezone.localdate()
    row_num = 2

    for prog in progressions:
        quote = prog.quote
        bank_loan = prog.bank_loan
        cash_deal = prog.cash_deal

        car = (
            (bank_loan.car if bank_loan and bank_loan.car_id else None)
            or (cash_deal.car if cash_deal and cash_deal.car_id else None)
            or (quote.car if quote and quote.car_id else None)
            or (
                quote.emi_sheet.car
                if quote and quote.emi_sheet_id and quote.emi_sheet.car_id
                else None
            )
        )

        # Purchase & Vehicle details
        pur_date = (
            timezone.localtime(car.created_at).date()
            if car and car.created_at
            else None
        )
        supplier = car.supplier if car else ""
        chassis = (
            (car.chassis_number if car else "")
            or (quote.vehicle_chassis_number if quote else "")
        )
        make_model = " ".join(
            part
            for part in [
                car.make if car else (quote.vehicle_make if quote else ""),
                car.model if car else (quote.vehicle_model if quote else ""),
            ]
            if part
        )
        suffix = chassis[-4:] if chassis else (car.stock_id if car else "")
        vehicle_label = f"{make_model} - {suffix}".strip(" -")
        model_year = car.year if car else (quote.vehicle_year if quote else "")

        # Document statuses (Invoice & Hayaza / Possession)
        if car:
            doc_types = set(
                VehicleDocument.objects.filter(
                    car=car, is_archived=False
                ).values_list("document_type", flat=True)
            )
            invoice_status = (
                "Rcd" if VehicleDocument.DocumentType.INVOICE in doc_types else "Pending"
            )
            has_hayaza = (
                VehicleDocument.DocumentType.POSSESSION in doc_types
                or bool(car.possession_certificate)
            )
            hayaza_status = "Prime Rides" if has_hayaza else "Pending"
            pur_amount = float(car.purchase_cost or Decimal("0.00"))
            direct_exp = float(
                car.expenses.aggregate(total=Sum("amount"))["total"] or Decimal("0.00")
            )
        else:
            invoice_status = "-"
            hayaza_status = "-"
            pur_amount = 0.0
            direct_exp = 0.0

        # Seller, Customer, Bank
        seller = ""
        if quote and quote.salesperson:
            seller = (
                f"{quote.salesperson.first_name} {quote.salesperson.last_name}".strip()
                or quote.salesperson.email
            )

        customer_name = (
            quote.customer.customer_name
            if quote and quote.customer
            else (quote.customer_name if quote else "")
        )
        customer_phone = (
            quote.customer.phone_number
            if quote and quote.customer
            else (quote.customer_mobile if quote else "")
        )
        bank_name = (
            bank_loan.bank_name
            if bank_loan
            else ("CASH" if quote and quote.payment_method == Quote.PaymentMethod.CASH else "")
        )

        # Cashflow & Sale
        adv_received, cust_exp = _net_receipts_for_quote(quote)
        reg_date = (
            timezone.localtime(prog.completed_at).date()
            if prog.completed_at
            else None
        )

        if cash_deal and cash_deal.selling_price is not None:
            selling_price = float(cash_deal.selling_price)
        elif bank_loan and bank_loan.selling_price is not None:
            selling_price = float(bank_loan.selling_price)
        else:
            selling_price = float(quote.price or Decimal("0.00")) if quote else 0.0

        revenue = float(adv_received - cust_exp)
        due_days = (
            f"{max(((reg_date or today) - pur_date).days, 0)} days"
            if pur_date
            else "-"
        )

        row_values = [
            pur_date,
            supplier,
            chassis,
            vehicle_label,
            model_year,
            invoice_status,
            hayaza_status,
            pur_amount,
            direct_exp,
            f"=H{row_num}+I{row_num}",      # Land Cost
            seller,
            customer_name,
            bank_name,
            float(adv_received),
            float(-cust_exp) if cust_exp else 0.0,
            revenue,
            reg_date,
            selling_price,
            f"=R{row_num}-J{row_num}",      # Bal (Selling Price - Land Cost)
            customer_phone,
            due_days,
        ]

        ws.row_dimensions[row_num].height = 20
        for col_idx, value in enumerate(row_values, start=1):
            group = COLUMNS[col_idx - 1][2]
            cell = ws.cell(row=row_num, column=col_idx, value=value)
            cell.font = bold_font if col_idx in (10, 18, 19) else data_font
            cell.fill = PatternFill("solid", fgColor=GROUP_STYLES[group]["tint"])
            cell.border = border

            if col_idx in (1, 17) and value:
                cell.number_format = "dd-mmm-yyyy"
                cell.alignment = Alignment(horizontal="center", vertical="center")
            elif col_idx in (8, 9, 10, 14, 15, 16, 18, 19):
                cell.number_format = "#,##0.00"
                cell.alignment = Alignment(horizontal="right", vertical="center")
            elif col_idx in (5, 6, 7, 21):
                cell.alignment = Alignment(horizontal="center", vertical="center")
            else:
                cell.alignment = Alignment(horizontal="left", vertical="center")

        row_num += 1

    # ---------------------------------------------------------
    # Totals Row
    # ---------------------------------------------------------
    if row_num > 2:
        last_data_row = row_num - 1
        ws.row_dimensions[row_num].height = 24
        total_fill = PatternFill("solid", fgColor="E2E8F0")
        total_font = Font(name="Calibri", size=11, bold=True, color="0F172A")

        for col_idx in range(1, len(COLUMNS) + 1):
            cell = ws.cell(row=row_num, column=col_idx)
            cell.fill = total_fill
            cell.font = total_font
            cell.border = border

            if col_idx == 1:
                cell.value = "TOTAL"
                cell.alignment = Alignment(horizontal="center", vertical="center")
            elif col_idx in (8, 9, 10, 14, 15, 16, 18, 19):
                col_letter = get_column_letter(col_idx)
                cell.value = f"=SUM({col_letter}2:{col_letter}{last_data_row})"
                cell.number_format = "#,##0.00"
                cell.alignment = Alignment(horizontal="right", vertical="center")

    buffer = io.BytesIO()
    wb.save(buffer)
    buffer.seek(0)
    return buffer