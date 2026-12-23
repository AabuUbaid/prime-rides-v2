from decimal import Decimal
from email.utils import quote
from django.db.models import Q, Sum
from django.utils import timezone
from inventory.models import Car
from inventory.services import InventoryService
from finance.models import (
    BalanceSheet,
    BankLoan,
    CashDeal,
    CashReceipt,
)

from insurance.models import Insurance
from django.db import transaction
from django.db.models import Sum
from rest_framework.exceptions import ValidationError
from insurance.services import create_insurance

from finance.models import (
    BankLoan,
    CashDeal,
    CashReceipt,
)
from quotes.models import Quote
from rta.models import RTARecord
from .registration_services import get_registration_documents
from proforma.models import Proforma
from delivery_note.models import DeliveryNote
from insurance.models import Insurance
from .models import (
    Progression,
    ProgressionOverrideAudit,
)


def _cash_advance_received(*, quote, cash_deal):
    if cash_deal.advance_amount <= Decimal("0.00"):
        return False

    payment_categories = {
        CashReceipt.Category.ADVANCE,
        CashReceipt.Category.DOWN_PAYMENT,
        CashReceipt.Category.ADDITIONAL_PAYMENT,
        CashReceipt.Category.FINAL_PAYMENT,
    }

    customer_payments = (
        CashReceipt.objects
        .filter(
            quote=quote,
            category__in=payment_categories,
            direction=CashReceipt.Direction.CUSTOMER_PAYMENT,
        )
        .aggregate(total=Sum("amount"))
        .get("total")
        or Decimal("0.00")
    )

    reversed_payments = (
        CashReceipt.objects
        .filter(
            quote=quote,
            category=CashReceipt.Category.ADVANCE,
            direction=CashReceipt.Direction.COMPANY_ON_BEHALF,
        )
        .aggregate(total=Sum("amount"))
        .get("total")
        or Decimal("0.00")
    )

    actual_received = customer_payments - reversed_payments

    return actual_received >= cash_deal.advance_amount


def _get_quote_or_raise(*, quote_id):
    try:
        return (
            Quote.objects
            .select_related(
                "customer",
                "car",
                "salesperson",
            )
            .get(pk=quote_id)
        )
    except Quote.DoesNotExist:
        raise ValidationError(
            "Quote/Deal not found."
        )


@transaction.atomic
def sync_progression_for_quote(*, quote_id):
    """
    Synchronize Progression activation with the
    existing commercial/financial source.

    Progression stores only its own workflow state and
    references the authoritative BankLoan/CashDeal source.

    Vehicle, seller, customer, bank, pricing, evaluation,
    and submitted-date display values are derived by the
    Progression serializer from those source records.
    """

    quote = (
        Quote.objects
        .select_related(
            "customer",
            "car",
            "salesperson",
        )
        .select_for_update(
            of=("self",)
        )
        .get(pk=quote_id)
    )

    progression = (
        Progression.objects
        .select_for_update()
        .filter(quote=quote)
        .first()
    )

    # -------------------------------------------------
    # CANCELLED / DRAFT QUOTE
    # -------------------------------------------------

    if quote.status in {
        Quote.Status.CANCELLED,
        getattr(Quote.Status, "DRAFT", "draft"),
    }:
        if (
            progression is not None
            and progression.status != Progression.Status.COMPLETED
        ):
            progression.status = Progression.Status.INACTIVE
            progression.save(
                update_fields=[
                    "status",
                    "updated_at",
                ]
            )
        return progression

   # -------------------------------------------------
