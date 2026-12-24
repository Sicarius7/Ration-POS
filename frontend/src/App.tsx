import { useCallback, useEffect, useId, useMemo, useState, type FormEvent, type ReactNode } from "react";
import { api, dateLabel, json, limitDecimalPlaces, money, shopPath, stepNumberInput, text, type Row } from "./api";
import { formatLocalDate } from "./date";
import POSPage from "./POSPage";

type Screen = "overview" | "pos" | "items" | "inventory" | "stock-add" | "stock-adjustment" | "orders" | "receives" | "bills" | "payments" | "credits" | "directory" | "master-data";
type StockActionType = "MANUAL_RECEIPT" | "STOCK_ADJUSTMENT";
type StockAdjustmentDirection = "INCREASE" | "DECREASE";
type StockAdjustmentReason = "EXPIRED" | "SPOILED" | "DAMAGED" | "STOLEN" | "PHYSICAL_COUNT" | "ENTRY_CORRECTION" | "OTHER";
type ModalKind = "shop" | "item" | "vendor" | "order" | "receive" | "bill" | "payment" | "apply-credit" | "credit" | "advance" | "refund-advance" | "address" | "master-category" | "master-brand" | "master-manufacturer" | "master-unit" | "master-account" | "master-tax" | "master-shipment-preference" | null;
type MasterCollection = "vendors" | "manufacturers" | "brands" | "categories" | "units" | "accounts" | "taxCodes" | "shipmentPreferences";
type MasterRecords = Record<MasterCollection, Row[]>;
type DocumentKind = "order" | "receive" | "bill" | "payment" | "credit";
type DocumentEdit = { kind: DocumentKind; row: Row } | null;
type DocumentLine = { client_id: string; item_id: string; account_id: string; quantity: string; rate: string; discount_percent: string; tax_code_id: string; gst_rate_percent: string; purchase_unit_id?: string; purchase_conversion_factor?: string };
type DataSet = {
  shops: Row[];
  items: Row[];
  archivedItems: Row[];
  vendors: Row[];
  accounts: Row[];
  addresses: Row[];
  categories: Row[];
  brands: Row[];
  manufacturers: Row[];
  units: Row[];
  shipmentPreferences: Row[];
  archivedMasters: MasterRecords;
  taxCodes: Row[];
  orders: Row[];
  receives: Row[];
  bills: Row[];
  inventory: Row[];
  inventoryActions: Row[];
  posSales: Row[];
  posReturns: Row[];
  payments: Row[];
  credits: Row[];
};

const emptyData: DataSet = {
  shops: [], items: [], archivedItems: [], vendors: [], accounts: [], addresses: [], categories: [],
  brands: [], manufacturers: [], units: [], shipmentPreferences: [],
  archivedMasters: { vendors: [], manufacturers: [], brands: [], categories: [], units: [], accounts: [], taxCodes: [], shipmentPreferences: [] },
  taxCodes: [], orders: [], receives: [], bills: [], inventory: [], inventoryActions: [],
  posSales: [], posReturns: [], payments: [], credits: [],
};

const navigation: { id: Screen; label: string; icon: string; group: string }[] = [
  { id: "overview", label: "Overview", icon: "grid", group: "Workspace" },
  { id: "pos", label: "POS Checkout", icon: "receipt", group: "Workspace" },
  { id: "items", label: "Items", icon: "box", group: "Workspace" },
  { id: "inventory", label: "Overview", icon: "grid", group: "Stock Management" },
  { id: "stock-adjustment", label: "Stock Adjustment", icon: "close", group: "Stock Management" },
  { id: "orders", label: "Purchase orders", icon: "cart", group: "Purchasing" },
  { id: "receives", label: "Receiving", icon: "receive", group: "Purchasing" },
  { id: "bills", label: "Bills", icon: "receipt", group: "Payables" },
  { id: "payments", label: "Payments", icon: "credit", group: "Payables" },
  { id: "credits", label: "Vendor credits", icon: "rotate", group: "Payables" },
  { id: "directory", label: "Directory", icon: "users", group: "Manage" },
  { id: "master-data", label: "Master Data", icon: "settings", group: "Manage" },
];

const stockActionByScreen: Partial<Record<Screen, StockActionType>> = {
  "stock-adjustment": "STOCK_ADJUSTMENT",
};

const today = () => formatLocalDate();
let documentLineSequence = 0;
const nextDocumentLineId = () => `line-${++documentLineSequence}`;
const roundCurrency = (amount: number) => Math.round((amount + Number.EPSILON) * 100) / 100;
function allocateAmount(total: number, weights: number[]): number[] {
  const weightTotal = weights.reduce((sum, weight) => sum + weight, 0);
  let accumulatedWeight = 0;
  let allocated = 0;
  return weights.map((weight) => {
    accumulatedWeight += weight;
    const cumulative = weightTotal ? roundCurrency(total * accumulatedWeight / weightTotal) : 0;
    const share = roundCurrency(cumulative - allocated);
    allocated = cumulative;
    return share;
  });
}
const value = (row: Row, key: string, fallback = "") => text(row[key], fallback);
const activeStatus = (status: unknown) => String(status ?? "").toUpperCase();
const accountByKey = (accounts: Row[], key: string) => accounts.find((account) => account.system_key === key);
const vendorName = (vendors: Row[], id: unknown) =>
  text(vendors.find((vendor) => Number(vendor.id) === Number(id))?.name, "Unknown vendor");
const itemName = (items: Row[], id: unknown) =>
  text(items.find((item) => Number(item.id) === Number(id))?.name, "Unknown item");

function Icon({ name, size = 18 }: { name: string; size?: number }) {
  const paths: Record<string, ReactNode> = {
    grid: <><rect x="3" y="3" width="7" height="7" rx="1.5" /><rect x="14" y="3" width="7" height="7" rx="1.5" /><rect x="3" y="14" width="7" height="7" rx="1.5" /><rect x="14" y="14" width="7" height="7" rx="1.5" /></>,
    box: <><path d="m12 3 9 5-9 5-9-5 9-5Z" /><path d="m3 8 9 5 9-5M3 8v9l9 5 9-5V8M12 13v9" /></>,
    cart: <><circle cx="9" cy="20" r="1" /><circle cx="19" cy="20" r="1" /><path d="M2 3h2l2.4 12.2a2 2 0 0 0 2 1.6h9.8a2 2 0 0 0 2-1.6L22 8H5" /></>,
    receive: <><path d="M12 3v12m-5-5 5 5 5-5" /><path d="M4 17v3h16v-3" /></>,
    receipt: <><path d="M4 3h16v18l-3-2-3 2-2-2-3 2-2-2-3 2V3Z" /><path d="M8 8h8M8 12h8M8 16h4" /></>,
    credit: <><rect x="2" y="5" width="20" height="14" rx="2" /><path d="M2 10h20M6 15h4" /></>,
    rotate: <><path d="M20 7v5h-5M4 17v-5h5" /><path d="M5.5 9a7 7 0 0 1 11.6-2L20 12M4 12l2.9 5a7 7 0 0 0 11.6-2" /></>,
    users: <><path d="M16 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2" /><circle cx="10" cy="7" r="4" /><path d="M20 21v-2a4 4 0 0 0-3-3.9M16 3.1a4 4 0 0 1 0 7.8" /></>,
    search: <><circle cx="11" cy="11" r="7" /><path d="m20 20-4-4" /></>,
    bell: <><path d="M18 8a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9" /><path d="M10 21h4" /></>,
    plus: <><path d="M12 5v14M5 12h14" /></>,
    arrow: <><path d="M5 12h14m-7-7 7 7-7 7" /></>,
    close: <><path d="m18 6-12 12M6 6l12 12" /></>,
    menu: <><path d="M4 6h16M4 12h16M4 18h16" /></>,
    check: <><path d="m5 12 4 4L19 6" /></>,
    clock: <><circle cx="12" cy="12" r="9" /><path d="M12 7v5l3 2" /></>,
    spark: <><path d="m12 3 1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8L12 3ZM19 16l.8 2.2L22 19l-2.2.8L19 22l-.8-2.2L16 19l2.2-.8L19 16Z" /></>,
    dots: <><circle cx="5" cy="12" r="1" /><circle cx="12" cy="12" r="1" /><circle cx="19" cy="12" r="1" /></>,
    chevron: <path d="m9 18 6-6-6-6" />,
    settings: <><circle cx="12" cy="12" r="3" /><path d="m19.4 15 .1.1 1.4 1.1-1.4 2.4-1.7-.7a8 8 0 0 1-1.7 1l-.3 1.8h-2.8l-.3-1.8a8 8 0 0 1-1.7-1l-1.7.7-1.4-2.4 1.4-1.1a7 7 0 0 1 0-2l-1.4-1.1 1.4-2.4 1.7.7a8 8 0 0 1 1.7-1l.3-1.8h2.8l.3 1.8a8 8 0 0 1 1.7 1l1.7-.7 1.4 2.4-1.4 1.1a7 7 0 0 1 0 2Z" /></>,
  };
  return <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{paths[name] ?? paths.grid}</svg>;
}

function quantityLabel(value: unknown) {
  const quantity = Number(value ?? 0);
  return new Intl.NumberFormat("en-IN", { maximumFractionDigits: 2 }).format(Number.isFinite(quantity) ? quantity : 0);
}

function dateTimeLabel(value: unknown) {
  if (!value) return "—";
  const parsed = new Date(String(value));
  return Number.isNaN(parsed.getTime())
    ? String(value)
    : new Intl.DateTimeFormat("en-IN", {
      day: "2-digit", month: "short", year: "numeric",
      hour: "2-digit", minute: "2-digit",
    }).format(parsed);
}

function Status({ status }: { status: unknown }) {
  const raw = activeStatus(status);
  const style = raw === "PAID" || raw === "RECEIVED" || raw === "APPLIED" ? "success"
    : raw === "DRAFT" ? "neutral" : raw === "VOID" || raw === "CANCELLED" ? "muted"
      : raw === "PARTIALLY_PAID" || raw === "PARTIALLY_RECEIVED" || raw === "PARTIALLY_APPLIED" ? "warning" : "info";
  return <span className={`status status-${style}`}><i />{raw.replaceAll("_", " ") || "—"}</span>;
}

function App() {
  const [data, setData] = useState<DataSet>(emptyData);
  const [shopId, setShopId] = useState<number | null>(() => {
    const saved = Number(localStorage.getItem("ration-shop-id"));
    return Number.isFinite(saved) && saved > 0 ? saved : null;
  });
  const [screen, setScreen] = useState<Screen>("overview");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [modal, setModal] = useState<ModalKind>(null);
  const [pageForm, setPageForm] = useState<FormKind | null>(null);
  const [editingMaster, setEditingMaster] = useState<MasterEdit>(null);
  const [editingItem, setEditingItem] = useState<Row | null>(null);
  const [editingDocument, setEditingDocument] = useState<DocumentEdit>(null);
  const [selectedBill, setSelectedBill] = useState<Row | null>(null);
  const [selectedAdvance, setSelectedAdvance] = useState<Row | null>(null);
  const [detailRecord, setDetailRecord] = useState<{ title: string; row: Row } | null>(null);
  const [settlementBill, setSettlementBill] = useState<Row | null>(null);
  const [openingStock, setOpeningStock] = useState(false);
  const [stockActionType, setStockActionType] = useState<StockActionType | null>(null);
  const [billForInventoryReceipt, setBillForInventoryReceipt] = useState<Row | null>(null);
  const [search, setSearch] = useState("");
  const [mobileNav, setMobileNav] = useState(false);

  const currentShop = data.shops.find((shop) => Number(shop.id) === shopId) ?? null;
  const loadShops = useCallback(async () => {
    const shops = await api<Row[]>("/shops");
    const saved = Number(localStorage.getItem("ration-shop-id"));
    const chosen = shops.some((shop) => Number(shop.id) === shopId)
      ? shopId
      : shops.some((shop) => Number(shop.id) === saved) ? saved : Number(shops[0]?.id) || null;
    setData((previous) => ({ ...previous, shops }));
    setShopId(chosen);
    if (chosen) localStorage.setItem("ration-shop-id", String(chosen));
    else localStorage.removeItem("ration-shop-id");
    return chosen;
  }, [shopId]);

  const refresh = useCallback(async (selectedId = shopId) => {
    setLoading(true);
    setError("");
    try {
      const shops = await api<Row[]>("/shops");
      const chosen = shops.some((shop) => Number(shop.id) === selectedId)
        ? selectedId
        : shops.some((shop) => Number(shop.id) === Number(localStorage.getItem("ration-shop-id")))
          ? Number(localStorage.getItem("ration-shop-id")) : Number(shops[0]?.id) || null;
      setData((previous) => ({ ...previous, shops }));
      setShopId(chosen);
      if (!chosen) {
        setData({ ...emptyData, shops });
        return;
      }
      localStorage.setItem("ration-shop-id", String(chosen));
      const base = shopPath(chosen);
      const [items, archivedItems, vendors, accounts, addresses, categories, brands, manufacturers, units, shipmentPreferences, taxCodes,
        orders, receives, bills, payments, credits, inventory, inventoryActions, posSales, posReturns, archivedVendors, archivedManufacturers, archivedBrands, archivedCategories,
        archivedUnits, archivedAccounts, archivedShipmentPreferences, archivedTaxCodes] = await Promise.all([
        api<Row[]>(`${base}/items?limit=200`),
        api<Row[]>(`${base}/items?archived=true&limit=200`),
        api<Row[]>(`${base}/masters/vendors?limit=200`),
        api<Row[]>(`${base}/masters/accounts?limit=200`),
        api<Row[]>(`${base}/addresses`),
        api<Row[]>(`${base}/masters/categories?limit=200`),
        api<Row[]>(`${base}/masters/brands?limit=200`),
        api<Row[]>(`${base}/masters/manufacturers?limit=200`),
        api<Row[]>(`${base}/masters/units?limit=200`),
        api<Row[]>(`${base}/masters/shipment-preferences?limit=200`),
        api<Row[]>(`${base}/masters/tax-codes?limit=200`),
        api<Row[]>(`${base}/purchase-orders?limit=200`),
        api<Row[]>(`${base}/purchase-receives?limit=200`),
        api<Row[]>(`${base}/bills?limit=200`),
        api<Row[]>(`${base}/payments-made?limit=200`),
        api<Row[]>(`${base}/vendor-credits?limit=200`),
        api<Row[]>(`${base}/inventory?limit=200`),
        api<Row[]>(`${base}/inventory/actions?limit=200`),
        api<Row[]>(`${base}/pos/sales?limit=200`),
        api<Row[]>(`${base}/pos/returns`),
        api<Row[]>(`${base}/masters/vendors?archived=true&limit=200`),
        api<Row[]>(`${base}/masters/manufacturers?archived=true&limit=200`),
        api<Row[]>(`${base}/masters/brands?archived=true&limit=200`),
        api<Row[]>(`${base}/masters/categories?archived=true&limit=200`),
        api<Row[]>(`${base}/masters/units?archived=true&limit=200`),
        api<Row[]>(`${base}/masters/accounts?archived=true&limit=200`),
        api<Row[]>(`${base}/masters/shipment-preferences?archived=true&limit=200`),
        api<Row[]>(`${base}/masters/tax-codes?archived=true&limit=200`),
      ]);
        const gstTaxCodes = taxCodes.filter((taxCode) => taxCode.tax_type === "GST");
        const archivedGstTaxCodes = archivedTaxCodes.filter((taxCode) => taxCode.tax_type === "GST");
      setData({ shops, items, archivedItems, vendors, accounts, addresses, categories, brands, manufacturers, units, shipmentPreferences,
          archivedMasters: { vendors: archivedVendors, manufacturers: archivedManufacturers, brands: archivedBrands, categories: archivedCategories, units: archivedUnits, accounts: archivedAccounts, shipmentPreferences: archivedShipmentPreferences, taxCodes: archivedGstTaxCodes },
          taxCodes: gstTaxCodes, orders, receives, bills, payments, credits, inventory, inventoryActions, posSales, posReturns });
    } catch (caught) {
      const message = caught instanceof Error ? caught.message : "Could not load workspace data";
      setError(message === "Internal Server Error"
        ? "The API returned an internal error. Check that the backend is running and its database is migrated."
        : message);
    } finally {
      setLoading(false);
    }
  }, [shopId]);

  useEffect(() => { void refresh(); }, []); // Initial workspace hydration.
  useEffect(() => {
    if (!notice) return;
    const timer = window.setTimeout(() => setNotice(""), 3800);
    return () => window.clearTimeout(timer);
  }, [notice]);

  const run = async (label: string, action: () => Promise<unknown>) => {
    setBusy(true);
    setError("");
    try {
      await action();
      await refresh(shopId);
      setNotice(label);
      setModal(null);
      setPageForm(null);
      setEditingMaster(null);
      setEditingItem(null);
      setEditingDocument(null);
      setOpeningStock(false);
      setStockActionType(null);
      setBillForInventoryReceipt(null);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "The operation could not be completed");
    } finally {
      setBusy(false);
    }
  };

  const openModal = (kind: ModalKind) => {
    setError("");
    if (kind && kind !== "shop" && kind !== "apply-credit" && kind !== "apply-advance" && kind !== "refund-advance") {
      setEditingMaster(null);
      setEditingItem(null);
      setEditingDocument(null);
      setPageForm(kind);
      setModal(null);
      return;
    }
    setModal(kind);
  };
  const navigate = (next: Screen) => {
    setScreen(next);
    setSearch("");
    setMobileNav(false);
    setPageForm(null);
    setEditingMaster(null);
    setEditingItem(null);
    setEditingDocument(null);
    setEditingDocument(null);
    setModal(null);
    setSelectedBill(null);
    setSelectedAdvance(null);
    setOpeningStock(false);
    setStockActionType(null);
    setBillForInventoryReceipt(null);
  };
  const selectedNav = navigation.find((item) => item.id === screen);
  const editDocument = (kind: DocumentKind, row: Row) => {
    setError("");
    setEditingDocument({ kind, row });
    setEditingMaster(null);
    setEditingItem(null);
    setDetailRecord(null);
    setSettlementBill(null);
    setPageForm(kind);
    setModal(null);
  };
  const actions: Record<Screen, { label: string; kind: typeof modal } | null> = {
    overview: { label: "New purchase order", kind: "order" },
    pos: null,
    items: { label: "Add item", kind: "item" },
    inventory: null,
    "stock-add": null,
    "stock-adjustment": null,
    orders: { label: "Create order", kind: "order" },
    receives: { label: "Receive goods", kind: "receive" },
    bills: { label: "Create bill", kind: "bill" },
    payments: { label: "Record payment", kind: "payment" },
    credits: { label: "New vendor credit", kind: "credit" },
    directory: { label: "Add vendor", kind: "vendor" },
    "master-data": null,
  };

  const counts = useMemo(() => ({
    payable: data.bills.filter((bill) => !["PAID", "VOID", "DRAFT"].includes(activeStatus(bill.status)))
      .reduce((sum, bill) => sum + Number(bill.balance_due ?? 0), 0),
    openOrders: data.orders.filter((order) => ["SENT", "PARTIALLY_RECEIVED"].includes(activeStatus(order.status))).length,
    outstandingBills: data.bills.filter((bill) => !["PAID", "VOID", "DRAFT"].includes(activeStatus(bill.status))).length,
    availableCredits: data.credits.filter((credit) => !["VOID", "APPLIED"].includes(activeStatus(credit.status)))
      .reduce((sum, credit) => sum + Number(credit.credits_remaining ?? 0), 0),
  }), [data.bills, data.orders, data.credits]);

  const pageTitle = pageForm ? editingItem ? "Edit item" : editingDocument ? `Edit ${formRecordLabel(editingDocument.kind)}` : editingMaster ? `Edit ${formRecordLabel(editingMaster.kind)}` : modalTitle(pageForm) : selectedNav?.label ?? "Overview";

  return (
    <div className="app-shell">
      {mobileNav && <button className="mobile-backdrop" onClick={() => setMobileNav(false)} aria-label="Close navigation" />}
      <aside className={`sidebar ${mobileNav ? "sidebar-open" : ""}`}>
        <div className="brand-lockup">
          <div className="brand-mark"><span>R</span><i /></div>
          <div><strong>Ration<span>Flow</span></strong><small>INVENTORY &amp; ACCOUNTS</small></div>
          <button className="icon-btn sidebar-close" aria-label="Close navigation" onClick={() => setMobileNav(false)}><Icon name="close" /></button>
        </div>
        <div className="shop-switcher">
          <div className="shop-avatar">{currentShop ? value(currentShop, "shop_name", "S").slice(0, 1).toUpperCase() : "R"}</div>
          <div className="shop-switcher-copy">
            <small>WORKING IN</small>
            <select aria-label="Select shop" value={shopId ?? ""} onChange={(event) => {
              const next = Number(event.target.value) || null;
              setShopId(next);
              if (next) localStorage.setItem("ration-shop-id", String(next));
              void refresh(next);
            }}>
              {data.shops.length === 0 && <option value="">Set up your shop</option>}
              {data.shops.map((shop) => <option key={shop.id} value={shop.id}>{value(shop, "shop_name")}</option>)}
            </select>
          </div>
          <Icon name="chevron" size={15} />
        </div>
        <nav className="side-nav">
          {(["Workspace", "Stock Management", "Purchasing", "Payables", "Manage"] as const).map((group) => (
            <div className="nav-group" key={group}>
              <span className="nav-heading">{group}</span>
              {navigation.filter((entry) => entry.group === group).map((entry) => (
                <button key={entry.id} className={`nav-link ${screen === entry.id ? "nav-link-active" : ""}`} onClick={() => navigate(entry.id)}>
                  <Icon name={entry.icon} size={18} /><span>{entry.label}</span>
                  {entry.id === "bills" && counts.outstandingBills > 0 && <em>{counts.outstandingBills}</em>}
                </button>
              ))}
            </div>
          ))}
        </nav>
        <div className="sidebar-bottom">
          <div className="help-card">
            <div className="help-orbit"><Icon name="spark" size={17} /></div>
            <strong>Everything in its place.</strong>
            <p>Keep purchasing, stock, and payables moving together.</p>
            <button onClick={() => navigate("directory")}>Manage workspace <Icon name="arrow" size={14} /></button>
          </div>
          <div className="profile-row"><div className="profile-avatar">A</div><div><strong>Local operator</strong><small>Workspace owner</small></div><button className="icon-btn" onClick={() => openModal("shop")} aria-label="Add another shop"><Icon name="settings" /></button></div>
        </div>
      </aside>

      <main className="main-panel">
        <header className="topbar">
          <div className="topbar-left">
            <button className="icon-btn mobile-menu" aria-label="Open navigation" onClick={() => setMobileNav(true)}><Icon name="menu" /></button>
            <div className="breadcrumbs"><span>{selectedNav?.group ?? "Workspace"}</span><Icon name="chevron" size={14} /><strong>{pageTitle}</strong></div>
          </div>
          <div className="topbar-tools">
            {!pageForm && screen !== "pos" && <label className="global-search"><Icon name="search" size={17} /><input placeholder="Search this page..." value={search} onChange={(event) => setSearch(event.target.value)} /><kbd>⌘ K</kbd></label>}
            <button className="icon-btn notification-btn" aria-label="Notifications"><Icon name="bell" /><i /></button>
            <span className="topbar-divider" />
            <div className="topbar-date"><span className="today-dot" />{new Intl.DateTimeFormat("en-IN", { weekday: "short", day: "2-digit", month: "short" }).format(new Date())}</div>
          </div>
        </header>

        <div className="page-content">
          {error && <div className="alert alert-error"><span>{error}</span><button onClick={() => setError("")}><Icon name="close" size={16} /></button></div>}
          {loading && !data.shops.length ? <div className="loading-state"><div className="loader" /><span>Preparing your workspace…</span></div>
            : !shopId ? <ShopWelcome onCreate={() => openModal("shop")} />
              : pageForm ? <WorkspaceFormPage title={pageTitle} subtitle={editingMaster || editingItem || editingDocument ? "Update this shop record and save your changes." : modalSubtitle(pageForm)} editing={Boolean(editingMaster || editingItem || editingDocument)} onBack={() => { setPageForm(null); setEditingMaster(null); setEditingItem(null); setEditingDocument(null); }}>
                <WorkspaceForm kind={pageForm} data={data} shopId={shopId} busy={busy} initialBill={selectedBill} initialAdvance={selectedAdvance} initialMaster={editingMaster} initialItem={editingItem} initialDocument={editingDocument} onRefresh={() => refresh(shopId)} onSubmit={(label, action) => void run(label, action)} />
              </WorkspaceFormPage>
              : <>
                <div className="page-heading">
                  <div><div className="eyebrow">{screen === "overview" ? "YOUR BUSINESS AT A GLANCE" : selectedNav?.group === "Stock Management" ? "STOCK MANAGEMENT" : `${currentShop ? value(currentShop, "shop_name") : "SHOP"} · WORKSPACE`}</div><h1>{screen === "overview" ? "Good business starts here." : pageTitle}</h1>
                    <p>{screen === "overview" ? "A clear view of what's moving, what's due, and what's next." : subtitleFor(screen)}</p></div>
                  <div className="heading-actions">
                    {screen === "overview" && <button className="button button-quiet" onClick={() => void refresh(shopId)}><Icon name="rotate" size={16} /> Refresh</button>}
                    {screen === "credits" && <button className="button button-quiet" onClick={() => openModal("advance")}><Icon name="plus" size={17} />New advanced payment</button>}
                    {screen === "inventory" && <button className="button button-primary" onClick={() => setOpeningStock(true)}><Icon name="plus" size={17} />Set opening stock</button>}
                    {stockActionByScreen[screen] && <button className="button button-primary" onClick={() => setStockActionType(stockActionByScreen[screen] ?? null)}><Icon name="plus" size={17} />{stockActionSubmitLabel(stockActionByScreen[screen]!)}</button>}
                    {actions[screen] && <button className="button button-primary" onClick={() => openModal(actions[screen]!.kind)}><Icon name="plus" size={17} />{actions[screen]!.label}</button>}
                  </div>
                </div>
                {screen === "overview" && <Dashboard data={data} counts={counts} navigate={navigate} openModal={openModal} />}
                {screen === "pos" && <POSPage key={shopId} shopId={shopId} sales={data.posSales} returns={data.posReturns} onRefresh={() => refresh(shopId)} />}
                {screen === "items" && <ItemsPage data={data} archivedItems={data.archivedItems} search={search} onView={(title, row) => setDetailRecord({ title, row })} onEdit={(item) => {
                  setError("");
                  setEditingItem(item);
                  setEditingMaster(null);
                  setEditingDocument(null);
                  setPageForm("item");
                }} onDelete={(item) => {
                  if (!window.confirm(`Archive item "${value(item, "name", "this item")}"? It will be removed from active items.`)) return;
                  void run("Item archived", () => api(`${shopPath(shopId)}/items/${item.id}`, { method: "DELETE" }));
                }} onRestore={(id) => void run("Item restored", () => api(`${shopPath(shopId)}/items/${id}/restore`, { method: "POST" }))} />}
                {screen === "inventory" && <InventoryPage inventory={data.inventory} search={search} />}
                {screen === "stock-add" && <StockAddPage
                  inventory={data.inventory}
                  vendors={data.vendors}
                  bills={data.bills}
                  search={search}
                  onReceiveBill={setBillForInventoryReceipt}
                />}
                {stockActionByScreen[screen] && <StockActionPage
                  actionType={stockActionByScreen[screen]!}
                  actions={data.inventoryActions}
                  inventory={data.inventory}
                  search={search}
                  onVoid={(id) => {
                    if (!window.confirm("Void this stock action and reverse its inventory and accounting entries?")) return;
                    void run("Stock action voided", () => api(`${shopPath(shopId)}/inventory/actions/${id}/void`, { method: "POST" }));
                  }}
                />}
                {screen === "orders" && <OrdersPage data={data} search={search} onView={(title, row) => setDetailRecord({ title, row })} onEdit={(row) => editDocument("order", row)} onSend={(id) => void run("Purchase order sent", () => api(`${shopPath(shopId)}/purchase-orders/${id}/send`, { method: "POST" }))} onCancel={(id) => void run("Purchase order cancelled", () => api(`${shopPath(shopId)}/purchase-orders/${id}/cancel`, { method: "POST" }))} />}
                {screen === "receives" && <ReceivesPage data={data} search={search} onView={(title, row) => setDetailRecord({ title, row })} onEdit={(row) => editDocument("receive", row)} onPost={(id) => void run("Receipt posted", () => api(`${shopPath(shopId)}/purchase-receives/${id}/receive`, { method: "POST" }))} onCancel={(id) => void run("Receipt cancelled", () => api(`${shopPath(shopId)}/purchase-receives/${id}/cancel`, { method: "POST" }))} />}
                {screen === "bills" && <BillsPage data={data} search={search} onView={(title, row) => setDetailRecord({ title, row })} onEdit={(row) => editDocument("bill", row)} onOpen={(id) => void run("Bill opened", () => api(`${shopPath(shopId)}/bills/${id}/open`, json("POST")))} onVoid={(id) => void run("Bill voided", () => api(`${shopPath(shopId)}/bills/${id}/void`, { method: "POST" }))} onPay={(bill) => { setSelectedBill(bill); openModal("payment"); }} onApplyCredit={(bill) => { setSelectedBill(bill); openModal("apply-credit"); }} onReceiveStock={(bill) => setBillForInventoryReceipt(bill)} />}
                {screen === "payments" && <PaymentsPage data={data} search={search} onBillClick={(id) => {
                  setSettlementBill(null);
                  void api<Row>(`${shopPath(shopId)}/bills/${id}`)
                    .then(setSettlementBill)
                    .catch((caught: unknown) => setError(caught instanceof Error ? caught.message : "Could not load bill settlement"));
                }} />}
                {screen === "credits" && <CreditsPage data={data} search={search} onView={(title, row) => setDetailRecord({ title, row })} onViewAdvance={(row) => { void api<Row>(`${shopPath(shopId)}/vendor-advances/${row.id}`).then((detail) => setDetailRecord({ title: "Advanced payment", row: detail })).catch((caught: unknown) => setError(caught instanceof Error ? caught.message : "Could not load advanced payment")); }} onRefund={(row) => { setSelectedAdvance(row); openModal("refund-advance"); }} onEdit={(row) => editDocument("credit", row)} onOpen={(id) => void run("Vendor credit opened", () => api(`${shopPath(shopId)}/vendor-credits/${id}/open`, { method: "POST" }))} onVoid={(id) => { if (window.confirm("Void this credit and reverse its accounting entry?")) void run("Vendor credit voided", () => api(`${shopPath(shopId)}/vendor-credits/${id}/void`, { method: "POST" })); }} />}
                {screen === "directory" && <DirectoryPage data={data} search={search} onView={(title, row) => setDetailRecord({ title, row })} onEditVendor={(row) => {
                  setError("");
                  setEditingMaster({ kind: "vendor", row });
                  setEditingItem(null);
                  setEditingDocument(null);
                  setPageForm("vendor");
                }} onEditAddress={(row) => {
                  setError("");
                  setEditingMaster({ kind: "address", row });
                  setEditingItem(null);
                  setEditingDocument(null);
                  setPageForm("address");
                }} onAddress={(kind) => openModal(kind ?? "address")} onMasterData={() => navigate("master-data")} />}
                {screen === "master-data" && <MasterDataPage data={data} search={search} onView={(title, row) => setDetailRecord({ title, row })} onAdd={(kind) => openModal(kind)} onEdit={(kind, row) => {
                  setError("");
                  setEditingMaster({ kind, row });
                  setEditingItem(null);
                  setEditingDocument(null);
                  setPageForm(kind);
                  setModal(null);
                }} onRestore={(section, row) => void run(`${section.singular} restored`, () => api(`${shopPath(shopId)}/masters/${section.endpoint}/${row.id}/restore`, { method: "POST" }))} onDelete={(section, row) => {
                  const recordName = value(row, "name", value(row, "code", section.singular));
                  if (!window.confirm(`Archive ${section.singular.toLowerCase()} "${recordName}"? It will be removed from active lists.`)) return;
                  void run(`${section.singular} archived`, () => api(`${shopPath(shopId)}/masters/${section.endpoint}/${row.id}`, { method: "DELETE" }));
                }} />}
              </>}
        </div>
      </main>

      {notice && <div className="toast"><span className="toast-check"><Icon name="check" size={15} /></span>{notice}</div>}
      {detailRecord && shopId !== null && <Modal title={detailRecord.title} subtitle="Record details and change history" onClose={() => setDetailRecord(null)}><RecordDetails row={detailRecord.row} shopId={shopId} entityType={auditEntityType(detailRecord.title)} /></Modal>}
      {settlementBill && shopId && <Modal title={`Bill ${value(settlementBill, "bill_number")}`} subtitle="Payment and settlement breakdown" onClose={() => setSettlementBill(null)}><BillSettlementSummary bill={settlementBill} credits={data.credits} onEditPayment={(payment) => editDocument("payment", payment)} onPostPayment={(id) => {
        setSettlementBill(null);
        void run("Payment posted", () => api(`${shopPath(shopId)}/payments-made/${id}/paid`, { method: "POST" }));
      }} onVoidPayment={(id) => {
        setSettlementBill(null);
        void run("Payment voided", () => api(`${shopPath(shopId)}/payments-made/${id}/void`, { method: "POST" }));
      }} /></Modal>}
      {openingStock && shopId && <Modal title="Set opening stock" subtitle="Record the starting stock count for this shop." onClose={() => setOpeningStock(false)}>
        <InventoryOpeningForm inventory={data.inventory} busy={busy} onSubmit={(lines) => void run("Opening stock recorded", () => api(`${shopPath(shopId)}/inventory/opening-balances`, json("POST", { lines })))} />
      </Modal>}
      {stockActionType && shopId && <Modal title={stockActionTitle(stockActionType)} subtitle={stockActionSubtitle(stockActionType)} onClose={() => setStockActionType(null)}>
        <InventoryActionForm
          actionType={stockActionType}
          data={data}
          shopId={shopId}
          busy={busy}
          onRefresh={() => refresh(shopId)}
          onCreateItem={async (label, action) => {
            setBusy(true);
            setError("");
            try {
              const created = await action();
              await refresh(shopId);
              setNotice(label);
              return created;
            } catch (caught) {
              setError(caught instanceof Error ? caught.message : "Item creation could not be completed");
              return null;
            } finally {
              setBusy(false);
            }
          }}
          onSubmit={(payload) => void run("Stock action recorded", () => api(`${shopPath(shopId)}/inventory/actions`, json("POST", payload)))}
        />
      </Modal>}
      {billForInventoryReceipt && shopId && <Modal title={`Receive stock · ${value(billForInventoryReceipt, "bill_number")}`} subtitle="Record delivered goods from this bill. This does not change the bill balance." onClose={() => setBillForInventoryReceipt(null)}>
        <BillInventoryReceiptForm bill={billForInventoryReceipt} items={data.items} units={data.units} busy={busy} onSubmit={(payload) => void run("Stock received", () => api(`${shopPath(shopId)}/bills/${billForInventoryReceipt.id}/inventory-receipts`, json("POST", payload)))} />
      </Modal>}
      {modal && (shopId || modal === "shop") && <Modal title={modalTitle(modal)} subtitle={modalSubtitle(modal)} onClose={() => setModal(null)}>
        {modal === "shop" ? <ShopForm busy={busy} onSubmit={(payload) => void run("Shop created", async () => {
          const created = await api<Row>("/shops", json("POST", payload));
          const shops = await loadShops();
          const newShopId = Number(created.id) || shops;
          if (newShopId) { setShopId(newShopId); localStorage.setItem("ration-shop-id", String(newShopId)); }
          await refresh(newShopId);
        })} />
          : shopId !== null ? <WorkspaceForm kind={modal} data={data} shopId={shopId} busy={busy} initialBill={selectedBill} initialAdvance={selectedAdvance} initialMaster={null} initialItem={null} initialDocument={null} onRefresh={() => refresh(shopId)} onSubmit={(label, action) => void run(label, action)} /> : null}
      </Modal>}
    </div>
  );
}

