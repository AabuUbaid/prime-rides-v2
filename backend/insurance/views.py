
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models import Case, DateField, F, IntegerField, Q, Value, When
from django.utils import timezone

from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView
from config.pagination import StandardResultsSetPagination

from accounts.permissions import IsMasterOrAdmin
from quotes.models import Quote

from .models import Insurance
from .serializers import (
    InsuranceSerializer,
    StandaloneInsuranceCreateSerializer,
)
from .services import (
    approve_new_insurance,
    bulk_import_insurances,
    create_insurance,
    create_standalone_insurance,
    start_insurance_renewal,
    update_insurance_remark,
    update_insurance_renewal_status,
    update_insurance_status,
)


class InsuranceCreateAPIView(APIView):
    permission_classes = [IsMasterOrAdmin]

    def post(self, request, quote_id):
        try:
            quote = Quote.objects.get(pk=quote_id)

            insurance = create_insurance(
                quote=quote,
                user=request.user,
            )

            return Response(
                {
                    "success": True,
                    "message": "Insurance created successfully.",
                    "data": InsuranceSerializer(insurance).data,
                },
                status=status.HTTP_201_CREATED,
            )

        except Quote.DoesNotExist:
            return Response(
                {
                    "success": False,
                    "message": "Quote not found.",
                },
                status=status.HTTP_404_NOT_FOUND,
            )

        except DjangoValidationError as exc:
            return Response(
                {
                    "success": False,
                    "message": (
                        exc.messages[0]
                        if getattr(exc, "messages", None)
                        else str(exc)
                    ),
                },
                status=status.HTTP_400_BAD_REQUEST,
            )


class InsuranceStatusUpdateAPIView(APIView):
    permission_classes = [IsMasterOrAdmin]

    def patch(self, request, pk):
        try:
            insurance = Insurance.objects.get(pk=pk)

            application_status = request.data.get(
                "application_status"
            )

            if application_status:
                insurance = update_insurance_status(
                    insurance=insurance,
                    application_status=application_status,
                    policy_number=request.data.get("policy_number"),
                    expiry_date=request.data.get("expiry_date"),
                )

            if "remark" in request.data:
                insurance = update_insurance_remark(
                    insurance=insurance,
                    remark=request.data.get("remark"),
                )

            return Response(
                {
                    "success": True,
                    "message": "Insurance status updated successfully.",
                    "data": InsuranceSerializer(insurance).data,
                },
                status=status.HTTP_200_OK,
            )

        except Insurance.DoesNotExist:
            return Response(
                {
                    "success": False,
                    "message": "Insurance not found.",
                },
                status=status.HTTP_404_NOT_FOUND,
            )

        except DjangoValidationError as exc:
            return Response(
                {
                    "success": False,
                    "message": (
                        exc.messages[0]
                        if getattr(exc, "messages", None)
                        else str(exc)
                    ),
                },
                status=status.HTTP_400_BAD_REQUEST,
            )


class InsuranceListAPIView(APIView):
    permission_classes = [IsMasterOrAdmin]

    def get(self, request):
        insurances = (
            Insurance.objects
            .select_related(
                "quote",
                "bank_loan",
                "cash_deal",
            )
            .prefetch_related("policy_cycles")
        )

        quote_id = request.query_params.get("quote_id")
        source_type = request.query_params.get("source_type", "").strip()
        search = request.query_params.get("search", "").strip()
        application_status = request.query_params.get(
            "application_status"
        )

        if quote_id:
            insurances = insurances.filter(
                quote_id=quote_id
            )

        if source_type:
            insurances = insurances.filter(
                source_type=source_type
            )

        if application_status:
            insurances = insurances.filter(
                application_status=application_status
            )

        if search:
            insurances = insurances.filter(
                Q(quote__quote_number__icontains=search)
                | Q(customer_name__icontains=search)
                | Q(customer_mobile__icontains=search)
                | Q(policy_number__icontains=search)
                | Q(vehicle_stock_id__icontains=search)
                | Q(vehicle_make__icontains=search)
                | Q(vehicle_model__icontains=search)
                | Q(vehicle_colour__icontains=search)
                | Q(vehicle_chassis_number__icontains=search)
                | Q(vehicle_engine_number__icontains=search)
            )

        today = timezone.localdate()
        insurances = insurances.annotate(
            expiry_priority=Case(
                When(expiry_date__gte=today, then=Value(0)),
                When(expiry_date__lt=today, then=Value(1)),
                default=Value(2),
                output_field=IntegerField(),
            ),
            upcoming_expiry_date=Case(
                When(expiry_date__gte=today, then=F("expiry_date")),
                default=Value(None),
                output_field=DateField(),
            ),
            expired_expiry_date=Case(
                When(expiry_date__lt=today, then=F("expiry_date")),
                default=Value(None),
                output_field=DateField(),
            ),
        ).order_by(
            "expiry_priority",
            F("upcoming_expiry_date").asc(nulls_last=True),
            F("expired_expiry_date").desc(nulls_last=True),
            "-created_at",
            "-id",
        )

        paginator = StandardResultsSetPagination()
        page = paginator.paginate_queryset(insurances, request, view=self)

        response = paginator.get_paginated_response(
            InsuranceSerializer(page, many=True).data,
        )
        response.status_code = status.HTTP_200_OK
        return response


