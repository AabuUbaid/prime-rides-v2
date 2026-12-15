from rest_framework import serializers

from django.db.models import Q

from .services import normalize_phone_number

from .models import Customer, CustomerDocument
from quotes.models import Quote


class CustomerDocumentSerializer(
    serializers.ModelSerializer
):
    class Meta:
        model = CustomerDocument

        fields = (
            "id",
            "category",
            "document",
            "created_at",
            "updated_at",
        )

        read_only_fields = (
            "id",
            "created_at",
            "updated_at",
        )


class CustomerDocumentCreateSerializer(
    serializers.ModelSerializer
):
    class Meta:
        model = CustomerDocument

        fields = (
            "category",
            "document",
        )

    def validate(self, attrs):
        customer = self.context.get("customer")

        if (
            attrs.get("category")
            == CustomerDocument.Category.COMPANY_TRADE_LICENSE
        ):
            if (
                customer is None
                or customer.customer_type != Customer.CustomerType.COMPANY
            ):
                raise serializers.ValidationError(
                    {
                        "category": (
                            "Company Trade License can only be uploaded "
                            "for company customers."
                        )
                    }
                )

        return attrs
    def validate_document(
        self,
        value,
    ):
        allowed_extensions = {
            ".pdf",
            ".jpg",
            ".jpeg",
            ".png",
        }

        name = value.name.lower()

        if not any(
            name.endswith(extension)
            for extension in allowed_extensions
        ):
            raise serializers.ValidationError(
                "Only PDF, JPG, JPEG, and PNG files are supported."
            )

        max_size = 10 * 1024 * 1024

        if value.size > max_size:
            raise serializers.ValidationError(
                "Document size must not exceed 10 MB."
            )

        return value


class CustomerCreateSerializer(
    serializers.Serializer
):
    customer_name = serializers.CharField(
        max_length=255,
    )

    phone_number = serializers.CharField(
        max_length=30,
    )
    
    emirates_id_number = serializers.CharField(
        max_length=50,
        required=False,
        allow_blank=True,
    )

    email = serializers.EmailField(
        required=False,
        allow_blank=True,
    )

    documents = CustomerDocumentCreateSerializer(
        many=True,
        required=False,
    )
    customer_type = serializers.ChoiceField(
        choices=Customer.CustomerType.choices,
        required=False,
        default=Customer.CustomerType.INDIVIDUAL,
    )

    company_name = serializers.CharField(
        max_length=255,
        required=False,
        allow_blank=True,
    )

    trn = serializers.CharField(
        max_length=100,
        required=False,
        allow_blank=True,
    )

    trade_license_number = serializers.CharField(
        max_length=100,
        required=False,
        allow_blank=True,
    )

    def validate_customer_name(
        self,
        value,
    ):
        value = value.strip()

        if not value:
            raise serializers.ValidationError(
                "Customer name is required."
            )

        return value

    def validate_phone_number(self, value):
        return normalize_phone_number(value)
    def validate(self, attrs):
        customer_type = attrs.get(
            "customer_type",
            Customer.CustomerType.INDIVIDUAL,
        )

        company_name = attrs.get(
            "company_name",
            "",
        ).strip()

        trn = attrs.get(
            "trn",
            "",
        ).strip()

        trade_license_number = attrs.get(
            "trade_license_number",
            "",
        ).strip()

        if customer_type == Customer.CustomerType.COMPANY:
            if not company_name:
                raise serializers.ValidationError(
                    {
                        "company_name": (
                            "Company name is required for company customers."
                        )
                    }
                )

            if not trn:
                raise serializers.ValidationError(
                    {
                        "trn": (
                            "TRN is required for company customers."
                        )
                    }
                )

            if not trade_license_number:
                raise serializers.ValidationError(
                    {
                        "trade_license_number": (
                            "Trade licence number is required "
                            "for company customers."
                        )
                    }
                )

        attrs["company_name"] = company_name
        attrs["trn"] = trn
        attrs["trade_license_number"] = trade_license_number

        return attrs


