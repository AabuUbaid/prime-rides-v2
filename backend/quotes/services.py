from decimal import Decimal

from django.db import transaction
from django.db.models import Q
from rest_framework.exceptions import ValidationError


from finance.models import EmiSheet
from inventory.models import Car
from inventory.services import InventoryService
from customers.services import create_customer
from inventory.special_price_services import (
        SpecialPriceService,
)
from .models import Quote, QuoteExpense, QuoteSequence


QUOTE_SEQUENCE_NAME = "quote"
QUOTE_NUMBER_PREFIX = "LEDGER"


# =========================================================
# QUOTE NUMBER
# =========================================================

def generate_quote_number():
    """
    Generate a collision-safe Quote number using a
    database-locked sequence row.

    Example:
        LEDGER-001
        LEDGER-002
        LEDGER-003
    """
    with transaction.atomic():
        sequence, _ = (
            QuoteSequence.objects
            .select_for_update()
            .get_or_create(
                name=QUOTE_SEQUENCE_NAME,
                defaults={
                    "current_number": 0,
                },
            )
        )

        sequence.current_number += 1
        sequence.save(
            update_fields=["current_number"],
        )

        return (
            f"{QUOTE_NUMBER_PREFIX}-"
            f"{sequence.current_number:03d}"
        )


# =========================================================
# HISTORICAL VEHICLE SNAPSHOT
# =========================================================

def snapshot_car_to_quote(
    *,
    quote,
    car,
):
    """
    Copy the current Inventory vehicle data into the
    Quote's historical vehicle snapshot.
    """
    quote.vehicle_stock_id = car.stock_id
    quote.vehicle_make = car.make
    quote.vehicle_model = car.model
    quote.vehicle_variant = car.variant
    quote.vehicle_year = car.year
    quote.vehicle_colour = car.colour
    quote.vehicle_mileage = car.mileage
    quote.vehicle_chassis_number = car.chassis_number
    quote.vehicle_engine_number = car.engine_number


# =========================================================
# HISTORICAL EMI SNAPSHOT
# =========================================================

def snapshot_emi_to_quote(
    *,
    quote,
    emi_sheet,
):
    """
    Copy historical vehicle and financial information
    from an existing EmiSheet into the Quote.

    This deliberately reads the saved EMI snapshot rather
    than recalculating Finance settings.
    """
    # -----------------------------------------------------
    # Historical vehicle snapshot
    # -----------------------------------------------------

    quote.vehicle_stock_id = emi_sheet.vehicle_stock_id
    quote.vehicle_make = emi_sheet.vehicle_make
    quote.vehicle_model = emi_sheet.vehicle_model
    quote.vehicle_variant = emi_sheet.vehicle_variant
    quote.vehicle_year = emi_sheet.vehicle_year
    quote.vehicle_colour = emi_sheet.vehicle_colour
    quote.vehicle_mileage = emi_sheet.vehicle_mileage

    quote.vehicle_chassis_number = (
        emi_sheet.vehicle_chassis_number
    )

    quote.vehicle_engine_number = (
        emi_sheet.vehicle_engine_number
    )

    if emi_sheet.customer is None:
        raise ValidationError(
            "The selected EMI is not associated with a Customer."
        )

    # -----------------------------------------------------
    # Historical customer snapshot
    # -----------------------------------------------------
    quote.customer = emi_sheet.customer
    quote.customer_name = emi_sheet.customer_name
    quote.customer_mobile = emi_sheet.customer_mobile
   

    # -----------------------------------------------------
    # Historical EMI / Finance snapshot
    # -----------------------------------------------------

    quote.emi_bank_name = emi_sheet.bank_name
    quote.emi_interest_rate = emi_sheet.interest_rate
    quote.emi_vehicle_price = emi_sheet.vehicle_price
    quote.emi_vat_enabled = emi_sheet.vat_enabled
    quote.emi_vat_amount = emi_sheet.vat_amount

    # Quote vehicle price is the Car Value (Evaluation)
    quote.price = emi_sheet.car_value_evaluation

    quote.down_payment =(
        emi_sheet.car_value_evaluation
        * Decimal("20")
        / Decimal("100")
    )
    quote.emi_down_payment = emi_sheet.down_payment
    quote.emi_finance_amount = emi_sheet.finance_amount
    quote.emi_expense_total = emi_sheet.expense_total
    quote.emi_tenure_years = emi_sheet.tenure_years
    quote.emi_total_interest = emi_sheet.total_interest
    quote.emi_total_payable = emi_sheet.total_payable
    quote.emi_monthly_emi = emi_sheet.monthly_emi