class InsuranceDetailAPIView(APIView):
    permission_classes = [IsMasterOrAdmin]

    def get(self, request, pk):
        try:
            insurance = (
                Insurance.objects
                .select_related(
                    "quote",
                    "bank_loan",
                    "cash_deal",
                )
                .get(pk=pk)
            )

            return Response(
                {
                    "success": True,
                    "data": InsuranceSerializer(insurance).data,
                },
                status=status.HTTP_200_OK,
            )

        except Insurance.DoesNotExist:
            return Response(
                {
                    "success": False,
                    "message": "Insurance not found.",
                },
                status=status.HTTP_404_NOT_FOUND,
            )


class InsuranceRenewalStartAPIView(APIView):
    permission_classes = [IsMasterOrAdmin]

    def post(self, request, pk):
        try:
            insurance = Insurance.objects.get(pk=pk)

            insurance = start_insurance_renewal(
                insurance=insurance,
            )

            return Response(
                {
                    "success": True,
                    "message": "Insurance renewal started successfully.",
                    "data": InsuranceSerializer(insurance).data,
                },
                status=status.HTTP_200_OK,
            )

        except Insurance.DoesNotExist:
            return Response(
                {
                    "success": False,
                    "message": "Insurance not found.",
                },
                status=status.HTTP_404_NOT_FOUND,
            )

        except DjangoValidationError as exc:
            return Response(
                {
                    "success": False,
                    "message": (
                        exc.messages[0]
                        if getattr(exc, "messages", None)
                        else str(exc)
                    ),
                },
                status=status.HTTP_400_BAD_REQUEST,
            )


class InsuranceRenewalStatusUpdateAPIView(APIView):
    permission_classes = [IsMasterOrAdmin]

    def patch(self, request, pk):
        try:
            insurance = Insurance.objects.get(pk=pk)

            renewal_status = request.data.get(
                "renewal_status"
            )

            if not renewal_status:
                return Response(
                    {
                        "success": False,
                        "message": "renewal_status is required.",
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

            insurance = update_insurance_renewal_status(
                insurance=insurance,
                renewal_status=renewal_status,
            )

            if "remark" in request.data:
                insurance = update_insurance_remark(
                    insurance=insurance,
                    remark=request.data.get("remark"),
                )

            return Response(
                {
                    "success": True,
                    "message": (
                        "Insurance renewal status updated successfully."
                    ),
                    "data": InsuranceSerializer(insurance).data,
                },
                status=status.HTTP_200_OK,
            )

        except Insurance.DoesNotExist:
            return Response(
                {
                    "success": False,
                    "message": "Insurance not found.",
                },
                status=status.HTTP_404_NOT_FOUND,
            )

        except DjangoValidationError as exc:
            return Response(
                {
                    "success": False,
                    "message": (
                        exc.messages[0]
                        if getattr(exc, "messages", None)
                        else str(exc)
                    ),
                },
                status=status.HTTP_400_BAD_REQUEST,
            )


class InsuranceRenewalApproveAPIView(APIView):
    permission_classes = [IsMasterOrAdmin]

    def post(self, request, pk):
        try:
            insurance = Insurance.objects.get(pk=pk)

            new_policy = approve_new_insurance(
                insurance=insurance,
                policy_number=request.data.get("policy_number"),
                expiry_date=request.data.get("expiry_date"),
            )

            return Response(
                {
                    "success": True,
                    "message": "New Insurance approved successfully.",
                    "data": InsuranceSerializer(insurance).data,
                    "new_policy": {
                        "id": new_policy.id,
                        "cycle_number": new_policy.cycle_number,
                        "policy_number": new_policy.policy_number,
                        "start_date": new_policy.start_date,
                        "expiry_date": new_policy.expiry_date,
                        "is_active": new_policy.is_active,
                    },
                },
                status=status.HTTP_200_OK,
            )

        except Insurance.DoesNotExist:
            return Response(
                {
                    "success": False,
                    "message": "Insurance not found.",
                },
                status=status.HTTP_404_NOT_FOUND,
            )

        except DjangoValidationError as exc:
            return Response(
                {
                    "success": False,
                    "message": (
                        exc.messages[0]
                        if getattr(exc, "messages", None)
                        else str(exc)
                    ),
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
            
            
class StandaloneInsuranceCreateAPIView(APIView):
    permission_classes = [IsMasterOrAdmin]

    def post(self, request):
        serializer = StandaloneInsuranceCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        try:
            insurance = create_standalone_insurance(
                user=request.user,
                **serializer.validated_data,
            )
        except DjangoValidationError as exc:
            return Response(
                {
                    "success": False,
                    "message": (
                        exc.messages[0]
                        if getattr(exc, "messages", None)
                        else str(exc)
                    ),
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        return Response(
            {
                "success": True,
                "message": "Standalone Insurance record created successfully.",
                "data": InsuranceSerializer(insurance).data,
            },
            status=status.HTTP_201_CREATED,
        )


class InsuranceBulkImportAPIView(APIView):
    permission_classes = [IsMasterOrAdmin]

    def post(self, request):
        uploaded_file = request.FILES.get("file")
        if not uploaded_file:
            return Response(
                {
                    "success": False,
                    "message": "Please upload a CSV or Excel (.xlsx) file.",
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            result = bulk_import_insurances(
                uploaded_file=uploaded_file,
                user=request.user,
            )
        except DjangoValidationError as exc:
            return Response(
                {
                    "success": False,
                    "message": (
                        exc.messages[0]
                        if getattr(exc, "messages", None)
                        else str(exc)
                    ),
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        return Response(
            {
                "success": True,
                "message": (
                    f"Imported {result['created_count']} of "
                    f"{result['total_rows']} insurance records."
                ),
                "data": result,
            },
            status=status.HTTP_200_OK,
        )