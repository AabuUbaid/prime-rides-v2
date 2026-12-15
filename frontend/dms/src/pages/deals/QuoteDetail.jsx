import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { toast } from "react-toastify";
import { useAuth } from "../../context/AuthContext";
import {
  getQuote,
  updateQuote,
  getQuotePrint,
  proceedToCashDeal,
  proceedToBankLoan,
} from "../../api/quotes";
import {
  getCompanies,
  getCompanyDocuments,
  downloadCompanyDocument,
} from "../../api/company";
import { createInsurance } from "../../api/insurance";
import { getApiErrorMessage } from "../../utils/errorMessage";
import { printDocument } from "../../utils/print";
import QuotePrintTemplate from "../../components/printing/templates/QuotePrintTemplate";

const STATUS_LABELS = {
  draft: "Draft",
  quote: "Quote",
  booked: "Booked",
  sold: "Sold",
  cancelled: "Cancelled",
};

const STATUS_ACTIONS = {
  draft: [
    {
      value: "quote",
      label: "Finalize Quote",
    },
    {
      value: "cancelled",
      label: "Cancel Draft",
    },
  ],
  quote: [
    {
      value: "booked",
      label: "Mark as Booked",
    },
    {
      value: "cancelled",
      label: "Cancel Quote",
    },
  ],
  booked: [
    {
      value: "cancelled",
      label: "Cancel Deal",
    },
  ],
  sold: [],
  cancelled: [],
};

function formatCurrency(value) {
  if (value === null || value === undefined || value === "") {
    return "-";
  }

  const number = Number(value);

  if (Number.isNaN(number)) {
    return String(value);
  }

  return new Intl.NumberFormat("en-AE", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }).format(number);
}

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

function formatDateInput(value) {
  if (!value) {
    return "";
  }

  return String(value).slice(0, 10);
}

function getStatusClass(status) {
  switch (status) {
    case "draft":
      return "border border-purple-200 bg-purple-50 text-purple-700";

    case "quote":
      return "border border-blue-200 bg-blue-50 text-blue-700";

    case "booked":
      return "border border-amber-200 bg-amber-50 text-amber-700";

    case "sold":
      return "border border-emerald-200 bg-emerald-50 text-emerald-700";

    case "cancelled":
      return "border border-rose-200 bg-rose-50 text-rose-700";

    default:
      return "border border-slate-200 bg-slate-100 text-slate-600";
  }
}

function DetailRow({ label, value }) {
  return (
    <div className="flex flex-col gap-1 border-b border-slate-100 py-3.5 last:border-b-0 sm:flex-row sm:items-center sm:justify-between">
      <span className="text-xs font-medium text-slate-500">{label}</span>

      <span className="text-sm font-semibold text-slate-800 sm:text-right">
        {value ?? "-"}
      </span>
    </div>
  );
}

function Section({ title, children }) {
  return (
    <section className="overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-[0_2px_8px_rgba(15,23,42,0.04)]">
      <div className="border-b border-slate-100 px-5 py-4">
        <h2 className="text-sm font-bold tracking-tight text-slate-900">
          {title}
        </h2>
      </div>

      <div className="px-5 py-1">{children}</div>
    </section>
  );
}

function EditableField({ label, children }) {
  return (
    <div className="border-b border-slate-100 py-3.5 last:border-b-0">
      <label className="mb-2 block text-[11px] font-bold uppercase tracking-[0.08em] text-slate-500">
        {label}
      </label>

      {children}
    </div>
  );
}

