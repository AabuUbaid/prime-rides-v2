import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { toast } from "react-toastify";
import {
  bulkImportInsurances,
  createStandaloneInsurance,
  getInsurances,
} from "../../api/insurance";
import { getApiErrorMessage } from "../../utils/errorMessage";

const INITIAL_FORM = {
  customer_name: "",
  customer_mobile: "",
  customer_email: "",
  vehicle_make: "",
  vehicle_model: "",
  vehicle_year: "",
  vehicle_colour: "",
  vehicle_chassis_number: "",
  vehicle_engine_number: "",
  vehicle_mileage: "",
  application_status: "applied",
  policy_number: "",
  expiry_date: "",
  remark: "",
};

const CSV_TEMPLATE_HEADERS = [
  "customer_name",
  "customer_mobile",
  "customer_email",
  "vehicle_make",
  "vehicle_model",
  "vehicle_year",
  "vehicle_colour",
  "vehicle_chassis_number",
  "vehicle_engine_number",
  "vehicle_mileage",
  "application_status",
  "policy_number",
  "expiry_date",
  "remark",
];

const SAMPLE_CSV_ROWS = [
  [
    "Ahmed Al Mansoori",
    "0501234567",
    "ahmed.mansoori@example.com",
    "Toyota",
    "Land Cruiser",
    "2024",
    "White",
    "JTMHV05J104123456",
    "1UR1234567",
    "25000",
    "approved",
    "POL-2026-1001",
    "2027-06-30",
    "Previous customer renewal",
  ],
  [
    "Sara Al Hashimi",
    "+971 58 874 3776",
    "sara.h@example.com",
    "Nissan",
    "Patrol",
    "2023",
    "Black",
    "JN8AY2NY9P9123456",
    "VK56123456",
    "41000",
    "applied",
    "",
    "",
    "Requested new insurance quote",
  ],
  [
    "Rahul Nair",
    "+91 98765 43210",
    "rahul.nair@example.com",
    "Mercedes-Benz",
    "C200",
    "2022",
    "Silver",
    "W1K2060421F123456",
    "M254123456",
    "32000",
    "approved",
    "POL-2026-1002",
    "2027-01-10",
    "Expiring within 30 days",
  ],
];

function formatDate(value) {
  if (!value) {
    return "-";
  }

  const date = new Date(value);

  if (Number.isNaN(date.getTime())) {
    return String(value);
  }

  return date.toLocaleDateString("en-AE", {
    year: "numeric",
    month: "short",
    day: "2-digit",
  });
}

function formatStatus(value) {
  if (!value) {
    return "-";
  }

  return String(value)
    .toLowerCase()
    .split("_")
    .map((part) => part.charAt(0).toUpperCase() + part.slice(1))
    .join(" ");
}

function getStatusClass(status) {
  switch (String(status || "").toUpperCase()) {
    case "APPROVED":
      return "bg-green-100 text-green-700";

    case "DOCUMENTS_PENDING":
      return "bg-amber-100 text-amber-700";

    case "APPLIED":
      return "bg-blue-100 text-blue-700";

    default:
      return "bg-gray-100 text-gray-700";
  }
}

function getExpiryClass(status) {
  switch (status) {
    case "normal":
      return "bg-green-100 text-green-700";

    case "renewal_priority":
      return "bg-amber-100 text-amber-700";

    case "expiring_today":
      return "bg-orange-100 text-orange-700";

    case "expired":
      return "bg-red-100 text-red-700";

    default:
      return "bg-gray-100 text-gray-700";
  }
}

const PAGE_SIZE_OPTIONS = [10, 20, 50, 100];