function subtitleFor(screen: Screen) {
  const descriptions: Record<Screen, string> = {
    overview: "", pos: "Scan products, take payment, and keep the checkout moving.", items: "Your goods catalog, organized and ready for every purchase.", inventory: "Stock on hand and moving weighted-average valuation.", "stock-add": "Receive catalog items into stock from vendor bills.", "stock-adjustment": "Increase or decrease stock and record why the quantity changed.", orders: "Create orders, track delivery, and keep your vendor commitments clear.",
    receives: "Record partial deliveries and update stock when each receipt is posted.", bills: "Track vendor invoices, balances, and what needs attention.", payments: "Track outgoing payments and bill settlement adjustments together.", credits: "Credit notes and advanced payments available to settle bills.", directory: "The people and places behind your purchasing workflow.", "master-data": "Manage the shared records used across your shop.",
  };
  return descriptions[screen];
}

function stockActionLabel(actionType: string) {
  const labels: Record<string, string> = {
    MANUAL_RECEIPT: "Manual addition",
    STOCK_ADJUSTMENT: "Stock adjustment",
  };
  return labels[actionType] ?? actionType.replaceAll("_", " ");
}

function stockActionTitle(actionType: StockActionType) {
  return ({
    MANUAL_RECEIPT: "Add stock",
    STOCK_ADJUSTMENT: "Stock Adjustment",
  })[actionType];
}

function stockActionSubtitle(actionType: StockActionType) {
  return ({
    MANUAL_RECEIPT: "Add items with a unit cost. The item’s purchase account is used automatically, and its value updates the moving weighted average.",
    STOCK_ADJUSTMENT: "Adjust stock up or down at its moving weighted-average cost. Decreases post to Inventory Loss / Damaged Goods; increases post to Inventory Adjustment Gain.",
  })[actionType];
}

function stockActionSubmitLabel(actionType: StockActionType) {
  return ({
    MANUAL_RECEIPT: "Add stock",
    STOCK_ADJUSTMENT: "Record adjustment",
  })[actionType];
}

function ShopWelcome({ onCreate }: { onCreate: () => void }) {
  return <section className="welcome-card"><div className="welcome-visual"><div className="welcome-circle circle-one" /><div className="welcome-circle circle-two" /><div className="welcome-box"><Icon name="box" size={36} /></div><span className="welcome-spark spark-one">✦</span><span className="welcome-spark spark-two">✳</span></div>
    <div className="welcome-copy"><span className="eyebrow">YOUR NEW WORKSPACE</span><h2>Let’s get your shop set up.</h2><p>Create a shop to start managing your goods, purchase orders, purchase receipts, and vendor bills in one place.</p><button className="button button-primary" onClick={onCreate}><Icon name="plus" size={17} /> Set up your shop</button></div></section>;
}

function WorkspaceFormPage({ title, subtitle, editing, onBack, children }: { title: string; subtitle: string; editing: boolean; onBack: () => void; children: ReactNode }) {
  return <section className="workspace-form-page">
    <div className="workspace-form-heading">
      <button className="button button-quiet button-small" type="button" onClick={onBack}><Icon name="arrow" size={15} /> Back</button>
      <div><span className="eyebrow">{editing ? "WORKSPACE · EDIT RECORD" : "WORKSPACE · NEW RECORD"}</span><h1>{title}</h1><p>{subtitle}</p></div>
    </div>
    <div className="panel workspace-form-panel">{children}</div>
  </section>;
}

function Dashboard({ data, counts, navigate, openModal }: {
  data: DataSet; counts: { payable: number; openOrders: number; outstandingBills: number; availableCredits: number };
  navigate: (screen: Screen) => void; openModal: (kind: ModalKind) => void;
}) {
  const recent: (Row & { _kind: string; _date: unknown; _label: unknown; _amount: unknown })[] = [
    ...data.bills.map((row) => ({ ...row, _kind: "Bill", _date: row.bill_date, _label: row.bill_number, _amount: row.total })),
    ...data.orders.map((row) => ({ ...row, _kind: "Purchase order", _date: row.order_date, _label: row.po_number, _amount: row.total })),
    ...data.receives.map((row) => ({ ...row, _kind: "Purchase receipt", _date: row.received_date, _label: row.receive_number, _amount: null })),
  ].sort((a, b) => String(b._date ?? "").localeCompare(String(a._date ?? ""))).slice(0, 5);
  const monthly = Array.from({ length: 6 }, (_, index) => {
    const date = new Date();
    date.setMonth(date.getMonth() - (5 - index));
    const amount = data.bills.filter((bill) => {
      const parsed = new Date(String(bill.bill_date ?? ""));
      return parsed.getMonth() === date.getMonth() && parsed.getFullYear() === date.getFullYear() && activeStatus(bill.status) !== "VOID";
    }).reduce((sum, bill) => sum + Number(bill.total ?? 0), 0);
    return { label: new Intl.DateTimeFormat("en", { month: "short" }).format(date), amount };
  });
  const maxAmount = Math.max(...monthly.map((month) => month.amount), 1);
  const dueBills = data.bills.filter((bill) => !["PAID", "VOID", "DRAFT"].includes(activeStatus(bill.status))).slice(0, 4);
  const shortcuts: { label: string; detail: string; icon: string; kind: "item" | "order" | "receive" | "bill" }[] = [
    { label: "Add an item", detail: "Grow your catalog", icon: "box", kind: "item" },
    { label: "Create purchase order", detail: "Order from a vendor", icon: "cart", kind: "order" },
    { label: "Record delivery", detail: "Log a delivery", icon: "receive", kind: "receive" },
    { label: "Record a bill", detail: "Track an invoice", icon: "receipt", kind: "bill" },
  ];
  return <>
    <section className="welcome-banner"><div className="banner-content"><div className="banner-pill"><span /> ALL YOUR SHOP OPERATIONS, TOGETHER</div><h2>Make room for <em>good work.</em></h2><p>Stay on top of purchasing and payables, with your stock story connected from order to delivery.</p><button className="banner-link" onClick={() => navigate("orders")}>Explore purchasing <Icon name="arrow" size={15} /></button></div><div className="banner-art" aria-hidden="true"><div className="art-glow" /><div className="art-sun" /><div className="art-arch" /><div className="art-shelf shelf-one"><i /><i /><i /></div><div className="art-shelf shelf-two"><i /><i /><i /></div><div className="art-plant"><b /><i /><i /><i /></div><div className="art-cube" /><div className="art-stem" /></div></section>
    <section className="metric-grid">
      <Metric icon="receipt" label="Outstanding payables" amount={money(counts.payable)} detail={`${counts.outstandingBills} ${counts.outstandingBills === 1 ? "bill" : "bills"} to follow up`} tone="peach" onClick={() => navigate("bills")} />
      <Metric icon="cart" label="Open purchase orders" amount={String(counts.openOrders)} detail="Orders in progress" tone="blue" onClick={() => navigate("orders")} />
      <Metric icon="box" label="Items in catalog" amount={String(data.items.length)} detail="Goods ready to order" tone="green" onClick={() => navigate("items")} />
      <Metric icon="rotate" label="Available vendor credits" amount={money(counts.availableCredits)} detail="Ready to apply to bills" tone="lavender" onClick={() => navigate("credits")} />
    </section>
    <section className="dashboard-grid">
      <div className="panel spend-panel"><div className="panel-heading"><div><h3>Purchasing overview</h3><p>Bill totals across the last six months</p></div><span className="panel-icon"><Icon name="receipt" /></span></div>
        {data.bills.length === 0 ? <EmptyInline title="Your spend story starts here" detail="Bills you record will show up in this overview." /> : <div className="chart-wrap"><div className="chart-y"><span>{money(maxAmount).replace(/\.00$/, "")}</span><span>{money(maxAmount / 2).replace(/\.00$/, "")}</span><span>₹0</span></div><div className="chart-area"><div className="chart-gridline line-one" /><div className="chart-gridline line-two" /><div className="chart-gridline line-three" /><div className="bars">{monthly.map((month) => <div key={`${month.label}-${monthly.indexOf(month)}`} className="bar-col"><div className="bar-tooltip">{money(month.amount)}</div><div className={`bar ${month.amount > 0 ? "bar-filled" : ""}`} style={{ height: `${Math.max(4, month.amount / maxAmount * 100)}%` }} /><span>{month.label}</span></div>)}</div></div></div>}
        <div className="chart-footnote"><span><i /> Bill total</span><span>INR · Based on recorded bills</span></div>
      </div>
      <div className="panel shortcuts-panel"><div className="panel-heading"><div><h3>Quick actions</h3><p>Keep the workflow moving</p></div><span className="small-label">SHORTCUTS</span></div>
        <div className="shortcut-list">{shortcuts.map((shortcut) => <button key={shortcut.kind} className="shortcut" onClick={() => openModal(shortcut.kind)}><span className={`shortcut-icon ${shortcut.kind}`}><Icon name={shortcut.icon} size={18} /></span><span className="shortcut-copy"><strong>{shortcut.label}</strong><small>{shortcut.detail}</small></span><Icon name="arrow" size={16} /></button>)}</div>
      </div>
    </section>
    <DashboardStockOverview inventory={data.inventory} navigate={navigate} />
    <section className="dashboard-grid bottom-grid">
      <div className="panel activity-panel"><div className="panel-heading"><div><h3>Recent activity</h3><p>The latest changes across your shop</p></div><button className="text-button" onClick={() => navigate("orders")}>View purchasing <Icon name="arrow" size={14} /></button></div>
        {recent.length === 0 ? <EmptyInline title="A clean slate" detail="Your purchases and bills will appear here as you go." /> : <div className="activity-list">{recent.map((row) => <div className="activity-row" key={`${row._kind}-${row.id}`}><span className={`activity-icon ${row._kind === "Bill" ? "activity-bill" : row._kind === "Purchase order" ? "activity-order" : "activity-stock"}`}><Icon name={row._kind === "Bill" ? "receipt" : row._kind === "Purchase order" ? "cart" : "receive"} size={16} /></span><div className="activity-main"><strong>{text(row._label)}</strong><small>{row._kind} · {vendorName(data.vendors, row.vendor_id)}</small></div><Status status={row.status} /><span className="activity-amount">{row._amount == null ? dateLabel(row._date) : money(row._amount)}</span></div>)}</div>}
      </div>
      <div className="panel due-panel"><div className="panel-heading"><div><h3>Needs your attention</h3><p>Open bills with a balance due</p></div><span className="attention-count">{dueBills.length}</span></div>
        {dueBills.length === 0 ? <div className="all-clear"><span><Icon name="check" size={19} /></span><strong>All caught up</strong><p>No open bill balances to chase right now.</p></div> : <div className="due-list">{dueBills.map((bill) => <button key={bill.id} className="due-item" onClick={() => navigate("bills")}><span className="due-marker" /><span className="due-copy"><strong>{value(bill, "bill_number")}</strong><small>{vendorName(data.vendors, bill.vendor_id)} · due {dateLabel(bill.due_date)}</small></span><b>{money(bill.balance_due)}</b><Icon name="chevron" size={15} /></button>)}</div>}
        <button className="panel-footer-link" onClick={() => navigate("bills")}>Open bills <Icon name="arrow" size={14} /></button>
      </div>
    </section>
    <div className="dashboard-footer"><span>Built for thoughtful shopkeeping.</span><span>{text(data.shops[0]?.default_currency, "INR")} · Your data stays in your workspace</span></div>
  </>;
}

function DashboardStockOverview({ inventory, navigate }: { inventory: Row[]; navigate: (screen: Screen) => void }) {
  const stockedItems = inventory.filter((row) => Number(row.on_hand) > 0).length;
  const totalValue = inventory.reduce((sum, row) => sum + Number(row.stock_value ?? 0), 0);
  const rows = [...inventory].sort((left, right) =>
    String(left.name ?? "").localeCompare(String(right.name ?? ""))
  ).slice(0, 5);
  return <section className="panel stock-overview-panel">
    <div className="panel-heading">
      <div><h3>Stock management overview</h3><p>Current quantities and moving weighted-average valuation</p></div>
      <div className="stock-overview-actions">
        <button className="text-button" onClick={() => navigate("inventory")}>View inventory <Icon name="arrow" size={14} /></button>
      </div>
    </div>
    <div className="metric-grid stock-overview-metrics">
      <Metric icon="box" label="Inventory value" amount={money(totalValue)} detail="Current stock value" tone="green" onClick={() => navigate("inventory")} />
      <Metric icon="box" label="Catalog items" amount={String(inventory.length)} detail="Items tracked in stock" tone="blue" onClick={() => navigate("inventory")} />
      <Metric icon="check" label="Items with stock" amount={String(stockedItems)} detail="Positive on-hand quantity" tone="green" onClick={() => navigate("inventory")} />
    </div>
    <div className="stock-overview-table-heading"><strong>Inventory snapshot</strong><span>Showing {rows.length} of {inventory.length} items</span></div>
    {rows.length ? <Table columns={["Item", "Unit", "On hand", "Stock value"]}>
      {rows.map((row) => <tr key={row.item_id}>
        <td><strong>{value(row, "name")}</strong><small className="table-secondary">{value(row, "sku")}</small></td>
        <td>{value(row, "unit_abbreviation")}</td>
        <td className="amount-cell">{quantityLabel(row.on_hand)}</td>
        <td className="amount-cell">{money(row.stock_value)}</td>
      </tr>)}
    </Table> : <EmptyInline title="No inventory yet" detail="Receive catalog items from a vendor bill to start tracking stock value." />}
  </section>;
}