class CustomerUpdateSerializer(
    serializers.Serializer
):
    customer_name = serializers.CharField(
        max_length=255,
        required=False,
    )

    phone_number = serializers.CharField(
        max_length=30,
        required=False,
    )
    
    emirates_id_number = serializers.CharField(
        max_length=50,
        required=False,
        allow_blank=True,
    )

    email = serializers.EmailField(
        required=False,
        allow_blank=True,
    )
    customer_type = serializers.ChoiceField(
        choices=Customer.CustomerType.choices,
        required=False,
    )

    company_name = serializers.CharField(
        max_length=255,
        required=False,
        allow_blank=True,
    )

    trn = serializers.CharField(
        max_length=100,
        required=False,
        allow_blank=True,
    )

    trade_license_number = serializers.CharField(
        max_length=100,
        required=False,
        allow_blank=True,
    )
    
    def validate_phone_number(self, value):
        return normalize_phone_number(value)
    
    def validate(self, attrs):
        customer_type = attrs.get(
            "customer_type",
            getattr(
                self.instance,
                "customer_type",
                Customer.CustomerType.INDIVIDUAL,
            ),
        )

        company_name = attrs.get(
            "company_name",
            getattr(self.instance, "company_name", ""),
        ).strip()

        trn = attrs.get(
            "trn",
            getattr(self.instance, "trn", ""),
        ).strip()

        trade_license_number = attrs.get(
            "trade_license_number",
            getattr(
                self.instance,
                "trade_license_number",
                "",
            ),
        ).strip()

        if customer_type == Customer.CustomerType.COMPANY:
            if not company_name:
                raise serializers.ValidationError(
                    {
                        "company_name": (
                            "Company name is required for company customers."
                        )
                    }
                )

            if not trn:
                raise serializers.ValidationError(
                    {
                        "trn": (
                            "TRN is required for company customers."
                        )
                    }
                )

            if not trade_license_number:
                raise serializers.ValidationError(
                    {
                        "trade_license_number": (
                            "Trade license number is required "
                            "for company customers."
                        )
                    }
                )

        attrs["company_name"] = company_name
        attrs["trn"] = trn
        attrs["trade_license_number"] = trade_license_number

        return attrs


class CustomerListSerializer(
    serializers.ModelSerializer
):
    agent_id = serializers.UUIDField(
        source="agent.id",
        read_only=True,
    )

    class Meta:
        model = Customer

        fields = (
            "id",
            "customer_type",
            "customer_name",
            "company_name",
            "trn",
            "trade_license_number",
            "phone_number",
            "emirates_id_number",
            "email",
            "agent_id",
            "created_at",
            "updated_at",
        )

        read_only_fields = fields


class CustomerQuoteSerializer(
    serializers.ModelSerializer
):
    class Meta:
        model = Quote

        fields = (
            "id",
            "quote_number",
            "status",
            "price",
            "payment_method",
            "down_payment",
            "extra_down_payment",
            "vehicle_stock_id",
            "vehicle_make",
            "vehicle_model",
            "vehicle_year",
            "created_at",
        )

        read_only_fields = fields