function parsePaginatedResponse(response, fallbackPage, fallbackPageSize) {
  const body = response ?? {};
  const meta = body.pagination ?? body.data?.pagination ?? null;

  const items = Array.isArray(body.data)
    ? body.data
    : Array.isArray(body.results)
      ? body.results
      : Array.isArray(body.data?.results)
        ? body.data.results
        : Array.isArray(body)
          ? body
          : [];

  const count = Number(meta?.count ?? body.count ?? items.length);
  const currentPageSize = Number(
    meta?.page_size ?? body.page_size ?? fallbackPageSize,
  );
  const effectivePageSize =
    currentPageSize > 0 ? currentPageSize : fallbackPageSize;
  const totalPages = Math.max(
    1,
    Number(meta?.total_pages ?? body.total_pages) ||
    Math.ceil(count / effectivePageSize),
  );
  const currentPage = Math.min(
    totalPages,
    Math.max(1, Number(meta?.current_page ?? meta?.page ?? fallbackPage) || 1),
  );

  const hasNext =
    meta && "next" in meta
      ? Boolean(meta.next)
      : "next" in body
        ? Boolean(body.next)
        : currentPage < totalPages;

  const hasPrevious =
    meta && "previous" in meta
      ? Boolean(meta.previous)
      : "previous" in body
        ? Boolean(body.previous)
        : currentPage > 1;

  return {
    items,
    count,
    currentPage,
    pageSize: effectivePageSize,
    totalPages,
    hasNext,
    hasPrevious,
  };
}