function Metric({ icon, label, amount, detail, tone, onClick }: { icon: string; label: string; amount: string; detail: string; tone: string; onClick: () => void }) {
  return <button className="metric-card" onClick={onClick}><div className="metric-top"><span className={`metric-icon ${tone}`}><Icon name={icon} size={18} /></span><Icon name="arrow" size={15} /></div><span className="metric-label">{label}</span><strong className="metric-value">{amount}</strong><span className="metric-detail">{detail}</span></button>;
}

function EmptyInline({ title, detail }: { title: string; detail: string }) {
  return <div className="empty-inline"><span className="empty-mark"><Icon name="spark" size={17} /></span><strong>{title}</strong><p>{detail}</p></div>;
}

function ItemsPage({ data, archivedItems, search, onView, onEdit, onDelete, onRestore }: { data: DataSet; archivedItems: Row[]; search: string; onView: (title: string, row: Row) => void; onEdit: (item: Row) => void; onDelete: (item: Row) => void; onRestore: (id: number) => void }) {
  const [view, setView] = useState<"active" | "archived">("active");
  const source = view === "active" ? data.items : archivedItems;
  const rows = source.filter((item) => `${item.name} ${item.sku ?? ""} ${item.type}`.toLowerCase().includes(search.toLowerCase()));
  const isArchived = view === "archived";
  return <>  <div className="summary-strip"><span><strong>{data.items.length}</strong> active items</span><span><strong>{archivedItems.length}</strong> archived items</span><span className="strip-note">Opening stock and vendor bill receipts update inventory</span></div>
    <div className="item-view-tabs" role="tablist" aria-label="Item status">
      <button type="button" role="tab" aria-selected={!isArchived} className={!isArchived ? "item-view-tab item-view-tab-active" : "item-view-tab"} onClick={() => setView("active")}>Active <small>{data.items.length}</small></button>
      <button type="button" role="tab" aria-selected={isArchived} className={isArchived ? "item-view-tab item-view-tab-active" : "item-view-tab"} onClick={() => setView("archived")}>Archived <small>{archivedItems.length}</small></button>
    </div>
    <section className="panel table-panel"><PanelTitle title={isArchived ? "Archived items" : "Goods catalog"} detail={isArchived ? "Restore archived items to return them to the active catalog." : "Items available for purchase documents"} count={rows.length} /><Table columns={["Item", "SKU", "Category", "Unit", "Purchase cost", "Status", "Actions"]} empty={rows.length === 0 ? isArchived ? "No archived items." : "No items yet. Add a goods item to begin your catalog." : undefined}>
      {rows.map((item) => <RecordRow key={item.id} row={item} title={isArchived ? "Archived item" : "Item"} onOpen={onView}><td><div className="product-cell"><span className="product-thumb"><Icon name="box" size={19} /></span><div><strong>{value(item, "name")}</strong><small>{value(item, "item_type", "SINGLE_ITEM").replaceAll("_", " ")}</small></div></div></td><td className="mono">{value(item, "sku")}</td><td>{text(data.categories.find((row) => Number(row.id) === Number(item.category_id))?.name)}</td><td>{text(data.units.find((row) => Number(row.id) === Number(item.unit_id))?.abbreviation)}</td><td className="amount-cell">{item.purchase_info_enabled ? money(item.cost_price) : "—"}</td><td><span className={`status ${isArchived ? "status-muted" : "status-success"}`}><i />{isArchived ? "Archived" : "Active"}</span></td><td><RowActions>{isArchived ? <button onClick={() => onRestore(Number(item.id))}>Unarchive</button> : <><button onClick={() => onEdit(item)}>Edit</button><button className="danger-action" onClick={() => onDelete(item)}>Archive</button></>}</RowActions></td></RecordRow>)}
    </Table></section></>;
}

function InventoryPage({ inventory, search }: { inventory: Row[]; search: string }) {
  const query = search.toLowerCase();
  const rows = inventory.filter((row) => `${row.name} ${row.sku ?? ""}`.toLowerCase().includes(query));
  const stockedItems = inventory.filter((row) => Number(row.on_hand) > 0).length;
  const totalValue = inventory.reduce((sum, row) => sum + Number(row.stock_value ?? 0), 0);
  return <>
    <div className="summary-strip"><span><strong>{inventory.length}</strong> catalog items</span><span><strong>{stockedItems}</strong> with stock</span><span><strong>{money(totalValue)}</strong> inventory value</span></div>
    <div className="info-banner"><span className="info-banner-icon"><Icon name="box" /></span><span><strong>Available stock equals on-hand stock.</strong><small>Stock movements use moving weighted-average cost. Receipts can come from vendor bills or manual additions.</small></span></div>
    <section className="panel table-panel"><PanelTitle title="Shop inventory" detail="Physical quantity and moving weighted-average valuation" count={rows.length} /><Table columns={["Item", "SKU", "Unit", "On hand", "Avg. cost", "Stock value", "Opening stock"]} empty={rows.length === 0 ? "No inventory items match this search." : undefined}>
      {rows.map((row) => <tr key={row.item_id}>
        <td><div className="product-cell"><span className="product-thumb"><Icon name="box" size={19} /></span><strong>{value(row, "name")}</strong></div></td>
        <td className="mono">{value(row, "sku")}</td><td>{value(row, "unit_abbreviation")}</td>
        <td className="amount-cell">{quantityLabel(row.on_hand)}</td>
        <td className="amount-cell">{money(row.average_unit_cost)}</td><td className="amount-cell">{money(row.stock_value)}</td>
        <td><span className={`status ${row.opening_balance_allowed ? "status-muted" : "status-success"}`}><i />{row.opening_balance_allowed ? "Available" : "Locked"}</span></td>
      </tr>)}
    </Table></section>
  </>;
}

function StockAddPage({ inventory, vendors, bills, search, onReceiveBill }: {
  inventory: Row[];
  vendors: Row[];
  bills: Row[];
  search: string;
  onReceiveBill: (bill: Row) => void;
}) {
  const eligibleBills = bills.filter((bill) =>
    !["DRAFT", "VOID"].includes(activeStatus(bill.status))
    && (Array.isArray(bill.lines) ? bill.lines as Row[] : []).some((line) =>
      line.item_id != null && Number(line.remaining_quantity ?? line.quantity) > 0)
  );
  const rows = eligibleBills.filter((bill) => {
    const lines = Array.isArray(bill.lines) ? bill.lines as Row[] : [];
    const itemText = lines.filter((line) =>
      line.item_id != null && Number(line.remaining_quantity ?? line.quantity) > 0
    ).map((line) => value(
      inventory.find((item) => Number(item.item_id) === Number(line.item_id)) ?? { id: 0 },
      "name",
      "Catalog item",
    )).join(" ");
    return `${bill.bill_number ?? ""} ${vendorName(vendors, bill.vendor_id)} ${bill.status ?? ""} ${itemText}`
      .toLowerCase().includes(search.toLowerCase());
  });
  return <>
    <section className="panel table-panel">
      <PanelTitle title="Bills ready to receive" detail="Receive remaining catalog-item quantities from a vendor bill" count={rows.length} />
      <Table columns={["Bill", "Vendor", "Bill date", "Remaining items", "Bill total", ""]} empty={rows.length === 0 ? "No eligible bills with unreceived catalog items match this search." : undefined}>
        {rows.map((bill) => {
          const lines = (Array.isArray(bill.lines) ? bill.lines as Row[] : []).filter((line) =>
            line.item_id != null && Number(line.remaining_quantity ?? line.quantity) > 0
          );
          return <tr key={bill.id}>
            <td><strong className="table-primary">{value(bill, "bill_number")}</strong></td>
            <td>{vendorName(vendors, bill.vendor_id)}</td>
            <td>{dateLabel(bill.bill_date)}</td>
            <td>{lines.length} {lines.length === 1 ? "line" : "lines"}</td>
            <td className="amount-cell">{money(bill.total)}</td>
            <td><RowActions><button onClick={() => onReceiveBill(bill)}>Receive stock</button></RowActions></td>
          </tr>;
        })}
      </Table>
    </section>
  </>;
}

function StockActionPage({ actionType, actions, inventory, search, onVoid }: {
  actionType: StockActionType;
  actions: Row[];
  inventory: Row[];
  search: string;
  onVoid: (id: number) => void;
}) {
  const rows = actions.filter((action) => {
    if (action.action_type !== actionType) return false;
    const lines = Array.isArray(action.lines) ? action.lines as Row[] : [];
    const lineText = lines.map((line) => itemName(inventory, line.item_id)).join(" ");
    return `${action.action_number ?? ""} ${action.reason ?? ""} ${action.adjustment_direction ?? ""} ${action.reason_code ?? ""} ${lineText}`
      .toLowerCase().includes(search.toLowerCase());
  });
  return <>
    <div className="summary-strip"><span><strong>{rows.length}</strong> {stockActionLabel(actionType).toLowerCase()} actions</span><span className="strip-note">Every stock adjustment records a direction and reason.</span></div>
    <section className="panel table-panel">
      <PanelTitle title={`${stockActionLabel(actionType)} history`} detail={stockActionSubtitle(actionType)} count={rows.length} />
      <Table columns={["Action", "Date", "Details", "Value", "Status", ""]} empty={rows.length === 0 ? `No ${stockActionLabel(actionType).toLowerCase()} actions match this search.` : undefined}>
        {rows.map((action) => {
          const lines = Array.isArray(action.lines) ? action.lines as Row[] : [];
          const detail = lines.map((line) => `${quantityLabel(line.quantity)} × ${itemName(inventory, line.item_id)}`).join(", ");
          const amount = lines.reduce((sum, line) => sum + Number(line.value_amount ?? 0), 0);
          const voided = Boolean(action.voided_at);
          const reasonLabel = stockAdjustmentReasonLabel(value(action, "reason_code"));
          const actionReason = action.action_type === "STOCK_ADJUSTMENT"
            ? `${value(action, "adjustment_direction")} · ${reasonLabel}${action.reason ? `: ${action.reason}` : ""}`
            : value(action, "reason", "No reason provided");
          return <tr key={action.id}>
            <td><strong>{value(action, "action_number")}</strong><small className="stock-history-kind">{stockActionLabel(value(action, "action_type"))}</small></td>
            <td>{dateLabel(action.action_date)}</td>
            <td><strong>{actionReason}</strong><small className="stock-history-kind">{detail || "—"}</small></td>
            <td className="amount-cell">{amount ? money(amount) : "—"}</td>
            <td><Status status={voided ? "VOID" : "POSTED"} /></td>
            <td>{!voided && <button className="text-button danger-text-button" onClick={() => onVoid(Number(action.id))}>Void</button>}</td>
          </tr>;
        })}
      </Table>
    </section>
  </>;
}

function InventoryOpeningForm({ inventory, busy, onSubmit }: { inventory: Row[]; busy: boolean; onSubmit: (lines: { item_id: number; quantity: number; unit_cost: number }[]) => void }) {
  const eligibleItems = inventory.filter((row) => row.opening_balance_allowed);
  const [quantities, setQuantities] = useState<Record<number, { quantity: string; unit_cost: string }>>({});
  const [formError, setFormError] = useState("");
  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    let validationError = "";
    const lines = eligibleItems.flatMap((item) => {
      const values = quantities[Number(item.item_id)] ?? { quantity: "", unit_cost: "" };
      const quantity = Number(values.quantity) || 0;
      const unitCost = Number(values.unit_cost);
      if (quantity === 0) return [];
      if (!Number.isFinite(unitCost) || unitCost < 0) {
        validationError = `Enter a valid unit cost for ${value(item, "name")}.`;
        return [];
      }
      return [{ item_id: Number(item.item_id), quantity, unit_cost: unitCost }];
    });
    if (validationError) {
      setFormError(validationError);
      return;
    }
    if (!lines.length) {
      setFormError("Enter an on-hand quantity for at least one item.");
      return;
    }
    setFormError("");
    onSubmit(lines);
  };
  return <form className="form-body" onSubmit={submit}>
    <p className="form-note">Opening stock can be recorded once per item, before any stock activity. Enter the starting unit cost for weighted-average valuation.</p>
    {eligibleItems.length ? <div className="inventory-entry-list">
      <div className="inventory-entry-heading inventory-opening-heading"><span>Item</span><span>On hand</span><span>Unit cost</span></div>
      {eligibleItems.map((item) => {
        const itemId = Number(item.item_id);
        const values = quantities[itemId] ?? { quantity: "", unit_cost: "" };
        return <div className="inventory-entry-row inventory-opening-row" key={itemId}>
          <div><strong>{value(item, "name")}</strong><small>{value(item, "unit_abbreviation")}</small></div>
          <Field label="On hand"><input aria-label={`${value(item, "name")} on hand`} type="number" min="0" step="any" value={values.quantity} onKeyDown={(event) => stepNumberInput(event, values.quantity, (quantity) => setQuantities((previous) => ({ ...previous, [itemId]: { ...values, quantity } })))} onChange={(event) => {
            setFormError("");
            setQuantities((previous) => ({ ...previous, [itemId]: { ...values, quantity: limitDecimalPlaces(event.target.value) } }));
          }} /></Field>
          <Field label="Unit cost"><input aria-label={`${value(item, "name")} unit cost`} type="number" min="0" step="any" value={values.unit_cost} onKeyDown={(event) => stepNumberInput(event, values.unit_cost, (unit_cost) => setQuantities((previous) => ({ ...previous, [itemId]: { ...values, unit_cost } })))} onChange={(event) => {
            setFormError("");
            setQuantities((previous) => ({ ...previous, [itemId]: { ...values, unit_cost: limitDecimalPlaces(event.target.value) } }));
          }} /></Field>
        </div>;
      })}
    </div> : <EmptyInline title="No items eligible for opening stock" detail="Opening stock is available only before an item has any inventory activity." />}
    {formError && <div className="alert alert-error"><span>{formError}</span></div>}
    <FormFooter busy={busy} submit="Record opening stock" note="Each entered item is recorded once." disabled={!eligibleItems.length} />
  </form>;
}

type StockActionLineForm = { item_id: string; quantity: string; unit_cost: string };

function stockAdjustmentReasonLabel(reason: string) {
  return ({
    EXPIRED: "Expired",
    SPOILED: "Spoiled",
    DAMAGED: "Damaged",
    STOLEN: "Stolen",
    PHYSICAL_COUNT: "Physical count correction",
    ENTRY_CORRECTION: "Previous entry correction",
    OTHER: "Other",
  } as Record<string, string>)[reason] ?? reason.replaceAll("_", " ");
}

function InventoryActionForm({ actionType, data, shopId, busy, onSubmit, onCreateItem, onRefresh }: {
  actionType: StockActionType;
  data: DataSet;
  shopId: number;
  busy: boolean;
  onRefresh: () => Promise<void>;
  onCreateItem: (label: string, action: () => Promise<unknown>) => Promise<unknown>;
  onSubmit: (payload: {
    action_type: StockActionType;
    action_date: string;
    reason?: string;
    adjustment_direction?: StockAdjustmentDirection;
    reason_code?: StockAdjustmentReason;
    lines: { item_id: number; quantity: number; unit_cost?: number }[];
  }) => void;
}) {
  const [actionDate, setActionDate] = useState(today());
  const [direction, setDirection] = useState<StockAdjustmentDirection>("DECREASE");
  const [reasonCode, setReasonCode] = useState<StockAdjustmentReason>("EXPIRED");
  const [reason, setReason] = useState("");
  const [creatingItem, setCreatingItem] = useState(false);
  const [lines, setLines] = useState<StockActionLineForm[]>([{
    item_id: "", quantity: "", unit_cost: "",
  }]);
  const [formError, setFormError] = useState("");
  const manual = actionType === "MANUAL_RECEIPT";
  const increasing = !manual && direction === "INCREASE";
  const inventory = data.inventory;
  const updateLine = (index: number, patch: Partial<StockActionLineForm>) => {
    setFormError("");
    setLines((previous) => previous.map((line, lineIndex) =>
      lineIndex === index ? { ...line, ...patch } : line
    ));
  };
  const selectItem = (index: number, itemId: string) => {
    const catalogItem = data.items.find((item) => Number(item.id) === Number(itemId));
    const currentStock = inventory.find((item) => Number(item.item_id) === Number(itemId));
    updateLine(index, {
      item_id: itemId,
      ...(manual ? {
        unit_cost: catalogItem?.cost_price != null
          ? String(catalogItem.cost_price)
          : Number(currentStock?.average_unit_cost) > 0 ? String(currentStock?.average_unit_cost) : "",
      } : {}),
    });
  };
  const handleCreatedItem = (result: unknown) => {
    const createdItem = result && typeof result === "object" && "id" in result ? result : null;
    const itemId = createdItem ? Number(createdItem.id) : NaN;
    const createdCost = createdItem && "cost_price" in createdItem && createdItem.cost_price != null
      ? String(createdItem.cost_price) : "";
    if (!Number.isFinite(itemId) || itemId <= 0) {
      setFormError("The item was created, but could not be selected. Choose it from the item list.");
      return;
    }
    setLines((previous) => {
      const emptyIndex = previous.findIndex((line) => !line.item_id);
      if (emptyIndex < 0) {
        return [...previous, {
          item_id: String(itemId), quantity: "", unit_cost: createdCost,
        }];
      }
      return previous.map((line, index) => index === emptyIndex
        ? { ...line, item_id: String(itemId), unit_cost: createdCost } : line);
    });
    setCreatingItem(false);
  };
  const submitNewItem = (label: string, action: () => Promise<unknown>) => {
    void onCreateItem(label, action).then(handleCreatedItem);
  };
  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const cleanLines = lines.filter((line) => line.item_id && Number(line.quantity) > 0);
    if (!cleanLines.length) {
      setFormError("Select an item and enter a quantity greater than zero.");
      return;
    }
    const itemIds = cleanLines.map((line) => Number(line.item_id));
    if (new Set(itemIds).size !== itemIds.length) {
      setFormError("Each item can be listed only once per stock action.");
      return;
    }
    if (!manual && reasonCode === "OTHER" && !reason.trim()) {
      setFormError("Enter details for the Other adjustment reason.");
      return;
    }
    for (const line of cleanLines) {
      if (manual && (!line.unit_cost || !Number.isFinite(Number(line.unit_cost)) || Number(line.unit_cost) < 0)) {
        setFormError("Enter a valid unit cost for every added item.");
        return;
      }
      if (increasing && line.unit_cost && (!Number.isFinite(Number(line.unit_cost)) || Number(line.unit_cost) < 0)) {
        setFormError("Enter a valid unit cost or leave it blank to use the current item cost.");
        return;
      }
    }
    setFormError("");
    onSubmit({
      action_type: actionType,
      action_date: actionDate,
      ...(reason.trim() ? { reason: reason.trim() } : {}),
      ...(!manual ? {
        adjustment_direction: direction,
        reason_code: reasonCode,
      } : {}),
      lines: cleanLines.map((line) => ({
        item_id: Number(line.item_id),
        quantity: Number(line.quantity),
        ...(manual || (increasing && line.unit_cost !== "") ? {
          unit_cost: Number(line.unit_cost),
        } : {}),
      })),
    });
  };
  return <>
    <form className="form-body" onSubmit={submit}>
    <p className="form-note">{stockActionSubtitle(actionType)}</p>
    <div className="form-grid">
      <Field label="Action date" required><input required type="date" value={actionDate} onChange={(event) => setActionDate(event.target.value)} /></Field>
      {!manual && <>
        <Field label="Adjustment" required><select required value={direction} onChange={(event) => setDirection(event.target.value as StockAdjustmentDirection)}><option value="DECREASE">Decrease stock</option><option value="INCREASE">Increase stock</option></select></Field>
        <Field label="Reason" required><select required value={reasonCode} onChange={(event) => setReasonCode(event.target.value as StockAdjustmentReason)}><option value="EXPIRED">Expired</option><option value="SPOILED">Spoiled</option><option value="DAMAGED">Damaged</option><option value="STOLEN">Stolen</option><option value="PHYSICAL_COUNT">Physical count correction</option><option value="ENTRY_CORRECTION">Previous entry correction</option><option value="OTHER">Other</option></select></Field>
        {reasonCode === "OTHER" && <Field label="Details" required wide><input required maxLength={250} value={reason} onChange={(event) => setReason(event.target.value)} placeholder="Describe the adjustment reason" /></Field>}
      </>}
      {manual && <Field label="Reason (optional)" wide><input maxLength={250} value={reason} onChange={(event) => setReason(event.target.value)} placeholder="Add context for this stock action" /></Field>}
    </div>
    {manual && <div className="stock-create-item-row"><span>Item not listed?</span><button className="text-button" type="button" onClick={() => setCreatingItem(true)}><Icon name="plus" size={14} /> Create new item</button></div>}
    <div className="stock-action-line-list">
      {lines.map((line, index) => <div className="stock-action-line" key={index}>
        <Field label="Item" required><select required value={line.item_id} onChange={(event) => selectItem(index, event.target.value)}><option value="">Choose item</option>{inventory.map((item) => <option key={item.item_id} value={item.item_id}>{value(item, "name")} · available {quantityLabel(item.available)}</option>)}</select></Field>
        <Field label={manual ? "Quantity to add" : increasing ? "Quantity to increase" : "Quantity to decrease"} required><input required type="number" min="0.01" step="any" value={line.quantity} onKeyDown={(event) => stepNumberInput(event, line.quantity, (quantity) => updateLine(index, { quantity }))} onChange={(event) => updateLine(index, { quantity: limitDecimalPlaces(event.target.value) })} /></Field>
        {manual && <Field label="Unit cost" required><input required type="number" min="0" step="any" value={line.unit_cost} onKeyDown={(event) => stepNumberInput(event, line.unit_cost, (unit_cost) => updateLine(index, { unit_cost }))} onChange={(event) => updateLine(index, { unit_cost: limitDecimalPlaces(event.target.value) })} /></Field>}
        {increasing && Number(inventory.find((item) => Number(item.item_id) === Number(line.item_id))?.on_hand ?? 0) <= 0 && <Field label="Unit cost (optional)"><input type="number" min="0" step="any" value={line.unit_cost} onKeyDown={(event) => stepNumberInput(event, line.unit_cost, (unit_cost) => updateLine(index, { unit_cost }))} onChange={(event) => updateLine(index, { unit_cost: limitDecimalPlaces(event.target.value) })} placeholder="Use item cost if blank" /></Field>}
        {lines.length > 1 && <button className="icon-btn stock-line-remove" type="button" aria-label="Remove item line" onClick={() => setLines((previous) => previous.filter((_, lineIndex) => lineIndex !== index))}><Icon name="close" size={16} /></button>}
      </div>)}
    </div>
    <button className="text-button stock-add-line" type="button" onClick={() => setLines((previous) => [...previous, { item_id: "", quantity: "", unit_cost: "" }])}><Icon name="plus" size={14} /> Add another item</button>
    {formError && <div className="alert alert-error"><span>{formError}</span></div>}
      <FormFooter busy={busy} submit={stockActionSubmitLabel(actionType)} />
    </form>
    {creatingItem && <Modal title="Create a catalog item" subtitle="Add the item details, then it will be selected for this stock entry." onClose={() => setCreatingItem(false)}>
      <WorkspaceForm kind="item" data={data} shopId={shopId} busy={busy} initialBill={null} initialAdvance={null} initialMaster={null} initialItem={null} initialDocument={null} onRefresh={onRefresh} onSubmit={submitNewItem} />
    </Modal>}
  </>;
}

