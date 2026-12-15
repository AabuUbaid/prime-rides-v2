import csv
import io
from customers.services import create_customer
from django.core.exceptions import ValidationError as DjangoValidationError
from datetime import date, datetime

from finance.models import BankLoan, CashDeal
from quotes.models import Quote
from .models import Insurance
from django.db import transaction, models


def validate_policy_dates(*, expiry_date, start_date=None):
    if isinstance(expiry_date, str):
        try:
            expiry_date = datetime.strptime(
                expiry_date,
                "%Y-%m-%d",
            ).date()
        except ValueError:
            raise DjangoValidationError(
                "Expiry date must be in YYYY-MM-DD format."
            )

    if not expiry_date:
        raise DjangoValidationError(
            "Expiry date is required."
        )

    if start_date and expiry_date <= start_date:
        raise DjangoValidationError(
            "Expiry date must be after the start date."
        )

    return expiry_date
def resolve_eligible_deal(
    *,
    quote,
    bank_loan=None,
    cash_deal=None,
):
    """
    Resolve the authoritative downstream transaction for Insurance.

    Finance:
        BankLoan must belong to the Quote and be approved.

    Cash:
        CashDeal must belong to the Quote and have an advance received.
    """
    if quote.status != Quote.Status.BOOKED:
        raise DjangoValidationError(
            "Insurance is only available for a booked Quote."
        )

    # -------------------------------------------------
    # FINANCE
    # -------------------------------------------------
    if quote.payment_method == Quote.PaymentMethod.FINANCE:
        if bank_loan is None:
            bank_loan = (
            BankLoan.objects
            .filter(
                quote=quote,
                status=BankLoan.Status.APPROVED,
            )
            .order_by("-updated_at", "-created_at")
            .first()
        )

        if bank_loan is None:
            raise DjangoValidationError(
                "Insurance is only available after the Bank Loan is approved."
            )

        if bank_loan.quote_id != quote.id:
            raise DjangoValidationError(
                "Bank Loan does not belong to this Quote."
            )

        if bank_loan.status != BankLoan.Status.APPROVED:
            raise DjangoValidationError(
                "Insurance is only available after the Bank Loan is approved."
            )

        return {
            "payment_method": Quote.PaymentMethod.FINANCE,
            "quote": quote,
            "bank_loan": bank_loan,
            "cash_deal": None,
        }

    # -------------------------------------------------
    # CASH
    # -------------------------------------------------
    if quote.payment_method == Quote.PaymentMethod.CASH:
        if cash_deal is None:
            try:
                cash_deal = CashDeal.objects.get(
                    quote=quote,
                )
            except CashDeal.DoesNotExist:
                raise DjangoValidationError(
                    "No Cash Deal exists for this Quote."
                )

        if cash_deal.quote_id != quote.id:
            raise DjangoValidationError(
                "Cash Deal does not belong to this Quote."
            )

        if cash_deal.advance_amount <= 0:
            raise DjangoValidationError(
                "Insurance is only available after an advance payment is received."
            )

        return {
            "payment_method": Quote.PaymentMethod.CASH,
            "quote": quote,
            "bank_loan": None,
            "cash_deal": cash_deal,
        }

    raise DjangoValidationError(
        "Insurance is not available for this payment method."
    )
    