# =========================================================
# PAYMENT METHOD VALIDATION
# =========================================================

def validate_payment_method(payment_method):
    """
    Validate the Quote payment method.

    Allowed values:
        Cash
        Finance

    Blank is allowed because payment_method is optional
    in the current Quote workflow.
    """
    if payment_method in (
        None,
        "",
    ):
        return

    allowed_methods = {
        Quote.PaymentMethod.CASH,
        Quote.PaymentMethod.FINANCE,
    }

    if payment_method not in allowed_methods:
        raise ValidationError(
            "Invalid payment method. "
            "Allowed values are Cash and Finance."
        )
        
# =========================================================
# SOURCE / PAYMENT METHOD VALIDATION
# =========================================================

def validate_source_payment_method(
    *,
    source,
    payment_method,
):
    """
    Enforce the Quote source/payment relationship.

    Stock:
        Cash only

    Saved EMI:
        Finance only
    """

    if source == Quote.Source.STOCK:
        if payment_method != Quote.PaymentMethod.CASH:
            raise ValidationError(
                "Stock quotes must use Cash payment."
            )
        return

    if source == Quote.Source.SAVED_EMI:
        if payment_method != Quote.PaymentMethod.FINANCE:
            raise ValidationError(
                "Saved EMI quotes must use Finance payment."
            )
        return

    raise ValidationError(
        f"Unsupported quote source: {source}"
    )


# =========================================================
# SOURCE VALIDATION
# =========================================================

def validate_quote_source(
    *,
    source,
    car=None,
    emi_sheet=None,
):
    """
    Defense-in-depth validation for Quote source integrity.

    Stock:
        car required
        emi_sheet must be absent

    Saved EMI:
        emi_sheet required
        car must be absent
    """
    if source == Quote.Source.STOCK:
        if car is None:
            raise ValidationError(
                "A vehicle is required for a stock quote."
            )

        if emi_sheet is not None:
            raise ValidationError(
                "An EMI sheet cannot be supplied for a stock quote."
            )

        return

    if source == Quote.Source.SAVED_EMI:
        if emi_sheet is None:
            raise ValidationError(
                "An EMI sheet is required for a saved EMI quote."
            )

        if car is not None:
            raise ValidationError(
                "A car cannot be supplied for a saved EMI quote."
            )
            
        if emi_sheet.status == "draft":
            raise ValidationError(
                "A Draft EMI sheet must be finalized before creating a Quote."
            )

        return

    raise ValidationError(
        f"Unsupported quote source: {source}"
    )


# =========================================================
# RESERVED VEHICLE VALIDATION
# =========================================================

def validate_stock_vehicle_for_quote(
    car,
):
    """
    A vehicle can be used to create a Quote only when
    its current inventory status is AVAILABLE or RESERVED.
    """
    if car is None:
        return

    allowed_statuses = {
        Car.Status.AVAILABLE,
        Car.Status.RESERVED,
    }

    if car.status not in allowed_statuses:
        raise ValidationError(
            "A Quote can only be created for a vehicle "
            "with Available or Reserved status."
        )
        

def _other_open_quotes_for_car(*, car, exclude_quote_id=None):
    car_filter = Q(car=car) | Q(emi_sheet__car=car)
    if car.stock_id:
        car_filter |= Q(vehicle_stock_id=car.stock_id)

    qs = Quote.objects.filter(
        car_filter,
        status__in=[Quote.Status.QUOTE, Quote.Status.BOOKED],
    )
    if exclude_quote_id is not None:
        qs = qs.exclude(pk=exclude_quote_id)
    return qs


def _sync_car_status_after_cancel(*, car, cancelled_quote):
    """
    Only release a car to RESERVED/AVAILABLE if no other open quote
    still holds a lock on it.
    """
    from finance.models import BankLoan

    other_quotes = _other_open_quotes_for_car(
        car=car,
        exclude_quote_id=cancelled_quote.id,
    )

    has_other_hard_lock = (
        other_quotes.filter(
            payment_method=Quote.PaymentMethod.CASH,
            status=Quote.Status.BOOKED,
        ).exists()
        or BankLoan.objects.filter(
            quote__in=other_quotes,
            status=BankLoan.Status.APPROVED,
        ).exists()
    )

    if has_other_hard_lock:
        return  # Keep BOOKED for the other confirmed deal.

    if other_quotes.exists():
        if car.status == Car.Status.BOOKED:
            InventoryService.update_car_status(
                car=car,
                new_status=Car.Status.RESERVED,
            )
        return

    if car.status == Car.Status.BOOKED:
        InventoryService.update_car_status(
            car=car,
            new_status=Car.Status.RESERVED,
        )

    if car.status == Car.Status.RESERVED:
        InventoryService.update_car_status(
            car=car,
            new_status=Car.Status.AVAILABLE,
        )


