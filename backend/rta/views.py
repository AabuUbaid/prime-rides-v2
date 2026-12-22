from django.http import FileResponse
from django.shortcuts import get_object_or_404
from .services import (
    create_rta_record,
    build_rta_document_data,
)
from rest_framework import generics, status
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from config.pagination import StandardResultsSetPagination

from accounts.permissions import IsMaster, IsMasterOrAdmin, IsNotAdmin

from .models import (
    RTARecord,
    RTADocument,
    RTATemplate,
)
from .serializers import (
    RTARecordSerializer,
    RTADocumentSerializer,
    RTATemplateSerializer,
    RTARecordDateUpdateSerializer
)
from .services import (
    create_rta_record,
    build_rta_document_data,
)


class RTARecordListCreateView(generics.ListCreateAPIView):
    queryset = RTARecord.objects.select_related(
        "quote",
        "car",
        "customer",
        "company",
        "branch",
    ).order_by("-created_at")

    serializer_class = RTARecordSerializer
    permission_classes = [IsAuthenticated]
    pagination_class = StandardResultsSetPagination

    def get_permissions(self):
        return [IsAuthenticated(), IsMasterOrAdmin()]

    def get_queryset(self):
        queryset = super().get_queryset()

        quote_id = self.request.query_params.get("quote_id")
        record_type = self.request.query_params.get("record_type")
        status = self.request.query_params.get("status")

        if quote_id:
            queryset = queryset.filter(quote_id=quote_id)

        if record_type:
            queryset = queryset.filter(record_type=record_type)

        if status:
            queryset = queryset.filter(status=status)

        return queryset

    def perform_create(self, serializer):
        quote = serializer.validated_data.get("quote")

        car = serializer.validated_data.get("car")
        customer = serializer.validated_data.get("customer")
        company = serializer.validated_data.get("company")
        branch = serializer.validated_data.get("branch")

        extra_fields = {
            key: value
            for key, value in serializer.validated_data.items()
            if key not in {
                "quote",
                "car",
                "customer",
                "company",
                "branch",
                "snapshot_data",
                "record_type",
            }
        }

        record = create_rta_record(
            record_type=serializer.validated_data["record_type"],
            quote=quote,
            user=self.request.user,
            car=car,
            customer=customer,
            company=company,
            branch=branch,
            **extra_fields,
        )

        serializer.instance = record


class RTAMasterUpdateView(generics.RetrieveUpdateAPIView):
    queryset = RTARecord.objects.select_related(
        "quote",
        "car",
        "customer",
        "company",
        "branch",
    )

    serializer_class = RTARecordSerializer
    permission_classes = [
        IsAuthenticated,
        IsMasterOrAdmin,
    ]

    def get_permissions(self):
        if self.request.method in {"PUT", "PATCH"}:
            return [IsAuthenticated(), IsMaster()]

        return [IsAuthenticated(), IsMasterOrAdmin()]
    
