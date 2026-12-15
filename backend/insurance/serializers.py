from rest_framework import serializers

from .models import Insurance, InsurancePolicy
from .services import get_policy_expiry_info


class InsurancePolicySerializer(serializers.ModelSerializer):
    class Meta:
        model = InsurancePolicy
        fields = [
            "id",
            "cycle_number",
            "policy_number",
            "start_date",
            "expiry_date",
            "is_active",
            "created_at",
            "updated_at",
        ]

        read_only_fields = [
            "id",
            "cycle_number",
            "policy_number",
            "start_date",
            "expiry_date",
            "is_active",
            "created_at",
            "updated_at",
        ]


class InsuranceSerializer(serializers.ModelSerializer):
    days_remaining = serializers.SerializerMethodField()
    expiry_status = serializers.SerializerMethodField()
    policy_cycles = InsurancePolicySerializer(
        many=True,
        read_only=True,
    )

    class Meta:
        model = Insurance
        fields = [
            "id",
            "quote",
            "bank_loan",
            "cash_deal",
            "customer_name",
            "customer_mobile",
            "vehicle_stock_id",
            "vehicle_make",
            "vehicle_model",
            "vehicle_year",
            "vehicle_colour",
            "vehicle_chassis_number",
            "vehicle_engine_number",
            "vehicle_mileage",
            "payment_method",
            "application_status",
            "policy_number",
            "expiry_date",
            "days_remaining",
            "expiry_status",
            "renewal_status",
            "policy_cycles",
            "remark",
            "created_by",
            "created_at",
            "updated_at",
            "source_type",
            "customer"
        ]

        read_only_fields = [
            "id",
            "quote",
            "bank_loan",
            "cash_deal",
            "customer_name",
            "customer_mobile",
            "vehicle_stock_id",
            "vehicle_make",
            "vehicle_model",
            "vehicle_year",
            "vehicle_colour",
            "vehicle_chassis_number",
            "vehicle_engine_number",
            "vehicle_mileage",
            "payment_method",
            "days_remaining",
            "expiry_status",
            "policy_cycles",
            "renewal_status",
            "created_by",
            "created_at",
            "updated_at",
            "source_type",
            "customer"
        ]

    def get_days_remaining(self, obj):
        if not obj.expiry_date:
            return None

        return get_policy_expiry_info(
            insurance=obj,
        )["days_remaining"]


    def get_expiry_status(self, obj):
        if not obj.expiry_date:
            return None

        return get_policy_expiry_info(
            insurance=obj,
        )["expiry_status"]
        
        
class StandaloneInsuranceCreateSerializer(serializers.Serializer):
    customer_name = serializers.CharField(max_length=255)
    customer_mobile = serializers.CharField(max_length=30)
    customer_email = serializers.EmailField(required=False, allow_blank=True, default="")

    vehicle_make = serializers.CharField(max_length=100, required=False, allow_blank=True, default="")
    vehicle_model = serializers.CharField(max_length=100, required=False, allow_blank=True, default="")
    vehicle_year = serializers.IntegerField(required=False, allow_null=True)
    vehicle_colour = serializers.CharField(max_length=50, required=False, allow_blank=True, default="")
    vehicle_chassis_number = serializers.CharField(max_length=100, required=False, allow_blank=True, default="")
    vehicle_engine_number = serializers.CharField(max_length=100, required=False, allow_blank=True, default="")
    vehicle_mileage = serializers.IntegerField(required=False, allow_null=True)

    payment_method = serializers.CharField(max_length=30, required=False, allow_blank=True, default="External")
    application_status = serializers.ChoiceField(
        choices=Insurance.ApplicationStatus.choices,
        required=False,
        default=Insurance.ApplicationStatus.APPLIED,
    )
    policy_number = serializers.CharField(max_length=100, required=False, allow_blank=True, default="")
    expiry_date = serializers.DateField(required=False, allow_null=True)
    remark = serializers.CharField(required=False, allow_blank=True, default="")