# =========================================================
# STATUS TRANSITIONS
# =========================================================

ALLOWED_STATUS_TRANSITIONS = {
    Quote.Status.DRAFT: {
        Quote.Status.QUOTE,
        Quote.Status.CANCELLED,
    },

    Quote.Status.QUOTE: {
        Quote.Status.BOOKED,
        Quote.Status.SOLD,
        Quote.Status.CANCELLED,
    },

    Quote.Status.BOOKED: {
        Quote.Status.SOLD,
        Quote.Status.CANCELLED,
    },

    Quote.Status.SOLD: set(),

    Quote.Status.CANCELLED: set(),
}


def validate_status_transition(
    current_status,
    new_status,
):
    """
    Validate the allowed Quote lifecycle transitions.

    Allowed:
        Quote   -> Booked
        Quote   -> Sold
        Quote   -> Cancelled
        Booked  -> Sold
        Booked  -> Cancelled

    No transitions are allowed out of:
        Sold
        Cancelled

    Re-saving the same status is allowed.
    """
    if current_status == new_status:
        return

    allowed = ALLOWED_STATUS_TRANSITIONS.get(
        current_status,
        set(),
    )

    if new_status not in allowed:
        raise ValidationError(
            f"Cannot change Quote status from "
            f"{current_status} to {new_status}."
        )


# =========================================================
# QUOTE EXPENSES
# =========================================================

def create_quote_expenses(
    *,
    quote,
    expenses=None,
):
    """
    Create internal QuoteExpense records.

    `expenses` is expected to be an iterable of dictionaries,
    for example:

        [
            {
                "expense_type": "evaluation",
                "name": "Evaluation",
                "description": "",
                "estimated_min": Decimal("1000.00"),
                "estimated_max": Decimal("1200.00"),
                "actual_amount": None,
                "applies": True,
            }
        ]

    This function stores the supplied quotation-stage
    information. It does not perform Finance calculations.
    """
    if not expenses:
        return []

    created_expenses = []

    for expense_data in expenses:
        created_expenses.append(
            QuoteExpense.objects.create(
                quote=quote,
                expense_type=expense_data["expense_type"],
                name=expense_data["name"],
                description=expense_data.get(
                    "description",
                    "",
                ),
                estimated_min=expense_data.get(
                    "estimated_min",
                ),
                estimated_max=expense_data.get(
                    "estimated_max",
                ),
                actual_amount=expense_data.get(
                    "actual_amount",
                ),
                applies=expense_data.get(
                    "applies",
                    True,
                ),
            )
        )

    return created_expenses


# =========================================================
# CREATE QUOTE
# =========================================================