function BillInventoryReceiptForm({ bill, items, units, busy, onSubmit }: { bill: Row; items: Row[]; units: Row[]; busy: boolean; onSubmit: (payload: { receipt_date: string; lines: { bill_item_id: number; quantity_received: number }[] }) => void }) {
  const billLines = Array.isArray(bill.lines) ? bill.lines as Row[] : [];
  const eligibleLines = billLines.filter((line) => line.item_id != null && Number(line.remaining_quantity ?? line.quantity) > 0);
  const [quantities, setQuantities] = useState<Record<number, string>>({});
  const [formError, setFormError] = useState("");
  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    let validationError = "";
    const lines = eligibleLines.flatMap((line) => {
      const lineId = Number(line.id);
      const quantity = Number(quantities[lineId]) || 0;
      if (quantity === 0) return [];
      const remaining = Number(line.remaining_quantity ?? line.quantity);
      if (quantity > remaining) {
        validationError = `Quantity received cannot exceed the remaining ${quantityLabel(remaining)} for ${billItemName(line, items)}.`;
        return [];
      }
      return [{ bill_item_id: lineId, quantity_received: quantity }];
    });
    if (validationError) {
      setFormError(validationError);
      return;
    }
    if (!lines.length) {
      setFormError("Enter a received quantity for at least one bill item.");
      return;
    }
    setFormError("");
    onSubmit({ receipt_date: today(), lines });
  };
  return <form className="form-body" onSubmit={submit}>
    <p className="form-note">Receiving stock is separate from bill payment. Account-only lines and non-catalog items cannot be received.</p>
    {eligibleLines.length ? <div className="inventory-entry-list">
      <div className="inventory-entry-heading inventory-receipt-heading"><span>Bill item · remaining</span><span>Received</span></div>
      {eligibleLines.map((line) => {
        const lineId = Number(line.id);
        const remaining = Number(line.remaining_quantity ?? line.quantity);
        const itemName = billItemName(line, items);
        const item = items.find((candidate) => Number(candidate.id) === Number(line.item_id));
        const unit = units.find((candidate) => Number(candidate.id) === Number(line.purchase_unit_id ?? item?.purchase_unit_id ?? item?.unit_id));
        const stockUnit = units.find((candidate) => Number(candidate.id) === Number(item?.unit_id));
        const conversion = Number(line.purchase_conversion_factor ?? 1);
        return <div className="inventory-entry-row" key={lineId}>
          <div><strong>{itemName}</strong><small>{quantityLabel(remaining)} {value(unit ?? {}, "abbreviation")} remaining · 1 {value(unit ?? {}, "abbreviation")} = {quantityLabel(conversion)} {value(stockUnit ?? {}, "abbreviation")}</small></div>
          <Field label="Received"><input aria-label={`${itemName} quantity received`} type="number" min="0" max={remaining} step="any" value={quantities[lineId] ?? ""} onKeyDown={(event) => stepNumberInput(event, quantities[lineId] ?? "", (quantity) => setQuantities((previous) => ({ ...previous, [lineId]: quantity })))} onChange={(event) => {
            setFormError("");
            setQuantities((previous) => ({ ...previous, [lineId]: limitDecimalPlaces(event.target.value) }));
          }} /></Field>
        </div>;
      })}
    </div> : <EmptyInline title="No bill items remain to receive" detail="All catalog-linked bill quantities have already been received." />}
    {formError && <div className="alert alert-error"><span>{formError}</span></div>}
    <FormFooter busy={busy} submit="Post stock receipt" note="This records physical stock only, not a payment." disabled={!eligibleLines.length} />
  </form>;
}

function billItemName(line: Row, items: Row[]) {
  return value(items.find((item) => Number(item.id) === Number(line.item_id)) ?? {}, "name", "Catalog item");
}

function OrdersPage({ data, search, onView, onEdit, onSend, onCancel }: { data: DataSet; search: string; onView: (title: string, row: Row) => void; onEdit: (row: Row) => void; onSend: (id: number) => void; onCancel: (id: number) => void }) {
  const rows = data.orders.filter((row) => `${row.po_number} ${vendorName(data.vendors, row.vendor_id)} ${row.status}`.toLowerCase().includes(search.toLowerCase()));
  return <><div className="summary-strip"><span><strong>{data.orders.length}</strong> purchase orders</span><span><strong>{data.orders.filter((row) => row.status === "DRAFT").length}</strong> drafts</span><span><strong>{data.orders.filter((row) => row.status === "PARTIALLY_RECEIVED").length}</strong> partially received</span><span className="strip-note">Posted receipts update stock at the ordered cost</span></div>
    <section className="panel table-panel"><PanelTitle title="Purchase orders" detail="Track vendor orders from draft through delivery" count={rows.length} /><Table columns={["Order", "Vendor", "Order date", "Delivery", "Total", "Status", "Actions"]} empty={rows.length === 0 ? "No purchase orders match this view." : undefined}>
      {rows.map((row) => <RecordRow key={row.id} row={row} title="Purchase order" onOpen={onView}><td><strong className="table-primary">{value(row, "po_number")}</strong><small className="table-secondary">{value(row, "reference_number")}</small></td><td>{vendorName(data.vendors, row.vendor_id)}</td><td>{dateLabel(row.order_date)}</td><td>{dateLabel(row.delivery_date)}</td><td className="amount-cell">{money(row.total)}</td><td><Status status={row.status} /></td><td><RowActions>{row.status === "DRAFT" && <><button onClick={() => onEdit(row)}>Edit</button><button onClick={() => onSend(Number(row.id))}>Send order</button></>}{["SENT", "PARTIALLY_RECEIVED"].includes(activeStatus(row.status)) && <button className="danger-action" onClick={() => onCancel(Number(row.id))}>Cancel</button>}</RowActions></td></RecordRow>)}
    </Table></section></>;
}

function ReceivesPage({ data, search, onView, onEdit, onPost, onCancel }: { data: DataSet; search: string; onView: (title: string, row: Row) => void; onEdit: (row: Row) => void; onPost: (id: number) => void; onCancel: (id: number) => void }) {
  const rows = data.receives.filter((row) => `${row.receive_number} ${row.status} ${row.tracking_number ?? ""}`.toLowerCase().includes(search.toLowerCase()));
  return <><div className="info-banner"><span className="info-banner-icon"><Icon name="receive" /></span><span><strong>Posting a receipt updates inventory.</strong><small>Received quantities are converted into stock units and valued at the purchase-order cost.</small></span></div>
    <section className="panel table-panel"><PanelTitle title="Purchase receipts" detail="Partial deliveries are supported—remaining quantities stay open" count={rows.length} /><Table columns={["Receipt", "Purchase order", "Received date", "Tracking", "Status", "Actions"]} empty={rows.length === 0 ? "No receipts yet. Start from a sent purchase order." : undefined}>
      {rows.map((row) => <RecordRow key={row.id} row={row} title="Purchase receipt" onOpen={onView}><td><strong className="table-primary">{value(row, "receive_number")}</strong></td><td className="mono">PO #{text(row.purchase_order_id)}</td><td>{dateLabel(row.received_date)}</td><td>{value(row, "tracking_number")}</td><td><Status status={row.status} /></td><td><RowActions>{row.status === "DRAFT" && <><button onClick={() => onEdit(row)}>Edit</button><button onClick={() => onPost(Number(row.id))}>Post receipt</button><button className="danger-action" onClick={() => onCancel(Number(row.id))}>Cancel</button></>}{row.status === "RECEIVED" && <button className="danger-action" onClick={() => onCancel(Number(row.id))}>Cancel receipt</button>}</RowActions></td></RecordRow>)}
    </Table></section></>;
}

function BillsPage({ data, search, onView, onEdit, onOpen, onVoid, onPay, onApplyCredit, onReceiveStock }: { data: DataSet; search: string; onView: (title: string, row: Row) => void; onEdit: (row: Row) => void; onOpen: (id: number) => void; onVoid: (id: number) => void; onPay: (bill: Row) => void; onApplyCredit: (bill: Row) => void; onReceiveStock: (bill: Row) => void }) {
  const rows = data.bills.filter((row) => `${row.bill_number} ${vendorName(data.vendors, row.vendor_id)} ${row.status}`.toLowerCase().includes(search.toLowerCase()));
  const canReceiveStock = (bill: Row) => bill.purchase_order_id == null
    && !["DRAFT", "VOID"].includes(activeStatus(bill.status))
    && (Array.isArray(bill.lines) ? bill.lines as Row[] : []).some((line) =>
      line.item_id != null && Number(line.remaining_quantity ?? line.quantity) > 0);
  return <><div className="summary-strip"><span><strong>{data.bills.length}</strong> bills</span><span><strong>{data.bills.filter((row) => row.status === "DRAFT").length}</strong> drafts</span><span><strong>{rows.filter((row) => Number(row.balance_due) > 0 && !["DRAFT", "VOID"].includes(activeStatus(row.status))).length}</strong> with balance due</span><span className="strip-note">PO-linked stock is received from purchase receipts</span></div>
    <section className="panel table-panel"><PanelTitle title="Vendor bills" detail="Open bills, review balances, and settle with payment or credits" count={rows.length} /><Table columns={["Bill", "Vendor", "Bill date", "Due date", "Total", "Balance due", "Status", "Actions"]} empty={rows.length === 0 ? "No bills recorded yet." : undefined}>
      {rows.map((row) => <RecordRow key={row.id} row={row} title="Vendor bill" onOpen={onView}>
        <td><strong className="table-primary">{value(row, "bill_number")}</strong><small className="table-secondary">{row.purchase_order_id == null ? "No purchase order" : `PO #${text(row.purchase_order_id)}`}</small></td>
        <td>{vendorName(data.vendors, row.vendor_id)}</td><td>{dateLabel(row.bill_date)}</td><td>{dateLabel(row.due_date)}</td>
        <td className="amount-cell">{money(row.total)}</td><td className="amount-cell balance-cell">{money(row.balance_due)}</td><td><Status status={row.status} /></td>
        <td><RowActions>
          {row.status === "DRAFT" && <><button onClick={() => onEdit(row)}>Edit</button><button onClick={() => onOpen(Number(row.id))}>Open bill</button></>}
          {["OPEN", "PARTIALLY_PAID"].includes(activeStatus(row.status)) && <button onClick={() => onPay(row)}>Record payment</button>}
          {["OPEN", "PARTIALLY_PAID"].includes(activeStatus(row.status)) && data.credits.some((credit) => Number(credit.vendor_id) === Number(row.vendor_id) && ["OPEN", "PARTIALLY_APPLIED"].includes(activeStatus(credit.status)) && Number(credit.credits_remaining) > 0) && <button onClick={() => onApplyCredit(row)}>Apply credit</button>}
          {canReceiveStock(row) && <button onClick={() => onReceiveStock(row)}>Receive stock</button>}
          {!["VOID", "DRAFT"].includes(activeStatus(row.status)) && !hasPaidPayment(row) && <button className="danger-action" onClick={() => onVoid(Number(row.id))}>Void bill</button>}
        </RowActions></td>
      </RecordRow>)}
    </Table></section></>;
}

function PaymentsPage({ data, search, onBillClick }: { data: DataSet; search: string; onBillClick: (id: number) => void }) {
  const query = search.toLowerCase();
  const rows = data.bills.filter((bill) => {
    const payments = Array.isArray(bill.payments) ? bill.payments as Row[] : [];
    const creditAllocations = Array.isArray(bill.credit_allocations) ? bill.credit_allocations as Row[] : [];
    const advanceAllocations = Array.isArray(bill.advance_allocations) ? bill.advance_allocations as Row[] : [];
    if (!payments.length && !creditAllocations.length && !advanceAllocations.length) return false;
    const activity = [
      ...payments.flatMap((payment) => [payment.payment_number, payment.reference_number, payment.payment_mode, payment.status]),
      ...creditAllocations.map((allocation) => data.credits.find((credit) => Number(credit.id) === Number(allocation.vendor_credit_id))?.credit_note_number),
      ...advanceAllocations.map((allocation) => allocation.advance_id),
    ].join(" ");
    return `${bill.bill_number} ${vendorName(data.vendors, bill.vendor_id)} ${bill.status} ${activity}`.toLowerCase().includes(query);
  }).sort((left, right) => String(right.bill_date ?? "").localeCompare(String(left.bill_date ?? "")));
  const draftCount = rows.reduce((count, bill) => count + (Array.isArray(bill.payments)
    ? (bill.payments as Row[]).filter((payment) => payment.status === "DRAFT").length : 0), 0);
  return <><div className="summary-strip"><span><strong>{rows.length}</strong> bills with settlement activity</span><span><strong>{draftCount}</strong> draft payments</span><span className="strip-note">Select a bill number to view its payment split</span></div>
    <section className="panel table-panel"><PanelTitle title="Bills with payment activity" detail="Open a bill to see its payments, vendor credits, and advances" count={rows.length} /><Table columns={["Bill", "Vendor", "Bill date", "Total", "Settled", "Balance due", "Status"]} empty={rows.length === 0 ? "No bills with payment activity found." : undefined}>
      {rows.map((bill) => {
        const amount = Number(bill.total) - Number(bill.balance_due);
        return <tr className="record-row" key={bill.id}>
          <td><button className="bill-link" onClick={() => onBillClick(Number(bill.id))}>{value(bill, "bill_number")}</button></td>
          <td>{vendorName(data.vendors, bill.vendor_id)}</td><td>{dateLabel(bill.bill_date)}</td>
          <td className="amount-cell">{money(bill.total)}</td><td className="amount-cell">{money(Number.isFinite(amount) ? amount : 0)}</td>
          <td className="amount-cell balance-cell">{money(bill.balance_due)}</td><td><Status status={bill.status} /></td>
        </tr>;
      })}
    </Table></section></>;
}

type SettlementLine = { id: string; reference: string; date: unknown; method: string; amount: unknown; status: string; payment?: Row };

function BillSettlementSummary({ bill, credits, onEditPayment, onPostPayment, onVoidPayment }: { bill: Row; credits: Row[]; onEditPayment: (payment: Row) => void; onPostPayment: (id: number) => void; onVoidPayment: (id: number) => void }) {
  const payments: SettlementLine[] = (Array.isArray(bill.payments) ? bill.payments as Row[] : []).map((payment) => ({
    id: `payment-${payment.id}`, reference: String(payment.payment_number ?? "Payment"),
    date: payment.payment_date, method: String(payment.payment_mode ?? "Payment"),
    amount: payment.payment_amount, status: String(payment.status ?? ""), payment,
  }));
  const creditAllocations = Array.isArray(bill.credit_allocations) ? bill.credit_allocations as Row[] : [];
  const advanceAllocations = Array.isArray(bill.advance_allocations) ? bill.advance_allocations as Row[] : [];
  const advanceCreditIds = new Set(credits.filter((credit) => credit.credit_type === "ADVANCE").map((credit) => Number(credit.id)));
  const vendorCreditLines = creditAllocations.filter((allocation) =>
    !advanceCreditIds.has(Number(allocation.vendor_credit_id))).map((allocation) => {
      const credit = credits.find((row) => Number(row.id) === Number(allocation.vendor_credit_id));
      return {
        id: `credit-${allocation.id}`, reference: String(credit?.credit_note_number ?? `Credit #${allocation.vendor_credit_id}`),
        date: allocation.created_at, method: "Vendor credit",
        amount: allocation.amount, status: allocation.reversed_at ? "REVERSED" : "APPLIED",
      };
    });
  const advanceLines: SettlementLine[] = [
    ...creditAllocations.filter((allocation) =>
      advanceCreditIds.has(Number(allocation.vendor_credit_id))).map((allocation) => {
        const credit = credits.find((row) => Number(row.id) === Number(allocation.vendor_credit_id));
        const advance = credit?.advance && typeof credit.advance === "object" ? credit.advance as Row : null;
        return {
          id: `advance-credit-${allocation.id}`,
          reference: String(advance?.advance_number ?? credit?.credit_note_number ?? `Advance #${allocation.vendor_credit_id}`),
          date: allocation.created_at, method: "Advance applied",
          amount: allocation.amount, status: allocation.reversed_at ? "REVERSED" : "APPLIED",
        };
      }),
    ...advanceAllocations.map((allocation) => {
      const credit = credits.find((row) => row.credit_type === "ADVANCE" && row.advance
        && typeof row.advance === "object" && Number((row.advance as Row).id) === Number(allocation.advance_id));
      const advance = credit?.advance && typeof credit.advance === "object" ? credit.advance as Row : null;
      return {
        id: `advance-${allocation.id}`,
        reference: String(advance?.advance_number ?? `Advance #${allocation.advance_id}`),
        date: allocation.created_at, method: "Advance applied",
        amount: allocation.amount, status: allocation.reversed_at ? "REVERSED" : "APPLIED",
      };
    }),
  ];
  const groups: { title: string; lines: SettlementLine[] }[] = [
    { title: "Payments", lines: payments },
    { title: "Vendor credits", lines: vendorCreditLines },
    { title: "Advances", lines: advanceLines },
  ];
  const settledAmount = (lines: SettlementLine[]) => lines.reduce((total, line) => {
    const amount = Number(line.amount);
    return ["PAID", "APPLIED"].includes(activeStatus(line.status)) && Number.isFinite(amount) ? total + amount : total;
  }, 0);

  return <div className="bill-settlement-summary">
    <div className="settlement-total"><span>Settled amount</span><strong>{money(groups.reduce((total, group) => total + settledAmount(group.lines), 0))}</strong><small>Draft, void, and reversed entries are excluded.</small></div>
    <div className="settlement-groups">{groups.map((group) => <section className="settlement-group" key={group.title}>
      <header><div><strong>{group.title}</strong><small>{group.lines.length} {group.lines.length === 1 ? "entry" : "entries"}</small></div><strong>{money(settledAmount(group.lines))}</strong></header>
      {group.lines.length ? <div className="settlement-lines">{group.lines.map((line) => <div className="settlement-line" key={line.id}>
        <div><strong>{line.reference}</strong><small>{dateLabel(line.date)} · {line.method}</small></div>
        <div><strong>{money(line.amount)}</strong><Status status={line.status} />
          {line.payment && activeStatus(line.status) === "DRAFT" && <RowActions><button onClick={() => { if (line.payment) onEditPayment(line.payment); }}>Edit</button><button onClick={() => { if (line.payment) onPostPayment(Number(line.payment.id)); }}>Mark paid</button></RowActions>}
          {line.payment && activeStatus(line.status) === "PAID" && <RowActions><button className="danger-action" onClick={() => { if (line.payment) onVoidPayment(Number(line.payment.id)); }}>Void payment</button></RowActions>}
        </div>
      </div>)}</div> : <p className="settlement-empty">No {group.title.toLowerCase()} recorded for this bill.</p>}
    </section>)}</div>
  </div>;
}

function hasPaidPayment(bill: Row) {
  return Array.isArray(bill.payments) && bill.payments.some((payment) => activeStatus((payment as Row).status) === "PAID");
}

function CreditsPage({ data, search, onView, onViewAdvance, onRefund, onEdit, onOpen, onVoid }: { data: DataSet; search: string; onView: (title: string, row: Row) => void; onViewAdvance: (row: Row) => void; onRefund: (row: Row) => void; onEdit: (row: Row) => void; onOpen: (id: number) => void; onVoid: (id: number) => void }) {
  const [type, setType] = useState<"CREDIT" | "ADVANCE">("CREDIT");
  const rows = data.credits.filter((row) => row.credit_type === type && `${row.credit_note_number} ${vendorName(data.vendors, row.vendor_id)} ${row.status}`.toLowerCase().includes(search.toLowerCase()));
  return <><div className="summary-strip"><span><strong>{data.credits.length}</strong> vendor credits</span><span><strong>{money(data.credits.reduce((sum, row) => sum + Number(row.credits_remaining ?? 0), 0))}</strong> available balance</span><span className="strip-note">Apply credits during bill settlement</span></div>
    <div className="item-view-tabs" role="tablist" aria-label="Vendor credit type">
      <button type="button" role="tab" aria-selected={type === "CREDIT"} className={type === "CREDIT" ? "item-view-tab item-view-tab-active" : "item-view-tab"} onClick={() => setType("CREDIT")}>Credit notes</button>
      <button type="button" role="tab" aria-selected={type === "ADVANCE"} className={type === "ADVANCE" ? "item-view-tab item-view-tab-active" : "item-view-tab"} onClick={() => setType("ADVANCE")}>Advanced payments</button>
    </div>
    <section className="panel table-panel"><PanelTitle title={type === "ADVANCE" ? "Advanced payments" : "Credit notes"} detail="Balances available to settle bills" count={rows.length} /><Table columns={["Number", "Vendor", "Date", "Total", "Available", "Status", "Actions"]} empty={rows.length === 0 ? "No records match this view." : undefined}>
      {rows.map((row) => {
        const advance = row.credit_type === "ADVANCE" && row.advance && typeof row.advance === "object" ? { ...(row.advance as Row), remaining: row.credits_remaining } : null;
        return <RecordRow key={row.id} row={row} title="Vendor credit" onOpen={advance ? () => onViewAdvance(advance) : onView}><td><strong className="table-primary">{value(row, "credit_note_number")}</strong><small className="table-secondary">{value(row, "subject")}</small></td><td>{vendorName(data.vendors, row.vendor_id)}</td><td>{dateLabel(row.credit_date)}</td><td className="amount-cell">{money(row.total)}</td><td className="amount-cell balance-cell">{money(row.credits_remaining)}</td><td><Status status={row.status} /></td><td><RowActions>{row.status === "DRAFT" && <><button onClick={() => onEdit(row)}>Edit</button><button onClick={() => onOpen(Number(row.id))}>Open credit</button></>}{advance && Number(row.credits_remaining) > 0 && <button onClick={() => onRefund(advance)}>Record refund</button>}{row.status === "OPEN" && Number(row.credits_remaining) === Number(row.total) && <button className="danger-action" onClick={() => onVoid(Number(row.id))}>Void {advance ? "advanced payment" : "credit"}</button>}</RowActions></td></RecordRow>;
      })}
    </Table></section></>;
}

function DirectoryPage({ data, search, onView, onEditVendor, onEditAddress, onAddress, onMasterData }: { data: DataSet; search: string; onView: (title: string, row: Row) => void; onEditVendor: (row: Row) => void; onEditAddress: (row: Row) => void; onAddress: (kind?: ModalKind) => void; onMasterData: () => void }) {
  const vendors = data.vendors.filter((row) => `${row.name} ${row.email ?? ""} ${row.phone ?? ""}`.toLowerCase().includes(search.toLowerCase()));
  return <><div className="directory-grid">
    <section className="panel directory-card"><PanelTitle title="Vendors" detail="Suppliers connected to this shop" count={vendors.length} /><div className="directory-list">{vendors.length === 0 ? <EmptyInline title="No vendors yet" detail="Add vendors to start creating purchase orders." /> : vendors.map((vendor) => <div key={vendor.id} className="directory-row record-surface" tabIndex={0} onClick={() => onView("Vendor", vendor)} onKeyDown={(event) => { if (event.target === event.currentTarget && event.key === "Enter") onView("Vendor", vendor); }}><span className="vendor-avatar">{value(vendor, "name", "V").slice(0, 1).toUpperCase()}</span><div className="directory-main"><strong>{value(vendor, "name")}</strong><small>{value(vendor, "email", value(vendor, "phone", "No contact details"))}</small></div><span className="terms-chip">{value(vendor, "payment_terms", "DUE_ON_RECEIPT").replaceAll("_", " ")}</span><button className="button button-quiet button-small" onClick={(event) => { event.stopPropagation(); onEditVendor(vendor); }}>Edit</button></div>)}</div></section>
    <section className="panel directory-card"><div className="panel-heading"><div><h3>Delivery addresses</h3><p>Shop addresses used on purchase documents</p></div><button className="button button-quiet button-small" onClick={() => onAddress()}><Icon name="plus" size={15} /> Add address</button></div>
      <div className="directory-list">{data.addresses.filter((address) => address.owner_type === "SHOP").length === 0 ? <EmptyInline title="Add your shop address" detail="Purchase orders and bills need a delivery address." /> : data.addresses.filter((address) => address.owner_type === "SHOP").map((address) => <div key={address.id} className="address-row record-surface" tabIndex={0} onClick={() => onView("Delivery address", address)} onKeyDown={(event) => { if (event.target === event.currentTarget && event.key === "Enter") onView("Delivery address", address); }}><span className="address-pin"><Icon name="receive" size={16} /></span><div className="directory-main"><strong>{value(address, "label")}{Boolean(address.is_default) && <span className="default-chip">DEFAULT</span>}</strong><small>{value(address, "line1")}, {value(address, "city")}, {value(address, "state")} {value(address, "postal_code")}</small></div><button className="button button-quiet button-small" onClick={(event) => { event.stopPropagation(); onEditAddress(address); }}>Edit</button></div>)}</div></section>
  </div>
    <section className="panel master-overview"><div className="panel-heading"><div><h3>Catalog organization</h3><p>Supporting records used across your shop</p></div><button className="button button-quiet button-small" onClick={onMasterData}>Manage master data <Icon name="arrow" size={14} /></button></div><div className="master-counts">{([ ["Categories", data.categories.length], ["Brands", data.brands.length], ["Manufacturers", data.manufacturers.length], ["Accounts", data.accounts.length]] as [string, number][]).map(([label, count]) => <div key={label}><strong>{count}</strong><span>{label}</span></div>)}</div><p className="master-note">These records are shop-specific and are used to keep item, tax, and accounting data consistent.</p></section>
  </>;
}

type MasterSection = {
  key: MasterCollection;
  endpoint: string;
  label: string;
  singular: string;
  description: string;
  kind: FormKind;
  columns: { label: string; get: (row: Row) => string }[];
  canEdit?: (row: Row) => boolean;
  canDelete?: (row: Row) => boolean;
};

function MasterDataPage({ data, search, onView, onAdd, onEdit, onRestore, onDelete }: {
  data: DataSet;
  search: string;
  onView: (title: string, row: Row) => void;
  onAdd: (kind: FormKind) => void;
  onEdit: (kind: FormKind, row: Row) => void;
  onRestore: (section: MasterSection, row: Row) => void;
  onDelete: (section: MasterSection, row: Row) => void;
}) {
  const sections: MasterSection[] = [
    { key: "vendors", endpoint: "vendors", label: "Vendors", singular: "Vendor", description: "Suppliers connected to this shop.", kind: "vendor", columns: [
      { label: "Vendor", get: (row) => value(row, "name") },
      { label: "Contact", get: (row) => value(row, "email", value(row, "phone", "No contact details")) },
      { label: "Payment terms", get: (row) => value(row, "payment_terms", "DUE_ON_RECEIPT").replaceAll("_", " ") },
    ] },
    { key: "manufacturers", endpoint: "manufacturers", label: "Manufacturers", singular: "Manufacturer", description: "Manufacturers referenced by catalog items.", kind: "master-manufacturer", columns: [
      { label: "Name", get: (row) => value(row, "name") },
    ] },
    { key: "brands", endpoint: "brands", label: "Brands", singular: "Brand", description: "Brands used to organize catalog items.", kind: "master-brand", columns: [
      { label: "Name", get: (row) => value(row, "name") },
    ] },
    { key: "categories", endpoint: "categories", label: "Categories", singular: "Category", description: "Categories used to classify catalog items.", kind: "master-category", columns: [
      { label: "Name", get: (row) => value(row, "name") },
    ] },
    { key: "accounts", endpoint: "accounts", label: "Accounts", singular: "Account", description: "Shop chart of accounts used by purchasing and payables.", kind: "master-account", columns: [
      { label: "Code", get: (row) => value(row, "code") },
      { label: "Account", get: (row) => value(row, "name") },
      { label: "Type", get: (row) => value(row, "account_type").replaceAll("_", " ") },
      { label: "Scope", get: (row) => row.is_system ? "System" : "Custom" },
    ], canEdit: (row) => !Boolean(row.is_system), canDelete: (row) => !Boolean(row.is_system) },
    { key: "taxCodes", endpoint: "tax-codes", label: "GST codes", singular: "GST code", description: "GST rates configured for this shop.", kind: "master-tax", columns: [
      { label: "Code", get: (row) => value(row, "code") },
      { label: "Name", get: (row) => value(row, "name") },
      { label: "Type", get: (row) => value(row, "tax_type") },
      { label: "Rate", get: (row) => `${value(row, "rate_percent", "0")}%` },
      { label: "Status", get: (row) => row.is_active ? "Active" : "Inactive" },
    ] },
    { key: "shipmentPreferences", endpoint: "shipment-preferences", label: "Shipment preferences", singular: "Shipment preference", description: "Reusable shipping methods for purchase orders.", kind: "master-shipment-preference", columns: [
      { label: "Name", get: (row) => value(row, "name") },
    ] },
  ];
  const [selectedKey, setSelectedKey] = useState<MasterCollection>("vendors");
  const [view, setView] = useState<"active" | "archived">("active");
  const section = sections.find((entry) => entry.key === selectedKey) ?? sections[0];
  const sourceRows = view === "active" ? data[section.key] : data.archivedMasters[section.key];
  const rows = sourceRows.filter((row) =>
    `${row.name ?? ""} ${row.code ?? ""} ${row.email ?? ""} ${row.phone ?? ""} ${row.abbreviation ?? ""} ${row.tax_type ?? ""}`
      .toLowerCase().includes(search.toLowerCase())
  );

  return <>
    <div className="item-view-tabs" role="tablist" aria-label="Master record status">
      <button type="button" role="tab" aria-selected={view === "active"} className={view === "active" ? "item-view-tab item-view-tab-active" : "item-view-tab"} onClick={() => setView("active")}>Active <small>{data[section.key].length}</small></button>
      <button type="button" role="tab" aria-selected={view === "archived"} className={view === "archived" ? "item-view-tab item-view-tab-active" : "item-view-tab"} onClick={() => setView("archived")}>Archived <small>{data.archivedMasters[section.key].length}</small></button>
    </div>
    <div className="master-data-tabs" role="tablist" aria-label="Master data types">
      {sections.map((entry) => <button key={entry.key} type="button" role="tab" aria-selected={entry.key === selectedKey} className={`master-data-tab ${entry.key === selectedKey ? "master-data-tab-active" : ""}`} onClick={() => setSelectedKey(entry.key)}>
        <span>{entry.label}</span><small>{(view === "active" ? data[entry.key] : data.archivedMasters[entry.key]).length}</small>
      </button>)}
    </div>
    <section className="panel table-panel master-data-panel" role="tabpanel">
      <div className="master-data-heading"><div><h3>{view === "archived" ? `Archived ${section.label.toLowerCase()}` : section.label}</h3><p>{view === "archived" ? "Restore a record to make it available in this shop again." : section.description}</p></div>{view === "active" && <button className="button button-primary button-small" onClick={() => onAdd(section.kind)}><Icon name="plus" size={15} /> Add {section.singular.toLowerCase()}</button>}</div>
      <Table columns={[...section.columns.map((column) => column.label), "Actions"]} empty={rows.length === 0 ? `No ${view === "archived" ? "archived " : ""}${section.label.toLowerCase()} found${search ? " matching this search" : ""}.` : undefined}>
        {rows.map((row) => <RecordRow key={row.id} row={row} title={section.singular} onOpen={onView}>
          {section.columns.map((column) => <td key={column.label}>{column.get(row)}</td>)}
          <td><RowActions>{view === "archived"
            ? <button onClick={() => onRestore(section, row)}>Unarchive</button>
            : section.canEdit?.(row) === false
              ? <button disabled title="System accounts cannot be changed or deleted">Protected</button>
              : <><button onClick={() => onEdit(section.kind, row)}>Edit</button><button className="danger-action" onClick={() => onDelete(section, row)}>Archive</button></>}</RowActions></td>
        </RecordRow>)}
      </Table>
      <p className="master-data-note">Archiving removes a record from active lists. Records in use cannot be deleted.</p>
    </section>
  </>;
}

function PanelTitle({ title, detail, count }: { title: string; detail: string; count: number }) {
  return <div className="table-title"><div><h3>{title}</h3><p>{detail}</p></div><span className="result-count">{count} {count === 1 ? "record" : "records"}</span></div>;
}

function Table({ columns, children, empty }: { columns: string[]; children: ReactNode; empty?: string }) {
  return <div className="table-scroll"><table><thead><tr>{columns.map((column, index) => <th key={`${column}-${index}`}>{column}</th>)}</tr></thead><tbody>{empty ? <tr><td colSpan={columns.length}><div className="table-empty"><span className="empty-mark"><Icon name="spark" size={18} /></span><strong>{empty}</strong></div></td></tr> : children}</tbody></table></div>;
}

function RecordRow({ row, title, onOpen, children }: { row: Row; title: string; onOpen: (title: string, row: Row) => void; children: ReactNode }) {
  const open = () => onOpen(title, row);
  return <tr className="record-row" tabIndex={0} aria-label={`View ${title.toLowerCase()} details`} onClick={(event) => {
    if ((event.target as HTMLElement).closest("button")) return;
    open();
  }} onKeyDown={(event) => {
    if (event.target === event.currentTarget && (event.key === "Enter" || event.key === " ")) {
      event.preventDefault();
      open();
    }
  }}>{children}</tr>;
}

function auditEntityType(title: string): string | null {
  return ({
    "Item": "ITEM",
    "Archived item": "ITEM",
    "Purchase order": "PURCHASE_ORDER",
    "Purchase receipt": "PURCHASE_RECEIVE",
    "Vendor bill": "BILL",
    "Vendor credit": "VENDOR_CREDIT",
    Vendor: "VENDOR",
    "Delivery address": "ADDRESS",
    Manufacturer: "MANUFACTURER",
    Brand: "BRAND",
    Category: "CATEGORY",
    Account: "ACCOUNT",
    "GST code": "TAX_CODE",
    "Shipment preference": "SHIPMENT_PREFERENCE",
  } as Record<string, string>)[title] ?? null;
}

function RecordDetails({ row, shopId, entityType }: { row: Row; shopId: number; entityType: string | null }) {
  const [tab, setTab] = useState<"DETAILS" | "LOGS">("DETAILS");
  const [logs, setLogs] = useState<Row[]>([]);
  const [loadingLogs, setLoadingLogs] = useState(false);
  const [logsError, setLogsError] = useState("");

  useEffect(() => {
    if (tab !== "LOGS" || entityType === null) return;
    let active = true;
    setLoadingLogs(true);
    setLogsError("");
    setLogs([]);
    api<Row[]>(`${shopPath(shopId)}/audit-logs?entity_type=${encodeURIComponent(entityType)}&entity_id=${row.id}`)
      .then((entries) => { if (active) setLogs(entries); })
      .catch((caught: unknown) => {
        if (active) setLogsError(caught instanceof Error ? caught.message : "Could not load change history");
      })
      .finally(() => { if (active) setLoadingLogs(false); });
    return () => { active = false; };
  }, [entityType, row.id, shopId, tab]);

  return <div className="record-details">
    {entityType && <div className="item-view-tabs" role="tablist" aria-label="Record details">
      <button className={`item-view-tab ${tab === "DETAILS" ? "item-view-tab-active" : ""}`} type="button" role="tab" aria-selected={tab === "DETAILS"} onClick={() => setTab("DETAILS")}>Details</button>
      <button className={`item-view-tab ${tab === "LOGS" ? "item-view-tab-active" : ""}`} type="button" role="tab" aria-selected={tab === "LOGS"} onClick={() => setTab("LOGS")}>Logs</button>
    </div>}
    {tab === "DETAILS" || entityType === null
      ? <DetailEntries value={row} />
      : <AuditLogList logs={logs} loading={loadingLogs} error={logsError} />}
  </div>;
}

function AuditLogList({ logs, loading, error }: { logs: Row[]; loading: boolean; error: string }) {
  if (loading) return <div className="audit-empty">Loading change history…</div>;
  if (error) return <div className="audit-empty audit-error">{error}</div>;
  if (!logs.length) return <div className="audit-empty">No changes logged yet. Activity is recorded from when audit history was enabled.</div>;
  return <div className="audit-log-list">{logs.map((entry) => {
    const rawChanges = entry.changes;
    const changes = rawChanges && typeof rawChanges === "object" && !Array.isArray(rawChanges)
      ? Object.entries(rawChanges as Record<string, unknown>) : [];
    return <article className="audit-log-entry" key={entry.id}>
      <header><div><strong>{detailLabel(value(entry, "action"))}</strong><small>{detailLabel(value(entry, "entity_type"))} #{entry.entity_id}</small></div><div className="audit-log-meta"><strong>{value(entry, "actor", "SYSTEM")}</strong><time>{dateTimeLabel(entry.created_at)}</time></div></header>
      <dl className="audit-change-list">{changes.map(([field, change]) => {
        const values = change && typeof change === "object" && !Array.isArray(change)
          ? change as Record<string, unknown> : {};
        return <div className="audit-change" key={field}>
          <dt>{detailLabel(field)}</dt>
          <dd><span>From <DetailValue value={values.old} /></span><span>To <DetailValue value={values.new} /></span></dd>
        </div>;
      })}</dl>
    </article>;
  })}</div>;
}

function DetailEntries({ value: record }: { value: unknown }) {
  if (Array.isArray(record)) return record.length ? <div className="detail-list">{record.map((entry, index) => <section className="detail-entry" key={index}><DetailValue value={entry} /></section>)}</div> : <span className="detail-empty">None</span>;
  if (record && typeof record === "object") return <dl className="detail-grid">{Object.entries(record).map(([key, value]) => <div className="detail-field" key={key}><dt>{detailLabel(key)}</dt><dd><DetailValue value={value} /></dd></div>)}</dl>;
  return <DetailValue value={record} />;
}

function DetailValue({ value: detail }: { value: unknown }) {
  if (detail === null || detail === undefined || detail === "") return <span className="detail-empty">—</span>;
  if (Array.isArray(detail)) return <DetailEntries value={detail} />;
  if (typeof detail === "object") return <DetailEntries value={detail} />;
  if (typeof detail === "boolean") return <span>{detail ? "Yes" : "No"}</span>;
  return <span>{String(detail)}</span>;
}

function detailLabel(key: string) {
  return key.replaceAll("_", " ").replace(/\b\w/g, (letter) => letter.toUpperCase());
}

function RowActions({ children }: { children: ReactNode }) {
  return <div className="row-actions">{children}</div>;
}

function Modal({ title, subtitle, onClose, children }: { title: string; subtitle: string; onClose: () => void; children: ReactNode }) {
  const titleId = useId();
  return <div className="modal-backdrop" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose(); }}><section className="modal-card" role="dialog" aria-modal="true" aria-labelledby={titleId}><header className="modal-header"><div><span className="eyebrow">WORKSPACE</span><h2 id={titleId}>{title}</h2><p>{subtitle}</p></div><button className="icon-btn modal-close" onClick={onClose} aria-label="Close"><Icon name="close" /></button></header>{children}</section></div>;
}