# FINANCE
# -------------------------------------------------

    if quote.payment_method == Quote.PaymentMethod.FINANCE:
        latest_loan = (
            BankLoan.objects
            .filter(quote=quote)
            .order_by("-updated_at", "-id")
            .first()
        )

        # ---------------------------------------------
        # Bank Loan exists → Active Progression
        # ---------------------------------------------

        if latest_loan is not None:
            loan_approved = latest_loan.status == BankLoan.Status.APPROVED

            progression_data = {
                "source_type": Progression.SourceType.FINANCE,
                "bank_loan": latest_loan,
                "cash_deal": None,
                "status": Progression.Status.ACTIVE,
            }

            if progression is None:
                initial_stage = (
                    Progression.Stage.EVALUATION
                    if loan_approved
                    else Progression.Stage.APPLIED
                )
                return Progression.objects.create(
                    quote=quote,
                    current_stage=initial_stage,
                    created_by=quote.salesperson,
                    **progression_data,
                )

            # Do not overwrite a completed progression.
            if progression.status != Progression.Status.COMPLETED:
                update_fields = [
                    "source_type",
                    "bank_loan",
                    "cash_deal",
                    "status",
                    "updated_at",
                ]

                for field, value in progression_data.items():
                    setattr(
                        progression,
                        field,
                        value,
                    )

                if (
                    loan_approved
                    and progression.current_stage == Progression.Stage.APPLIED
                ):
                    progression.current_stage = Progression.Stage.EVALUATION
                    update_fields.append("current_stage")

                progression.save(update_fields=update_fields)

            return progression

        return progression

    # -------------------------------------------------
# CASH
# -------------------------------------------------

    if quote.payment_method == Quote.PaymentMethod.CASH:
        cash_deal = (
            CashDeal.objects
            .filter(quote=quote)
            .first()
        )

        # Cash Deal does not exist yet.
        if cash_deal is None:
            return progression

        # Fully paid / ready for delivery.
        cash_ready_for_delivery = (
            cash_deal.balance_amount <= Decimal("0.00")
            or cash_deal.status == CashDeal.Status.READY_FOR_DELIVERY
        )

        # Partially paid Cash Deal requires an actual receipt.
        advance_received = _cash_advance_received(
            quote=quote,
            cash_deal=cash_deal,
        )

        if advance_received or cash_ready_for_delivery:
            progression_data = {
                "source_type": Progression.SourceType.CASH,
                "bank_loan": None,
                "cash_deal": cash_deal,
                "status": Progression.Status.ACTIVE,
            }

            if progression is None:
                return Progression.objects.create(
                    quote=quote,
                    current_stage=Progression.Stage.EVALUATION,
                    created_by=quote.salesperson,
                    **progression_data,
                )

            if progression.status != Progression.Status.COMPLETED:
                update_fields = [
                    "source_type",
                    "bank_loan",
                    "cash_deal",
                    "status",
                    "updated_at",
                ]

                for field, value in progression_data.items():
                    setattr(
                        progression,
                        field,
                        value,
                    )

                if progression.current_stage == Progression.Stage.ADVANCE_RECEIVED:
                    progression.current_stage = Progression.Stage.EVALUATION
                    update_fields.append("current_stage")

                progression.save(update_fields=update_fields)

            return progression

        # Cash Deal exists but is not financially active.
        if progression is not None:
            if progression.status != Progression.Status.COMPLETED:
                progression.cash_deal = cash_deal
                progression.status = Progression.Status.INACTIVE

                progression.save(
                    update_fields=[
                        "cash_deal",
                        "status",
                        "updated_at",
                    ]
                )

        return progression
    

    # -------------------------------------------------
    # UNSUPPORTED PAYMENT METHOD
    # -------------------------------------------------

    raise ValidationError(
        "Unsupported Quote payment method for Progression."
    )