@transaction.atomic
def create_quote(
    *,
    source,
    customer_name,
    customer_mobile,
    price,
    payment_method="",
    vat_enabled=False,
    vat_amount=Decimal("0.00"),
    extra_down_payment=Decimal("0.00"),
    deposit_date=None,
    car=None,
    emi_sheet=None,
    salesperson=None,
    expenses=None,
    special_price_request_id=None,
    status=Quote.Status.QUOTE,
    created_by=None,
):
    """
    Create a Quote and establish its historical snapshot.

    This function is the main service entry point for Quote
    creation. API views should call this service instead of
    containing business logic themselves.
    """

    # -----------------------------------------------------
    # Validate source first
    # -----------------------------------------------------

    validate_quote_source(
        source=source,
        car=car,
        emi_sheet=emi_sheet,
    )

    # -----------------------------------------------------
    # Validate payment method
    # -----------------------------------------------------

    validate_payment_method(
        payment_method,
    )
    
    validate_source_payment_method(
        source=source,
        payment_method=payment_method,
    )

    # -----------------------------------------------------
    # Stock-specific validation
    # -----------------------------------------------------

    if source == Quote.Source.STOCK:
        validate_stock_vehicle_for_quote(
            car,
        )
    elif source == Quote.Source.SAVED_EMI and emi_sheet is not None:
        validate_stock_vehicle_for_quote(
            emi_sheet.car,
        )
    # -----------------------------------------------------
    # Special Price validation
    # -----------------------------------------------------

    transaction_car = car

    if transaction_car is None and emi_sheet is not None:
        transaction_car = getattr(
            emi_sheet,
            "car",
            None,
        )

    special_price_request = (
        SpecialPriceService.validate_transaction_price(
            special_price_request_id=(
                special_price_request_id
            ),
            car=transaction_car,
            transaction_price=price,
            actor=created_by,
            transaction_type="quote",
            emi_sheet=emi_sheet,
        )
    )

    # -----------------------------------------------------
    # Generate backend-controlled Quote number
    # -----------------------------------------------------

    quote_number = generate_quote_number()


   # Resolve Customer for every Quote source.
    customer_result = create_customer(
        customer_name=customer_name,
        phone_number=customer_mobile,
        agent=None,
    )
    customer = customer_result["customer"]

    # -----------------------------------------------------
    # Create base Quote
    # -----------------------------------------------------

        # -----------------------------------------------------
    # Final Cash/Stock quotation amount
    # Vehicle Price + VAT + applicable Quote Expenses
    # -----------------------------------------------------
    quote_price = price

    if source == Quote.Source.STOCK:
        base_price = Decimal(str(price or "0.00"))

        vat_component = (
            Decimal(str(vat_amount or "0.00"))
            if vat_enabled
            else Decimal("0.00")
        )

        expense_total = sum(
            Decimal(str(expense_data.get("actual_amount") or "0.00"))
            for expense_data in (expenses or [])
            if expense_data.get("applies", True)
        )

        quote_price = (
            base_price
            + vat_component
            + expense_total
        )

    quote = Quote(
    quote_number=quote_number,
    source=source,

    car=car,
    emi_sheet=emi_sheet,

    customer=customer,

    customer_name=customer_name,
    customer_mobile=customer.phone_number,

    salesperson=salesperson,

    price=quote_price,
    payment_method=payment_method,

    vat_enabled=vat_enabled,
    vat_amount=vat_amount,

    extra_down_payment=extra_down_payment,
    deposit_date=deposit_date,

    status=status or Quote.Status.QUOTE,
)

    # -----------------------------------------------------
    # Historical snapshot
    # -----------------------------------------------------

    if source == Quote.Source.STOCK:
        snapshot_car_to_quote(
            quote=quote,
            car=car,
        )

    elif source == Quote.Source.SAVED_EMI:
        snapshot_emi_to_quote(
            quote=quote,
            emi_sheet=emi_sheet,
        )

    # -----------------------------------------------------
    # Save Quote
    # -----------------------------------------------------

    quote.save()

    # -----------------------------------------------------
    # Reserve vehicle and bind Special Price only for
    # active Quotes (not Drafts)
    # -----------------------------------------------------

    if quote.status != Quote.Status.DRAFT:
        if source == Quote.Source.STOCK and payment_method == Quote.PaymentMethod.CASH:
            if car is not None and car.status == Car.Status.AVAILABLE:
                InventoryService.update_car_status(
                    car=car,
                    new_status=Car.Status.RESERVED,
                )

        elif (
            source == Quote.Source.SAVED_EMI
            and payment_method == Quote.PaymentMethod.FINANCE
        ):
            emi_car = emi_sheet.car if emi_sheet is not None else None

            if emi_car is not None and emi_car.status == Car.Status.AVAILABLE:
                InventoryService.update_car_status(
                    car=emi_car,
                    new_status=Car.Status.RESERVED,
                )

        if special_price_request is not None:
            SpecialPriceService.bind_to_transaction(
                special_request=special_price_request,
                transaction_type="quote",
                transaction=quote,
                actor=created_by,
            )

    # -----------------------------------------------------
    # Create internal expenses
    # -----------------------------------------------------

    create_quote_expenses(
        quote=quote,
        expenses=expenses,
    )

    return quote

# =========================================================
# UPDATE QUOTE
# =========================================================