function ShopForm({ busy, onSubmit }: { busy: boolean; onSubmit: (payload: Record<string, unknown>) => void }) {
  const [form, setForm] = useState({ shop_name: "", legal_name: "", tax_registration_id: "", contact_email: "", contact_phone: "", default_currency: "INR" });
  const change = (key: keyof typeof form, val: string) => setForm((previous) => ({ ...previous, [key]: val }));
  return <form className="form-body" onSubmit={(event) => { event.preventDefault(); onSubmit({ ...form, legal_name: optional(form.legal_name), tax_registration_id: optional(form.tax_registration_id), contact_email: optional(form.contact_email), contact_phone: optional(form.contact_phone) }); }}>
    <div className="form-grid"><Field label="Shop name" required><input required maxLength={160} value={form.shop_name} onChange={(event) => change("shop_name", event.target.value)} placeholder="e.g. Green Basket Market" /></Field><Field label="Legal name"><input value={form.legal_name} onChange={(event) => change("legal_name", event.target.value)} placeholder="Registered business name" /></Field><Field label="GSTIN / Tax registration"><input value={form.tax_registration_id} onChange={(event) => change("tax_registration_id", event.target.value)} placeholder="Optional" /></Field><Field label="Contact email"><input type="email" value={form.contact_email} onChange={(event) => change("contact_email", event.target.value)} placeholder="hello@yourshop.in" /></Field><Field label="Phone number"><input value={form.contact_phone} onChange={(event) => change("contact_phone", event.target.value)} placeholder="+91" /></Field><Field label="Currency"><select value={form.default_currency} onChange={(event) => change("default_currency", event.target.value)}><option value="INR">INR · Indian Rupee</option></select></Field></div>
    <FormFooter busy={busy} submit="Create shop" />
  </form>;
}

type FormKind = Exclude<ModalKind, "shop" | null>;
type MasterEdit = { kind: FormKind; row: Row } | null;