def create_insurance(
    *,
    quote,
    user,
    bank_loan=None,
    cash_deal=None,
):
    """
    Create the initial Insurance record from the
    authoritative downstream transaction.
    """

    eligible = resolve_eligible_deal(
        quote=quote,
        bank_loan=bank_loan,
        cash_deal=cash_deal,
    )

    if hasattr(quote, "insurance"):
        raise DjangoValidationError(
            "Insurance already exists for this Quote."
        )

    bank_loan = eligible["bank_loan"]
    cash_deal = eligible["cash_deal"]

    # -------------------------------------------------
    # Finance source
    # -------------------------------------------------

    if bank_loan is not None:
        customer_name = bank_loan.customer_name
        customer_mobile = bank_loan.customer_mobile

        vehicle_stock_id = bank_loan.vehicle_stock_id
        vehicle_make = bank_loan.vehicle_make
        vehicle_model = bank_loan.vehicle_model
        vehicle_year = bank_loan.vehicle_year
        vehicle_colour = bank_loan.vehicle_colour
        vehicle_chassis_number = (
            bank_loan.vehicle_chassis_number
        )
        vehicle_engine_number = (
            bank_loan.vehicle_engine_number
        )
        vehicle_mileage = bank_loan.vehicle_mileage

    # -------------------------------------------------
    # Cash source
    # -------------------------------------------------

    else:
        customer_name = cash_deal.customer_name
        customer_mobile = cash_deal.customer_mobile

        vehicle_stock_id = cash_deal.vehicle_stock_id
        vehicle_make = cash_deal.vehicle_make
        vehicle_model = cash_deal.vehicle_model
        vehicle_year = cash_deal.vehicle_year
        vehicle_colour = cash_deal.vehicle_colour
        vehicle_chassis_number = (
            cash_deal.vehicle_chassis_number
        )
        vehicle_engine_number = (
            cash_deal.vehicle_engine_number
        )
        vehicle_mileage = cash_deal.vehicle_mileage

    return Insurance.objects.create(
        quote=quote,
        bank_loan=bank_loan,
        cash_deal=cash_deal,

        customer_name=customer_name,
        customer_mobile=customer_mobile,

        vehicle_stock_id=vehicle_stock_id,
        vehicle_make=vehicle_make,
        vehicle_model=vehicle_model,
        vehicle_year=vehicle_year,
        vehicle_colour=vehicle_colour,
        vehicle_chassis_number=vehicle_chassis_number,
        vehicle_engine_number=vehicle_engine_number,
        vehicle_mileage=vehicle_mileage,

        payment_method=eligible["payment_method"],

        application_status=Insurance.ApplicationStatus.APPLIED,

        created_by=user,
    )
    
@transaction.atomic
def update_insurance_status(
    *,
    insurance,
    application_status,
    policy_number=None,
    expiry_date=None,
):
    """
    Update Insurance application status using controlled transitions.
    """

    current_status = insurance.application_status

    allowed_transitions = {
        Insurance.ApplicationStatus.APPLIED: {
            Insurance.ApplicationStatus.DOCUMENTS_PENDING,
        },
        Insurance.ApplicationStatus.DOCUMENTS_PENDING: {
            Insurance.ApplicationStatus.APPROVED,
        },
        Insurance.ApplicationStatus.APPROVED: set(),
    }

    if application_status == current_status:
        return insurance

    if application_status not in allowed_transitions.get(
        current_status,
        set(),
    ):
        raise DjangoValidationError(
            "Invalid Insurance status transition."
        )

    if application_status == Insurance.ApplicationStatus.APPROVED:
        if not policy_number:
            raise DjangoValidationError(
                "Policy number is required for Insurance approval."
            )

        if not expiry_date:
            raise DjangoValidationError(
                "Expiry date is required for Insurance approval."
            )

        if isinstance(expiry_date, str):
            try:
                expiry_date = datetime.strptime(
                    expiry_date,
                    "%Y-%m-%d",
                ).date()
            except ValueError:
                raise DjangoValidationError(
                    "Expiry date must be in YYYY-MM-DD format."
                )

        insurance.policy_number = policy_number
        insurance.expiry_date = expiry_date

    insurance.application_status = application_status

    update_fields = [
        "application_status",
        "updated_at",
    ]

    if application_status == Insurance.ApplicationStatus.APPROVED:
        update_fields.extend(
            [
                "policy_number",
                "expiry_date",
            ]
        )

    insurance.save(
        update_fields=update_fields,
    )
    if application_status == Insurance.ApplicationStatus.APPROVED:
        create_initial_policy_cycle(insurance=insurance)

    return insurance

@transaction.atomic
def create_initial_policy_cycle(
    *,
    insurance,
):
    from .models import InsurancePolicy

    if insurance.application_status != (
        Insurance.ApplicationStatus.APPROVED
    ):
        raise DjangoValidationError(
            "Insurance must be approved before creating a policy cycle."
        )

    if not insurance.policy_number:
        raise DjangoValidationError(
            "Policy number is required."
        )

    if not insurance.expiry_date:
        raise DjangoValidationError(
            "Expiry date is required."
        )

    if insurance.policy_cycles.exists():
        return insurance.policy_cycles.order_by(
            "cycle_number"
        ).first()

    return InsurancePolicy.objects.create(
        insurance=insurance,
        cycle_number=1,
        policy_number=insurance.policy_number,
        start_date=insurance.created_at.date(),
        expiry_date=insurance.expiry_date,
        is_active=True,
    )
    
    