@transaction.atomic
def update_quote(
    *,
    quote,
    salesperson=None,
    extra_down_payment=None,
    deposit_date=None,
    status=None,
    expense_updates=None,
):
    """
    Update only explicitly editable Quote fields.

    Historical/source fields are intentionally excluded.

    Editable fields:
        salesperson
        extra_down_payment
        deposit_date
        status
        expense actual_amount / applies
    """

    # -----------------------------------------------------
    # Status
    # -----------------------------------------------------

    previous_status = quote.status

    if status is not None and status != previous_status:
        validate_status_transition(
            previous_status,
            status,
        )

                # -------------------------------------------------
        # Resolve the actual inventory vehicle
        # -------------------------------------------------
        car = quote.car

        # Finance / Saved EMI Quotes do not store car directly.
        # Resolve the vehicle using the historical stock ID.
        if car is None and quote.vehicle_stock_id:
            car = (
                Car.objects
                .select_for_update()
                .filter(
                    stock_id=quote.vehicle_stock_id,
                )
                .first()
            )

        if car is None:
            raise ValidationError(
                "The vehicle associated with this Quote could not be found."
            )

        # -------------------------------------------------
        # Draft → Quote (Finalize Draft)
        # -------------------------------------------------
        if status == Quote.Status.QUOTE:
            validate_stock_vehicle_for_quote(car)

            if car.status == Car.Status.AVAILABLE:
                InventoryService.update_car_status(
                    car=car,
                    new_status=Car.Status.RESERVED,
                )

        # -------------------------------------------------
        # Quote → Booked
        # -------------------------------------------------
        elif status == Quote.Status.BOOKED:

            if quote.payment_method == Quote.PaymentMethod.FINANCE:
                # Finance booking keeps the vehicle RESERVED.
                if car.status == Car.Status.AVAILABLE:
                    InventoryService.update_car_status(
                        car=car,
                        new_status=Car.Status.RESERVED,
                    )

            elif quote.payment_method == Quote.PaymentMethod.CASH:
                from finance.services import get_net_advance_for_quote

                required_advance = (
                    (quote.down_payment or Decimal("0.00"))
                    + (quote.extra_down_payment or Decimal("0.00"))
                )

                net_advance = get_net_advance_for_quote(quote=quote)

                if net_advance < required_advance:
                    raise ValidationError(
                        "The required advance payment must be received "
                        "before booking this vehicle."
                    )

                if car.status in {Car.Status.BOOKED, Car.Status.SOLD}:
                    raise ValidationError(
                        "This vehicle is already booked or sold under another deal."
                    )

                if car.status != Car.Status.BOOKED:
                    InventoryService.prepare_car_for_booking(
                        car=car,
                    )

        # -------------------------------------------------
        # Quote → Sold
        # -------------------------------------------------
        elif status == Quote.Status.SOLD:

            # Inventory progression must remain:
            # AVAILABLE → RESERVED → BOOKED → SOLD
            if car.status != Car.Status.BOOKED:
                InventoryService.prepare_car_for_booking(
                    car=car,
                )

            if car.status == Car.Status.BOOKED:
                InventoryService.update_car_status(
                    car=car,
                    new_status=Car.Status.SOLD,
                )

        # -------------------------------------------------
        # Quote → Cancelled
        # -------------------------------------------------
        elif status == Quote.Status.CANCELLED:

            if previous_status != Quote.Status.DRAFT:
                _sync_car_status_after_cancel(
                    car=car,
                    cancelled_quote=quote,
                )

    # -----------------------------------------------------
    # Salesperson
    # -----------------------------------------------------

    if salesperson is not None:
        quote.salesperson = salesperson

    # -----------------------------------------------------
    # Deposit
    # -----------------------------------------------------

    if extra_down_payment is not None:
        quote.extra_down_payment = extra_down_payment

    if deposit_date is not None:
        quote.deposit_date = deposit_date

    # -----------------------------------------------------
    # Save Quote only after applying changes
    # -----------------------------------------------------

    if status is not None:
        quote.status = status

    quote.save()

    if status == Quote.Status.CANCELLED:
        from progression.services import sync_progression_for_quote

        sync_progression_for_quote(
            quote_id=quote.id,
        )

    # -----------------------------------------------------
    # Expense actual-value updates
    # -----------------------------------------------------

    if expense_updates:
        for expense_data in expense_updates:
            expense_id = expense_data["id"]

            try:
                expense = (
                    QuoteExpense.objects.get(
                        id=expense_id,
                        quote=quote,
                    )
                )
            except QuoteExpense.DoesNotExist:
                raise ValidationError(
                    f"Quote expense {expense_id} "
                    "does not belong to this Quote."
                )

            if "actual_amount" in expense_data:
                expense.actual_amount = (
                    expense_data["actual_amount"]
                )

            if "applies" in expense_data:
                expense.applies = (
                    expense_data["applies"]
                )

            expense.save()

    return quote