function WorkspaceForm({ kind, data, shopId, busy, initialBill, initialAdvance, initialMaster, initialItem, initialDocument, onRefresh, onSubmit }: { kind: FormKind; data: DataSet; shopId: number; busy: boolean; initialBill: Row | null; initialAdvance: Row | null; initialMaster: MasterEdit; initialItem: Row | null; initialDocument: DocumentEdit; onRefresh: () => Promise<void>; onSubmit: (label: string, action: () => Promise<unknown>) => void }) {
  const base = shopPath(shopId);
  const [vendorId, setVendorId] = useState(initialMaster?.kind === "vendor" ? String(initialMaster.row.id) : String(initialDocument?.row.vendor_id ?? ""));
  const [orderId, setOrderId] = useState(initialDocument && ["receive", "bill"].includes(initialDocument.kind) ? String(initialDocument.row.purchase_order_id ?? "") : "");
  const [billId, setBillId] = useState(initialBill ? String(initialBill.id) : initialDocument?.kind === "payment" ? String(initialDocument.row.bill_id ?? "") : "");
  const [addressId, setAddressId] = useState(String(initialMaster?.kind === "address" ? initialMaster.row.id : initialDocument?.row.delivery_address_id ?? ""));
  const [inlineMaster, setInlineMaster] = useState<"category" | "brand" | "manufacturer" | "unit" | null>(null);
  const [inlineMasterName, setInlineMasterName] = useState("");
  const [inlineMasterAbbreviation, setInlineMasterAbbreviation] = useState("");
  const [inlineMasterError, setInlineMasterError] = useState("");
  const [inlineMasterBusy, setInlineMasterBusy] = useState(false);
  const [itemImages, setItemImages] = useState<{ front: File | null; rear: File | null; other: File[] }>({ front: null, rear: null, other: [] });
  const [imageError, setImageError] = useState("");
  const [lines, setLines] = useState<DocumentLine[]>(() => {
    const source = initialDocument && ["order", "bill", "credit"].includes(initialDocument.kind) && Array.isArray(initialDocument.row.lines) ? initialDocument.row.lines as Row[] : [];
    return source.length ? source.map((line) => ({
      client_id: nextDocumentLineId(),
      item_id: String(line.item_id ?? ""), account_id: String(line.account_id ?? ""), quantity: String(line.quantity ?? "1"),
      rate: String(line.rate ?? "0"), discount_percent: String(line.discount_percent ?? "0"),
      tax_code_id: String(line.tax_code_id ?? ""),
      gst_rate_percent: String(line.gst_rate_percent ?? data.taxCodes.find((code) => Number(code.id) === Number(line.tax_code_id))?.rate_percent ?? data.items.find((item) => Number(item.id) === Number(line.item_id))?.gst_rate_percent ?? "18"),
      purchase_unit_id: line.purchase_unit_id == null ? undefined : String(line.purchase_unit_id),
      purchase_conversion_factor: line.purchase_conversion_factor == null ? undefined : String(line.purchase_conversion_factor),
    })) : [{ client_id: nextDocumentLineId(), item_id: "", account_id: "", quantity: "1", rate: "0", discount_percent: "0", tax_code_id: "", gst_rate_percent: "18" }];
  });
  const [openBillNow, setOpenBillNow] = useState(false);
  const [creditDiscountEdited, setCreditDiscountEdited] = useState(false);
  const [fields, setFields] = useState<Record<string, string>>(() => ({
    name: "", sku: "", category_id: "", brand_id: "", brand_new_name: "", manufacturer_id: "", manufacturer_new_name: "", unit_id: "", purchase_unit_id: "", purchase_conversion_factor: "1", unit_name: "", unit_abbreviation: "", gst_rate_percent: "18",
    item_type: "SINGLE_ITEM", identifiers: "", length_cm: "", width_cm: "", height_cm: "", weight_kg: "",
    cost_price: "", selling_price: "", sales_info_enabled: "false", sales_account_id: "", sales_description: "", purchase_description: "", is_returnable: "true", description: "", email: "", phone: "", tax_registration_id: "",
    order_date: today(), delivery_date: "", bill_date: today(), due_date: "", received_date: today(), credit_date: today(),
    order_number: "", reference_number: "", adjustment: "0", discount_scope: "ORDER", order_discount: "0", tax_level: "ITEM",
    transaction_tax_id: "", transaction_gst_percent: "18", shipment_preference_id: "", terms_and_conditions: "", discount_amount: "0",
    initial_payment: "", initial_credit_id: "", initial_credit_amount: "",
    abbreviation: "", code: "", account_type: "EXPENSE", tax_type: "GST", rate_percent: "", account_id: "",
    payment_terms: "DUE_ON_RECEIPT", is_active: "true", quantity: "1", amount: "", payment_mode: "BANK_TRANSFER",
    tracking_number: "", tracking_url: "", subject: "", notes: "", line1: "", line2: "", city: "", state: "", postal_code: "", label: "",
    ...(initialMaster ? {
      name: value(initialMaster.row, "name", ""),
      code: value(initialMaster.row, "code", ""),
      account_type: value(initialMaster.row, "account_type", "EXPENSE"),
      tax_type: value(initialMaster.row, "tax_type", "GST"),
      rate_percent: value(initialMaster.row, "rate_percent", ""),
      account_id: value(initialMaster.row, "account_id", ""),
      abbreviation: value(initialMaster.row, "abbreviation", ""),
      is_active: String(initialMaster.row.is_active ?? true),
      email: value(initialMaster.row, "email", ""),
      phone: value(initialMaster.row, "phone", ""),
      tax_registration_id: value(initialMaster.row, "tax_registration_id", ""),
      payment_terms: value(initialMaster.row, "payment_terms", "DUE_ON_RECEIPT"),
      notes: value(initialMaster.row, initialMaster.kind === "master-account" ? "description" : "notes", ""),
    } : {}),
    ...(initialItem ? {
      name: value(initialItem, "name", ""),
      sku: value(initialItem, "sku", ""),
      category_id: value(initialItem, "category_id", ""),
      brand_id: value(initialItem, "brand_id", ""),
      manufacturer_id: value(initialItem, "manufacturer_id", ""),
      unit_id: value(initialItem, "unit_id", ""),
      purchase_unit_id: value(initialItem, "purchase_unit_id", initialItem.unit_id),
      purchase_conversion_factor: value(initialItem, "purchase_conversion_factor", "1"),
      gst_rate_percent: value(initialItem, "gst_rate_percent", "18"),
      item_type: value(initialItem, "item_type", "SINGLE_ITEM"),
      identifiers: Array.isArray(initialItem.identifiers) ? initialItem.identifiers.map(String).join(", ") : "",
      length_cm: value(initialItem, "length_cm", ""),
      width_cm: value(initialItem, "width_cm", ""),
      height_cm: value(initialItem, "height_cm", ""),
      weight_kg: value(initialItem, "weight_kg", ""),
      cost_price: initialItem.purchase_info_enabled ? value(initialItem, "cost_price", "") : "",
      purchase_account_id: value(initialItem, "purchase_account_id", ""),
      preferred_vendor_id: value(initialItem, "preferred_vendor_id", ""),
      selling_price: value(initialItem, "selling_price", ""),
      sales_info_enabled: String(Boolean(initialItem.sales_info_enabled)),
      sales_account_id: value(initialItem, "sales_account_id", ""),
      sales_description: value(initialItem, "sales_description", ""),
      purchase_description: value(initialItem, "purchase_description", ""),
      is_returnable: String(initialItem.is_returnable ?? true),
      description: value(initialItem, "description", ""),
    } : {}),
    ...(initialMaster?.kind === "address" ? {
      label: value(initialMaster.row, "label", ""), line1: value(initialMaster.row, "line1", ""),
      line2: value(initialMaster.row, "line2", ""), city: value(initialMaster.row, "city", ""),
      state: value(initialMaster.row, "state", ""), postal_code: value(initialMaster.row, "postal_code", ""),
    } : {}),
    ...(initialDocument ? {
      order_date: value(initialDocument.row, "order_date", today()),
      delivery_date: value(initialDocument.row, "delivery_date", ""),
      bill_date: value(initialDocument.row, "bill_date", today()),
      due_date: value(initialDocument.row, "due_date", ""),
      received_date: value(initialDocument.row, initialDocument.kind === "payment" ? "payment_date" : "received_date", today()),
      credit_date: value(initialDocument.row, "credit_date", today()),
      order_number: value(initialDocument.row, "order_number", ""),
      reference_number: value(initialDocument.row, "reference_number", ""),
      adjustment: value(initialDocument.row, "adjustment", "0"),
      discount_amount: value(initialDocument.row, "discount_amount", "0"),
      discount_scope: value(initialDocument.row, "discount_scope", "NONE") === "NONE" ? "ORDER" : value(initialDocument.row, "discount_scope", "ORDER"),
      order_discount: ["order", "bill", "credit"].includes(initialDocument.kind)
        ? String(initialDocument.row.order_discount_percent != null
          ? initialDocument.row.order_discount_percent
          : Number(initialDocument.row.sub_total)
            ? Number((Number(initialDocument.kind === "order" ? initialDocument.row.order_discount ?? 0 : initialDocument.row.discount_amount ?? 0) * 100 / Number(initialDocument.row.sub_total)).toFixed(2))
            : 0)
        : value(initialDocument.row, "order_discount", "0"),
      tax_level: value(initialDocument.row, "tax_level", "TRANSACTION"),
      transaction_tax_id: value(initialDocument.row, "transaction_tax_id", ""),
      transaction_gst_percent: String(initialDocument.row.transaction_gst_percent ?? data.taxCodes.find((code) => Number(code.id) === Number(initialDocument.row.transaction_tax_id))?.rate_percent ?? (["bill", "credit"].includes(initialDocument.kind) ? "0" : "18")),
      shipment_preference_id: value(initialDocument.row, "shipment_preference_id", ""),
      terms_and_conditions: value(initialDocument.row, "terms_and_conditions", ""),
      payment_terms: value(initialDocument.row, "payment_terms", "DUE_ON_RECEIPT"),
      payment_mode: value(initialDocument.row, "payment_mode", "BANK_TRANSFER"),
      paid_through_account_id: value(initialDocument.row, "paid_through_account_id", ""),
      amount: value(initialDocument.row, "payment_amount", ""),
      tracking_number: value(initialDocument.row, "tracking_number", ""),
      tracking_url: value(initialDocument.row, "tracking_url", ""),
      subject: value(initialDocument.row, "subject", ""),
      notes: value(initialDocument.row, initialDocument.kind === "receive" ? "internal_notes" : "notes", value(initialDocument.row, "internal_notes", "")),
      ...(initialDocument.kind === "receive" && Array.isArray(initialDocument.row.lines) ? Object.fromEntries((initialDocument.row.lines as Row[]).map((line) => [`receive_${line.purchase_order_item_id}`, String(line.quantity_to_receive ?? "0")])) : {}),
    } : {}),
  }));
  const set = (key: string, val: string) => setFields((previous) => ({ ...previous, [key]: val }));
  const vendorAddresses = data.addresses.filter((address) => address.owner_type === "SHOP");
  const defaultAddress = vendorAddresses.find((address) => address.is_default) ?? vendorAddresses[0];
  const itemUnits = data.units.filter((unit) =>
    unit.is_predefined === true ||
    Number(unit.id) === Number(initialItem?.unit_id) ||
    Number(unit.id) === Number(initialItem?.purchase_unit_id)
  );
  const purchaseAccount = accountByKey(data.accounts, "PURCHASES") ?? data.accounts.find((account) => account.account_type === "EXPENSE");
  const inventoryAccount = accountByKey(data.accounts, "INVENTORY") ?? data.accounts.find((account) => account.account_type === "ASSET");
  const cashAccount = accountByKey(data.accounts, "CASH") ?? data.accounts.find((account) => account.account_type === "ASSET");
  const bankAccount = accountByKey(data.accounts, "BANK") ?? data.accounts.find((account) => account.account_type === "ASSET");
  const selectedOrder = data.orders.find((order) => Number(order.id) === Number(orderId));
  const orderLines = Array.isArray(selectedOrder?.lines) ? selectedOrder.lines as Row[] : [];
  const selectedBill = initialBill ?? data.bills.find((bill) => Number(bill.id) === Number(billId));
  const billVendorId = Number(kind === "bill" ? vendorId : selectedBill?.vendor_id ?? vendorId);
  const eligibleCredits = data.credits.filter((credit) =>
    Number(credit.vendor_id) === billVendorId &&
    ["OPEN", "PARTIALLY_APPLIED"].includes(activeStatus(credit.status)) &&
    Number(credit.credits_remaining) > 0
  );

  useEffect(() => {
    if (!addressId && defaultAddress) setAddressId(String(defaultAddress.id));
  }, [addressId, defaultAddress]);
  const selectBillOrder = (id: string) => {
    setOrderId(id);
    const order = data.orders.find((row) => Number(row.id) === Number(id));
    if (order && Array.isArray(order.lines)) {
      setLines((order.lines as Row[]).map((line) => ({
        client_id: nextDocumentLineId(),
        item_id: String(line.item_id),
        account_id: String(line.account_id),
        quantity: String(Math.max(0, Number(line.quantity) - Number(line.billed_qty ?? 0))),
        purchase_unit_id: line.purchase_unit_id == null ? undefined : String(line.purchase_unit_id),
        purchase_conversion_factor: line.purchase_conversion_factor == null ? undefined : String(line.purchase_conversion_factor),
        rate: String(line.rate),
        discount_percent: String(line.discount_percent ?? 0),
        tax_code_id: String(line.tax_code_id ?? ""),
        gst_rate_percent: String(line.gst_rate_percent ?? data.items.find((item) => Number(item.id) === Number(line.item_id))?.gst_rate_percent ?? "18"),
      })));
    }
  };

  const addLine = () => setLines((previous) => [...previous, { client_id: nextDocumentLineId(), item_id: "", account_id: "", quantity: "1", rate: "0", discount_percent: "0", tax_code_id: "", gst_rate_percent: "18" }]);
  const updateLine = (index: number, key: string, val: string) => setLines((previous) => previous.map((line, at) => at === index ? { ...line, [key]: val } : line));
  const removeLine = (index: number) => setLines((previous) => previous.filter((_line, at) => at !== index));
  const lineAmounts = lines.map((line) => roundCurrency(
    (Number(line.quantity) || 0) * (Number(line.rate) || 0) *
    (1 - (fields.discount_scope === "ITEM" ? Number(line.discount_percent) || 0 : 0) / 100)
  ));
  const lineTotal = roundCurrency(lineAmounts.reduce((sum, amount) => sum + amount, 0));
  const preserveCreditDiscount = initialDocument?.kind === "credit" &&
    initialDocument.row.order_discount_percent == null && Number(initialDocument.row.discount_amount) > 0 &&
    fields.discount_scope === "ORDER" && !creditDiscountEdited;
  const orderDiscountAmount = fields.discount_scope === "ORDER"
    ? preserveCreditDiscount
      ? Number(initialDocument?.row.discount_amount)
      : roundCurrency(lineTotal * Number(fields.order_discount || 0) / 100)
    : 0;
  const taxableSubtotal = roundCurrency(Math.max(0, lineTotal - orderDiscountAmount));
  const orderDiscountFactor = lineTotal > 0 ? taxableSubtotal / lineTotal : 1;
  const itemGstAmounts = lines.map((_line, index) => fields.tax_level === "ITEM"
    ? roundCurrency(lineAmounts[index] * (Number(lines[index].gst_rate_percent) || 0) / 100 * orderDiscountFactor)
    : 0);
  const totalGst = fields.tax_level === "TRANSACTION"
    ? roundCurrency(taxableSubtotal * (Number(fields.transaction_gst_percent) || 0) / 100)
    : roundCurrency(itemGstAmounts.reduce((sum, amount) => sum + amount, 0));
  const allocatedDiscounts = allocateAmount(orderDiscountAmount, lineAmounts);
  const lineGstAmounts = fields.tax_level === "TRANSACTION"
    ? allocateAmount(totalGst, lineAmounts.map((amount, index) => Math.max(0, amount - allocatedDiscounts[index])))
    : itemGstAmounts;
  const cleanLines = () => lines.map((line) => ({
    item_id: Number(line.item_id),
    account_id: Number(line.account_id || purchaseAccount?.id || inventoryAccount?.id),
    quantity: Number(line.quantity),
    rate: Number(line.rate),
    discount_percent: fields.discount_scope === "ITEM" ? Number(line.discount_percent || 0) : 0,
    tax_code_id: fields.tax_level === "ITEM" && kind !== "order" ? optionalNumber(line.tax_code_id) : null,
    ...(["order", "bill", "credit"].includes(kind) ? { gst_rate_percent: Number(line.gst_rate_percent) } : {}),
  }));
  const ensureLines = () => {
    if (lines.length === 0) throw new Error("Add at least one line item.");
    if (lines.some((line) => !line.item_id || !line.quantity || Number(line.quantity) <= 0 || !line.rate || Number(line.rate) < 0)) {
      throw new Error("Choose an item and enter a positive quantity and a valid rate for every line.");
    }
    if (cleanLines().some((line) => !Number.isFinite(line.account_id))) throw new Error("A purchase or inventory account is required for every line.");
  };
  const submitForm = (event: FormEvent<HTMLFormElement>, submit: () => Promise<unknown>, label: string) => {
    event.preventDefault();
    onSubmit(label, submit);
  };
  const createInlineMaster = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!inlineMaster) return;
    setInlineMasterBusy(true);
    setInlineMasterError("");
    try {
      const endpoints = { category: "categories", brand: "brands", manufacturer: "manufacturers", unit: "units" };
      const payload = inlineMaster === "unit"
        ? { name: inlineMasterName.trim(), abbreviation: inlineMasterAbbreviation.trim() }
        : { name: inlineMasterName.trim() };
      const created = await api<Row>(`${base}/masters/${endpoints[inlineMaster]}`, json("POST", payload));
      await onRefresh();
      const field = { category: "category_id", brand: "brand_id", manufacturer: "manufacturer_id", unit: "unit_id" }[inlineMaster];
      set(field, String(created.id));
      setInlineMaster(null);
      setInlineMasterName("");
      setInlineMasterAbbreviation("");
    } catch (caught) {
      setInlineMasterError(caught instanceof Error ? caught.message : "Could not create this record");
    } finally {
      setInlineMasterBusy(false);
    }
  };

  if (kind.startsWith("master-")) {
    const master = kind.slice("master-".length);
    const paths: Record<string, string> = { category: "categories", brand: "brands", manufacturer: "manufacturers", unit: "units", account: "accounts", tax: "tax-codes", "shipment-preference": "shipment-preferences" };
    const masterPayload = () => {
      if (master === "unit") return { name: fields.name, abbreviation: fields.abbreviation };
      if (master === "account") return { code: fields.code, name: fields.name, account_type: fields.account_type, description: optional(fields.notes) };
      if (master === "tax") return { code: fields.code, name: fields.name, tax_type: "GST", rate_percent: Number(fields.rate_percent), account_id: optionalNumber(fields.account_id), is_active: fields.is_active === "true" };
      return { name: fields.name };
    };
    const masterPath = `${base}/masters/${paths[master]}${initialMaster ? `/${initialMaster.row.id}` : ""}`;
    const submitMaster = () => api(masterPath, json(initialMaster ? "PUT" : "POST", masterPayload()));
    return <form className="form-body" onSubmit={(event) => submitForm(event, submitMaster, `${masterLabel(master)} ${initialMaster ? "updated" : "added"}`)}>
      <div className="form-grid"><Field label="Name" required><input required value={fields.name} onChange={(event) => set("name", event.target.value)} placeholder={`${masterLabel(master)} name`} /></Field>
        {master === "unit" && <Field label="Abbreviation" required><input required value={fields.abbreviation} onChange={(event) => set("abbreviation", event.target.value)} placeholder="e.g. kg" /></Field>}
        {master === "account" && <><Field label="Account code" required><input required value={fields.code} onChange={(event) => set("code", event.target.value)} /></Field><Field label="Account type" required><select value={fields.account_type} onChange={(event) => set("account_type", event.target.value)}><option value="ASSET">Asset</option><option value="LIABILITY">Liability</option><option value="EQUITY">Equity</option><option value="INCOME">Income</option><option value="EXPENSE">Expense</option></select></Field><Field label="Description"><input value={fields.notes} onChange={(event) => set("notes", event.target.value)} /></Field></>}
        {master === "tax" && <><Field label="GST code" required><input required value={fields.code} onChange={(event) => set("code", event.target.value)} placeholder="e.g. GST-5" /></Field><Field label="Rate (%)" required><NumberInput required min={0} max={100} value={fields.rate_percent} onChange={(next) => set("rate_percent", next)} /></Field><Field label="Posting account"><select value={fields.account_id} onChange={(event) => set("account_id", event.target.value)}><option value="">Default GST account</option>{data.accounts.filter((account) => account.account_type === "ASSET").map((account) => <option key={account.id} value={account.id}>{value(account, "name")}</option>)}</select></Field><Field label="Status"><select value={fields.is_active} onChange={(event) => set("is_active", event.target.value)}><option value="true">Active</option><option value="false">Inactive</option></select></Field></>}
      </div><FormFooter busy={busy} submit={initialMaster ? "Save changes" : `Add ${masterLabel(master).toLowerCase()}`} />
    </form>;
  }

  if (kind === "vendor") return <form className="form-body" onSubmit={(event) => submitForm(event, () => api(`${base}/masters/vendors${initialMaster ? `/${initialMaster.row.id}` : ""}`, json(initialMaster ? "PUT" : "POST", {
    name: fields.name, email: optional(fields.email), phone: optional(fields.phone), tax_registration_id: optional(fields.tax_registration_id),
    payment_terms: fields.payment_terms, notes: optional(fields.notes),
  })), `Vendor ${initialMaster ? "updated" : "added"}`)}>
    <div className="form-grid"><Field label="Vendor / supplier name" required><input required value={fields.name} onChange={(event) => set("name", event.target.value)} placeholder="Business or person" /></Field><Field label="GSTIN"><input value={fields.tax_registration_id} onChange={(event) => set("tax_registration_id", event.target.value)} placeholder="Optional" /></Field><Field label="Email"><input type="email" value={fields.email} onChange={(event) => set("email", event.target.value)} placeholder="accounts@supplier.in" /></Field><Field label="Phone"><input value={fields.phone} onChange={(event) => set("phone", event.target.value)} placeholder="+91" /></Field><Field label="Payment terms"><PaymentTermsSelect value={fields.payment_terms} onChange={(val) => set("payment_terms", val)} /></Field><Field label="Internal notes" wide><textarea value={fields.notes} onChange={(event) => set("notes", event.target.value)} placeholder="Optional details for your team" /></Field></div><FormFooter busy={busy} submit={initialMaster ? "Save changes" : "Add vendor"} />
  </form>;

  if (kind === "address") return <form className="form-body" onSubmit={(event) => submitForm(event, () => api(`${base}/addresses${initialMaster?.kind === "address" ? `/${initialMaster.row.id}` : ""}`, json(initialMaster?.kind === "address" ? "PUT" : "POST", {
    label: fields.label, owner_type: "SHOP", owner_id: shopId, line1: fields.line1, line2: optional(fields.line2),
    city: fields.city, state: fields.state, postal_code: fields.postal_code, country: "IN", is_default: initialMaster?.kind === "address" ? Boolean(initialMaster.row.is_default) : !defaultAddress,
  })), initialMaster?.kind === "address" ? "Delivery address updated" : "Delivery address added")}>
    <div className="form-grid"><Field label="Address label" required><input required value={fields.label} onChange={(event) => set("label", event.target.value)} placeholder="Main shop / warehouse" /></Field><Field label="Address line 1" required><input required value={fields.line1} onChange={(event) => set("line1", event.target.value)} /></Field><Field label="Address line 2"><input value={fields.line2} onChange={(event) => set("line2", event.target.value)} /></Field><Field label="City" required><input required value={fields.city} onChange={(event) => set("city", event.target.value)} /></Field><Field label="State" required><input required value={fields.state} onChange={(event) => set("state", event.target.value)} /></Field><Field label="PIN code" required><input required value={fields.postal_code} onChange={(event) => set("postal_code", event.target.value)} /></Field></div>
    {!defaultAddress && !initialMaster && <div className="form-note"><Icon name="spark" size={15} /> This will be set as your default shop address.</div>}<FormFooter busy={busy} submit={initialMaster?.kind === "address" ? "Save changes" : "Save address"} />
  </form>;

  if (kind === "item") return <>
    <form className="form-body" onSubmit={(event) => submitForm(event, async () => {
    if (!fields.unit_id || !fields.purchase_unit_id) throw new Error("Select stock and purchase units before continuing.");
    const salesAccountId = fields.sales_account_id || String(accountByKey(data.accounts, "SALES")?.id ?? "");
    if (fields.sales_info_enabled === "true" && (!fields.selling_price || !salesAccountId)) throw new Error("Sales information requires a selling price and sales account.");
    const files = [itemImages.front, itemImages.rear, ...itemImages.other].filter((file): file is File => file !== null);
    if (files.length > 15) throw new Error("Choose no more than 15 images in total.");
    if (files.some((file) => file.size > 5 * 1024 * 1024)) throw new Error("Each image must be 5 MB or smaller.");
    const payload = {
      name: fields.name, category_id: optionalNumber(fields.category_id),
      brand_id: optionalNumber(fields.brand_id),
      manufacturer_id: optionalNumber(fields.manufacturer_id),
      gst_rate_percent: Number(fields.gst_rate_percent),
      length_cm: optionalDecimal(fields.length_cm), width_cm: optionalDecimal(fields.width_cm),
      height_cm: optionalDecimal(fields.height_cm), weight_kg: optionalDecimal(fields.weight_kg),
      item_type: fields.item_type, unit_id: optionalNumber(fields.unit_id),
      purchase_unit_id: optionalNumber(fields.purchase_unit_id),
      purchase_conversion_factor: Number(fields.purchase_conversion_factor),
      sku: optional(fields.sku), identifiers: fields.identifiers.split(",").map((identifier) => identifier.trim()).filter(Boolean),
      description: optional(fields.description), sales_info_enabled: fields.sales_info_enabled === "true",
      selling_price: fields.sales_info_enabled === "true" ? Number(fields.selling_price) : null,
      sales_account_id: fields.sales_info_enabled === "true" ? Number(salesAccountId) : null,
      sales_description: optional(fields.sales_description),
      purchase_info_enabled: fields.cost_price !== "", cost_price: fields.cost_price === "" ? null : Number(fields.cost_price),
      purchase_account_id: fields.cost_price === "" ? null : Number(fields.purchase_account_id || purchaseAccount?.id),
      purchase_description: optional(fields.purchase_description),
      preferred_vendor_id: optionalNumber(fields.preferred_vendor_id), is_returnable: fields.is_returnable === "true",
    };
    if (payload.purchase_info_enabled && !payload.purchase_account_id) throw new Error("A purchase expense account is required.");
    const item = await api<Row>(`${base}/items${initialItem ? `/${initialItem.id}` : ""}`, json(initialItem ? "PUT" : "POST", payload));
    const upload = async (role: string, file: File) => {
      const body = new FormData();
      body.append("file", file);
      await api(`${base}/items/${item.id}/images?role=${role}`, { method: "POST", body });
    };
    if (!initialItem) {
      if (itemImages.front) await upload("front", itemImages.front);
      if (itemImages.rear) await upload("rear", itemImages.rear);
      for (const file of itemImages.other) await upload("other", file);
    }
    return item;
  }, initialItem ? "Item updated" : "Item added") }>
    <div className="form-grid">
      <Field label="Item name" required><input required value={fields.name} onChange={(event) => set("name", event.target.value)} placeholder="e.g. Basmati rice 5 kg" /></Field>
      <Field label="SKU"><input value={fields.sku} onChange={(event) => set("sku", event.target.value)} placeholder="Optional unique code" /></Field>
      <InlineMasterPicker label="Category" value={fields.category_id} onChange={(val) => set("category_id", val)} options={data.categories.map((row) => ({ id: row.id, label: value(row, "name") }))} placeholder="Choose category" onCreate={() => { setInlineMaster("category"); setInlineMasterName(""); setInlineMasterError(""); }} />
      <InlineMasterPicker label="Brand" value={fields.brand_id} onChange={(val) => set("brand_id", val)} options={data.brands.map((row) => ({ id: row.id, label: value(row, "name") }))} placeholder="Choose brand" onCreate={() => { setInlineMaster("brand"); setInlineMasterName(""); setInlineMasterError(""); }} />
      <InlineMasterPicker label="Manufacturer" value={fields.manufacturer_id} onChange={(val) => set("manufacturer_id", val)} options={data.manufacturers.map((row) => ({ id: row.id, label: value(row, "name") }))} placeholder="Choose manufacturer" onCreate={() => { setInlineMaster("manufacturer"); setInlineMasterName(""); setInlineMasterError(""); }} />
      <Field label="GST (%)" required><NumberInput required min={0} max={100} value={fields.gst_rate_percent} onChange={(next) => set("gst_rate_percent", next)} /></Field>
      <Field label="Item type"><select value={fields.item_type} onChange={(event) => set("item_type", event.target.value)}><option value="SINGLE_ITEM">Single item</option><option value="CONTAINS_VARIANTS">Contains variants</option></select></Field>
      <Field label="Stock / selling unit" required><select required value={fields.unit_id} onChange={(event) => {
        const nextUnitId = event.target.value;
        const purchaseFollowsStock = !fields.purchase_unit_id || fields.purchase_unit_id === fields.unit_id;
        set("unit_id", nextUnitId);
        if (purchaseFollowsStock) set("purchase_unit_id", nextUnitId);
      }}><option value="">Choose stock unit</option>{itemUnits.map((row) => <option key={row.id} value={row.id}>{value(row, "name")} ({value(row, "abbreviation")})</option>)}</select></Field>
      <Field label="Purchase unit" required><select required value={fields.purchase_unit_id || fields.unit_id} onChange={(event) => {
        set("purchase_unit_id", event.target.value);
        if (event.target.value === fields.unit_id) set("purchase_conversion_factor", "1");
      }}><option value="">Choose purchase unit</option>{itemUnits.map((row) => <option key={row.id} value={row.id}>{value(row, "name")} ({value(row, "abbreviation")})</option>)}</select></Field>
      <Field label={`Stock units per ${value(data.units.find((unit) => Number(unit.id) === Number(fields.purchase_unit_id || fields.unit_id)) ?? {}, "abbreviation", "purchase unit")}`} required><input required disabled={Boolean(fields.unit_id && fields.purchase_unit_id === fields.unit_id)} type="number" min="0.01" step="any" value={fields.purchase_conversion_factor} onKeyDown={(event) => stepNumberInput(event, fields.purchase_conversion_factor, (factor) => set("purchase_conversion_factor", factor))} onChange={(event) => set("purchase_conversion_factor", limitDecimalPlaces(event.target.value))} /></Field>
      <div className="form-note"><Icon name="spark" size={15} /> For example, if stock is tracked in kg, set Bag as the purchase unit and enter 25 for a 25 kg bag. POS prices and quantities use the stock unit.</div>
      <Field label="Length (cm)"><NumberInput min={0} value={fields.length_cm} onChange={(next) => set("length_cm", next)} /></Field>
      <Field label="Width (cm)"><NumberInput min={0} value={fields.width_cm} onChange={(next) => set("width_cm", next)} /></Field>
      <Field label="Height (cm)"><NumberInput min={0} value={fields.height_cm} onChange={(next) => set("height_cm", next)} /></Field>
      <Field label="Weight (kg)"><NumberInput min={0} value={fields.weight_kg} onChange={(next) => set("weight_kg", next)} /></Field>
      <Field label="Identifiers (comma-separated)" wide><input value={fields.identifiers} onChange={(event) => set("identifiers", event.target.value)} placeholder="Barcodes or alternate identifiers" /></Field>
      <Field label={`Purchase cost (INR / ${value(data.units.find((unit) => Number(unit.id) === Number(fields.purchase_unit_id || fields.unit_id)) ?? {}, "abbreviation", "purchase unit")})`}><NumberInput min={0} value={fields.cost_price} onChange={(next) => set("cost_price", next)} placeholder="Optional" /></Field>
      <Field label="Purchase account"><select value={fields.purchase_account_id || String(purchaseAccount?.id ?? "")} onChange={(event) => set("purchase_account_id", event.target.value)}><option value="">Default purchases account</option>{data.accounts.filter((account) => account.account_type === "EXPENSE").map((account) => <option key={account.id} value={account.id}>{value(account, "name")}</option>)}</select></Field>
      <Field label="Preferred vendor"><select value={fields.preferred_vendor_id ?? ""} onChange={(event) => set("preferred_vendor_id", event.target.value)}><option value="">No preference</option>{data.vendors.map((vendor) => <option key={vendor.id} value={vendor.id}>{value(vendor, "name")}</option>)}</select></Field>
      <Field label="Returnable"><select value={fields.is_returnable} onChange={(event) => set("is_returnable", event.target.value)}><option value="true">Yes</option><option value="false">No</option></select></Field>
      <Field label="Sales information"><select value={fields.sales_info_enabled} onChange={(event) => set("sales_info_enabled", event.target.value)}><option value="false">Disabled</option><option value="true">Enabled</option></select></Field>
      {fields.sales_info_enabled === "true" && <>
        <Field label={`Selling price (INR / ${value(data.units.find((unit) => Number(unit.id) === Number(fields.unit_id)) ?? {}, "abbreviation", "stock unit")})`} required><NumberInput required min={0} value={fields.selling_price} onChange={(next) => set("selling_price", next)} /></Field>
        <Field label="Sales account" required><select required value={fields.sales_account_id || String(accountByKey(data.accounts, "SALES")?.id ?? "")} onChange={(event) => set("sales_account_id", event.target.value)}><option value="">Choose sales account</option>{data.accounts.filter((account) => account.account_type === "INCOME").map((account) => <option key={account.id} value={account.id}>{value(account, "name")}</option>)}</select></Field>
        <Field label="Sales description" wide><input value={fields.sales_description} onChange={(event) => set("sales_description", event.target.value)} /></Field>
      </>}
      <Field label="Purchase description" wide><input value={fields.purchase_description} onChange={(event) => set("purchase_description", event.target.value)} /></Field>
      <Field label="Description" wide><textarea value={fields.description} onChange={(event) => set("description", event.target.value)} placeholder="Optional item details" /></Field>
    </div>
    {!initialItem && <div className="image-upload-grid"><Field label="Front image"><input type="file" accept="image/png,image/jpeg,image/webp" onChange={(event) => { setImageError(""); setItemImages((current) => ({ ...current, front: event.target.files?.[0] ?? null })); }} /></Field><Field label="Rear image"><input type="file" accept="image/png,image/jpeg,image/webp" onChange={(event) => { setImageError(""); setItemImages((current) => ({ ...current, rear: event.target.files?.[0] ?? null })); }} /></Field><Field label="Other images"><input type="file" accept="image/png,image/jpeg,image/webp" multiple onChange={(event) => { const selected = Array.from(event.target.files ?? []); setImageError(selected.length + Number(Boolean(itemImages.front)) + Number(Boolean(itemImages.rear)) > 15 ? "The item cannot have more than 15 images total." : ""); setItemImages((current) => ({ ...current, other: selected })); }} /></Field></div>}{imageError && <p className="inline-form-error">{imageError}</p>}
    <div className="form-note"><Icon name="box" size={15} /> Goods item · Purchase orders do not update stock; posting a purchase receipt does. {initialItem ? "Images are unchanged when editing item details." : "Images must be PNG, JPEG, or WebP, up to 5 MB each."}</div><FormFooter busy={busy} submit={initialItem ? "Save changes" : "Add item"} />
    </form>
    {inlineMaster && <Modal title={`Create ${masterLabel(inlineMaster)}`} subtitle="Create it here and it will be selected for this item." onClose={() => setInlineMaster(null)}>
      <form className="form-body" onSubmit={(event) => void createInlineMaster(event)}>
        <div className="form-grid">
          <Field label={`${masterLabel(inlineMaster)} name`} required><input autoFocus required value={inlineMasterName} onChange={(event) => setInlineMasterName(event.target.value)} /></Field>
          {inlineMaster === "unit" && <Field label="Abbreviation" required><input required value={inlineMasterAbbreviation} onChange={(event) => setInlineMasterAbbreviation(event.target.value)} placeholder="e.g. kg" /></Field>}
        </div>
        {inlineMasterError && <p className="inline-form-error">{inlineMasterError}</p>}
        <FormFooter busy={inlineMasterBusy} submit={`Create ${masterLabel(inlineMaster).toLowerCase()}`} />
      </form>
    </Modal>}
  </>;

  if (kind === "order") return <form className="form-body form-body-wide" onSubmit={(event) => submitForm(event, async () => {
    if (!vendorId) throw new Error("Choose a vendor before adding purchase-order items.");
    ensureLines();
    const payload = {
      vendor_id: Number(vendorId), delivery_address_id: Number(addressId),
      reference_number: optional(fields.reference_number), order_date: fields.order_date,
      delivery_date: optional(fields.delivery_date), payment_terms: fields.payment_terms,
      tax_level: fields.tax_level, transaction_tax_id: null,
      transaction_gst_percent: fields.tax_level === "TRANSACTION" ? Number(fields.transaction_gst_percent) : null,
      shipment_preference_id: optionalNumber(fields.shipment_preference_id), discount_scope: fields.discount_scope,
      order_discount: 0, order_discount_percent: fields.discount_scope === "ORDER" ? Number(fields.order_discount || 0) : null, adjustment: Number(fields.adjustment || 0), notes: optional(fields.notes),
      terms_and_conditions: optional(fields.terms_and_conditions),
      pdf_template_id: initialDocument?.kind === "order" ? initialDocument.row.pdf_template_id ?? null : null,
      custom_fields: initialDocument?.kind === "order" ? initialDocument.row.custom_fields ?? {} : {},
      lines: cleanLines(), client_total: null,
    };
    const editing = initialDocument?.kind === "order";
    await api(`${base}/purchase-orders${editing ? `/${initialDocument.row.id}` : ""}`, json(editing ? "PUT" : "POST", payload));
  }, initialDocument?.kind === "order" ? "Purchase order updated" : "Purchase order created")}>
    <div className="form-grid"><Field label="Vendor" required><VendorSelect value={vendorId} vendors={data.vendors} onChange={(id) => setVendorId(id)} /></Field><Field label="Deliver to" required><AddressSelect value={addressId} addresses={vendorAddresses} onChange={setAddressId} /></Field><Field label="Order date" required><input type="date" required value={fields.order_date} onChange={(event) => set("order_date", event.target.value)} /></Field><Field label="Expected delivery"><input type="date" min={fields.order_date} value={fields.delivery_date} onChange={(event) => set("delivery_date", event.target.value)} /></Field><Field label="Reference number"><input value={fields.reference_number} onChange={(event) => set("reference_number", event.target.value)} placeholder="Optional" /></Field><Field label="Payment terms"><PaymentTermsSelect value={fields.payment_terms} onChange={(val) => set("payment_terms", val)} /></Field><Field label="Shipment preference"><select value={fields.shipment_preference_id} onChange={(event) => set("shipment_preference_id", event.target.value)}><option value="">No preference</option>{data.shipmentPreferences.map((preference) => <option key={preference.id} value={preference.id}>{value(preference, "name")}</option>)}</select></Field></div>
    <LineEditor lines={lines} items={data.items} units={data.units} accounts={data.accounts} taxCodes={data.taxCodes} taxLevel={fields.tax_level} purchaseAccount={purchaseAccount} inventoryAccount={inventoryAccount} updateLine={updateLine} removeLine={removeLine} addLine={addLine} editableGst showGstAmounts showDiscount={fields.discount_scope === "ITEM"} lineGstAmounts={lineGstAmounts} allocatedDiscounts={allocatedDiscounts} settings={<div className="form-grid line-settings">
      <Field label="Tax calculation"><select value={fields.tax_level} onChange={(event) => set("tax_level", event.target.value)}><option value="ITEM">Item level</option><option value="TRANSACTION">Transaction level</option></select></Field>
      <Field label="Discount scope"><select value={fields.discount_scope} onChange={(event) => set("discount_scope", event.target.value)}><option value="ORDER">Whole order</option><option value="ITEM">Per line</option></select></Field>
      {fields.discount_scope === "ORDER" && <Field label="Order discount (%)"><NumberInput min={0} max={100} value={fields.order_discount} onChange={(next) => set("order_discount", next)} /></Field>}
      {fields.tax_level === "TRANSACTION" && <Field label="Transaction GST (%)"><NumberInput required min={0} max={100} value={fields.transaction_gst_percent} onChange={(next) => set("transaction_gst_percent", next)} /></Field>}
      <Field label="Adjustment (+/-)"><NumberInput value={fields.adjustment} onChange={(next) => set("adjustment", next)} /></Field>
    </div>} />
    <TotalsPreview subtotal={lineTotal} adjustment={Number(fields.adjustment || 0)} discount={orderDiscountAmount} tax={totalGst} includeTax />
    <Field label="Terms and conditions"><textarea value={fields.terms_and_conditions} onChange={(event) => set("terms_and_conditions", event.target.value)} /></Field>
    <Field label="Internal notes"><textarea value={fields.notes} onChange={(event) => set("notes", event.target.value)} placeholder="Optional notes for your team" /></Field>
    <FormFooter busy={busy} submit={initialDocument?.kind === "order" ? "Save changes" : "Create draft order"} />
  </form>;

  if (kind === "receive") return <form className="form-body" onSubmit={(event) => submitForm(event, async () => {
    if (!orderId) throw new Error("Select a sent purchase order.");
    const selected = orderLines.map((line) => ({
      purchase_order_item_id: Number(line.id),
      quantity_to_receive: Number(fields[`receive_${line.id}`] ?? 0),
    })).filter((line) => line.quantity_to_receive > 0);
    if (selected.length === 0) throw new Error("Enter a quantity to receive for at least one line.");
    const receivePayload = {
      purchase_order_id: Number(orderId), received_date: fields.received_date,
      tracking_number: optional(fields.tracking_number), tracking_url: optional(fields.tracking_url),
      internal_notes: optional(fields.notes), lines: selected,
    };
    if (initialDocument?.kind === "receive") await api(`${base}/purchase-receives/${initialDocument.row.id}`, json("PUT", receivePayload));
    else {
      const receive = await api<Row>(`${base}/purchase-receives`, json("POST", receivePayload));
      await api(`${base}/purchase-receives/${receive.id}/receive`, { method: "POST" });
    }
  }, initialDocument?.kind === "receive" ? "Receipt draft updated" : "Purchase receipt posted")}>
    <div className="form-grid"><Field label="Purchase order" required wide><select required value={orderId} onChange={(event) => setOrderId(event.target.value)}><option value="">Choose an open purchase order</option>{data.orders.filter((order) => ["SENT", "PARTIALLY_RECEIVED"].includes(activeStatus(order.status))).map((order) => <option key={order.id} value={order.id}>{value(order, "po_number")} · {vendorName(data.vendors, order.vendor_id)}</option>)}</select></Field><Field label="Date received" required><input type="date" required value={fields.received_date} onChange={(event) => set("received_date", event.target.value)} /></Field><Field label="Tracking number"><input value={fields.tracking_number} onChange={(event) => set("tracking_number", event.target.value)} /></Field><Field label="Tracking URL"><input type="url" value={fields.tracking_url} onChange={(event) => set("tracking_url", event.target.value)} placeholder="https://" /></Field></div>
    {orderId && <div className="receive-lines"><div className="line-heading"><strong>Quantities received</strong><span>Enter this delivery only</span></div>{orderLines.map((line) => { const remaining = Math.max(0, Number(line.quantity) - Number(line.received_qty ?? 0)); const item = data.items.find((row) => Number(row.id) === Number(line.item_id)); const purchaseUnit = data.units.find((unit) => Number(unit.id) === Number(line.purchase_unit_id ?? item?.purchase_unit_id)); const stockUnit = data.units.find((unit) => Number(unit.id) === Number(item?.unit_id)); const purchaseUnitName = purchaseUnit ? value(purchaseUnit, "name") : "purchase unit"; const purchaseUnitAbbreviation = purchaseUnit ? value(purchaseUnit, "abbreviation") : ""; const stockUnitName = stockUnit ? value(stockUnit, "name") : "stock unit"; const stockUnitAbbreviation = stockUnit ? value(stockUnit, "abbreviation") : ""; const factor = text(line.purchase_conversion_factor ?? 1); return <div key={line.id} className="receive-line"><div><strong>{itemName(data.items, line.item_id)}</strong><small>{remaining} {purchaseUnitName}{purchaseUnitAbbreviation ? ` (${purchaseUnitAbbreviation})` : ""} remaining of {text(line.quantity)} {purchaseUnitName}{purchaseUnitAbbreviation ? ` (${purchaseUnitAbbreviation})` : ""} · 1 {purchaseUnitName} = {factor} {stockUnitName}{stockUnitAbbreviation ? ` (${stockUnitAbbreviation})` : ""} in stock</small></div><Field label={`Quantity received (${purchaseUnitName}${purchaseUnitAbbreviation ? ` · ${purchaseUnitAbbreviation}` : ""})`}><NumberInput ariaLabel={`Quantity received in ${purchaseUnitName} for ${itemName(data.items, line.item_id)}`} min={0} max={remaining} value={fields[`receive_${line.id}`] ?? ""} onChange={(next) => set(`receive_${line.id}`, next)} placeholder="0" /></Field></div>; })}</div>}
    <div className="form-note"><Icon name="spark" size={15} /> {initialDocument?.kind === "receive" ? "Save changes to this draft before posting it." : "Posting this receipt updates inventory and purchase-order quantities."}</div><FormFooter busy={busy} submit={initialDocument?.kind === "receive" ? "Save changes" : "Post receipt"} />
  </form>;

  if (kind === "bill") return <form className="form-body form-body-wide" onSubmit={(event) => submitForm(event, async () => {
    ensureLines();
    if (!vendorId || !addressId) throw new Error("A vendor and shop delivery address are required.");
    const creditAmount = Number(fields.initial_credit_amount || 0);
    if (openBillNow && creditAmount > 0) {
      const selectedCredit = eligibleCredits.find((credit) => Number(credit.id) === Number(fields.initial_credit_id));
      if (!selectedCredit) throw new Error("Choose an available vendor credit before applying an amount.");
      if (creditAmount > Number(selectedCredit.credits_remaining)) throw new Error("The requested amount exceeds the selected credit balance.");
    }
    const editing = initialDocument?.kind === "bill";
    const bill = await api<Row>(`${base}/bills${editing ? `/${initialDocument.row.id}` : ""}`, json(editing ? "PUT" : "POST", {
      vendor_id: Number(vendorId), purchase_order_id: optionalNumber(orderId), delivery_address_id: Number(addressId),
      order_number: optional(fields.order_number), bill_date: fields.bill_date, due_date: optional(fields.due_date),
      payment_terms: fields.payment_terms, subject: optional(fields.subject), tax_level: fields.tax_level,
      transaction_tax_id: fields.tax_level === "TRANSACTION" ? optionalNumber(fields.transaction_tax_id) : null,
      transaction_gst_percent: fields.tax_level === "TRANSACTION" ? Number(fields.transaction_gst_percent) : null,
      discount_scope: fields.discount_scope, order_discount: 0, order_discount_percent: fields.discount_scope === "ORDER" ? Number(fields.order_discount || 0) : null, adjustment: Number(fields.adjustment || 0),
      notes: optional(fields.notes), lines: cleanLines().map(({ discount_percent, ...line }) => ({ ...line, discount_percent })),
      pdf_template_id: initialDocument?.kind === "bill" ? initialDocument.row.pdf_template_id ?? null : null,
      custom_fields: initialDocument?.kind === "bill" ? initialDocument.row.custom_fields ?? {} : {},
      client_total: null,
    }));
    if (openBillNow) {
      const paymentAmount = Number(fields.initial_payment || 0);
      const payments = paymentAmount > 0 ? [{
        vendor_id: Number(vendorId), bill_id: Number(bill.id), payment_amount: paymentAmount,
        payment_date: fields.bill_date, payment_mode: fields.payment_mode,
        paid_through_account_id: Number(fields.paid_through_account_id || bankAccount?.id || cashAccount?.id),
        reference_number: optional(fields.reference_number),
      }] : [];
      const credit_allocations = creditAmount > 0 ? [{
        vendor_credit_id: Number(fields.initial_credit_id), amount: creditAmount,
      }] : [];
      await api(`${base}/bills/${bill.id}/open`, json("POST", { payments, credit_allocations }));
    }
  }, initialDocument?.kind === "bill" ? "Bill updated" : openBillNow ? "Bill opened" : "Bill draft created")}>
    <div className="form-grid"><Field label="Vendor" required><VendorSelect value={vendorId} vendors={data.vendors} onChange={(id) => { setVendorId(id); setOrderId(""); set("initial_credit_id", ""); set("initial_credit_amount", ""); }} /></Field><Field label="Purchase order" wide><select value={orderId} onChange={(event) => selectBillOrder(event.target.value)}><option value="">No purchase order</option>{data.orders.filter((order) => Number(order.vendor_id) === Number(vendorId) && ["SENT", "PARTIALLY_RECEIVED", "RECEIVED"].includes(activeStatus(order.status))).map((order) => <option key={order.id} value={order.id}>{value(order, "po_number")}</option>)}</select></Field><Field label="Deliver to" required><AddressSelect value={addressId} addresses={vendorAddresses} onChange={setAddressId} /></Field><Field label="Bill date" required><input type="date" required value={fields.bill_date} onChange={(event) => set("bill_date", event.target.value)} /></Field><Field label="Due date"><input type="date" min={fields.bill_date} value={fields.due_date} onChange={(event) => set("due_date", event.target.value)} /></Field><Field label="Order / invoice number"><input value={fields.order_number} onChange={(event) => set("order_number", event.target.value)} placeholder="Vendor's invoice reference" /></Field><Field label="Payment terms"><PaymentTermsSelect value={fields.payment_terms} onChange={(val) => set("payment_terms", val)} /></Field><Field label="Subject"><input value={fields.subject} onChange={(event) => set("subject", event.target.value)} maxLength={250} placeholder="Optional subject" /></Field></div>
    {orderId && <div className="form-note"><Icon name="spark" size={15} /> Lines are prefilled from the purchase order; adjust quantity and rate to match this invoice.</div>}
    <LineEditor lines={lines} items={data.items} units={data.units} accounts={data.accounts} taxCodes={data.taxCodes} taxLevel={fields.tax_level} purchaseAccount={purchaseAccount} inventoryAccount={inventoryAccount} updateLine={updateLine} removeLine={removeLine} addLine={addLine} editableGst showGstAmounts showDiscount={fields.discount_scope === "ITEM"} lineGstAmounts={lineGstAmounts} allocatedDiscounts={allocatedDiscounts} settings={<div className="form-grid line-settings">
      <Field label="Tax calculation"><select value={fields.tax_level} onChange={(event) => set("tax_level", event.target.value)}><option value="ITEM">Item level</option><option value="TRANSACTION">Transaction level</option></select></Field>
      <Field label="Discount scope"><select value={fields.discount_scope} onChange={(event) => set("discount_scope", event.target.value)}><option value="ORDER">Whole bill</option><option value="ITEM">Per line</option></select></Field>
      {fields.discount_scope === "ORDER" && <Field label="Bill discount (%)"><NumberInput min={0} max={100} value={fields.order_discount} onChange={(next) => set("order_discount", next)} /></Field>}
      {fields.tax_level === "TRANSACTION" && <Field label="Transaction GST (%)"><NumberInput required min={0} max={100} value={fields.transaction_gst_percent} onChange={(next) => set("transaction_gst_percent", next)} /></Field>}
      <Field label="Adjustment (+/-)"><NumberInput value={fields.adjustment} onChange={(next) => set("adjustment", next)} /></Field>
    </div>} />
    {!orderId && <div className="form-note">Add items directly, or optionally select a purchase order to prefill them.</div>}
    <TotalsPreview subtotal={lineTotal} adjustment={Number(fields.adjustment || 0)} discount={orderDiscountAmount} tax={totalGst} includeTax />
    <Field label="Internal notes"><textarea value={fields.notes} onChange={(event) => set("notes", event.target.value)} /></Field>
    <div className="settlement-box"><label className="toggle-row"><input type="checkbox" checked={openBillNow} onChange={(event) => setOpenBillNow(event.target.checked)} /><span><strong>Open bill now</strong><small>Post payable entries and optionally settle part of the balance.</small></span></label>
      {openBillNow && <div className="form-grid settlement-fields"><Field label="Direct payment (INR)"><NumberInput min={0} value={fields.initial_payment} onChange={(next) => set("initial_payment", next)} placeholder="0.00" /></Field><Field label="Payment method"><select value={fields.payment_mode} onChange={(event) => set("payment_mode", event.target.value)}><option>BANK_TRANSFER</option><option>CASH</option><option>UPI</option><option>CHEQUE</option><option>CARD</option><option>OTHER</option></select></Field><Field label="Paid through account"><select value={fields.paid_through_account_id || String(bankAccount?.id ?? cashAccount?.id ?? "")} onChange={(event) => set("paid_through_account_id", event.target.value)}><option value="">Default bank account</option>{data.accounts.filter((account) => account.account_type === "ASSET").map((account) => <option key={account.id} value={account.id}>{value(account, "name")}</option>)}</select></Field><Field label="Vendor credit"><select value={fields.initial_credit_id} onChange={(event) => set("initial_credit_id", event.target.value)}><option value="">No vendor credit</option>{eligibleCredits.map((credit) => <option key={credit.id} value={credit.id}>{value(credit, "credit_note_number")} · {money(credit.credits_remaining)} available</option>)}</select></Field>{fields.initial_credit_id && <Field label="Credit to apply (INR)"><NumberInput min={0} max={numericValue(eligibleCredits.find((credit) => Number(credit.id) === Number(fields.initial_credit_id)), "credits_remaining")} value={fields.initial_credit_amount} onChange={(next) => set("initial_credit_amount", next)} placeholder="0.00" /></Field>}</div>}
    </div>
    <FormFooter busy={busy} submit={initialDocument?.kind === "bill" ? "Save changes" : openBillNow ? "Create & open bill" : "Create bill draft"} />
  </form>;

  if (kind === "payment") return <form className="form-body" onSubmit={(event) => submitForm(event, async () => {
    const bill = data.bills.find((row) => Number(row.id) === Number(billId));
    if (!bill) throw new Error("Choose an open bill.");
    const paymentPayload = {
      vendor_id: Number(bill.vendor_id), bill_id: Number(bill.id), payment_amount: Number(fields.amount),
      payment_date: fields.received_date || today(), payment_mode: fields.payment_mode,
      paid_through_account_id: Number(fields.paid_through_account_id || bankAccount?.id || cashAccount?.id),
      reference_number: optional(fields.reference_number), internal_notes: optional(fields.notes),
      custom_fields: initialDocument?.kind === "payment" ? initialDocument.row.custom_fields ?? {} : {},
    };
    if (initialDocument?.kind === "payment") await api(`${base}/payments-made/${initialDocument.row.id}`, json("PUT", paymentPayload));
    else {
      const payment = await api<Row>(`${base}/payments-made`, json("POST", paymentPayload));
      await api(`${base}/payments-made/${payment.id}/paid`, { method: "POST" });
    }
  }, initialDocument?.kind === "payment" ? "Payment draft updated" : "Payment posted")}>
    <div className="form-grid"><Field label="Bill" required wide><select required value={billId} onChange={(event) => setBillId(event.target.value)}><option value="">Choose a bill with a balance</option>{data.bills.filter((bill) => ["OPEN", "PARTIALLY_PAID"].includes(activeStatus(bill.status)) && Number(bill.balance_due) > 0).map((bill) => <option key={bill.id} value={bill.id}>{value(bill, "bill_number")} · {vendorName(data.vendors, bill.vendor_id)} · {money(bill.balance_due)} due</option>)}</select></Field>{selectedBill && <div className="balance-callout"><span>REMAINING BALANCE</span><strong>{money(selectedBill.balance_due)}</strong></div>}<Field label="Payment amount (INR)" required><NumberInput required min={0.01} max={selectedBill?.balance_due ? Number(selectedBill.balance_due) : undefined} value={fields.amount} onChange={(next) => set("amount", next)} placeholder="0.00" /></Field><Field label="Payment date" required><input required type="date" value={fields.received_date} onChange={(event) => set("received_date", event.target.value)} /></Field><Field label="Payment method" required><select value={fields.payment_mode} onChange={(event) => set("payment_mode", event.target.value)}><option>BANK_TRANSFER</option><option>CASH</option><option>UPI</option><option>CHEQUE</option><option>CARD</option><option>OTHER</option></select></Field><Field label="Paid through account" required><select required value={fields.paid_through_account_id || String(bankAccount?.id ?? cashAccount?.id ?? "")} onChange={(event) => set("paid_through_account_id", event.target.value)}><option value="">Choose account</option>{data.accounts.filter((account) => account.account_type === "ASSET").map((account) => <option key={account.id} value={account.id}>{value(account, "name")} · {value(account, "code")}</option>)}</select></Field><Field label="Reference number"><input value={fields.reference_number} onChange={(event) => set("reference_number", event.target.value)} placeholder="Transaction / cheque reference" /></Field><Field label="Internal notes" wide><textarea value={fields.notes} onChange={(event) => set("notes", event.target.value)} /></Field></div>
    <div className="form-note"><Icon name="credit" size={15} /> {initialDocument?.kind === "payment" ? "Save changes to this draft before posting it." : "The payment will be posted against the selected bill immediately."}</div><FormFooter busy={busy} submit={initialDocument?.kind === "payment" ? "Save changes" : "Record payment"} />
  </form>;

  if (kind === "apply-credit") return <form className="form-body" onSubmit={(event) => submitForm(event, async () => {
    if (!selectedBill || !fields.initial_credit_id || Number(fields.amount) <= 0) throw new Error("Choose an available vendor credit and enter an amount.");
    await api(`${base}/bills/${selectedBill.id}/settlements`, json("POST", {
      credit_allocation: { vendor_credit_id: Number(fields.initial_credit_id), amount: Number(fields.amount) },
    }));
  }, "Vendor credit applied")}>
    <div className="form-grid"><div className="balance-callout"><span>BILL BALANCE DUE</span><strong>{money(selectedBill?.balance_due)}</strong></div><Field label="Vendor credit" required wide><select required value={fields.initial_credit_id} onChange={(event) => set("initial_credit_id", event.target.value)}><option value="">Choose available credit</option>{eligibleCredits.map((credit) => <option key={credit.id} value={credit.id}>{value(credit, "credit_note_number")} · {money(credit.credits_remaining)} available</option>)}</select></Field><Field label="Amount to apply (INR)" required><NumberInput required min={0.01} max={numericValue(eligibleCredits.find((credit) => Number(credit.id) === Number(fields.initial_credit_id)), "credits_remaining")} value={fields.amount} onChange={(next) => set("amount", next)} /></Field></div>
    <div className="form-note"><Icon name="rotate" size={15} /> The API checks both the bill balance and remaining credit before applying.</div><FormFooter busy={busy} submit="Apply credit" />
  </form>;

  if (kind === "advance") return <form className="form-body" onSubmit={(event) => submitForm(event, async () => {
    if (!vendorId) throw new Error("Choose a vendor.");
    await api(`${base}/vendor-credits`, json("POST", {
      credit_type: "ADVANCE", vendor_id: Number(vendorId), amount: Number(fields.amount), payment_date: fields.received_date,
      payment_mode: fields.payment_mode, paid_through_account_id: Number(fields.paid_through_account_id || bankAccount?.id || cashAccount?.id),
      reference_number: optional(fields.reference_number), notes: optional(fields.notes),
    }));
  }, "Advanced payment recorded")}>
    <div className="form-grid"><Field label="Vendor" required><VendorSelect value={vendorId} vendors={data.vendors} onChange={setVendorId} /></Field><Field label="Amount (INR)" required><NumberInput required min={0.01} value={fields.amount} onChange={(next) => set("amount", next)} /></Field><Field label="Payment date" required><input required type="date" value={fields.received_date} onChange={(event) => set("received_date", event.target.value)} /></Field><Field label="Payment method"><select value={fields.payment_mode} onChange={(event) => set("payment_mode", event.target.value)}><option>BANK_TRANSFER</option><option>CASH</option><option>UPI</option><option>CHEQUE</option><option>CARD</option><option>OTHER</option></select></Field><Field label="Paid through account" required><select required value={fields.paid_through_account_id || String(bankAccount?.id ?? cashAccount?.id ?? "")} onChange={(event) => set("paid_through_account_id", event.target.value)}><option value="">Choose account</option>{data.accounts.filter((account) => account.account_type === "ASSET" && account.system_key !== "VENDOR_ADVANCES").map((account) => <option key={account.id} value={account.id}>{value(account, "name")}</option>)}</select></Field><Field label="Reference number"><input value={fields.reference_number} onChange={(event) => set("reference_number", event.target.value)} /></Field><Field label="Notes" wide><textarea value={fields.notes} onChange={(event) => set("notes", event.target.value)} /></Field></div>
    <div className="form-note">This records a payment immediately as a vendor credit, without a bill or purchase order.</div><FormFooter busy={busy} submit="Record advanced payment" />
  </form>;

  if (kind === "refund-advance") return <form className="form-body" onSubmit={(event) => submitForm(event, async () => {
    if (!initialAdvance) throw new Error("Choose an advance.");
    await api(`${base}/vendor-advances/${initialAdvance.id}/refunds`, json("POST", {
      amount: Number(fields.amount), refund_date: fields.received_date,
      received_account_id: Number(fields.paid_through_account_id || bankAccount?.id || cashAccount?.id),
      reference_number: optional(fields.reference_number),
    }));
  }, "Advance refund recorded")}>
    <div className="form-grid"><div className="balance-callout"><span>UNUSED ADVANCE</span><strong>{money(initialAdvance?.remaining)}</strong></div><Field label="Refund amount (INR)" required><NumberInput required min={0.01} max={Number(initialAdvance?.remaining ?? 0)} value={fields.amount} onChange={(next) => set("amount", next)} /></Field><Field label="Refund date" required><input required type="date" value={fields.received_date} onChange={(event) => set("received_date", event.target.value)} /></Field><Field label="Received into account" required><select required value={fields.paid_through_account_id || String(bankAccount?.id ?? cashAccount?.id ?? "")} onChange={(event) => set("paid_through_account_id", event.target.value)}><option value="">Choose account</option>{data.accounts.filter((account) => account.account_type === "ASSET" && account.system_key !== "VENDOR_ADVANCES").map((account) => <option key={account.id} value={account.id}>{value(account, "name")}</option>)}</select></Field><Field label="Reference number"><input value={fields.reference_number} onChange={(event) => set("reference_number", event.target.value)} /></Field></div>
    <FormFooter busy={busy} submit="Record refund" />
  </form>;

  if (kind === "credit") return <form className="form-body form-body-wide" onSubmit={(event) => submitForm(event, async () => {
    ensureLines();
    if (!vendorId || !addressId) throw new Error("Choose a vendor and add a shop delivery address first.");
    const creditPayload = {
      vendor_id: Number(vendorId), delivery_address_id: Number(addressId), order_number: optional(fields.order_number),
      credit_date: fields.credit_date, subject: optional(fields.subject), tax_level: fields.tax_level,
      transaction_tax_id: fields.tax_level === "TRANSACTION" ? optionalNumber(fields.transaction_tax_id) : null,
      transaction_gst_percent: fields.tax_level === "TRANSACTION" ? Number(fields.transaction_gst_percent) : null,
      discount_scope: fields.discount_scope,
      discount_amount: preserveCreditDiscount ? Number(initialDocument?.row.discount_amount) : 0,
      order_discount_percent: fields.discount_scope === "ORDER" && !preserveCreditDiscount ? Number(fields.order_discount || 0) : null,
      adjustment: Number(fields.adjustment || 0), notes: optional(fields.notes),
      custom_fields: initialDocument?.kind === "credit" ? initialDocument.row.custom_fields ?? {} : {},
      lines: cleanLines(), client_total: null,
    };
    if (initialDocument?.kind === "credit") await api(`${base}/vendor-credits/${initialDocument.row.id}`, json("PUT", creditPayload));
    else {
      const credit = await api<Row>(`${base}/vendor-credits`, json("POST", creditPayload));
      await api(`${base}/vendor-credits/${credit.id}/open`, { method: "POST" });
    }
  }, initialDocument?.kind === "credit" ? "Vendor credit draft updated" : "Vendor credit opened")}>
    <div className="form-grid"><Field label="Vendor" required><VendorSelect value={vendorId} vendors={data.vendors} onChange={setVendorId} /></Field><Field label="Deliver to" required><AddressSelect value={addressId} addresses={vendorAddresses} onChange={setAddressId} /></Field><Field label="Credit date" required><input type="date" required value={fields.credit_date} onChange={(event) => set("credit_date", event.target.value)} /></Field><Field label="Order number"><input value={fields.order_number} onChange={(event) => set("order_number", event.target.value)} /></Field><Field label="Subject"><input value={fields.subject} onChange={(event) => set("subject", event.target.value)} maxLength={250} /></Field></div>
    <LineEditor lines={lines} items={data.items} units={data.units} accounts={data.accounts} taxCodes={data.taxCodes} taxLevel={fields.tax_level} purchaseAccount={purchaseAccount} inventoryAccount={inventoryAccount} updateLine={updateLine} removeLine={removeLine} addLine={addLine} editableGst showGstAmounts showDiscount={fields.discount_scope === "ITEM"} lineGstAmounts={lineGstAmounts} allocatedDiscounts={allocatedDiscounts} settings={<div className="form-grid line-settings">
      <Field label="Tax calculation"><select value={fields.tax_level} onChange={(event) => set("tax_level", event.target.value)}><option value="ITEM">Item level</option><option value="TRANSACTION">Transaction level</option></select></Field>
      <Field label="Discount scope"><select value={fields.discount_scope} onChange={(event) => set("discount_scope", event.target.value)}><option value="ORDER">Whole credit</option><option value="ITEM">Per line</option></select></Field>
      {fields.discount_scope === "ORDER" && <Field label="Credit discount (%)"><NumberInput min={0} max={100} value={fields.order_discount} onChange={(next) => { setCreditDiscountEdited(true); set("order_discount", next); }} /></Field>}
      {fields.tax_level === "TRANSACTION" && <Field label="Transaction GST (%)"><NumberInput required min={0} max={100} value={fields.transaction_gst_percent} onChange={(next) => set("transaction_gst_percent", next)} /></Field>}
      <Field label="Adjustment (+/-)"><NumberInput value={fields.adjustment} onChange={(next) => set("adjustment", next)} /></Field>
    </div>} />
    {preserveCreditDiscount && <div className="form-note">The existing fixed discount of {money(orderDiscountAmount)} is preserved until you edit the percentage.</div>}
    <TotalsPreview subtotal={lineTotal} adjustment={Number(fields.adjustment || 0)} discount={orderDiscountAmount} tax={totalGst} includeTax /><Field label="Internal notes"><textarea value={fields.notes} onChange={(event) => set("notes", event.target.value)} /></Field><FormFooter busy={busy} submit={initialDocument?.kind === "credit" ? "Save changes" : "Create and open credit"} />
  </form>;

  return <div />;
}