def get_policy_expiry_info(*, insurance):
    if not insurance.expiry_date:
        raise DjangoValidationError(
            "Insurance expiry date is not available."
        )

    days_remaining = (
        insurance.expiry_date - date.today()
    ).days

    if days_remaining > 30:
        expiry_status = "normal"
    elif days_remaining > 0:
        expiry_status = "renewal_priority"
    elif days_remaining == 0:
        expiry_status = "expiring_today"
    else:
        expiry_status = "expired"

    return {
        "days_remaining": days_remaining,
        "expiry_status": expiry_status,
    }
    
def is_renewal_eligible(*, insurance):
    expiry_info = get_policy_expiry_info(
        insurance=insurance,
    )

    return expiry_info["days_remaining"] <= 30

def start_insurance_renewal(*, insurance):
    if insurance.application_status != (
        Insurance.ApplicationStatus.APPROVED
    ):
        raise DjangoValidationError(
            "Insurance must be approved before renewal."
        )

    if not is_renewal_eligible(insurance=insurance):
        raise DjangoValidationError(
            "Insurance renewal is only available when the policy has 30 days or less remaining."
        )

    if insurance.renewal_status:
        raise DjangoValidationError(
            "Insurance renewal is already in progress or completed."
        )

    insurance.renewal_status = (
        Insurance.RenewalStatus.INFORMED_CUSTOMER
    )

    insurance.save(
        update_fields=[
            "renewal_status",
            "updated_at",
        ]
    )

    return insurance


def update_insurance_renewal_status(
    *,
    insurance,
    renewal_status,
):
    current_status = insurance.renewal_status

    allowed_transitions = {
        None: {
            Insurance.RenewalStatus.INFORMED_CUSTOMER,
        },
        Insurance.RenewalStatus.INFORMED_CUSTOMER: {
            Insurance.RenewalStatus.APPLIED_NEW,
        },
        Insurance.RenewalStatus.APPLIED_NEW: {
            Insurance.RenewalStatus.FOLLOW_UP,
        },
        Insurance.RenewalStatus.FOLLOW_UP: {
            Insurance.RenewalStatus.NOT_INTERESTED,
            Insurance.RenewalStatus.NEW_INSURANCE_APPROVED,
        },
        Insurance.RenewalStatus.NOT_INTERESTED: set(),
        Insurance.RenewalStatus.NEW_INSURANCE_APPROVED: set(),
    }

    if renewal_status == current_status:
        return insurance

    if renewal_status not in allowed_transitions.get(
        current_status,
        set(),
    ):
        raise DjangoValidationError(
            "Invalid Insurance renewal status transition."
        )

    insurance.renewal_status = renewal_status

    insurance.save(
        update_fields=[
            "renewal_status",
            "updated_at",
        ]
    )

    return insurance


