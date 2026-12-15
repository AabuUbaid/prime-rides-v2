from .models import (Car, CarImage, CarExpense, VehicleDocument,)
from django.shortcuts import get_object_or_404
from django.db.models import (
    Max,
    Count,
    Sum,
    Avg,
    Q,
    F,
    Value,
    DecimalField,
    Exists,
    OuterRef,
    Case,
    When,
    BooleanField,
)
from django.db.models.functions import Coalesce

from django.db.models import (
    Sum,
    Avg,
    Count,
)
from django.db.models import Sum
from datetime import timedelta
from django.utils import timezone


class InventorySelector:

    @staticmethod
    def list_cars(
        *,
        search=None,
        status=None,
        source=None,
        make=None,
        supplier=None,
        year=None,
        age=None,
        aged_90_plus=None,
        highlight_public=None,
        min_price=None,
        max_price=None,
        min_mileage=None,
        max_mileage=None,
        vehicle_type=None,
        branch=None,
        ordering="-created_at",
    ):

        vehicle_documents = VehicleDocument.objects.filter(
            car=OuterRef("pk"),
            is_archived=False,
        )

        queryset = (
            Car.objects
            .annotate(
                stock_expenses_total=Coalesce(
                    Sum("expenses__amount"),
                    Value(0),
                    output_field=DecimalField(
                        max_digits=12,
                        decimal_places=2,
                    ),
                ),
                                has_possession_document=Exists(
                    vehicle_documents.filter(
                        document_type=VehicleDocument.DocumentType.POSSESSION,
                    )
                ),

                has_invoice_document=Exists(
                    vehicle_documents.filter(
                        document_type=VehicleDocument.DocumentType.INVOICE,
                    )
                ),

                has_legacy_possession_certificate=Case(
                    When(
                        Q(possession_certificate__isnull=False)
                        & ~Q(possession_certificate=""),
                        then=Value(True),
                    ),
                    default=Value(False),
                    output_field=BooleanField(),
                ),
            )
            .prefetch_related("images")
        )

        if search:

            queryset = queryset.filter(
                Q(stock_id__icontains=search) |
                Q(make__icontains=search) |
                Q(model__icontains=search) |
                Q(variant__icontains=search) |
                Q(supplier__icontains=search) |
                Q(chassis_number__icontains=search) |
                Q(engine_number__icontains=search)
            )
            
        age = age
        aged_90_plus = aged_90_plus

        if age is not None:
            cutoff_date = timezone.localdate() - timedelta(days=age)

            queryset = queryset.filter(
                created_at__date__lte=cutoff_date
            )

        if aged_90_plus is True:
            cutoff_date = timezone.localdate() - timedelta(days=90)

            queryset = queryset.filter(
                created_at__date__lte=cutoff_date
            )

        if status:

            queryset = queryset.filter(
                status=status,
            )

        if make:
            
            queryset = queryset.filter(
                make__iexact=make,
            )
                
        if vehicle_type:

            queryset = queryset.filter(
                vehicle_type__iexact=vehicle_type,
            )
            
        if branch is not None:
            queryset = queryset.filter(branch_id=branch)
            
        if source:

            queryset = queryset.filter(
                source=source,
            )

        if supplier:

            queryset = queryset.filter(
                supplier__icontains=supplier,
            )

        if year:

            queryset = queryset.filter(
                year=year,
            )

        if highlight_public is not None:

            highlight = (
                str(highlight_public).lower() == "true"
            )

            queryset = queryset.filter(
                highlight_public=highlight,
            )

        if min_price:

            queryset = queryset.filter(
                asking_price__gte=min_price,
            )

        if max_price:

            queryset = queryset.filter(
                asking_price__lte=max_price,
            )

        if min_mileage:

            queryset = queryset.filter(
                mileage__gte=min_mileage,
            )

        if max_mileage:

            queryset = queryset.filter(
                mileage__lte=max_mileage,
            )

        return queryset.order_by(ordering)

    @staticmethod
    def get_expense_by_id(expense_id):
        return get_object_or_404(
            CarExpense,
           id=expense_id,
        )

    @staticmethod
    def get_car_by_id(car_id):
        return get_object_or_404(
            Car.objects.prefetch_related(
                "images",
                "expenses",
            ),
            id=car_id,
        )
        
    @staticmethod
    def get_sale_details(car):
        if car.status != Car.Status.SOLD:
            return None

        from quotes.models import Quote
        from finance.models import BankLoan, CashDeal
        from progression.models import Progression

        # 1. Prefer a completed Progression linked to this vehicle
        progression = (
            Progression.objects
            .select_related(
                "quote",
                "quote__customer",
                "quote__salesperson",
                "quote__emi_sheet",
                "bank_loan",
                "cash_deal",
            )
            .filter(
                Q(quote__car=car)
                | Q(bank_loan__car=car)
                | Q(cash_deal__car=car)
                | Q(quote__vehicle_stock_id=car.stock_id)
            )
            .order_by("-completed_at", "-updated_at")
            .first()
        )

        quote = progression.quote if progression else None

        # 2. Fallback: find the authoritative Quote for this vehicle
        if quote is None:
            quote = (
                Quote.objects
                .select_related("customer", "salesperson", "emi_sheet")
                .filter(
                    Q(car=car)
                    | Q(emi_sheet__car=car)
                    | Q(vehicle_stock_id=car.stock_id)
                )
                .exclude(status__in=[Quote.Status.CANCELLED, Quote.Status.DRAFT])
                .order_by(
                    Case(
                        When(status=Quote.Status.SOLD, then=Value(0)),
                        When(status=Quote.Status.BOOKED, then=Value(1)),
                        default=Value(2),
                    ),
                    "-updated_at",
                )
                .first()
            )

        if quote is None:
            return {
                "has_deal_record": False,
                "sold_at": car.updated_at,
            }

        bank_loan = (
            progression.bank_loan
            if progression and progression.bank_loan_id
            else (
                BankLoan.objects
                .filter(quote=quote)
                .order_by(
                    Case(
                        When(status=BankLoan.Status.APPROVED, then=Value(0)),
                        default=Value(1),
                    ),
                    "-updated_at",
                )
                .first()
            )
        )

        cash_deal = (
            progression.cash_deal
            if progression and progression.cash_deal_id
            else CashDeal.objects.filter(quote=quote).first()
        )

        salesperson = quote.salesperson
        salesperson_name = None
        if salesperson:
            full_name = f"{salesperson.first_name} {salesperson.last_name}".strip()
            salesperson_name = full_name or salesperson.email

        if quote.payment_method == Quote.PaymentMethod.CASH and cash_deal:
            selling_price = cash_deal.selling_price
        elif bank_loan and bank_loan.selling_price is not None:
            selling_price = bank_loan.selling_price
        else:
            selling_price = quote.price

        delivery_note = getattr(quote, "delivery_note", None)
        proforma = getattr(quote, "proforma", None)
        insurance = getattr(quote, "insurance", None)

        sold_at = (
            (progression.completed_at if progression else None)
            or quote.updated_at
            or car.updated_at
        )

        return {
            "has_deal_record": True,
            "sold_at": sold_at,
            "quote_id": quote.id,
            "quote_number": quote.quote_number,
            "quote_status": quote.status,
            "payment_method": quote.payment_method,
            "selling_price": selling_price,
            "customer_id": quote.customer_id,
            "customer_name": (
                quote.customer.customer_name
                if quote.customer
                else quote.customer_name
            ),
            "customer_mobile": (
                quote.customer.phone_number
                if quote.customer
                else quote.customer_mobile
            ),
            "salesperson_name": salesperson_name,
            "bank_loan": (
                {
                    "id": bank_loan.id,
                    "bank_name": bank_loan.bank_name,
                    "status": bank_loan.status,
                    "requested_finance": bank_loan.requested_finance,
                    "approved_finance": bank_loan.approved_finance,
                    "down_payment": quote.down_payment,
                }
                if bank_loan
                else None
            ),
            "cash_deal": (
                {
                    "id": cash_deal.id,
                    "status": cash_deal.status,
                    "advance_amount": cash_deal.advance_amount,
                    "balance_amount": cash_deal.balance_amount,
                }
                if cash_deal
                else None
            ),
            "progression_id": progression.id if progression else None,
            "registration_emirate": (
                progression.registration_emirate if progression else None
            ),
            "delivery_note_id": delivery_note.id if delivery_note else None,
            "proforma_id": proforma.id if proforma else None,
            "insurance_id": insurance.id if insurance else None,
        }

    # @staticmethod
    # def get_car_images(car):
    #     return (
    #         CarImage.objects
    #         .filter(car=car)
    #         .order_by("-is_cover", "id")
    #     )

    @staticmethod
    def get_image_by_id(image_id):
        return get_object_or_404(
            CarImage,
            id=image_id,
        )


    @staticmethod
    def dashboard_summary():
        vehicle_stats = Car.objects.aggregate(
            total_vehicles=Count("id"),
            available=Count(
                "id",
                filter=Q(status=Car.Status.AVAILABLE),
            ),
            reserved=Count(
                "id",
                filter=Q(status=Car.Status.RESERVED),
            ),
            sold=Count(
                "id",
                filter=Q(status=Car.Status.SOLD),
            ),
            upcoming=Count(
                "id",
                filter=Q(status=Car.Status.UPCOMING),
            ),
            in_house=Count(
                "id",
                filter=Q(status=Car.Status.IN_HOUSE),
            ),
            in_service=Count(
                "id",
                filter=Q(status=Car.Status.IN_SERVICE),
            ),
            highlighted_vehicles=Count(
                "id",
                filter=Q(highlight_public=True),
            ),
            inventory_value=Sum("asking_price"),
            average_purchase_cost=Avg("purchase_cost"),
            average_asking_price=Avg("asking_price"),
        )

        latest_vehicles = (
            Car.objects
            .order_by("-created_at")[:12]
        )

        expense_stats = CarExpense.objects.aggregate(
            total_expenses=Sum("amount")
        )

        return {
            **vehicle_stats,

            "total_expenses": expense_stats["total_expenses"] or 0,

            "latest_vehicles": [
                {
                    "id": str(car.id),
                    "stock_id": car.stock_id,
                    "year": car.year,
                    "make": car.make,
                    "model": car.model,
                    "variant": car.variant,
                    "status": car.status,
                    "asking_price": car.asking_price or 0,
                    "created_at": car.created_at,
                }
                for car in latest_vehicles
            ],
        }

    @staticmethod
    def get_expense_summary(car):

        total_expenses = (
            car.expenses.aggregate(
                total=Sum("amount"),
            )["total"]
            or 0
        )

        purchase_cost = car.purchase_cost or 0

        return {
            "expense_count": car.expenses.count(),
            "total_expenses": total_expenses,
            "net_cost": purchase_cost + total_expenses,
        }

    @staticmethod
    def get_car_images(car):

        return (
            CarImage.objects
            .filter(
                car=car,
            )
            .order_by(
                "display_order",
                "id",
            )
        )

    @staticmethod
    def get_images_by_ids(image_ids):

        return (
            CarImage.objects
            .filter(
                id__in=image_ids,
            )
        )
    
    @staticmethod
    def get_cars_by_ids(vehicle_ids):

        return (
            Car.objects.filter(
                id__in=vehicle_ids,
            )
        )