function LineEditor({ lines, items, units, accounts, taxCodes, taxLevel, purchaseAccount, inventoryAccount, updateLine, removeLine, addLine, showDiscount = true, editableGst = false, showGstAmounts = false, lineGstAmounts = [], allocatedDiscounts = [], canAddLine = true, settings }: {
  lines: DocumentLine[];
  items: Row[]; units: Row[]; accounts: Row[]; taxCodes: Row[]; taxLevel: string; purchaseAccount?: Row; inventoryAccount?: Row; showDiscount?: boolean; editableGst?: boolean;
  showGstAmounts?: boolean; lineGstAmounts?: number[]; allocatedDiscounts?: number[]; canAddLine?: boolean;
  updateLine: (index: number, key: string, val: string) => void; removeLine: (index: number) => void; addLine: () => void; settings?: ReactNode;
}) {
  return <div className="line-editor"><div className="line-heading"><div><strong>Line items</strong><small>Amounts are calculated by the server</small></div><button type="button" className="text-button" disabled={!canAddLine} onClick={addLine}><Icon name="plus" size={14} /> Add line</button></div>
    {settings}
    {lines.map((line, index) => {
      const item = items.find((row) => Number(row.id) === Number(line.item_id));
      const purchaseUnitId = line.purchase_unit_id ?? String(item?.purchase_unit_id ?? item?.unit_id ?? "");
      const purchaseUnit = units.find((unit) => Number(unit.id) === Number(purchaseUnitId));
      const stockUnit = units.find((unit) => Number(unit.id) === Number(item?.unit_id));
      const purchaseUnitName = purchaseUnit ? value(purchaseUnit, "name") : "unit";
      const purchaseUnitAbbreviation = purchaseUnit ? value(purchaseUnit, "abbreviation") : "";
      const stockUnitName = stockUnit ? value(stockUnit, "name") : "stock unit";
      const conversionFactor = line.purchase_conversion_factor ?? item?.purchase_conversion_factor;
      const gross = roundCurrency((Number(line.quantity) || 0) * (Number(line.rate) || 0));
      const amount = roundCurrency((Number(line.quantity) || 0) * (Number(line.rate) || 0) * (1 - (showDiscount ? Number(line.discount_percent) || 0 : 0) / 100));
      const discount = roundCurrency(gross - amount + (allocatedDiscounts[index] ?? 0));
      const gstAmount = showGstAmounts ? lineGstAmounts[index] ?? 0 : 0;
      return <div className="line-entry" key={line.client_id}><div className="line-entry-main">
        <Field label="Item"><select disabled={!canAddLine} value={line.item_id} onChange={(event) => { updateLine(index, "item_id", event.target.value); const selected = items.find((row) => Number(row.id) === Number(event.target.value)); updateLine(index, "rate", String(selected?.cost_price ?? "0")); updateLine(index, "account_id", String(selected?.purchase_account_id ?? purchaseAccount?.id ?? inventoryAccount?.id ?? "")); if (selected) { updateLine(index, "purchase_unit_id", String(selected.purchase_unit_id ?? selected.unit_id ?? "")); updateLine(index, "purchase_conversion_factor", String(selected.purchase_conversion_factor ?? "1")); } if (editableGst) { updateLine(index, "gst_rate_percent", String(selected?.gst_rate_percent ?? "18")); updateLine(index, "tax_code_id", ""); } }}><option value="">Choose item</option>{items.map((row) => { const unit = units.find((candidate) => Number(candidate.id) === Number(row.purchase_unit_id)); return <option key={row.id} value={row.id}>{value(row, "name")}{row.sku ? ` · ${row.sku}` : ""}{unit ? ` · ${value(unit, "abbreviation")}` : ""}</option>; })}</select></Field>
        <Field label="Account"><select value={line.account_id || String(item?.purchase_account_id ?? purchaseAccount?.id ?? inventoryAccount?.id ?? "")} onChange={(event) => updateLine(index, "account_id", event.target.value)}><option value="">Choose account</option>{accounts.map((account) => <option key={account.id} value={account.id}>{value(account, "name")}</option>)}</select></Field>
        <Field label={`Quantity (${purchaseUnitName}${purchaseUnitAbbreviation ? ` · ${purchaseUnitAbbreviation}` : ""})`}><NumberInput min={0.01} value={line.quantity} onChange={(next) => updateLine(index, "quantity", next)} />{conversionFactor != null && <small>1 {purchaseUnitName} = {text(conversionFactor)} {stockUnitName} in stock</small>}</Field>
        <Field label={`Rate (INR / ${purchaseUnitName}${purchaseUnitAbbreviation ? ` · ${purchaseUnitAbbreviation}` : ""})`}><NumberInput min={0} value={line.rate} onChange={(next) => updateLine(index, "rate", next)} /></Field>
        {showDiscount && <Field label="Discount %"><NumberInput min={0} max={100} value={line.discount_percent} onChange={(next) => updateLine(index, "discount_percent", next)} /></Field>}
        {taxLevel === "ITEM" && editableGst && <Field label="GST (%)" required><NumberInput required min={0} max={100} value={line.gst_rate_percent} onChange={(next) => updateLine(index, "gst_rate_percent", next)} /></Field>}
        {taxLevel === "ITEM" && !editableGst && <Field label="GST"><TaxCodeSelect value={line.tax_code_id} onChange={(val) => updateLine(index, "tax_code_id", val)} taxCodes={taxCodes} taxType="GST" defaultLabel={item ? `Item GST (${value(item, "gst_rate_percent", "18")}%)` : "Item GST"} /></Field>}
        <Field label={showGstAmounts ? "Line total (incl. GST)" : "Line total (before GST)"}><output className="line-total">{money(showGstAmounts ? roundCurrency(gross - discount + gstAmount) : amount)}{showGstAmounts && <small>Rate {money(gross)} - Discount {money(discount)} <br/>+ GST {money(gstAmount)}</small>}</output></Field>
      </div><button type="button" className="remove-line" aria-label="Remove line" onClick={() => removeLine(index)}><Icon name="close" size={16} /></button></div>;
    })}
  </div>;
}