@transaction.atomic
def approve_new_insurance(
    *,
    insurance,
    policy_number,
    expiry_date,
):
    from .models import InsurancePolicy

    if insurance.application_status != (
        Insurance.ApplicationStatus.APPROVED
    ):
        raise DjangoValidationError(
            "Insurance must be approved before approving a renewal."
        )

    if insurance.renewal_status != (
        Insurance.RenewalStatus.FOLLOW_UP
    ):
        raise DjangoValidationError(
            "Insurance renewal must be in Follow Up before approval."
        )

    if not policy_number:
        raise DjangoValidationError(
            "New policy number is required."
        )

    if not expiry_date:
        raise DjangoValidationError(
            "New expiry date is required."
        )
        
    if isinstance(expiry_date, str):
        try:
            expiry_date = datetime.strptime(
                expiry_date,
                "%Y-%m-%d",
            ).date()
        except ValueError:
            raise DjangoValidationError(
                "Expiry date must be in YYYY-MM-DD format."
            )

    active_policy = (
        insurance.policy_cycles
        .filter(is_active=True)
        .first()
    )

    if not active_policy:
        raise DjangoValidationError(
            "No active Insurance policy cycle exists."
        )
        
    next_cycle_number = (
        insurance.policy_cycles.aggregate(
            max_cycle=models.Max("cycle_number")
        )["max_cycle"] or 0
    ) + 1

    insurance.policy_cycles.filter(
        is_active=True,
    ).update(
        is_active=False,
    )

    new_policy = InsurancePolicy.objects.create(
        insurance=insurance,
        cycle_number=next_cycle_number,
        policy_number=policy_number,
        start_date=insurance.expiry_date,
        expiry_date=expiry_date,
        is_active=True,
    )

    insurance.policy_number = policy_number
    insurance.expiry_date = expiry_date
    insurance.renewal_status = (
        Insurance.RenewalStatus.NEW_INSURANCE_APPROVED
    )

    insurance.save(
        update_fields=[
            "policy_number",
            "expiry_date",
            "renewal_status",
            "updated_at",
        ]
    )

    return new_policy

def update_insurance_remark(
    *,
    insurance,
    remark,
):
    insurance.remark = (remark or "").strip()

    insurance.save(
        update_fields=[
            "remark",
            "updated_at",
        ]
    )

    return insurance

@transaction.atomic
def create_standalone_insurance(
    *,
    user,
    customer_name,
    customer_mobile,
    customer_email="",
    vehicle_make="",
    vehicle_model="",
    vehicle_year=None,
    vehicle_colour="",
    vehicle_chassis_number="",
    vehicle_engine_number="",
    vehicle_mileage=None,
    payment_method="External",
    application_status=Insurance.ApplicationStatus.APPLIED,
    policy_number="",
    expiry_date=None,
    remark="",
):
    """
    Create an Insurance record for a previous or external customer
    (not tied to a vehicle purchase Quote).
    Automatically resolves or creates the canonical Customer record.
    """
    from .models import InsurancePolicy

    customer_result = create_customer(
        customer_name=customer_name,
        phone_number=customer_mobile,
        email=customer_email or "",
        agent=user,
    )
    customer = customer_result["customer"]

    policy_number = (policy_number or "").strip()
    application_status = (
        application_status or Insurance.ApplicationStatus.APPLIED
    ).strip().lower()

    valid_statuses = {
        choice[0] for choice in Insurance.ApplicationStatus.choices
    }
    if application_status not in valid_statuses:
        raise DjangoValidationError(
            "Invalid application status."
        )

    parsed_expiry = None
    if expiry_date:
        parsed_expiry = validate_policy_dates(expiry_date=expiry_date)

    if application_status == Insurance.ApplicationStatus.APPROVED:
        if not policy_number:
            raise DjangoValidationError(
                "Policy number is required when status is Approved."
            )
        if not parsed_expiry:
            raise DjangoValidationError(
                "Expiry date is required when status is Approved."
            )
        if InsurancePolicy.objects.filter(policy_number=policy_number).exists():
            raise DjangoValidationError(
                f"Policy number '{policy_number}' already exists."
            )

    insurance = Insurance.objects.create(
        source_type=Insurance.SourceType.EXTERNAL,
        quote=None,
        customer=customer,
        bank_loan=None,
        cash_deal=None,
        customer_name=customer.customer_name,
        customer_mobile=customer.phone_number,
        vehicle_stock_id="",
        vehicle_make=(vehicle_make or "").strip(),
        vehicle_model=(vehicle_model or "").strip(),
        vehicle_year=vehicle_year or None,
        vehicle_colour=(vehicle_colour or "").strip(),
        vehicle_chassis_number=(vehicle_chassis_number or "").strip(),
        vehicle_engine_number=(vehicle_engine_number or "").strip(),
        vehicle_mileage=vehicle_mileage if vehicle_mileage not in ("", None) else None,
        payment_method=(payment_method or "External").strip(),
        application_status=application_status,
        policy_number=policy_number,
        expiry_date=parsed_expiry,
        remark=(remark or "").strip(),
        created_by=user,
    )

    if application_status == Insurance.ApplicationStatus.APPROVED:
        create_initial_policy_cycle(insurance=insurance)

    return insurance