export default function Insurance() {
  const [insurances, setInsurances] = useState([]);
  const [search, setSearch] = useState("");
  const [debouncedSearch, setDebouncedSearch] = useState("");
  const [sourceFilter, setSourceFilter] = useState("");
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(20);
  const [pagination, setPagination] = useState({
    count: 0,
    pageSize: 20,
    totalPages: 1,
    hasNext: false,
    hasPrevious: false,
  });
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [reloadTick, setReloadTick] = useState(0);

  // Add Standalone Insurance Modal
  const [showAddModal, setShowAddModal] = useState(false);
  const [formData, setFormData] = useState(INITIAL_FORM);
  const [submitting, setSubmitting] = useState(false);

  // Bulk Import Modal
  const [showImportModal, setShowImportModal] = useState(false);
  const [importFile, setImportFile] = useState(null);
  const [importing, setImporting] = useState(false);
  const [importResult, setImportResult] = useState(null);

  const [showSampleCsv, setShowSampleCsv] = useState(false);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      setDebouncedSearch(search.trim());
      setPage(1);
    }, 300);

    return () => window.clearTimeout(timer);
  }, [search]);

  useEffect(() => {
    let cancelled = false;

    async function loadInsurances() {
      try {
        setLoading(true);
        setError("");

        const params = {
          page,
          page_size: pageSize,
        };
        if (debouncedSearch) {
          params.search = debouncedSearch;
        }
        if (sourceFilter) {
          params.source_type = sourceFilter;
        }

        const response = await getInsurances(params);
        const parsed = parsePaginatedResponse(response, page, pageSize);

        if (!cancelled) {
          setInsurances(parsed.items);
          setPagination({
            count: parsed.count,
            pageSize: parsed.pageSize,
            totalPages: parsed.totalPages,
            hasNext: parsed.hasNext,
            hasPrevious: parsed.hasPrevious,
          });
        }
      } catch (err) {
        if (!cancelled) {
          setInsurances([]);
          setError(
            getApiErrorMessage(err, "Unable to load Insurance records."),
          );
        }
      } finally {
        if (!cancelled) {
          setLoading(false);
        }
      }
    }

    loadInsurances();

    return () => {
      cancelled = true;
    };
  }, [debouncedSearch, sourceFilter, page, pageSize, reloadTick]);

  const handleSearchSubmit = (event) => {
    event.preventDefault();
    setDebouncedSearch(search.trim());
    setPage(1);
  };



  const handleFormChange = (event) => {
    const { name, value } = event.target;
    setFormData((prev) => ({ ...prev, [name]: value }));
  };

  const handleCreateSubmit = async (event) => {
    event.preventDefault();

    if (!formData.customer_name.trim() || !formData.customer_mobile.trim()) {
      toast.error("Customer name and mobile number are required.");
      return;
    }

    if (formData.application_status === "approved") {
      if (!formData.policy_number.trim() || !formData.expiry_date) {
        toast.error(
          "Policy number and expiry date are required for Approved status.",
        );
        return;
      }
    }

    const payload = {
      customer_name: formData.customer_name.trim(),
      customer_mobile: formData.customer_mobile.trim(),
      customer_email: formData.customer_email.trim(),
      vehicle_make: formData.vehicle_make.trim(),
      vehicle_model: formData.vehicle_model.trim(),
      vehicle_year: formData.vehicle_year
        ? Number(formData.vehicle_year)
        : null,
      vehicle_colour: formData.vehicle_colour.trim(),
      vehicle_chassis_number: formData.vehicle_chassis_number.trim(),
      vehicle_engine_number: formData.vehicle_engine_number.trim(),
      vehicle_mileage: formData.vehicle_mileage
        ? Number(formData.vehicle_mileage)
        : null,
      application_status: formData.application_status,
      policy_number: formData.policy_number.trim(),
      expiry_date: formData.expiry_date || null,
      remark: formData.remark.trim(),
    };

    try {
      setSubmitting(true);
      const response = await createStandaloneInsurance(payload);

      if (response?.success === false) {
        throw new Error(response.message || "Unable to create Insurance.");
      }

      toast.success(
        response?.message || "Insurance record created successfully.",
      );
      setShowAddModal(false);
      setFormData(INITIAL_FORM);
      setPage(1);
      setReloadTick((t) => t + 1);
    } catch (err) {
      toast.error(getApiErrorMessage(err, "Unable to create Insurance."));
    } finally {
      setSubmitting(false);
    }
  };

  const handleDownloadTemplate = () => {
    const rows = SAMPLE_CSV_ROWS.map((row) => row.join(",")).join("\n");
    const csvContent = `${CSV_TEMPLATE_HEADERS.join(",")}\n${rows}\n`;
    const blob = new Blob([csvContent], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = "insurance_import_template.csv";
    link.click();
    URL.revokeObjectURL(url);
  };

  const handleImportSubmit = async (event) => {
    event.preventDefault();

    if (!importFile) {
      toast.error("Please select a CSV or Excel (.xlsx) file.");
      return;
    }

    try {
      setImporting(true);
      setImportResult(null);

      const response = await bulkImportInsurances(importFile);
      const result = response?.data ?? response;

      setImportResult(result);
      toast.success(
        response?.message ||
        `Imported ${result?.created_count ?? 0} insurance records.`,
      );
      setPage(1);
      setReloadTick((t) => t + 1);
    } catch (err) {
      toast.error(getApiErrorMessage(err, "Bulk import failed."));
    } finally {
      setImporting(false);
    }
  };

  return (
    <div className="p-6">
      <div className="mb-6 flex flex-col gap-4 lg:flex-row lg:items-end lg:justify-between">
        <div>
          <h1 className="text-2xl font-semibold text-gray-900">Insurance</h1>

          <p className="mt-1 text-sm text-gray-500">
            Manage Insurance applications, active policies, external customers,
            and renewals.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => {
              setImportFile(null);
              setImportResult(null);
              setShowSampleCsv(false);
              setShowImportModal(true);
            }}
            className="rounded-lg border border-gray-300 bg-white px-4 py-2.5 text-sm font-medium text-gray-700 hover:bg-gray-50"
          >
            Import CSV / Excel
          </button>

          <button
            type="button"
            onClick={() => {
              setFormData(INITIAL_FORM);
              setShowAddModal(true);
            }}
            className="rounded-lg bg-amber-500 px-4 py-2.5 text-sm font-semibold text-slate-950 hover:bg-amber-400"
          >
            + Add Insurance
          </button>
        </div>
      </div>

      {/* Filters & Search */}
      <div className="mb-5 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <select
          value={sourceFilter}
          onChange={(event) => {
            setSourceFilter(event.target.value);
            setPage(1);
          }}
          className="rounded-lg border border-gray-300 bg-white px-3 py-2.5 text-sm text-gray-700 outline-none focus:border-gray-500 sm:w-56"
        >
          <option value="">All Sources</option>
          <option value="deal">Vehicle Purchase</option>
          <option value="external">External / Standalone</option>
        </select>

        <form
          onSubmit={handleSearchSubmit}
          className="flex w-full gap-2 sm:w-auto"
        >
          <input
            type="search"
            value={search}
            onChange={(event) => setSearch(event.target.value)}
            placeholder="Search customer, policy, chassis..."
            className="w-full rounded-lg border border-gray-300 px-3 py-2.5 text-sm outline-none focus:border-gray-500 sm:w-80"
          />

          <button
            type="submit"
            className="rounded-lg bg-gray-900 px-4 py-2.5 text-sm font-medium text-white hover:bg-gray-800"
          >
            Search
          </button>
        </form>
      </div>

      {error && (
        <div className="mb-4 rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">
          {error}
        </div>
      )}

      <div className="overflow-hidden rounded-xl border border-gray-200 bg-white shadow-sm">
        {loading ? (
          <div className="p-10 text-center text-sm text-gray-500">
            Loading Insurance records...
          </div>
        ) : insurances.length === 0 ? (
          <div className="p-10 text-center text-sm text-gray-500">
            No Insurance records found.
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="min-w-full divide-y divide-gray-200">
              <thead className="bg-gray-50">
                <tr>
                  <th className="px-4 py-3 text-left text-xs font-semibold uppercase tracking-wide text-gray-500">
                    Customer
                  </th>

                  <th className="px-4 py-3 text-left text-xs font-semibold uppercase tracking-wide text-gray-500">
                    Vehicle
                  </th>

                  <th className="px-4 py-3 text-left text-xs font-semibold uppercase tracking-wide text-gray-500">
                    Source / Payment
                  </th>

                  <th className="px-4 py-3 text-left text-xs font-semibold uppercase tracking-wide text-gray-500">
                    Application
                  </th>

                  <th className="px-4 py-3 text-left text-xs font-semibold uppercase tracking-wide text-gray-500">
                    Policy
                  </th>

                  <th className="px-4 py-3 text-left text-xs font-semibold uppercase tracking-wide text-gray-500">
                    Expiry
                  </th>

                  <th className="px-4 py-3 text-right text-xs font-semibold uppercase tracking-wide text-gray-500">
                    Action
                  </th>
                </tr>
              </thead>

              <tbody className="divide-y divide-gray-100">
                {insurances.map((insurance) => {
                  const vehicle = [
                    insurance.vehicle_make,
                    insurance.vehicle_model,
                    insurance.vehicle_year,
                  ]
                    .filter(Boolean)
                    .join(" ");

                  const isExternal = insurance.source_type === "external";

                  return (
                    <tr key={insurance.id} className="hover:bg-gray-50">
                      <td className="px-4 py-4 align-top">
                        <div className="text-sm font-medium text-gray-900">
                          {insurance.customer_name || "-"}
                        </div>

                        <div className="mt-1 text-xs text-gray-500">
                          {insurance.customer_mobile || "-"}
                        </div>
                      </td>

                      <td className="px-4 py-4 align-top">
                        <div className="text-sm font-medium text-gray-900">
                          {vehicle || "-"}
                        </div>

                        <div className="mt-1 text-xs text-gray-500">
                          Chassis: {insurance.vehicle_chassis_number || "-"}
                        </div>

                        <div className="mt-1 text-xs text-gray-500">
                          Mileage: {insurance.vehicle_mileage ?? "-"}
                        </div>
                      </td>

                      <td className="px-4 py-4 align-top">
                        <span
                          className={`inline-flex rounded-full px-2.5 py-0.5 text-xs font-semibold ${isExternal
                            ? "bg-purple-100 text-purple-700"
                            : "bg-slate-100 text-slate-700"
                            }`}
                        >
                          {isExternal ? "External" : "Vehicle Purchase"}
                        </span>

                        <div className="mt-1 text-xs text-gray-500">
                          {insurance.payment_method || "-"}
                        </div>
                      </td>

                      <td className="px-4 py-4 align-top">
                        <span
                          className={`inline-flex rounded-full px-2.5 py-1 text-xs font-semibold ${getStatusClass(
                            insurance.application_status,
                          )}`}
                        >
                          {formatStatus(insurance.application_status)}
                        </span>
                      </td>

                      <td className="px-4 py-4 align-top">
                        <div className="text-sm font-medium text-gray-900">
                          {insurance.policy_number || "Not approved"}
                        </div>

                        <div className="mt-1 text-xs text-gray-500">
                          {formatDate(insurance.expiry_date)}
                        </div>
                      </td>

                      <td className="px-4 py-4 align-top">
                        <span
                          className={`inline-flex rounded-full px-2.5 py-1 text-xs font-semibold ${getExpiryClass(
                            insurance.expiry_status,
                          )}`}
                        >
                          {insurance.days_remaining !== null &&
                            insurance.days_remaining !== undefined
                            ? `${insurance.days_remaining} days`
                            : "-"}
                        </span>

                        <div className="mt-1 text-xs text-gray-500">
                          {formatStatus(insurance.expiry_status)}
                        </div>
                      </td>

                      <td className="px-4 py-4 text-right align-top">
                        <Link
                          to={`/finance/insurance/${insurance.id}`}
                          className="inline-flex rounded-lg border border-gray-300 px-3 py-2 text-sm font-medium text-gray-700 hover:bg-gray-50"
                        >
                          Open
                        </Link>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}

        {!loading && pagination.count > 0 && (
          <div className="flex flex-col gap-3 border-t border-gray-200 bg-gray-50 px-4 py-3 sm:flex-row sm:items-center sm:justify-between">
            <div className="text-xs text-gray-600">
              Showing{" "}
              <span className="font-semibold text-gray-900">
                {(page - 1) * pagination.pageSize + 1}
              </span>
              –
              <span className="font-semibold text-gray-900">
                {Math.min(page * pagination.pageSize, pagination.count)}
              </span>{" "}
              of{" "}
              <span className="font-semibold text-gray-900">
                {pagination.count}
              </span>{" "}
              records
            </div>

            <div className="flex flex-wrap items-center gap-3">
              <label className="flex items-center gap-2 text-xs text-gray-600">
                <span>Rows</span>
                <select
                  value={pageSize}
                  onChange={(event) => {
                    setPageSize(Number(event.target.value));
                    setPage(1);
                  }}
                  className="rounded-lg border border-gray-300 bg-white px-2 py-1.5 text-xs text-gray-700 outline-none focus:border-gray-500"
                >
                  {PAGE_SIZE_OPTIONS.map((size) => (
                    <option key={size} value={size}>
                      {size}
                    </option>
                  ))}
                </select>
              </label>

              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => setPage((p) => Math.max(1, p - 1))}
                  disabled={!pagination.hasPrevious || page <= 1}
                  className="rounded-lg border border-gray-300 bg-white px-3 py-1.5 text-xs font-medium text-gray-700 hover:bg-gray-100 disabled:cursor-not-allowed disabled:opacity-50"
                >
                  Previous
                </button>

                <span className="text-xs font-medium text-gray-700">
                  Page {page} of {pagination.totalPages}
                </span>

                <button
                  type="button"
                  onClick={() =>
                    setPage((p) => Math.min(pagination.totalPages, p + 1))
                  }
                  disabled={!pagination.hasNext || page >= pagination.totalPages}
                  className="rounded-lg border border-gray-300 bg-white px-3 py-1.5 text-xs font-medium text-gray-700 hover:bg-gray-100 disabled:cursor-not-allowed disabled:opacity-50"
                >
                  Next
                </button>
              </div>
            </div>
          </div>
        )}
      </div>

      {/* Add Standalone Insurance Modal */}
      {showAddModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4">
          <div className="max-h-[90vh] w-full max-w-2xl overflow-y-auto rounded-2xl bg-white p-6 shadow-xl">
            <div className="mb-4 flex items-center justify-between border-b border-gray-100 pb-3">
              <div>
                <h2 className="text-lg font-semibold text-gray-900">
                  Add External / Previous Customer Insurance
                </h2>
                <p className="text-xs text-gray-500">
                  Customer will automatically be linked or added to the
                  Customers directory.
                </p>
              </div>
              <button
                type="button"
                onClick={() => setShowAddModal(false)}
                className="text-xl leading-none text-gray-400 hover:text-gray-700"
              >
                ×
              </button>
            </div>

            <form onSubmit={handleCreateSubmit} className="space-y-4">
              <div className="grid gap-4 sm:grid-cols-2">
                <div>
                  <label className="mb-1 block text-xs font-semibold uppercase text-gray-600">
                    Customer Name *
                  </label>
                  <input
                    type="text"
                    name="customer_name"
                    value={formData.customer_name}
                    onChange={handleFormChange}
                    required
                    className="w-full rounded-lg border border-gray-300 px-3 py-2 text-sm outline-none focus:border-amber-500"
                  />
                </div>

                <div>
                  <label className="mb-1 block text-xs font-semibold uppercase text-gray-600">
                    Customer Mobile *
                  </label>
                  <input
                    type="tel"
                    name="customer_mobile"
                    value={formData.customer_mobile}
                    onChange={handleFormChange}
                    placeholder="e.g. 0588743776 or +971 588743776"
                    required
                    className="w-full rounded-lg border border-gray-300 px-3 py-2 text-sm outline-none focus:border-amber-500"
                  />
                </div>

                <div className="sm:col-span-2">
                  <label className="mb-1 block text-xs font-semibold uppercase text-gray-600">
                    Customer Email (Optional)
                  </label>
                  <input
                    type="email"
                    name="customer_email"
                    value={formData.customer_email}
                    onChange={handleFormChange}
                    className="w-full rounded-lg border border-gray-300 px-3 py-2 text-sm outline-none focus:border-amber-500"
                  />
                </div>
              </div>

              <div className="border-t border-gray-100 pt-4">
                <h3 className="mb-3 text-xs font-bold uppercase tracking-wider text-gray-500">
                  Vehicle Details
                </h3>
                <div className="grid gap-4 sm:grid-cols-3">
                  <div>
                    <label className="mb-1 block text-xs font-semibold text-gray-600">
                      Make
                    </label>
                    <input
                      type="text"
                      name="vehicle_make"
                      value={formData.vehicle_make}
                      onChange={handleFormChange}
                      className="w-full rounded-lg border border-gray-300 px-3 py-2 text-sm outline-none focus:border-amber-500"
                    />
                  </div>

                  <div>
                    <label className="mb-1 block text-xs font-semibold text-gray-600">
                      Model
                    </label>
                    <input
                      type="text"
                      name="vehicle_model"
                      value={formData.vehicle_model}
                      onChange={handleFormChange}
                      className="w-full rounded-lg border border-gray-300 px-3 py-2 text-sm outline-none focus:border-amber-500"
                    />
                  </div>

                  <div>
                    <label className="mb-1 block text-xs font-semibold text-gray-600">
                      Year
                    </label>
                    <input
                      type="number"
                      name="vehicle_year"
                      value={formData.vehicle_year}
                      onChange={handleFormChange}
                      className="w-full rounded-lg border border-gray-300 px-3 py-2 text-sm outline-none focus:border-amber-500"
                    />
                  </div>

                  <div>
                    <label className="mb-1 block text-xs font-semibold text-gray-600">
                      Colour
                    </label>
                    <input
                      type="text"
                      name="vehicle_colour"
                      value={formData.vehicle_colour}
                      onChange={handleFormChange}
                      className="w-full rounded-lg border border-gray-300 px-3 py-2 text-sm outline-none focus:border-amber-500"
                    />
                  </div>

                  <div>
                    <label className="mb-1 block text-xs font-semibold text-gray-600">
                      Chassis Number
                    </label>
                    <input
                      type="text"
                      name="vehicle_chassis_number"
                      value={formData.vehicle_chassis_number}
                      onChange={handleFormChange}
                      className="w-full rounded-lg border border-gray-300 px-3 py-2 text-sm outline-none focus:border-amber-500"
                    />
                  </div>

                  <div>
                    <label className="mb-1 block text-xs font-semibold text-gray-600">
                      Mileage (km)
                    </label>
                    <input
                      type="number"
                      name="vehicle_mileage"
                      value={formData.vehicle_mileage}
                      onChange={handleFormChange}
                      className="w-full rounded-lg border border-gray-300 px-3 py-2 text-sm outline-none focus:border-amber-500"
                    />
                  </div>
                </div>
              </div>

              <div className="border-t border-gray-100 pt-4">
                <h3 className="mb-3 text-xs font-bold uppercase tracking-wider text-gray-500">
                  Policy Details
                </h3>
                <div className="grid gap-4 sm:grid-cols-3">
                  <div>
                    <label className="mb-1 block text-xs font-semibold text-gray-600">
                      Application Status
                    </label>
                    <select
                      name="application_status"
                      value={formData.application_status}
                      onChange={handleFormChange}
                      className="w-full rounded-lg border border-gray-300 bg-white px-3 py-2 text-sm outline-none focus:border-amber-500"
                    >
                      <option value="applied">Applied</option>
                      <option value="documents_pending">
                        Documents Pending
                      </option>
                      <option value="approved">Approved</option>
                    </select>
                  </div>

                  <div>
                    <label className="mb-1 block text-xs font-semibold text-gray-600">
                      Policy Number
                      {formData.application_status === "approved" ? " *" : ""}
                    </label>
                    <input
                      type="text"
                      name="policy_number"
                      value={formData.policy_number}
                      onChange={handleFormChange}
                      required={formData.application_status === "approved"}
                      className="w-full rounded-lg border border-gray-300 px-3 py-2 text-sm outline-none focus:border-amber-500"
                    />
                  </div>

                  <div>
                    <label className="mb-1 block text-xs font-semibold text-gray-600">
                      Expiry Date
                      {formData.application_status === "approved" ? " *" : ""}
                    </label>
                    <input
                      type="date"
                      name="expiry_date"
                      value={formData.expiry_date}
                      onChange={handleFormChange}
                      required={formData.application_status === "approved"}
                      className="w-full rounded-lg border border-gray-300 px-3 py-2 text-sm outline-none focus:border-amber-500"
                    />
                  </div>
                </div>

                <div className="mt-4">
                  <label className="mb-1 block text-xs font-semibold text-gray-600">
                    Remark
                  </label>
                  <textarea
                    name="remark"
                    rows={2}
                    value={formData.remark}
                    onChange={handleFormChange}
                    className="w-full rounded-lg border border-gray-300 px-3 py-2 text-sm outline-none focus:border-amber-500"
                  />
                </div>
              </div>

              <div className="flex justify-end gap-2 border-t border-gray-100 pt-4">
                <button
                  type="button"
                  onClick={() => setShowAddModal(false)}
                  className="rounded-lg border border-gray-300 px-4 py-2 text-sm font-medium text-gray-700 hover:bg-gray-50"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={submitting}
                  className="rounded-lg bg-amber-500 px-4 py-2 text-sm font-semibold text-slate-950 hover:bg-amber-400 disabled:opacity-50"
                >
                  {submitting ? "Saving..." : "Save Insurance"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Bulk Import Modal */}
      {showImportModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4">
          <div className="max-h-[90vh] w-full max-w-lg overflow-y-auto rounded-2xl bg-white p-6 shadow-xl">
            <div className="mb-4 flex items-center justify-between border-b border-gray-100 pb-3">
              <div>
                <h2 className="text-lg font-semibold text-gray-900">
                  Bulk Import Insurance Records
                </h2>
                <p className="text-xs text-gray-500">
                  Upload a .csv or .xlsx file. Customers are automatically
                  created or matched by phone number.
                </p>
              </div>
              <button
                type="button"
                onClick={() => setShowImportModal(false)}
                className="text-xl leading-none text-gray-400 hover:text-gray-700"
              >
                ×
              </button>
            </div>

            <form onSubmit={handleImportSubmit} className="space-y-4">
              <div className="rounded-lg border border-gray-200 bg-gray-50 p-3 text-xs text-gray-600">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span>Need the exact column format?</span>

                  <div className="flex items-center gap-3">
                    <button
                      type="button"
                      onClick={() => setShowSampleCsv((prev) => !prev)}
                      className="font-semibold text-gray-800 underline hover:text-black"
                    >
                      {showSampleCsv ? "Hide Sample CSV" : "View Sample CSV"}
                    </button>

                    <button
                      type="button"
                      onClick={handleDownloadTemplate}
                      className="font-semibold text-amber-700 underline hover:text-amber-800"
                    >
                      Download CSV Template
                    </button>
                  </div>
                </div>

                {showSampleCsv && (
                  <div className="mt-3 space-y-2 border-t border-gray-200 pt-3">
                    <p className="text-[11px] text-gray-500">
                      Required: <strong>customer_name</strong>,{" "}
                      <strong>customer_mobile</strong>. If{" "}
                      <strong>application_status</strong> is{" "}
                      <code>approved</code>, <strong>policy_number</strong> and{" "}
                      <strong>expiry_date</strong> (YYYY-MM-DD) are also
                      required.
                    </p>

                    <div className="overflow-x-auto rounded border border-gray-200 bg-white">
                      <table className="min-w-full divide-y divide-gray-200 text-left text-[11px]">
                        <thead className="bg-gray-100 text-gray-700">
                          <tr>
                            {CSV_TEMPLATE_HEADERS.map((header) => (
                              <th
                                key={header}
                                className="whitespace-nowrap px-2.5 py-1.5 font-mono font-semibold"
                              >
                                {header}
                              </th>
                            ))}
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-gray-100 text-gray-600">
                          {SAMPLE_CSV_ROWS.map((row, rowIndex) => (
                            <tr key={rowIndex}>
                              {row.map((cell, cellIndex) => (
                                <td
                                  key={cellIndex}
                                  className="whitespace-nowrap px-2.5 py-1.5"
                                >
                                  {cell || "-"}
                                </td>
                              ))}
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </div>
                )}
              </div>

              <div>
                <label className="mb-1 block text-xs font-semibold uppercase text-gray-600">
                  Select File (.csv or .xlsx)
                </label>
                <input
                  type="file"
                  accept=".csv,.xlsx"
                  onChange={(event) =>
                    setImportFile(event.target.files?.[0] || null)
                  }
                  className="w-full rounded-lg border border-gray-300 p-2 text-sm"
                />
              </div>

              {importResult && (
                <div className="rounded-lg border border-gray-200 bg-gray-50 p-3 text-sm">
                  <div className="font-semibold text-gray-900">
                    Import Summary
                  </div>
                  <div className="mt-1 flex gap-4 text-xs">
                    <span className="text-gray-600">
                      Total: {importResult.total_rows}
                    </span>
                    <span className="font-semibold text-green-700">
                      Created: {importResult.created_count}
                    </span>
                    <span className="font-semibold text-red-700">
                      Failed: {importResult.failed_count}
                    </span>
                  </div>

                  {Array.isArray(importResult.errors) &&
                    importResult.errors.length > 0 && (
                      <div className="mt-2 max-h-40 overflow-y-auto rounded border border-red-200 bg-red-50 p-2 text-xs text-red-700">
                        {importResult.errors.map((errItem, idx) => (
                          <div key={idx}>
                            Row {errItem.row}: {errItem.error}
                          </div>
                        ))}
                      </div>
                    )}
                </div>
              )}

              <div className="flex justify-end gap-2 border-t border-gray-100 pt-4">
                <button
                  type="button"
                  onClick={() => setShowImportModal(false)}
                  className="rounded-lg border border-gray-300 px-4 py-2 text-sm font-medium text-gray-700 hover:bg-gray-50"
                >
                  Close
                </button>
                <button
                  type="submit"
                  disabled={importing || !importFile}
                  className="rounded-lg bg-gray-900 px-4 py-2 text-sm font-semibold text-white hover:bg-gray-800 disabled:opacity-50"
                >
                  {importing ? "Importing..." : "Upload & Import"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}