class RTARecordDateUpdateView(APIView):
    permission_classes = [
        IsAuthenticated,
        IsMasterOrAdmin,
    ]

    def patch(self, request, pk):
        rta_record = get_object_or_404(RTARecord, pk=pk)

        if rta_record.status == RTARecord.Status.CANCELLED:
            return Response(
                {
                    "success": False,
                    "message": "RTA date cannot be edited for a cancelled record.",
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        serializer = RTARecordDateUpdateSerializer(
            rta_record,
            data=request.data,
        )
        serializer.is_valid(raise_exception=True)

        rta_record.rta_date = serializer.validated_data["rta_date"]
        rta_record.save(update_fields=["rta_date", "updated_at"])

        return Response(
            {
                "success": True,
                "message": "RTA date updated successfully.",
                "data": RTARecordSerializer(rta_record).data,
            },
            status=status.HTTP_200_OK,
        )

class RTATemplateListCreateView(generics.ListCreateAPIView):
    queryset = RTATemplate.objects.select_related(
        "company",
    ).order_by(
        "company_id",
        "record_type",
    )

    serializer_class = RTATemplateSerializer
    permission_classes = [
        IsAuthenticated,
        IsMasterOrAdmin,
    ]

    def get_queryset(self):
        queryset = super().get_queryset()

        company_id = self.request.query_params.get("company_id")
        record_type = self.request.query_params.get("record_type")
        active_only = self.request.query_params.get("active")

        if company_id:
            queryset = queryset.filter(
                company_id=company_id,
            )

        if record_type:
            queryset = queryset.filter(
                record_type=record_type,
            )

        if active_only == "true":
            queryset = queryset.filter(
                is_active=True,
            )

        return queryset
    
    def get_permissions(self):

        return [IsAuthenticated(), IsMasterOrAdmin()]


class RTATemplateDetailView(generics.RetrieveUpdateAPIView):
    queryset = RTATemplate.objects.select_related(
        "company",
    )

    serializer_class = RTATemplateSerializer
    permission_classes = [
        IsAuthenticated,
        IsMasterOrAdmin,
    ]
    
    def get_permissions(self):
        if self.request.method == "GET":
            return [IsAuthenticated()]

        return [IsAuthenticated(), IsMasterOrAdmin()]    

class RTADocumentListCreateView(generics.ListCreateAPIView):
    serializer_class = RTADocumentSerializer
    permission_classes = [
        IsAuthenticated,
        IsMasterOrAdmin,
    ]

    def get_permissions(self):

        return [IsAuthenticated(), IsMasterOrAdmin()]

    parser_classes = [
        MultiPartParser,
        FormParser,
    ]

    def get_queryset(self):
        rta_record_id = self.kwargs["rta_record_id"]

        return RTADocument.objects.filter(
            rta_record_id=rta_record_id,
        ).select_related(
            "rta_record",
            "uploaded_by",
        )

    def perform_create(self, serializer):
        rta_record = get_object_or_404(
            RTARecord,
            pk=self.kwargs["rta_record_id"],
        )

        uploaded_file = serializer.validated_data["file"]

        serializer.save(
            rta_record=rta_record,
            uploaded_by=self.request.user,
            original_filename=uploaded_file.name,
            mime_type=getattr(
                uploaded_file,
                "content_type",
                "",
            ) or "",
            file_size=uploaded_file.size,
        )


class RTADocumentDownloadView(APIView):
    permission_classes = [
        IsAuthenticated,
        IsMasterOrAdmin,
    ]

    def get(self, request, pk):
        document = get_object_or_404(
            RTADocument,
            pk=pk,
        )

        if not document.file:
            return Response(
                {
                    "success": False,
                    "message": "Document file is missing.",
                },
                status=status.HTTP_404_NOT_FOUND,
            )

        return FileResponse(
            document.file.open("rb"),
            as_attachment=True,
            filename=document.original_filename,
        )


class RTADocumentDeleteView(APIView):
    permission_classes = [
        IsAuthenticated,
        IsMaster,
    ]

    def delete(self, request, pk):
        document = get_object_or_404(
            RTADocument,
            pk=pk,
        )

        document.file.delete(save=False)
        document.delete()

        return Response(
            {
                "success": True,
                "message": "RTA document deleted successfully.",
            },
            status=status.HTTP_204_NO_CONTENT,
        )
        
class RTAGeneratedDocumentView(APIView):
    permission_classes = [
        IsAuthenticated,
        IsMasterOrAdmin,
    ]

    def get(self, request, pk):
        rta_record = get_object_or_404(
            RTARecord.objects.select_related(
                "quote",
                "car",
                "customer",
                "company",
                "branch",
            ),
            pk=pk,
        )

        if rta_record.status == RTARecord.Status.CANCELLED:
            return Response(
                {
                    "success": False,
                    "message": (
                        "A document cannot be generated for "
                        "a cancelled RTA record."
                    ),
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            document_data = build_rta_document_data(
                rta_record,
            )
        except ValueError as exc:
            return Response(
                {
                    "success": False,
                    "message": str(exc),
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        return Response(
            {
                "success": True,
                "message": (
                    "RTA document data generated successfully."
                ),
                "data": document_data,
            },
            status=status.HTTP_200_OK,
        )