# =========================================================
# DOWNSTREAM WORKFLOW ACTIONS
# =========================================================

@transaction.atomic
def proceed_quote_to_bank_loan(
    *,
    quote,
    bank_id,
    agent=None,
    priority=None,
):
    """
    Explicitly proceed from a booked Finance Quote
    to a Bank Loan.

    This action is intentionally explicit.
    Booking a Quote alone does not create a Bank Loan.
    """

    # -----------------------------------------------------
    # Quote status
    # -----------------------------------------------------

    if quote.status != Quote.Status.BOOKED:
        raise ValidationError(
            "Only a booked Quote can proceed to a Bank Loan."
        )

    # -----------------------------------------------------
    # Payment method
    # -----------------------------------------------------

    if quote.payment_method != Quote.PaymentMethod.FINANCE:
        raise ValidationError(
            "Only Finance Quotes can proceed to a Bank Loan."
        )

    # -----------------------------------------------------
    # Required vehicle
    # -----------------------------------------------------

    if quote.car is None and quote.emi_sheet is None:
        raise ValidationError(
            "The Quote must have a vehicle or saved EMI sheet "
            "before proceeding to a Bank Loan."
        )

    # -----------------------------------------------------
    # Required customer
    # -----------------------------------------------------

    if quote.customer is None:
        raise ValidationError(
            "The Quote must have a customer before proceeding "
            "to a Bank Loan."
        )

    # -----------------------------------------------------
    # Prevent duplicate downstream record
    # -----------------------------------------------------

    from finance.models import BankLoan

    if BankLoan.objects.filter(
        quote=quote,
        status__in=[
            BankLoan.Status.PENDING,
            BankLoan.Status.APPROVED,
        ],
    ).exists():
        raise ValidationError(
            "An active bank loan application already exists for this quote."
        )

    # -----------------------------------------------------
    # Delegate Bank Loan business logic
    # -----------------------------------------------------

    from finance.services import create_bank_loan_from_quote

    bank_loan = create_bank_loan_from_quote(
        quote=quote,
        bank_id=bank_id,
        agent=agent or quote.salesperson,
        priority=priority,
    )

    car = bank_loan.car

    if car is not None:
        if car.status in {Car.Status.BOOKED, Car.Status.SOLD}:
            raise ValidationError(
                "This vehicle is already booked or sold under another deal."
            )

        if car.status == Car.Status.AVAILABLE:
            InventoryService.update_car_status(
                car=car,
                new_status=Car.Status.RESERVED,
            )

    from progression.services import sync_progression_for_quote

    sync_progression_for_quote(
        quote_id=quote.id,
    )
    
    
    return bank_loan


@transaction.atomic
def proceed_quote_to_cash_deal(
    *,
    quote,
):
    """
    Explicitly proceed from a booked Cash Quote
    to a Cash Deal.

    This action is intentionally explicit.
    Booking a Quote alone does not create a Cash Deal.
    """

    # -----------------------------------------------------
    # Quote status
    # -----------------------------------------------------

    if quote.status != Quote.Status.BOOKED:
        raise ValidationError(
            "Only a booked Quote can proceed to a Cash Deal."
        )

    # -----------------------------------------------------
    # Payment method
    # -----------------------------------------------------

    if quote.payment_method != Quote.PaymentMethod.CASH:
        raise ValidationError(
            "Only Cash Quotes can proceed to a Cash Deal."
        )

    # -----------------------------------------------------
    # Required vehicle
    # -----------------------------------------------------

    if quote.car is None:
        raise ValidationError(
            "The Quote must have a vehicle before proceeding "
            "to a Cash Deal."
        )

    # -----------------------------------------------------
    # Required customer
    # -----------------------------------------------------

    if quote.customer is None:
        raise ValidationError(
            "The Quote must have a customer before proceeding "
            "to a Cash Deal."
        )

    # -----------------------------------------------------
    # Prevent duplicate downstream record
    # -----------------------------------------------------

    from finance.models import CashDeal

    if CashDeal.objects.filter(
        quote=quote,
    ).exists():
        raise ValidationError(
            "A Cash Deal already exists for this Quote."
        )

    # -----------------------------------------------------
    # Delegate Cash Deal business logic
    # -----------------------------------------------------

    from finance.services import create_cash_deal

    cash_deal = create_cash_deal(
        quote=quote,
    )

    InventoryService.prepare_car_for_booking(
        car=quote.car,
    )

    return cash_deal