export default function QuoteDetail() {
  const { id } = useParams();
  const { user } = useAuth();

  const isSalesStaff = user?.role === "SALES_STAFF";

  const navigate = useNavigate();

  const [quote, setQuote] = useState(null);

  const [company, setCompany] = useState(null);
  const [companyLoading, setCompanyLoading] = useState(true);

  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);

  const [error, setError] = useState("");

  const [bankPriority, setBankPriority] = useState("medium");

  const [printing, setPrinting] = useState(false);
  const [printQuote, setPrintQuote] = useState(null);

  const [printAssets, setPrintAssets] = useState({
    logo: null,
    sealStamp: null,
  });

  const [includeSealStamp, setIncludeSealStamp] = useState(false);
  const [printAssetsLoading, setPrintAssetsLoading] = useState(false);

  const [editingCommercial, setEditingCommercial] = useState(false);

  const [editingExpenses, setEditingExpenses] = useState(false);

  const [extraDownPayment, setExtraDownPayment] = useState("");

  const [depositDate, setDepositDate] = useState("");

  const [expenseDrafts, setExpenseDrafts] = useState([]);

  useEffect(() => {
    let cancelled = false;

    async function load() {
      if (!id) {
        if (!cancelled) {
          setError("Quote ID is missing.");
          setLoading(false);
        }

        return;
      }

      try {
        if (!cancelled) {
          setLoading(true);
          setError("");
        }

        const response = await getQuote(id);

        if (!cancelled) {
          setQuote(response?.data || null);
        }
      } catch (err) {
        if (!cancelled) {
          setQuote(null);
          setError(err?.message || "Unable to load this quote.");
        }
      } finally {
        if (!cancelled) {
          setLoading(false);
        }
      }
    }

    load();

    return () => {
      cancelled = true;
    };
  }, [id]);

  useEffect(() => {
    let cancelled = false;

    async function loadCompany() {
      try {
        setCompanyLoading(true);

        const response = await getCompanies();

        const data = response?.data ?? response;

        if (!cancelled) {
          setCompany(data && typeof data === "object" ? data : null);
        }
      } catch (error) {
        if (!cancelled) {
          console.error("Failed to load company information:", error);
          setCompany(null);
        }
      } finally {
        if (!cancelled) {
          setCompanyLoading(false);
        }
      }
    }

    loadCompany();

    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    return () => {
      if (printAssets.logo) {
        URL.revokeObjectURL(printAssets.logo);
      }

      if (printAssets.sealStamp) {
        URL.revokeObjectURL(printAssets.sealStamp);
      }
    };
  }, [printAssets.logo, printAssets.sealStamp]);

  async function refreshQuote() {
    if (!id) {
      return null;
    }

    const response = await getQuote(id);
    const nextQuote = response?.data || null;

    setQuote(nextQuote);

    return nextQuote;
  }

  const startCommercialEdit = () => {
    setExtraDownPayment(quote?.extra_down_payment ?? "");

    setDepositDate(formatDateInput(quote?.deposit_date));

    setEditingCommercial(true);
  };

  const cancelCommercialEdit = () => {
    setExtraDownPayment(quote?.extra_down_payment ?? "");

    setDepositDate(formatDateInput(quote?.deposit_date));

    setEditingCommercial(false);
  };

  const saveCommercial = async () => {
    if (saving) {
      return;
    }

    try {
      setSaving(true);

      await updateQuote(id, {
        extra_down_payment: extraDownPayment === "" ? null : extraDownPayment,
        deposit_date: depositDate || null,
      });

      toast.success("Commercial details updated.");

      const response = await getQuote(id);

      setQuote(response?.data || null);
      setEditingCommercial(false);
    } catch (err) {
      toast.error(
        getApiErrorMessage(err, "Unable to update commercial details."),
      );
    } finally {
      setSaving(false);
    }
  };

  const startExpenseEdit = () => {
    const expenses = Array.isArray(quote?.expenses) ? quote.expenses : [];

    setExpenseDrafts(
      expenses.map((expense) => ({
        id: expense.id,
        actual_amount: expense.actual_amount ?? "",
        applies: expense.applies !== false,
      })),
    );

    setEditingExpenses(true);
  };

  const cancelExpenseEdit = () => {
    setExpenseDrafts([]);
    setEditingExpenses(false);
  };

  const updateExpenseDraft = (expenseId, field, value) => {
    setExpenseDrafts((current) =>
      current.map((expense) =>
        String(expense.id) === String(expenseId)
          ? {
            ...expense,
            [field]: value,
          }
          : expense,
      ),
    );
  };

  const saveExpenses = async () => {
    if (saving) {
      return;
    }

    try {
      setSaving(true);

      const expenseUpdates = expenseDrafts.map((expense) => ({
        id: expense.id,
        actual_amount:
          expense.actual_amount === "" ? null : expense.actual_amount,
        applies: Boolean(expense.applies),
      }));

      await updateQuote(id, {
        expense_updates: expenseUpdates,
      });

      toast.success("Expense details updated.");

      const response = await getQuote(id);

      setQuote(response?.data || null);
      setExpenseDrafts([]);
      setEditingExpenses(false);
    } catch (err) {
      toast.error(getApiErrorMessage(err, "Unable to update expenses."));
    } finally {
      setSaving(false);
    }
  };

  const handleStatusChange = async (nextStatus) => {
    if (!quote || saving) {
      return;
    }

    const allowedActions = STATUS_ACTIONS[quote.status] || [];

    const allowed = allowedActions.some(
      (action) => action.value === nextStatus,
    );

    if (!allowed) {
      toast.error("This status change is not allowed.");
      return;
    }

    const label = STATUS_LABELS[nextStatus] || nextStatus;

    const confirmed = window.confirm(
      `Are you sure you want to change this quote to "${label}"?`,
    );

    if (!confirmed) {
      return;
    }

    try {
      setSaving(true);

      await updateQuote(id, {
        status: nextStatus,
      });

      toast.success(`Quote updated to ${label}.`);

      const response = await getQuote(id);

      setQuote(response?.data || null);
    } catch (err) {
      toast.error(getApiErrorMessage(err, "Unable to update quote status."));
    } finally {
      setSaving(false);
    }
  };

  async function handleProceedToCashDeal() {
    if (!quote || saving) {
      return;
    }

    if (quote.status !== "booked") {
      toast.error("Cash Deal can only be started from a booked Quote.");
      return;
    }

    if (quote.payment_method !== "Cash") {
      toast.error("Only Cash Quotes can proceed to a Cash Deal.");
      return;
    }

    if (quote.deal_closed) {
      toast.error("This deal is already closed.");
      return;
    }

    if (quote.cash_deal?.id) {
      navigate(`/finance/cash-deals/${quote.cash_deal.id}`);
      return;
    }

    const confirmed = window.confirm(
      "Proceed with creating a Cash Deal from this booked Cash Quote?",
    );

    if (!confirmed) {
      return;
    }

    try {
      setSaving(true);

      const response = await proceedToCashDeal(id);

      if (response?.success === false) {
        throw new Error(response.message || "Unable to proceed to Cash Deal.");
      }

      const data = response?.data ?? response;
      const cashDealId = data?.cash_deal_id ?? data?.cash_deal?.id ?? data?.id;

      toast.success("Cash Deal created successfully.");

      if (cashDealId) {
        navigate(`/finance/cash-deals/${cashDealId}`);
        return;
      }

      await refreshQuote();
    } catch (err) {
      toast.error(getApiErrorMessage(err, "Unable to proceed to Cash Deal."));
    } finally {
      setSaving(false);
    }
  }

  async function handleProceedToBankLoan() {
    if (!quote || saving) {
      return;
    }

    if (quote.status !== "booked") {
      toast.error("Bank Loan can only be started from a booked Quote.");
      return;
    }

    if (quote.payment_method !== "Finance") {
      toast.error("Only Finance Quotes can proceed to a Bank Loan.");
      return;
    }

    if (quote.deal_closed) {
      toast.error("This deal is already closed.");
      return;
    }

    if (quote.active_bank_loan?.id) {
      navigate(`/finance/bank-loans/${quote.active_bank_loan.id}`);
      return;
    }

    if (quote.loan_approved) {
      toast.info("This Quote already has an approved Bank Loan.");
      return;
    }

    const confirmed = window.confirm(
      "Proceed with creating a Bank Loan from this booked Finance Quote?",
    );

    if (!confirmed) {
      return;
    }

    try {
      setSaving(true);

      const response = await proceedToBankLoan(id, {
        priority: bankPriority,
      });

      if (response?.success === false) {
        throw new Error(response.message || "Unable to proceed to Bank Loan.");
      }

      const data = response?.data ?? response;

      const bankLoanId = data?.bank_loan_id ?? data?.bank_loan?.id ?? data?.id;

      toast.success("Bank Loan created successfully.");

      if (bankLoanId) {
        navigate(`/finance/bank-loans/${bankLoanId}`);
        return;
      }

      await refreshQuote();
    } catch (err) {
      toast.error(getApiErrorMessage(err, "Unable to proceed to Bank Loan."));
    } finally {
      setSaving(false);
    }
  }

  async function handleCreateInsurance() {
    if (!quote || saving) {
      return;
    }

    try {
      setSaving(true);

      const response = await createInsurance(id);

      if (response?.success === false) {
        throw new Error(response.message || "Unable to create Insurance.");
      }

      const data = response?.data ?? response;
      const insuranceId = data?.id;

      if (!insuranceId) {
        throw new Error(
          "Insurance was created but no Insurance ID was returned.",
        );
      }

      toast.success("Insurance created successfully.");
      window.location.href = `/finance/insurance/${insuranceId}`;
    } catch (err) {
      toast.error(getApiErrorMessage(err, "Unable to create Insurance."));
    } finally {
      setSaving(false);
    }
  }

  async function loadQuotePrintAssets() {
    try {
      setPrintAssetsLoading(true);

      const response = await getCompanyDocuments();
      const documents = Array.isArray(response?.data)
        ? response.data
        : Array.isArray(response)
          ? response
          : [];

      const sealStampDocument = documents.find(
        (document) => document?.name === "Seal & Stamp",
      );

      let sealStampUrl = null;

      if (sealStampDocument?.id) {
        const sealStampBlob = await downloadCompanyDocument(
          sealStampDocument.id,
        );

        if (sealStampBlob instanceof Blob) {
          sealStampUrl = URL.createObjectURL(sealStampBlob);
        }
      }

      setPrintAssets({
        logo: null,
        sealStamp: sealStampUrl,
      });

      return {
        logo: null,
        sealStamp: sealStampUrl,
      };
    } finally {
      setPrintAssetsLoading(false);
    }
  }

  async function handlePrintQuote() {
    if (!id) {
      toast.error("Quote ID is missing.");
      return;
    }

    try {
      setPrinting(true);

      if (companyLoading) {
        toast.error("Company information is still loading.");
        return;
      }

      if (!company) {
        toast.error("Company information could not be loaded.");
        return;
      }

      const response = await getQuotePrint(id);

      if (!response?.success || !response?.data) {
        throw new Error("Quote print data could not be loaded.");
      }

      const printData = {
        ...response.data,

        finance: {
          ...(response.data.finance || {}),
          vehicle_amount: quote?.emi_vehicle_price ?? null,
          vat_amount: quote?.emi_vat_amount ?? null,
          finance_amount: quote?.emi_finance_amount ?? null,
        },
      };

      const assets = await loadQuotePrintAssets();

      if (includeSealStamp && !assets.sealStamp) {
        throw new Error(
          "Company Seal & Stamp is not configured. Please upload a Seal & Stamp document in Company Documents.",
        );
      }

      setPrintQuote(printData);
      setPrintAssets(assets);

      requestAnimationFrame(() => {
        requestAnimationFrame(() => {
          printDocument({
            customerName: printData?.customer?.name,
            documentNumber: printData?.quote_number,
            documentTitle: `${company?.legal_entity_name || "Company"
              } - Quotation - ${printData?.quote_number || id
              } - ${printData?.customer?.name || "Customer"}`,
          });
        });
      });
    } catch (err) {
      console.error("Quote print failed:", err);

      toast.error(
        getApiErrorMessage(
          err,
          "Unable to prepare the quotation for printing.",
        ),
      );
    } finally {
      setPrinting(false);
    }
  }

  if (loading) {
    return (
      <div className="flex min-h-[50vh] items-center justify-center px-4">
        <div className="w-full max-w-md rounded-2xl border border-slate-200 bg-white p-10 text-center shadow-sm">
          <div className="mx-auto mb-3 h-8 w-8 animate-spin rounded-full border-2 border-slate-200 border-t-amber-500" />

          <p className="text-sm font-medium text-slate-600">Loading quote...</p>
        </div>
      </div>
    );
  }

  if (error) {
    return (
      <div className="mx-auto w-full max-w-[1600px] px-4 py-6 sm:px-6 lg:px-8">
        <div className="mb-4">
          <Link
            to="/deals"
            className="text-sm font-semibold text-slate-500 transition hover:text-amber-600"
          >
            ← Back to Deals
          </Link>
        </div>

        <div className="rounded-2xl border border-rose-200 bg-rose-50 p-6">
          <h1 className="text-lg font-bold text-rose-800">
            Unable to load quote
          </h1>

          <p className="mt-2 text-sm text-rose-700">{error}</p>
        </div>
      </div>
    );
  }

  if (!quote) {
    return (
      <div className="p-6">
        <div className="rounded-xl border border-gray-200 bg-white p-10 text-center">
          <h1 className="text-lg font-semibold text-gray-900">
            Quote not found
          </h1>

          <Link
            to="/deals"
            className="mt-4 inline-block text-sm font-medium text-gray-600 underline"
          >
            Back to Deals
          </Link>
        </div>
      </div>
    );
  }

  const vehicleName = [
    quote.vehicle_make,
    quote.vehicle_model,
    quote.vehicle_variant,
  ]
    .filter(Boolean)
    .join(" ");

  const statusActions = quote.deal_closed
    ? []
    : STATUS_ACTIONS[quote.status] || [];
  const expenses = Array.isArray(quote.expenses) ? quote.expenses : [];

  const insuranceFinanceEligible =
    quote?.payment_method === "Finance" &&
    quote?.active_bank_loan?.status === "approved";

  const insuranceCashEligible =
    quote?.payment_method === "Cash" &&
    quote?.cash_deal?.status === "advance_received";

  const insuranceEligible =
    quote?.status === "booked" &&
    !quote?.insurance_applied &&
    (insuranceFinanceEligible || insuranceCashEligible);

  const financeFields = [
    quote.emi_bank_name,
    quote.emi_interest_rate,
    quote.emi_vehicle_price,
    quote.emi_finance_amount,
    quote.emi_tenure_years,
    quote.emi_total_interest,
    quote.emi_total_payable,
    quote.emi_monthly_emi,
  ];

  const hasFinanceData =
    quote.payment_method === "Finance" ||
    financeFields.some(
      (value) => value !== null && value !== undefined && value !== "",
    );

  const canReuseQuote =
    !quote.cash_deal?.id &&
    !quote.active_bank_loan?.id &&
    !quote.loan_approved &&
    !quote.deal_closed &&
    quote.status !== "sold";

  return (
    <div className="mx-auto w-full max-w-[1600px] px-4 py-6 sm:px-6 lg:px-8">
      <div className="no-print-screen">
        {/* Header */}
        <div className="mb-6 flex flex-col gap-5 lg:flex-row lg:items-start lg:justify-between">
          <div>
            <Link
              to="/deals"
              className="text-sm font-medium text-gray-600 hover:text-gray-900"
            >
              ← Back to Deals
            </Link>

            <div className="mt-3 flex flex-wrap items-center gap-3">
              <h1 className="text-2xl font-bold tracking-tight text-slate-900">
                {quote.quote_number || "Quote"}
              </h1>

              <span
                className={`inline-flex rounded-full border px-2.5 py-1 text-[10px] font-bold uppercase tracking-wide ${getStatusClass(
                  quote.status,
                )}`}
              >
                {STATUS_LABELS[quote.status] || quote.status || "-"}
              </span>
              {quote.insurance_applied && (
                <span className="rounded-full bg-blue-100 px-3 py-1 text-xs font-semibold text-blue-700">
                  Insurance Applied
                </span>
              )}

              {quote.loan_approved && (
                <span className="rounded-full bg-green-100 px-3 py-1 text-xs font-semibold text-green-700">
                  Loan Approved
                </span>
              )}

              {quote.deal_closed && (
                <span className="rounded-full bg-green-100 px-3 py-1 text-xs font-semibold text-green-700">
                  Deal Closed
                </span>
              )}
            </div>

            <p className="text-sm text-slate-400">
              Created {formatDate(quote.created_at)}
            </p>
          </div>

          <label className="no-print inline-flex cursor-pointer items-center gap-2 rounded-xl border border-slate-200 bg-white px-4 py-2.5 text-sm font-semibold text-slate-700 shadow-sm">
            <input
              type="checkbox"
              checked={includeSealStamp}
              onChange={(event) => setIncludeSealStamp(event.target.checked)}
              disabled={printing || printAssetsLoading}
              className="h-4 w-4 rounded border-slate-300 text-amber-500 focus:ring-amber-400"
            />

            <span>Add Company Seal &amp; Stamp</span>
          </label>

          <div className="flex flex-wrap gap-2">
            {canReuseQuote && (
              <button
                type="button"
                onClick={() => navigate(`/deals/new?reuse=${quote.id}`)}
                disabled={saving || printing}
                className="no-print inline-flex items-center gap-2 rounded-xl border border-amber-400 bg-amber-50 px-4 py-2.5 text-sm font-semibold text-amber-800 transition hover:bg-amber-100 disabled:cursor-not-allowed disabled:opacity-60"
              >
                Reuse Quote
              </button>
            )}

            <button
              type="button"
              onClick={handlePrintQuote}
              disabled={saving || printing}
              className="no-print inline-flex items-center gap-2 rounded-xl bg-slate-900 px-4 py-2.5 text-sm font-semibold text-white transition hover:bg-slate-800 disabled:cursor-not-allowed disabled:opacity-60"
            >
              {printing ? "Preparing..." : "Print Quote"}
            </button>

            {!isSalesStaff &&
              quote.status === "booked" &&
              quote.payment_method === "Cash" &&
              !quote.deal_closed &&
              (quote.cash_deal?.id ? (
                <Link
                  to={`/finance/cash-deals/${quote.cash_deal.id}`}
                  className="rounded-lg border border-green-300 bg-green-50 px-3 py-2 text-sm font-medium text-green-700 hover:bg-green-100"
                >
                  Open Cash Deal
                </Link>
              ) : (
                <button
                  type="button"
                  onClick={handleProceedToCashDeal}
                  disabled={saving}
                  className="rounded-xl bg-amber-500 px-4 py-2.5 text-sm font-bold text-slate-950 transition hover:bg-amber-400 disabled:cursor-not-allowed disabled:opacity-50"
                >
                  {saving ? "Processing..." : "Proceed to Cash Deal"}
                </button>
              ))}

            {!isSalesStaff &&
              quote.status === "booked" &&
              quote.payment_method === "Finance" &&
              !quote.deal_closed &&
              !quote.loan_approved &&
              (quote.active_bank_loan?.id ? (
                <div className="flex flex-wrap items-center gap-2">
                  <div className="rounded-lg border border-green-300 bg-green-50 px-3 py-2 text-sm font-medium text-green-700">
                    <Link
                      to={`/finance/bank-loans/${quote.active_bank_loan.id}`}
                    >
                      Bank Loan Created
                    </Link>
                  </div>

                  <div className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-sm text-slate-600">
                    Bank:{" "}
                    <span className="font-medium">
                      {quote.active_bank_loan.bank_name ||
                        quote.emi_bank_name ||
                        "Finance Bank"}
                    </span>
                  </div>

                  <div className="h-10 rounded-xl border border-slate-200 bg-white px-3 text-sm text-slate-700 outline-none transition focus:border-amber-400 focus:ring-2 focus:ring-amber-400/15">
                    Priority:{" "}
                    <span className="font-medium capitalize">
                      {quote.active_bank_loan.priority || "-"}
                    </span>
                  </div>
                </div>
              ) : quote.loan_approved ? (
                <div className="rounded-lg border border-green-300 bg-green-50 px-3 py-2 text-sm font-medium text-green-700">
                  Bank Loan Approved
                </div>
              ) : (
                <div className="flex flex-wrap items-center gap-2">
                  <div className="rounded-xl border border-gray-300 bg-gray-50 px-3 py-2 text-sm text-gray-700">
                    Bank:{" "}
                    <span className="font-medium">
                      {quote.emi_bank_name || "From Finance / EMI"}
                    </span>
                  </div>

                  <select
                    value={bankPriority}
                    onChange={(event) => setBankPriority(event.target.value)}
                    disabled={saving}
                    className="rounded-xl border border-gray-300 bg-white px-3 py-2 text-sm text-gray-700 outline-none focus:border-gray-500"
                  >
                    <option value="low">Low Priority</option>
                    <option value="medium">Medium Priority</option>
                    <option value="high">High Priority</option>
                  </select>

                  <button
                    type="button"
                    onClick={handleProceedToBankLoan}
                    disabled={saving}
                    className="rounded-xl bg-amber-500 px-4 py-2.5 text-sm font-bold text-slate-950 transition hover:bg-amber-400 disabled:cursor-not-allowed disabled:opacity-50"
                  >
                    {saving ? "Processing..." : "Proceed to Bank Loan"}
                  </button>
                </div>
              ))}

            {insuranceEligible && (
              <button
                type="button"
                onClick={handleCreateInsurance}
                disabled={saving}
                className="rounded-xl bg-cyan-500 px-4 py-2.5 text-sm font-bold text-white transition hover:bg-cyan-600 disabled:cursor-not-allowed disabled:opacity-50"
              >
                {saving ? "Processing..." : "Apply for Insurance"}
              </button>
            )}

            {statusActions.map((action) => (
              <button
                key={action.value}
                type="button"
                onClick={() => handleStatusChange(action.value)}
                disabled={saving}
                className={`rounded-lg px-4 py-2 text-sm font-medium text-white disabled:cursor-not-allowed disabled:opacity-50 ${action.value === "cancelled"
                  ? "bg-rose-500 hover:bg-rose-600"
                  : "bg-gray-900 hover:bg-gray-800"
                  }`}
              >
                {saving ? "Updating..." : action.label}
              </button>
            ))}
          </div>
        </div>

        <div className="grid gap-6 xl:grid-cols-2">
          {/* Customer */}
          <Section title="Customer">
            <DetailRow label="Customer Name" value={quote.customer_name} />

            <DetailRow label="Mobile" value={quote.customer_mobile} />

            <DetailRow label="Salesperson ID" value={quote.salesperson_id} />
          </Section>

          {/* Vehicle */}
          <Section title="Vehicle">
            <DetailRow label="Vehicle" value={vehicleName} />

            <DetailRow label="Stock ID" value={quote.vehicle_stock_id} />

            <DetailRow label="Year" value={quote.vehicle_year} />

            <DetailRow label="Colour" value={quote.vehicle_colour} />

            <DetailRow label="Mileage" value={quote.vehicle_mileage} />

            <DetailRow
              label="Chassis Number"
              value={quote.vehicle_chassis_number}
            />

            <DetailRow
              label="Engine Number"
              value={quote.vehicle_engine_number}
            />
          </Section>

          {/* Commercial */}
          <Section title="Commercial Details">
            {!editingCommercial ? (
              <>
                <DetailRow label="Price" value={formatCurrency(quote.price)} />

                <DetailRow
                  label="Payment Method"
                  value={quote.payment_method}
                />

                <DetailRow
                  label="Down Payment"
                  value={formatCurrency(quote.down_payment)}
                />

                <DetailRow
                  label="Extra Down Payment"
                  value={formatCurrency(quote.extra_down_payment)}
                />

                <DetailRow
                  label="Deposit Date"
                  value={formatDate(quote.deposit_date)}
                />

                <div className="py-3">
                  <button
                    type="button"
                    onClick={startCommercialEdit}
                    disabled={saving}
                    className="rounded-lg border border-gray-300 px-3 py-2 text-sm font-medium text-gray-700 hover:bg-gray-50 disabled:opacity-50"
                  >
                    Edit Deposit Details
                  </button>
                </div>
              </>
            ) : (
              <>
                {/* Protected fields */}
                <DetailRow label="Price" value={formatCurrency(quote.price)} />

                <DetailRow
                  label="Payment Method"
                  value={quote.payment_method}
                />

                <DetailRow
                  label="Down Payment"
                  value={formatCurrency(quote.down_payment)}
                />

                <EditableField label="Extra Down Payment">
                  <input
                    type="number"
                    min="0"
                    step="0.01"
                    value={extraDownPayment}
                    onChange={(event) =>
                      setExtraDownPayment(event.target.value)
                    }
                    className="h-10 w-full rounded-xl border border-slate-200 bg-white px-3 text-sm text-slate-800 outline-none transition focus:border-amber-400 focus:ring-2 focus:ring-amber-400/15"
                  />
                </EditableField>

                <EditableField label="Deposit Date">
                  <input
                    type="date"
                    value={depositDate}
                    onChange={(event) => setDepositDate(event.target.value)}
                    className="h-10 w-full rounded-xl border border-slate-200 bg-white px-3 text-sm text-slate-800 outline-none transition focus:border-amber-400 focus:ring-2 focus:ring-amber-400/15"
                  />
                </EditableField>

                <div className="flex gap-2 py-3">
                  <button
                    type="button"
                    onClick={saveCommercial}
                    disabled={saving}
                    className="rounded-lg bg-gray-900 px-4 py-2 text-sm font-medium text-white disabled:opacity-50"
                  >
                    {saving ? "Saving..." : "Save"}
                  </button>

                  <button
                    type="button"
                    onClick={cancelCommercialEdit}
                    disabled={saving}
                    className="rounded-lg border border-gray-300 px-4 py-2 text-sm font-medium text-gray-700"
                  >
                    Cancel
                  </button>
                </div>
              </>
            )}
          </Section>

          {/* Historical Finance */}
          {hasFinanceData && (
            <Section title="Historical Finance">
              <DetailRow label="Bank" value={quote.emi_bank_name} />

              <DetailRow
                label="Interest Rate"
                value={quote.emi_interest_rate}
              />

              <DetailRow
                label="Vehicle Price"
                value={formatCurrency(quote.emi_vehicle_price)}
              />

              <DetailRow
                label="VAT Enabled"
                value={quote.emi_vat_enabled ? "Yes" : "No"}
              />

              <DetailRow
                label="VAT Amount"
                value={formatCurrency(quote.emi_vat_amount)}
              />

              <DetailRow
                label="EMI Down Payment"
                value={formatCurrency(quote.emi_down_payment)}
              />

              <DetailRow
                label="Finance Amount"
                value={formatCurrency(quote.emi_finance_amount)}
              />

              <DetailRow
                label="Expense Total"
                value={formatCurrency(quote.emi_expense_total)}
              />

              <DetailRow
                label="Tenure"
                value={
                  quote.emi_tenure_years
                    ? `${quote.emi_tenure_years} years`
                    : "-"
                }
              />

              <DetailRow
                label="Total Interest"
                value={formatCurrency(quote.emi_total_interest)}
              />

              <DetailRow
                label="Total Payable"
                value={formatCurrency(quote.emi_total_payable)}
              />

              <DetailRow
                label="Monthly EMI"
                value={formatCurrency(quote.emi_monthly_emi)}
              />
            </Section>
          )}

          {/* Quote information */}
          <Section title="Quote Information">
            <DetailRow label="Quote Number" value={quote.quote_number} />

            <DetailRow label="Source" value={quote.source} />

            <DetailRow label="Customer ID" value={quote.customer_id} />

            <DetailRow label="Car ID" value={quote.car_id} />

            <DetailRow label="Saved EMI ID" value={quote.emi_sheet_id} />

            <DetailRow
              label="Status"
              value={STATUS_LABELS[quote.status] || quote.status}
            />

            <DetailRow label="Created" value={formatDate(quote.created_at)} />

            <DetailRow
              label="Last Updated"
              value={formatDate(quote.updated_at)}
            />
          </Section>

          {/* Expenses */}
          <Section title="Internal Expenses">
            {!editingExpenses ? (
              <>
                {expenses.length === 0 ? (
                  <div className="py-5 text-sm text-gray-500">
                    No internal expenses recorded.
                  </div>
                ) : (
                  <div className="py-1">
                    {expenses.map((expense) => (
                      <div
                        key={expense.id}
                        className="border-b border-gray-100 py-4 last:border-b-0"
                      >
                        <div className="flex items-start justify-between gap-4">
                          <div>
                            <div className="text-sm font-medium text-gray-900">
                              {expense.name || "Expense"}
                            </div>

                            {expense.description && (
                              <div className="mt-1 text-xs text-gray-500">
                                {expense.description}
                              </div>
                            )}
                          </div>

                          <div className="text-right">
                            <div className="text-sm font-medium text-gray-900">
                              {expense.applies === false
                                ? "Not Applied"
                                : "Applied"}
                            </div>

                            <div className="mt-1 text-sm text-gray-700">
                              Actual: {formatCurrency(expense.actual_amount)}
                            </div>
                          </div>
                        </div>

                        <div className="mt-2 text-xs text-gray-500">
                          Estimated:{" "}
                          {expense.estimated_min !== null
                            ? formatCurrency(expense.estimated_min)
                            : "-"}
                          {" – "}
                          {expense.estimated_max !== null
                            ? formatCurrency(expense.estimated_max)
                            : "-"}
                        </div>
                      </div>
                    ))}
                  </div>
                )}

                {expenses.length > 0 && (
                  <div className="py-3">
                    <button
                      type="button"
                      onClick={startExpenseEdit}
                      disabled={saving}
                      className="rounded-lg border border-gray-300 px-3 py-2 text-sm font-medium text-gray-700 hover:bg-gray-50 disabled:opacity-50"
                    >
                      Edit Expenses
                    </button>
                  </div>
                )}
              </>
            ) : (
              <>
                {expenseDrafts.map((draft) => {
                  const expense = expenses.find(
                    (item) => String(item.id) === String(draft.id),
                  );

                  if (!expense) {
                    return null;
                  }

                  return (
                    <div
                      key={draft.id}
                      className="border-b border-gray-100 py-4 last:border-b-0"
                    >
                      <div className="mb-3">
                        <div className="text-sm font-medium text-gray-900">
                          {expense.name || "Expense"}
                        </div>

                        {expense.description && (
                          <div className="mt-1 text-xs text-gray-500">
                            {expense.description}
                          </div>
                        )}
                      </div>

                      <div className="grid gap-4 md:grid-cols-2">
                        <div>
                          <label className="mb-2 block text-sm text-gray-500">
                            Actual Amount
                          </label>

                          <input
                            type="number"
                            min="0"
                            step="0.01"
                            value={draft.actual_amount}
                            onChange={(event) =>
                              updateExpenseDraft(
                                draft.id,
                                "actual_amount",
                                event.target.value,
                              )
                            }
                            className="h-10 w-full rounded-xl border border-slate-200 bg-white px-3 text-sm text-slate-800 outline-none transition focus:border-amber-400 focus:ring-2 focus:ring-amber-400/15"
                          />
                        </div>

                        <div>
                          <label className="mb-2 block text-sm text-gray-500">
                            Applies
                          </label>

                          <label className="flex min-h-[42px] items-center gap-2 rounded-lg border border-gray-300 px-3 py-2.5">
                            <input
                              type="checkbox"
                              checked={draft.applies}
                              onChange={(event) =>
                                updateExpenseDraft(
                                  draft.id,
                                  "applies",
                                  event.target.checked,
                                )
                              }
                            />

                            <span className="text-sm text-gray-700">
                              Expense applies
                            </span>
                          </label>
                        </div>
                      </div>
                    </div>
                  );
                })}

                <div className="flex gap-2 py-4">
                  <button
                    type="button"
                    onClick={saveExpenses}
                    disabled={saving}
                    className="rounded-lg bg-gray-900 px-4 py-2 text-sm font-medium text-white disabled:opacity-50"
                  >
                    {saving ? "Saving..." : "Save Expenses"}
                  </button>

                  <button
                    type="button"
                    onClick={cancelExpenseEdit}
                    disabled={saving}
                    className="rounded-lg border border-gray-300 px-4 py-2 text-sm font-medium text-gray-700"
                  >
                    Cancel
                  </button>
                </div>
              </>
            )}
          </Section>
        </div>
      </div>
      <QuotePrintTemplate
        quote={printQuote}
        company={company}
        printAssets={printAssets}
        includeSealStamp={includeSealStamp}
      />
    </div>
  );
}