def list_progressions(*, user, search=None):
    queryset = (
        Progression.objects
        .select_related(
            "quote",
            "quote__customer",
            "quote__car",
            "quote__salesperson",
            "quote__salesperson__staff_profile",
            "quote__emi_sheet",
            "bank_loan",
            "bank_loan__bank",
            "bank_loan__agent__staff_profile",
            "cash_deal",
            "cash_deal__agent__staff_profile",
        )
        .exclude(
            quote__status=Quote.Status.CANCELLED,
        )
        .exclude(
            status=Progression.Status.INACTIVE,
        )
    )
    
    if search:
            queryset = queryset.filter(
                Q(quote__quote_number__icontains=search)
                | Q(quote__customer_name__icontains=search)
                | Q(quote__customer_mobile__icontains=search)
                | Q(quote__car__stock_id__icontains=search)
                | Q(quote__car__make__icontains=search)
                | Q(quote__car__model__icontains=search)
                | Q(quote__car__chassis_number__icontains=search)
                | Q(quote__vehicle_stock_id__icontains=search)
                | Q(quote__vehicle_make__icontains=search)
                | Q(quote__vehicle_model__icontains=search)
                | Q(bank_loan__vehicle_stock_id__icontains=search)
                | Q(bank_loan__vehicle_make__icontains=search)
                | Q(bank_loan__vehicle_model__icontains=search)
                | Q(bank_loan__bank_name__icontains=search)
                | Q(cash_deal__vehicle_stock_id__icontains=search)
                | Q(cash_deal__vehicle_make__icontains=search)
                | Q(cash_deal__vehicle_model__icontains=search)
                | Q(quote__salesperson__first_name__icontains=search)
                | Q(quote__salesperson__last_name__icontains=search)
                | Q(quote__salesperson__email__icontains=search)
                | Q(status__icontains=search)
                | Q(current_stage__icontains=search)
                | Q(registration_emirate__icontains=search)
            )

    if user.role == "SALES_STAFF":
        queryset = queryset.filter(
            quote__salesperson=user,
        )

    return queryset


def get_progression(*, pk, user):
    queryset = list_progressions(user=user)

    try:
        return queryset.get(pk=pk)
    except Progression.DoesNotExist:
        raise ValidationError(
            "Progression not found."
        )
        


def _balance_sheet_is_settled(*, quote):
    balance_sheet = (
        BalanceSheet.objects
        .filter(quote=quote)
        .first()
    )

    if balance_sheet is None:
        return False

    receipts = (
        CashReceipt.objects
        .filter(quote=quote)
        .select_related("reversal_of")
    )

    total_received = Decimal("0.00")
    company_expenses = Decimal("0.00")

    for receipt in receipts:
        amount = receipt.amount

        if receipt.reversal_of_id:
            original = receipt.reversal_of

            if original.direction == (
                CashReceipt.Direction.CUSTOMER_PAYMENT
            ):
                total_received -= amount

            elif original.direction == (
                CashReceipt.Direction.COMPANY_ON_BEHALF
            ):
                company_expenses -= amount

            continue

        if receipt.direction == (
            CashReceipt.Direction.CUSTOMER_PAYMENT
        ):
            total_received += amount

        elif receipt.direction == (
            CashReceipt.Direction.COMPANY_ON_BEHALF
        ):
            company_expenses += amount

    if quote.payment_method == "Finance":
        vehicle_price = (
            getattr(quote, "emi_vehicle_price", None)
            or Decimal("0.00")
        )

        vat_amount = (
            getattr(quote, "emi_vat_amount", None)
            or Decimal("0.00")
        )

        base_vehicle_amount = vehicle_price + vat_amount

    else:
        cash_deal = (
            CashDeal.objects
            .filter(quote=quote)
            .order_by("-updated_at", "-id")
            .first()
        )

        if cash_deal is None:
            return False

        base_vehicle_amount = (
            cash_deal.selling_price
            or Decimal("0.00")
        )

    # Match the Finance Balance Sheet calculation:
    # Vehicle selling price + actual company expenses.
    total_spent = base_vehicle_amount + company_expenses

    return total_received == total_spent

       