def _parse_int_or_none(value):
    if value is None or str(value).strip() == "":
        return None
    try:
        return int(float(str(value).strip()))
    except (ValueError, TypeError):
        raise DjangoValidationError(f"Invalid integer value: {value}")


def _parse_date_flexible(value):
    if value is None or str(value).strip() == "":
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    raw = str(value).strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%m/%d/%Y"):
        try:
            return datetime.strptime(raw, fmt).date()
        except ValueError:
            continue
    raise DjangoValidationError(
        f"Invalid date '{raw}'. Use YYYY-MM-DD or DD/MM/YYYY."
    )


def bulk_import_insurances(*, uploaded_file, user):
    """
    Bulk import standalone Insurance records from CSV or XLSX.
    Processes each row inside its own atomic savepoint so valid rows
    succeed and invalid rows are reported with exact row numbers.
    """
    filename = (uploaded_file.name or "").lower()
    rows = []

    if filename.endswith(".csv"):
        decoded = uploaded_file.read().decode("utf-8-sig")
        reader = csv.DictReader(io.StringIO(decoded))
        for idx, row in enumerate(reader, start=2):
            normalized = {
                (k or "").strip().lower().replace(" ", "_"): v
                for k, v in row.items()
            }
            rows.append((idx, normalized))
    elif filename.endswith(".xlsx"):
        import openpyxl

        wb = openpyxl.load_workbook(uploaded_file, data_only=True)
        ws = wb.active
        headers = [
            str(cell.value or "").strip().lower().replace(" ", "_")
            for cell in ws[1]
        ]
        for idx, values in enumerate(
            ws.iter_rows(min_row=2, values_only=True), start=2
        ):
            if not any(v is not None and str(v).strip() != "" for v in values):
                continue
            rows.append((idx, dict(zip(headers, values))))
    else:
        raise DjangoValidationError(
            "Unsupported file format. Please upload a .csv or .xlsx file."
        )

    created_count = 0
    errors = []

    for row_num, data in rows:
        try:
            customer_name = str(data.get("customer_name") or "").strip()
            customer_mobile = str(
                data.get("customer_mobile") or data.get("phone_number") or ""
            ).strip()

            if not customer_name or not customer_mobile:
                raise DjangoValidationError(
                    "customer_name and customer_mobile are required."
                )

            policy_number = str(data.get("policy_number") or "").strip()
            expiry_date = _parse_date_flexible(data.get("expiry_date"))

            raw_status = str(data.get("application_status") or "").strip().lower()
            if not raw_status:
                raw_status = (
                    Insurance.ApplicationStatus.APPROVED
                    if policy_number and expiry_date
                    else Insurance.ApplicationStatus.APPLIED
                )

            with transaction.atomic():
                create_standalone_insurance(
                    user=user,
                    customer_name=customer_name,
                    customer_mobile=customer_mobile,
                    customer_email=str(data.get("customer_email") or data.get("email") or "").strip(),
                    vehicle_make=str(data.get("vehicle_make") or "").strip(),
                    vehicle_model=str(data.get("vehicle_model") or "").strip(),
                    vehicle_year=_parse_int_or_none(data.get("vehicle_year")),
                    vehicle_colour=str(data.get("vehicle_colour") or "").strip(),
                    vehicle_chassis_number=str(data.get("vehicle_chassis_number") or "").strip(),
                    vehicle_engine_number=str(data.get("vehicle_engine_number") or "").strip(),
                    vehicle_mileage=_parse_int_or_none(data.get("vehicle_mileage")),
                    payment_method=str(data.get("payment_method") or "External").strip(),
                    application_status=raw_status,
                    policy_number=policy_number,
                    expiry_date=expiry_date,
                    remark=str(data.get("remark") or "").strip(),
                )
            created_count += 1
        except Exception as exc:
            message = (
                exc.messages[0]
                if getattr(exc, "messages", None)
                else str(exc)
            )
            errors.append({"row": row_num, "error": message})

    return {
        "total_rows": len(rows),
        "created_count": created_count,
        "failed_count": len(errors),
        "errors": errors,
    }
    