function TaxCodeSelect({ value: selectedValue, onChange, taxCodes, taxType, defaultLabel }: {
  value: string; onChange: (value: string) => void; taxCodes: Row[]; taxType: "GST"; defaultLabel?: string;
}) {
  return <select value={selectedValue} onChange={(event) => onChange(event.target.value)}>
    <option value="">{defaultLabel ?? `No ${taxType} code`}</option>
    {taxCodes.filter((taxCode) => taxCode.tax_type === taxType && taxCode.is_active !== false).map((taxCode) => <option key={taxCode.id} value={taxCode.id}>{value(taxCode, "code")} · {value(taxCode, "rate_percent")}%</option>)}
  </select>;
}

function TotalsPreview({ subtotal, adjustment, discount = 0, tax = 0, includeTax = false }: { subtotal: number; adjustment: number; discount?: number; tax?: number; includeTax?: boolean }) {
  const total = Math.max(0, subtotal - discount + adjustment + (includeTax ? tax : 0));
  return <div className="totals-preview"><span>Subtotal <strong>{money(subtotal)}</strong></span>{discount !== 0 && <span>Discount <strong>{money(discount)}</strong></span>}{includeTax && <span>GST <strong>{money(tax)}</strong></span>}{adjustment !== 0 && <span>Adjustment <strong>{money(adjustment)}</strong></span>}<span className="totals-estimate">Estimated {includeTax ? "total" : "before GST"} <strong>{money(total)}</strong></span><small>{includeTax ? "Final total is computed by the API." : "Final GST and total are computed by the API."}</small></div>;
}

function Field({ label, required, wide, children }: { label: string; required?: boolean; wide?: boolean; children: ReactNode }) {
  return <label className={`form-field ${wide ? "field-wide" : ""}`}><span>{label}{required && <i>*</i>}</span>{children}</label>;
}

function NumberInput({ value, onChange, min, max, required, placeholder, ariaLabel }: {
  value: string;
  onChange: (value: string) => void;
  min?: number;
  max?: number;
  required?: boolean;
  placeholder?: string;
  ariaLabel?: string;
}) {
  const normalizedValue = limitDecimalPlaces(value);
  useEffect(() => {
    if (normalizedValue !== value) onChange(normalizedValue);
  }, [normalizedValue, onChange, value]);
  const adjust = (amount: number) => {
    let next = (Number(value) || 0) + amount;
    if (min !== undefined) next = Math.max(min, next);
    if (max !== undefined) next = Math.min(max, next);
    onChange(limitDecimalPlaces(next.toFixed(2)).replace(/(\.\d*?)0+$/, "$1").replace(/\.$/, ""));
  };
  return <div className="number-input">
    <input
      aria-label={ariaLabel}
      required={required}
      type="number"
      min={min}
      max={max}
      step="any"
      value={normalizedValue}
      placeholder={placeholder}
      onKeyDown={(event) => stepNumberInput(event, normalizedValue, onChange)}
      onChange={(event) => onChange(limitDecimalPlaces(event.target.value))}
    />
    <span className="number-input-actions">
      <button type="button" aria-label="Increase by 1" onClick={() => adjust(1)}>+</button>
      <button type="button" aria-label="Decrease by 1" onClick={() => adjust(-1)}>−</button>
    </span>
  </div>;
}

function FormFooter({ busy, submit, note = "Required fields are marked with *", disabled = false }: { busy: boolean; submit: string; note?: string; disabled?: boolean }) {
  return <div className="form-footer"><span>{note}</span><button className="button button-primary" type="submit" disabled={busy || disabled}>{busy && <span className="button-loader" />}{busy ? "Saving…" : submit}<Icon name="arrow" size={15} /></button></div>;
}

function VendorSelect({ value: selected, vendors, onChange }: { value: string; vendors: Row[]; onChange: (value: string) => void }) {
  return <select required value={selected} onChange={(event) => onChange(event.target.value)}><option value="">Choose vendor</option>{vendors.map((vendor) => <option key={vendor.id} value={vendor.id}>{value(vendor, "name")}</option>)}</select>;
}

function AddressSelect({ value: selected, addresses, onChange }: { value: string; addresses: Row[]; onChange: (value: string) => void }) {
  return <select required value={selected} onChange={(event) => onChange(event.target.value)}><option value="">Choose address</option>{addresses.map((address) => <option key={address.id} value={address.id}>{value(address, "label")}{address.is_default ? " · Default" : ""}</option>)}</select>;
}

function InlineMasterPicker({ label, value: selected, onChange, options, placeholder, onCreate, required = false }: {
  label: string; value: string; onChange: (value: string) => void; options: { id: unknown; label: string }[];
  placeholder: string; onCreate: () => void; required?: boolean;
}) {
  return <div className="inline-master-picker">
    <Field label={label} required={required}>
      <select value={selected} onChange={(event) => onChange(event.target.value)}>
        <option value="">{placeholder}</option>
        {options.map((option) => <option key={String(option.id)} value={String(option.id)}>{option.label}</option>)}
      </select>
    </Field>
    <button className="button button-quiet button-small" type="button" onClick={onCreate}><Icon name="plus" size={14} /> New</button>
  </div>;
}

function PaymentTermsSelect({ value: selected, onChange }: { value: string; onChange: (value: string) => void }) {
  const labels: Record<string, string> = { DUE_ON_RECEIPT: "Due on receipt", NET_7: "Net 7", NET_15: "Net 15", NET_30: "Net 30", NET_45: "Net 45", NET_60: "Net 60", CUSTOM: "Custom" };
  return <select value={selected} onChange={(event) => onChange(event.target.value)}>{Object.entries(labels).map(([key, label]) => <option key={key} value={key}>{label}</option>)}</select>;
}

function optional(value: string) {
  return value.trim() ? value.trim() : null;
}

function optionalNumber(value: string) {
  return value ? Number(value) : null;
}

function optionalDecimal(value: string) {
  return value ? Number(value) : null;
}

function numericValue(row: Row | undefined, key: string): number | undefined {
  if (!row || row[key] === null || row[key] === undefined || row[key] === "") return undefined;
  const parsed = Number(row[key]);
  return Number.isFinite(parsed) ? parsed : undefined;
}

function masterLabel(master: string) {
  const labels: Record<string, string> = {
    category: "Category", brand: "Brand", manufacturer: "Manufacturer",
    unit: "Unit", account: "Account", tax: "Tax code", "shipment-preference": "Shipment preference",
  };
  return labels[master] ?? "Record";
}

function formRecordLabel(kind: FormKind) {
  if (kind.startsWith("master-")) return masterLabel(kind.slice("master-".length)).toLowerCase();
  const labels: Partial<Record<FormKind, string>> = {
    vendor: "vendor", address: "delivery address", item: "item", order: "purchase order",
    receive: "purchase receipt", bill: "vendor bill", payment: "payment", credit: "vendor credit", advance: "vendor advance",
  };
  return labels[kind] ?? "record";
}

function modalTitle(kind: Exclude<ModalKind, null>) {
  const titles: Record<Exclude<ModalKind, null>, string> = {
    shop: "Create your shop", item: "Add a goods item", vendor: "Add a vendor",
    order: "New purchase order", receive: "Record delivery", bill: "Create a vendor bill",
    payment: "Record a payment", "apply-credit": "Apply vendor credit",
    advance: "Record advanced payment", "refund-advance": "Record advanced payment refund",
    credit: "Create vendor credit", address: "Add delivery address",
    "master-category": "Add category", "master-brand": "Add brand",
    "master-manufacturer": "Add manufacturer", "master-unit": "Add unit",
    "master-account": "Add account", "master-tax": "Add tax code", "master-shipment-preference": "Add shipment preference",
  };
  return titles[kind];
}

function modalSubtitle(kind: Exclude<ModalKind, null>) {
  const subtitles: Record<Exclude<ModalKind, null>, string> = {
    shop: "Set up a shop to begin your inventory workflow.", item: "Add the goods you purchase and track in stock.",
    vendor: "Keep supplier details ready for your next order.", order: "Start a draft. You can send it when it's ready.",
    receive: "Log the quantities that arrived in this delivery.", bill: "Create an invoice with or without a purchase order.",
    payment: "Apply a payment to a vendor bill.", "apply-credit": "Reduce a bill balance using an available credit.",
    advance: "Record a vendor payment before receiving a bill.", "refund-advance": "Record money returned by the vendor.",
    credit: "Create and open a credit for this vendor.", address: "Save a reusable shop delivery location.",
    "master-category": "Organize goods with shop-specific categories.", "master-brand": "Add a brand to your shop's item directory.",
    "master-manufacturer": "Add a manufacturer to your item directory.", "master-unit": "Create a reusable item unit.",
    "master-account": "Add a chart-of-accounts entry for this shop.", "master-tax": "Configure a GST rate for this shop.", "master-shipment-preference": "Create a reusable shipping method for purchase orders.",
  };
  return subtitles[kind];
}

export default App;