@transaction.atomic
def advance_progression_stage(
    *,
    progression,
    user,
    override_balance_gate=False,
    override_reason=None,
):
    """
    Advance an active Progression by exactly one valid stage.

    The stage transition is controlled by the backend state machine.
    The client cannot directly assign an arbitrary current_stage.

    Registration has a Balance Sheet gate:
    - Settled Balance Sheet → Registration → Delivery Video
    - Unsettled Balance Sheet → blocked
    - Master can override with a mandatory reason
    - Admin/SalesStaff cannot bypass the gate
    """

    # -------------------------------------------------
    # Lock only the Progression row.
    #
    # bank_loan and cash_deal are nullable, so they must
    # not be part of the FOR UPDATE join.
    # -------------------------------------------------

    progression = (
        Progression.objects
        .select_for_update(
            of=("self",)
        )
        .get(pk=progression.pk)
    )

    # Load related source data without row locking.
    progression = (
        Progression.objects
        .select_related(
            "quote",
            "bank_loan",
            "cash_deal",
        )
        .get(pk=progression.pk)
    )

    # -------------------------------------------------
    # Basic state validation
    # -------------------------------------------------

    if progression.status != Progression.Status.ACTIVE:
        raise ValidationError(
            "Only an active Progression can be advanced."
        )

    current_stage = progression.current_stage

    # -------------------------------------------------
    # EVALUATION
    #
    # Dubai:
    #   Evaluation → Passing
    #
    # Non-Dubai:
    #   Evaluation → Dubai Passing
    # -------------------------------------------------

    # -------------------------------------------------
    # APPLIED (Finance initial stage)
    # -------------------------------------------------

    if current_stage == Progression.Stage.APPLIED:
        if progression.source_type != Progression.SourceType.FINANCE:
            raise ValidationError(
                "Applied stage is only valid for Finance Progressions."
            )

        if (
            progression.bank_loan is None
            or progression.bank_loan.status != BankLoan.Status.APPROVED
        ):
            raise ValidationError(
                "Bank loan must be approved before moving to Evaluation."
            )

        progression.current_stage = Progression.Stage.EVALUATION

    # -------------------------------------------------
    # ADVANCE RECEIVED (Cash initial stage)
    # -------------------------------------------------

    elif current_stage == Progression.Stage.ADVANCE_RECEIVED:
        if progression.source_type != Progression.SourceType.CASH:
            raise ValidationError(
                "Advance Received stage is only valid for Cash Progressions."
            )

        if progression.cash_deal is None:
            raise ValidationError(
                "Cash Deal source is required before Evaluation."
            )

        cash_ready = (
            progression.cash_deal.balance_amount <= Decimal("0.00")
            or progression.cash_deal.status == CashDeal.Status.READY_FOR_DELIVERY
        )
        advance_ok = _cash_advance_received(
            quote=progression.quote,
            cash_deal=progression.cash_deal,
        )

        if not (advance_ok or cash_ready):
            raise ValidationError(
                "Advance payment must be received before moving to Evaluation."
            )

        progression.current_stage = Progression.Stage.EVALUATION

    # -------------------------------------------------
    # EVALUATION
    # -------------------------------------------------

    elif current_stage == Progression.Stage.EVALUATION:
        if (
            progression.source_type == Progression.SourceType.FINANCE
            and (
                progression.bank_loan is None
                or progression.bank_loan.status != BankLoan.Status.APPROVED
            )
        ):
            raise ValidationError(
                "Bank loan must be approved before Evaluation can be completed."
            )

        if not progression.registration_emirate:
            raise ValidationError(
                "Registration emirate must be selected "
                "before Evaluation can be completed."
            )

        if (
            progression.registration_emirate
            == Progression.RegistrationEmirate.DUBAI
        ):
            progression.current_stage = (
                Progression.Stage.PASSING
            )
        else:
            progression.current_stage = (
                Progression.Stage.DUBAI_PASSING
            )

    # -------------------------------------------------
    # DUBAI PASSING
    #
    # Non-Dubai route:
    # Dubai Passing → Registration Emirate Passing
    # -------------------------------------------------

    elif (
        current_stage
        == Progression.Stage.DUBAI_PASSING
    ):
        if (
            not progression.registration_emirate
            or progression.registration_emirate
            == Progression.RegistrationEmirate.DUBAI
        ):
            raise ValidationError(
                "A non-Dubai registration emirate is required "
                "before completing Dubai Passing."
            )

        progression.current_stage = (
            Progression.Stage.REGISTRATION_PASSING
        )

    # -------------------------------------------------
    # REGISTRATION EMIRATE PASSING
    #
    # Non-Dubai route:
    # Registration Emirate Passing → Insurance
    # -------------------------------------------------

    elif (
        current_stage
        == Progression.Stage.REGISTRATION_PASSING
    ):
        progression.current_stage = (
            Progression.Stage.INSURANCE
        )

    # -------------------------------------------------
    # PASSING
    #
    # Dubai route:
    # Passing → Insurance
    #
    # Insurance is created through the existing
    # Insurance service using the authoritative source.
    # -------------------------------------------------

    elif current_stage == Progression.Stage.PASSING:
        try:
            insurance = progression.quote.insurance
        except Exception:
            insurance = None

        if insurance is None:
            if progression.source_type == (
                Progression.SourceType.FINANCE
            ):
                if progression.bank_loan is None:
                    raise ValidationError(
                        "Bank Loan source is required "
                        "before Insurance."
                    )

                create_insurance(
                    quote=progression.quote,
                    user=user,
                    bank_loan=progression.bank_loan,
                    cash_deal=None,
                )

            elif progression.source_type == (
                Progression.SourceType.CASH
            ):
                if progression.cash_deal is None:
                    raise ValidationError(
                        "Cash Deal source is required "
                        "before Insurance."
                    )

                create_insurance(
                    quote=progression.quote,
                    user=user,
                    bank_loan=None,
                    cash_deal=progression.cash_deal,
                )

            else:
                raise ValidationError(
                    "Invalid Progression source type."
                )

        progression.current_stage = (
            Progression.Stage.INSURANCE
        )

    # -------------------------------------------------
    # INSURANCE
    #
    # Insurance business logic itself remains inside
    # the Insurance module.
    #
    # Progression only verifies that:
    # 1. Insurance record exists
    # 2. Insurance application is APPROVED
    #
    # Once approved:
    # Insurance → Registration
    # -------------------------------------------------

    elif current_stage == Progression.Stage.INSURANCE:
        try:
            insurance = progression.quote.insurance
        except Exception:
            insurance = None

        if insurance is None:
            raise ValidationError(
                "Insurance record must exist before "
                "leaving the Insurance stage."
            )

        if (
            insurance.application_status
            != Insurance.ApplicationStatus.APPROVED
        ):
            raise ValidationError(
                "Insurance must be approved before "
                "Progression can move to Registration."
            )

        progression.current_stage = (
            Progression.Stage.REGISTRATION
        )

    # -------------------------------------------------
    # REGISTRATION
    #
    # Balance Sheet gate:
    #
    # Settled:
    #     Registration → Delivery Video
    #
    # Unsettled:
    #     Block transition
    #
    # Master override:
    #     Require reason
    #     Create audit record
    #     Registration → Delivery Video
    # -------------------------------------------------

    elif current_stage == Progression.Stage.REGISTRATION:
        # -------------------------------------------------
        # REGISTRATION
        #
        # Registration can be completed only after ALL of
        # the following are true:
        #
        # 1. Possession Certificate exists.
        # 2. RTA Passing exists.
        # 3. Sale RTA has been saved for this Quote.
        # 4. Balance Sheet is settled.
        #
        # Mulkiya and RTA Submission Form are intentionally
        # NOT registration gates.
        # -------------------------------------------------

        registration_documents = get_registration_documents(
            quote=progression.quote,
        )

        if not registration_documents[
            "registration_documents_ready"
        ]:
            missing_labels = ", ".join(
                item["label"]
                for item in registration_documents[
                    "missing_documents"
                ]
            )

            raise ValidationError(
                "Registration documents are still missing: "
                f"{missing_labels}."
            )

        sale_rta_exists = (
            RTARecord.objects
            .filter(
                quote=progression.quote,
                record_type=RTARecord.RecordType.SALE,
            )
            .exists()
        )

        if not sale_rta_exists:
            raise ValidationError(
                "Sale RTA must be saved before "
                "Registration can be completed."
            )

        balance_settled = _balance_sheet_is_settled(
            quote=progression.quote,
        )

        # ---------------------------------------------
        # Balance Sheet settled
        # ---------------------------------------------

        if balance_settled:
            progression.current_stage = (
                Progression.Stage.DELIVERY_VIDEO
            )

        # ---------------------------------------------
        # Balance Sheet unsettled
        # ---------------------------------------------

        else:
            # Only Master can override the Balance Sheet gate.
            if override_balance_gate:
                if user.role != "MASTER":
                    raise ValidationError(
                        "Only Master can override the "
                        "Balance Sheet registration gate."
                    )

                if (
                    override_reason is None
                    or not override_reason.strip()
                ):
                    raise ValidationError(
                        "A reason is required when "
                        "overriding the Balance Sheet gate."
                    )

                previous_status = progression.status
                previous_stage = progression.current_stage

                progression.current_stage = (
                    Progression.Stage.DELIVERY_VIDEO
                )

                progression.save(
                    update_fields=[
                        "current_stage",
                        "updated_at",
                    ]
                )

                ProgressionOverrideAudit.objects.create(
                    progression=progression,
                    quote=progression.quote,
                    acted_by=user,
                    action="balance_sheet_registration_override",
                    reason=override_reason.strip(),
                    previous_status=previous_status,
                    new_status=progression.status,
                    previous_stage=previous_stage,
                    new_stage=progression.current_stage,
                )

                return progression

            raise ValidationError(
                "Balance Sheet must be settled before "
                "Registration can proceed."
            )

    # -------------------------------------------------
    # DELIVERY VIDEO
    #
    # Completion integration will be implemented here.
    # -------------------------------------------------

    elif current_stage == Progression.Stage.DELIVERY_VIDEO:
        # -------------------------------------------------
        # DELIVERY VIDEO → COMPLETED
        #
        # Final completion:
        # 1. Resolve the authoritative vehicle.
        # 2. Lock the vehicle for concurrency safety.
        # 3. Move vehicle Booked → Sold through InventoryService.
        # 4. Mark Progression Completed.
        # 5. Record completed_at.
        #
        # No independent financial/accounting record is
        # created here. Existing financial sources remain
        # authoritative.
        # -------------------------------------------------

    # -------------------------------------------------
    # DELIVERY DOCUMENT GATE
    # -------------------------------------------------
        if not Proforma.objects.filter(
            quote=progression.quote
        ).exists():
            raise ValidationError(
                "Proforma must be created before "
                "Delivery Video can be completed."
            )

        if not DeliveryNote.objects.filter(
            quote=progression.quote
        ).exists():
            raise ValidationError(
                "Delivery Note must be created before "
                "Delivery Video can be completed."
            )

        if progression.source_type == Progression.SourceType.FINANCE:
            if progression.bank_loan is None:
                raise ValidationError(
                    "Bank Loan source is required before Progression completion."
                )

            car = progression.bank_loan.car

        elif progression.source_type == Progression.SourceType.CASH:
            if progression.cash_deal is None:
                raise ValidationError(
                    "Cash Deal source is required before Progression completion."
                )

            car = progression.cash_deal.car

        else:
            raise ValidationError(
                "Invalid Progression source type."
            )

        if car is None:
            raise ValidationError(
                "Vehicle is required before Progression can be completed."
            )

        car = (
            Car.objects
            .select_for_update()
            .get(pk=car.pk)
        )

        if car.status not in {
            Car.Status.BOOKED,
            Car.Status.SOLD,
        }:
            raise ValidationError(
                f"Vehicle must be Booked before completion. "
                f"Current status: {car.status}."
            )

        if car.status == Car.Status.BOOKED:
            InventoryService.update_car_status(
                car=car,
                new_status=Car.Status.SOLD,
            )

        if progression.quote.status == Quote.Status.BOOKED:
            progression.quote.status = Quote.Status.SOLD
            progression.quote.save(
                update_fields=[
                    "status",
                    "updated_at",
                ]
            )

        progression.status = Progression.Status.COMPLETED
        progression.current_stage = Progression.Stage.COMPLETED
        progression.completed_at = timezone.now()

    # -------------------------------------------------
    # COMPLETED
    # -------------------------------------------------

    elif current_stage == Progression.Stage.COMPLETED:
        raise ValidationError(
            "Progression is already completed."
        )

    # -------------------------------------------------
    # UNKNOWN STAGE
    # -------------------------------------------------

    else:
        raise ValidationError(
            "Invalid Progression stage."
        )

    # -------------------------------------------------
    # Persist the stage change.
    # -------------------------------------------------

    progression.save(
        update_fields=[
            "status",
            "current_stage",
            "completed_at",
            "updated_at",
        ]
    )

    return progression