class CustomerDetailSerializer(
    serializers.ModelSerializer
):
    agent_id = serializers.UUIDField(
        source="agent.id",
        read_only=True,
    )

    documents = CustomerDocumentSerializer(
        many=True,
        read_only=True,
    )

    quotes = CustomerQuoteSerializer(
        many=True,
        read_only=True,
    )

    purchased_vehicles = serializers.SerializerMethodField()
    emi_sheets = serializers.SerializerMethodField()
    insurances = serializers.SerializerMethodField()

    def get_purchased_vehicles(self, obj):
        from finance.models import BankLoan, CashDeal
        from progression.models import Progression

        sold_quotes = (
            Quote.objects
            .select_related("car", "salesperson", "emi_sheet", "emi_sheet__car")
            .filter(customer=obj)
            .filter(
                Q(status=Quote.Status.SOLD)
                | Q(car__status="sold")
                | Q(emi_sheet__car__status="sold")
                | Q(progression__status=Progression.Status.COMPLETED)
            )
            .distinct()
            .order_by("-updated_at")
        )

        results = []

        for quote in sold_quotes:
            progression = getattr(quote, "progression", None)
            car = quote.car or (
                quote.emi_sheet.car if quote.emi_sheet_id else None
            )

            bank_loan = (
                progression.bank_loan
                if progression and progression.bank_loan_id
                else (
                    BankLoan.objects
                    .filter(quote=quote)
                    .order_by("-updated_at")
                    .first()
                )
            )

            cash_deal = (
                progression.cash_deal
                if progression and progression.cash_deal_id
                else CashDeal.objects.filter(quote=quote).first()
            )

            if car is None and bank_loan and bank_loan.car_id:
                car = bank_loan.car
            if car is None and cash_deal and cash_deal.car_id:
                car = cash_deal.car

            if quote.payment_method == Quote.PaymentMethod.CASH and cash_deal:
                selling_price = cash_deal.selling_price
            elif bank_loan and bank_loan.selling_price is not None:
                selling_price = bank_loan.selling_price
            else:
                selling_price = quote.price

            salesperson_name = None
            if quote.salesperson:
                full_name = (
                    f"{quote.salesperson.first_name} "
                    f"{quote.salesperson.last_name}"
                ).strip()
                salesperson_name = full_name or quote.salesperson.email

            results.append(
                {
                    "car_id": str(car.id) if car else None,
                    "vehicle_stock_id": (
                        car.stock_id if car else quote.vehicle_stock_id
                    ),
                    "vehicle_make": (
                        car.make if car else quote.vehicle_make
                    ),
                    "vehicle_model": (
                        car.model if car else quote.vehicle_model
                    ),
                    "vehicle_year": (
                        car.year if car else quote.vehicle_year
                    ),
                    "vehicle_chassis_number": (
                        car.chassis_number
                        if car
                        else quote.vehicle_chassis_number
                    ),
                    "quote_id": quote.id,
                    "quote_number": quote.quote_number,
                    "payment_method": quote.payment_method,
                    "bank_name": bank_loan.bank_name if bank_loan else None,
                    "selling_price": selling_price,
                    "salesperson_name": salesperson_name,
                    "progression_id": (
                        progression.id if progression else None
                    ),
                    "sold_at": (
                        (progression.completed_at if progression else None)
                        or quote.updated_at
                    ),
                }
            )

        return results

    def get_emi_sheets(self, obj):
        from finance.models import EmiSheet

        sheets = (
            EmiSheet.objects
            .filter(customer=obj)
            .order_by("-created_at")
        )

        return [
            {
                "id": sheet.id,
                "emi_number": sheet.emi_number,
                "vehicle_stock_id": sheet.vehicle_stock_id,
                "vehicle_make": sheet.vehicle_make,
                "vehicle_model": sheet.vehicle_model,
                "vehicle_year": sheet.vehicle_year,
                "bank_name": sheet.bank_name,
                "vehicle_price": sheet.vehicle_price,
                "finance_amount": sheet.finance_amount,
                "monthly_emi": sheet.monthly_emi,
                "tenure_years": sheet.tenure_years,
                "status": sheet.status,
                "created_at": sheet.created_at,
            }
            for sheet in sheets
        ]

    def get_insurances(self, obj):
        from insurance.models import Insurance

        records = (
            Insurance.objects
            .filter(Q(customer=obj) | Q(quote__customer=obj))
            .distinct()
            .order_by("-created_at")
        )

        return [
            {
                "id": record.id,
                "source_type": record.source_type,
                "quote_id": record.quote_id,
                "vehicle_make": record.vehicle_make,
                "vehicle_model": record.vehicle_model,
                "vehicle_year": record.vehicle_year,
                "vehicle_chassis_number": record.vehicle_chassis_number,
                "payment_method": record.payment_method,
                "application_status": record.application_status,
                "policy_number": record.policy_number,
                "expiry_date": record.expiry_date,
                "renewal_status": record.renewal_status,
                "created_at": record.created_at,
            }
            for record in records
        ]

    class Meta:
        model = Customer

        fields = (
            "id",
            "customer_name",
            "phone_number",
            "emirates_id_number",
            "email",
            "agent_id",
            "documents",
            "quotes",
            "purchased_vehicles",
            "emi_sheets",
            "insurances",
            "customer_type",
            "company_name",
            "trn",
            "trade_license_number",
            "created_at",
            "updated_at",
        )

        read_only_fields = fields