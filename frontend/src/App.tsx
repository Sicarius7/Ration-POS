import { useCallback, useEffect, useMemo, useState, type FormEvent, type ReactNode } from "react";
import { api, dateLabel, json, money, shopPath, text, type Row } from "./api";

type Screen = "overview" | "items" | "orders" | "receives" | "bills" | "payments" | "credits" | "directory";
type ModalKind = "shop" | "item" | "vendor" | "order" | "receive" | "bill" | "payment" | "apply-credit" | "credit" | "address" | "master-category" | "master-brand" | "master-manufacturer" | "master-unit" | "master-account" | "master-tax" | null;
type DataSet = {
  shops: Row[];
  items: Row[];
  vendors: Row[];
  accounts: Row[];
  addresses: Row[];
  categories: Row[];
  brands: Row[];
  manufacturers: Row[];
  units: Row[];
  taxCodes: Row[];
  orders: Row[];
  receives: Row[];
  bills: Row[];
  payments: Row[];
  credits: Row[];
};

const emptyData: DataSet = {
  shops: [], items: [], vendors: [], accounts: [], addresses: [], categories: [],
  brands: [], manufacturers: [], units: [], taxCodes: [], orders: [], receives: [], bills: [],
  payments: [], credits: [],
};

const navigation: { id: Screen; label: string; icon: string; group: string }[] = [
  { id: "overview", label: "Overview", icon: "grid", group: "Workspace" },
  { id: "items", label: "Items", icon: "box", group: "Workspace" },
  { id: "orders", label: "Purchase orders", icon: "cart", group: "Purchasing" },
  { id: "receives", label: "Receiving", icon: "receive", group: "Purchasing" },
  { id: "bills", label: "Bills", icon: "receipt", group: "Payables" },
  { id: "payments", label: "Payments", icon: "credit", group: "Payables" },
  { id: "credits", label: "Vendor credits", icon: "rotate", group: "Payables" },
  { id: "directory", label: "Directory", icon: "users", group: "Manage" },
];

const today = () => new Date().toISOString().slice(0, 10);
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
  const [selectedBill, setSelectedBill] = useState<Row | null>(null);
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
      const [items, vendors, accounts, addresses, categories, brands, manufacturers, units, taxCodes,
        orders, receives, bills, payments, credits] = await Promise.all([
        api<Row[]>(`${base}/items?limit=200`),
        api<Row[]>(`${base}/masters/vendors?limit=200`),
        api<Row[]>(`${base}/masters/accounts?limit=200`),
        api<Row[]>(`${base}/addresses`),
        api<Row[]>(`${base}/masters/categories?limit=200`),
        api<Row[]>(`${base}/masters/brands?limit=200`),
        api<Row[]>(`${base}/masters/manufacturers?limit=200`),
        api<Row[]>(`${base}/masters/units?limit=200`),
        api<Row[]>(`${base}/masters/tax-codes?limit=200`),
        api<Row[]>(`${base}/purchase-orders?limit=200`),
        api<Row[]>(`${base}/purchase-receives?limit=200`),
        api<Row[]>(`${base}/bills?limit=200`),
        api<Row[]>(`${base}/payments-made?limit=200`),
        api<Row[]>(`${base}/vendor-credits?limit=200`),
      ]);
      setData({ shops, items, vendors, accounts, addresses, categories, brands, manufacturers, units, taxCodes, orders, receives, bills, payments, credits });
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
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "The operation could not be completed");
    } finally {
      setBusy(false);
    }
  };

  const openModal = (kind: ModalKind) => {
    setError("");
    if (kind && kind !== "shop" && kind !== "apply-credit") {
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
    setModal(null);
    setSelectedBill(null);
  };
  const selectedNav = navigation.find((item) => item.id === screen);
  const actions: Record<Screen, { label: string; kind: typeof modal } | null> = {
    overview: { label: "New purchase order", kind: "order" },
    items: { label: "Add item", kind: "item" },
    orders: { label: "Create order", kind: "order" },
    receives: { label: "Receive goods", kind: "receive" },
    bills: { label: "Create bill", kind: "bill" },
    payments: { label: "Record payment", kind: "payment" },
    credits: { label: "New vendor credit", kind: "credit" },
    directory: { label: "Add vendor", kind: "vendor" },
  };

  const counts = useMemo(() => ({
    payable: data.bills.filter((bill) => !["PAID", "VOID", "DRAFT"].includes(activeStatus(bill.status)))
      .reduce((sum, bill) => sum + Number(bill.balance_due ?? 0), 0),
    openOrders: data.orders.filter((order) => ["SENT", "PARTIALLY_RECEIVED"].includes(activeStatus(order.status))).length,
    outstandingBills: data.bills.filter((bill) => !["PAID", "VOID", "DRAFT"].includes(activeStatus(bill.status))).length,
    availableCredits: data.credits.filter((credit) => !["VOID", "APPLIED"].includes(activeStatus(credit.status)))
      .reduce((sum, credit) => sum + Number(credit.credits_remaining ?? 0), 0),
  }), [data.bills, data.orders, data.credits]);

  const pageTitle = pageForm ? modalTitle(pageForm) : selectedNav?.label ?? "Overview";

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
          {(["Workspace", "Purchasing", "Payables", "Manage"] as const).map((group) => (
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
            <div className="breadcrumbs"><span>Workspace</span><Icon name="chevron" size={14} /><strong>{pageTitle}</strong></div>
          </div>
          <div className="topbar-tools">
            {!pageForm && <label className="global-search"><Icon name="search" size={17} /><input placeholder="Search this page..." value={search} onChange={(event) => setSearch(event.target.value)} /><kbd>⌘ K</kbd></label>}
            <button className="icon-btn notification-btn" aria-label="Notifications"><Icon name="bell" /><i /></button>
            <span className="topbar-divider" />
            <div className="topbar-date"><span className="today-dot" />{new Intl.DateTimeFormat("en-IN", { weekday: "short", day: "2-digit", month: "short" }).format(new Date())}</div>
          </div>
        </header>

        <div className="page-content">
          {error && <div className="alert alert-error"><span>{error}</span><button onClick={() => setError("")}><Icon name="close" size={16} /></button></div>}
          {loading && !data.shops.length ? <div className="loading-state"><div className="loader" /><span>Preparing your workspace…</span></div>
            : !shopId ? <ShopWelcome onCreate={() => openModal("shop")} />
              : pageForm ? <WorkspaceFormPage kind={pageForm} onBack={() => setPageForm(null)}>
                <WorkspaceForm kind={pageForm} data={data} shopId={shopId} busy={busy} initialBill={selectedBill} onRefresh={() => refresh(shopId)} onSubmit={(label, action) => void run(label, action)} />
              </WorkspaceFormPage>
              : <>
                <div className="page-heading">
                  <div><div className="eyebrow">{screen === "overview" ? "YOUR BUSINESS AT A GLANCE" : `${currentShop ? value(currentShop, "shop_name") : "SHOP"} · WORKSPACE`}</div><h1>{screen === "overview" ? "Good business starts here." : pageTitle}</h1>
                    <p>{screen === "overview" ? "A clear view of what's moving, what's due, and what's next." : subtitleFor(screen)}</p></div>
                  <div className="heading-actions">
                    {screen === "overview" && <button className="button button-quiet" onClick={() => void refresh(shopId)}><Icon name="rotate" size={16} /> Refresh</button>}
                    {actions[screen] && <button className="button button-primary" onClick={() => openModal(actions[screen]!.kind)}><Icon name="plus" size={17} />{actions[screen]!.label}</button>}
                  </div>
                </div>
                {screen === "overview" && <Dashboard data={data} counts={counts} navigate={navigate} openModal={openModal} />}
                {screen === "items" && <ItemsPage data={data} search={search} onDelete={(id) => void run("Item archived", () => api(`${shopPath(shopId)}/items/${id}`, { method: "DELETE" }))} />}
                {screen === "orders" && <OrdersPage data={data} search={search} onSend={(id) => void run("Purchase order sent", () => api(`${shopPath(shopId)}/purchase-orders/${id}/send`, { method: "POST" }))} onCancel={(id) => void run("Purchase order cancelled", () => api(`${shopPath(shopId)}/purchase-orders/${id}/cancel`, { method: "POST" }))} />}
                {screen === "receives" && <ReceivesPage data={data} search={search} onPost={(id) => void run("Stock updated from receipt", () => api(`${shopPath(shopId)}/purchase-receives/${id}/receive`, { method: "POST" }))} onCancel={(id) => void run("Receipt cancelled", () => api(`${shopPath(shopId)}/purchase-receives/${id}/cancel`, { method: "POST" }))} />}
                {screen === "bills" && <BillsPage data={data} search={search} onOpen={(id) => void run("Bill opened", () => api(`${shopPath(shopId)}/bills/${id}/open`, json("POST")))} onVoid={(id) => void run("Bill voided", () => api(`${shopPath(shopId)}/bills/${id}/void`, { method: "POST" }))} onPay={(bill) => { setSelectedBill(bill); openModal("payment"); }} onApplyCredit={(bill) => { setSelectedBill(bill); openModal("apply-credit"); }} />}
                {screen === "payments" && <PaymentsPage data={data} search={search} onVoid={(id) => void run("Payment voided", () => api(`${shopPath(shopId)}/payments-made/${id}/void`, { method: "POST" }))} onPost={(id) => void run("Payment posted", () => api(`${shopPath(shopId)}/payments-made/${id}/paid`, { method: "POST" }))} />}
                {screen === "credits" && <CreditsPage data={data} search={search} onOpen={(id) => void run("Vendor credit opened", () => api(`${shopPath(shopId)}/vendor-credits/${id}/open`, { method: "POST" }))} onVoid={(id) => void run("Vendor credit voided", () => api(`${shopPath(shopId)}/vendor-credits/${id}/void`, { method: "POST" }))} />}
                {screen === "directory" && <DirectoryPage data={data} search={search} onAddress={(kind) => openModal(kind ?? "address")} />}
              </>}
        </div>
      </main>

      {notice && <div className="toast"><span className="toast-check"><Icon name="check" size={15} /></span>{notice}</div>}
      {modal && (shopId || modal === "shop") && <Modal title={modalTitle(modal)} subtitle={modalSubtitle(modal)} onClose={() => setModal(null)}>
        {modal === "shop" ? <ShopForm busy={busy} onSubmit={(payload) => void run("Shop created", async () => {
          const created = await api<Row>("/shops", json("POST", payload));
          const shops = await loadShops();
          const newShopId = Number(created.id) || shops;
          if (newShopId) { setShopId(newShopId); localStorage.setItem("ration-shop-id", String(newShopId)); }
          await refresh(newShopId);
        })} />
          : shopId !== null ? <WorkspaceForm kind={modal} data={data} shopId={shopId} busy={busy} initialBill={selectedBill} onRefresh={() => refresh(shopId)} onSubmit={(label, action) => void run(label, action)} /> : null}
      </Modal>}
    </div>
  );
}

function subtitleFor(screen: Screen) {
  const descriptions: Record<Screen, string> = {
    overview: "", items: "Your goods catalog, organized and ready for every purchase.", orders: "Create orders, track delivery, and keep your vendor commitments clear.",
    receives: "Record partial deliveries and keep on-hand stock in sync.", bills: "Track vendor invoices, balances, and what needs attention.", payments: "Every outgoing payment, tied back to its bill.", credits: "Vendor credits available to apply against open bills.", directory: "The people and places behind your purchasing workflow.",
  };
  return descriptions[screen];
}

function ShopWelcome({ onCreate }: { onCreate: () => void }) {
  return <section className="welcome-card"><div className="welcome-visual"><div className="welcome-circle circle-one" /><div className="welcome-circle circle-two" /><div className="welcome-box"><Icon name="box" size={36} /></div><span className="welcome-spark spark-one">✦</span><span className="welcome-spark spark-two">✳</span></div>
    <div className="welcome-copy"><span className="eyebrow">YOUR NEW WORKSPACE</span><h2>Let’s get your shop set up.</h2><p>Create a shop to start managing your goods, purchase orders, stock receipts, and vendor bills in one place.</p><button className="button button-primary" onClick={onCreate}><Icon name="plus" size={17} /> Set up your shop</button></div></section>;
}

function WorkspaceFormPage({ kind, onBack, children }: { kind: FormKind; onBack: () => void; children: ReactNode }) {
  return <section className="workspace-form-page">
    <div className="workspace-form-heading">
      <button className="button button-quiet button-small" type="button" onClick={onBack}><Icon name="arrow" size={15} /> Back</button>
      <div><span className="eyebrow">WORKSPACE · NEW RECORD</span><h1>{modalTitle(kind)}</h1><p>{modalSubtitle(kind)}</p></div>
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
    ...data.receives.map((row) => ({ ...row, _kind: "Stock receipt", _date: row.received_date, _label: row.receive_number, _amount: null })),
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
    { label: "Receive stock", detail: "Log a delivery", icon: "receive", kind: "receive" },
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

function Metric({ icon, label, amount, detail, tone, onClick }: { icon: string; label: string; amount: string; detail: string; tone: string; onClick: () => void }) {
  return <button className="metric-card" onClick={onClick}><div className="metric-top"><span className={`metric-icon ${tone}`}><Icon name={icon} size={18} /></span><Icon name="arrow" size={15} /></div><span className="metric-label">{label}</span><strong className="metric-value">{amount}</strong><span className="metric-detail">{detail}</span></button>;
}

function EmptyInline({ title, detail }: { title: string; detail: string }) {
  return <div className="empty-inline"><span className="empty-mark"><Icon name="spark" size={17} /></span><strong>{title}</strong><p>{detail}</p></div>;
}

function ItemsPage({ data, search, onDelete }: { data: DataSet; search: string; onDelete: (id: number) => void }) {
  const rows = data.items.filter((item) => `${item.name} ${item.sku ?? ""} ${item.type}`.toLowerCase().includes(search.toLowerCase()));
  return <><div className="summary-strip"><span><strong>{data.items.length}</strong> catalog items</span><span><strong>{data.categories.length}</strong> categories</span><span><strong>{data.brands.length}</strong> brands</span><span className="strip-note">GOODS only · Inventory tracking is automatic</span></div>
    <section className="panel table-panel"><PanelTitle title="Goods catalog" detail="Items available to purchase and receive into stock" count={rows.length} /><Table columns={["Item", "SKU", "Category", "Unit", "Purchase cost", "Status", ""]} empty={rows.length === 0 ? "No items yet. Add a goods item to begin your catalog." : undefined}>
      {rows.map((item) => <tr key={item.id}><td><div className="product-cell"><span className="product-thumb"><Icon name="box" size={19} /></span><div><strong>{value(item, "name")}</strong><small>{value(item, "item_type", "SINGLE_ITEM").replaceAll("_", " ")}</small></div></div></td><td className="mono">{value(item, "sku")}</td><td>{text(data.categories.find((row) => Number(row.id) === Number(item.category_id))?.name)}</td><td>{text(data.units.find((row) => Number(row.id) === Number(item.unit_id))?.abbreviation)}</td><td className="amount-cell">{item.purchase_info_enabled ? money(item.cost_price) : "—"}</td><td><span className="status status-success"><i /> Active</span></td><td><button className="row-action" title="Archive item" onClick={() => onDelete(Number(item.id))}><Icon name="dots" /></button></td></tr>)}
    </Table></section></>;
}

function OrdersPage({ data, search, onSend, onCancel }: { data: DataSet; search: string; onSend: (id: number) => void; onCancel: (id: number) => void }) {
  const rows = data.orders.filter((row) => `${row.po_number} ${vendorName(data.vendors, row.vendor_id)} ${row.status}`.toLowerCase().includes(search.toLowerCase()));
  return <><div className="summary-strip"><span><strong>{data.orders.length}</strong> purchase orders</span><span><strong>{data.orders.filter((row) => row.status === "DRAFT").length}</strong> drafts</span><span><strong>{data.orders.filter((row) => row.status === "PARTIALLY_RECEIVED").length}</strong> partially received</span><span className="strip-note">Order → receive → stock</span></div>
    <section className="panel table-panel"><PanelTitle title="Purchase orders" detail="Track vendor orders from draft through delivery" count={rows.length} /><Table columns={["Order", "Vendor", "Order date", "Delivery", "Total", "Status", "Actions"]} empty={rows.length === 0 ? "No purchase orders match this view." : undefined}>
      {rows.map((row) => <tr key={row.id}><td><strong className="table-primary">{value(row, "po_number")}</strong><small className="table-secondary">{value(row, "reference_number")}</small></td><td>{vendorName(data.vendors, row.vendor_id)}</td><td>{dateLabel(row.order_date)}</td><td>{dateLabel(row.delivery_date)}</td><td className="amount-cell">{money(row.total)}</td><td><Status status={row.status} /></td><td><RowActions>{row.status === "DRAFT" && <button onClick={() => onSend(Number(row.id))}>Send order</button>}{["SENT", "PARTIALLY_RECEIVED"].includes(activeStatus(row.status)) && <button className="danger-action" onClick={() => onCancel(Number(row.id))}>Cancel</button>}</RowActions></td></tr>)}
    </Table></section></>;
}

function ReceivesPage({ data, search, onPost, onCancel }: { data: DataSet; search: string; onPost: (id: number) => void; onCancel: (id: number) => void }) {
  const rows = data.receives.filter((row) => `${row.receive_number} ${row.status} ${row.tracking_number ?? ""}`.toLowerCase().includes(search.toLowerCase()));
  return <><div className="info-banner"><span className="info-banner-icon"><Icon name="receive" /></span><span><strong>Stock changes when a receipt is posted.</strong><small>Draft receipts are safe to review. Posting updates per-shop stock and the purchase order quantities together.</small></span></div>
    <section className="panel table-panel"><PanelTitle title="Purchase receipts" detail="Partial deliveries are supported—remaining quantities stay open" count={rows.length} /><Table columns={["Receipt", "Purchase order", "Received date", "Tracking", "Status", "Actions"]} empty={rows.length === 0 ? "No receipts yet. Start from a sent purchase order." : undefined}>
      {rows.map((row) => <tr key={row.id}><td><strong className="table-primary">{value(row, "receive_number")}</strong></td><td className="mono">PO #{text(row.purchase_order_id)}</td><td>{dateLabel(row.received_date)}</td><td>{value(row, "tracking_number")}</td><td><Status status={row.status} /></td><td><RowActions>{row.status === "DRAFT" && <button onClick={() => onPost(Number(row.id))}>Post receipt</button>}{row.status === "DRAFT" && <button className="danger-action" onClick={() => onCancel(Number(row.id))}>Cancel</button>}{row.status === "RECEIVED" && <button className="danger-action" onClick={() => onCancel(Number(row.id))}>Reverse receipt</button>}</RowActions></td></tr>)}
    </Table></section></>;
}

function BillsPage({ data, search, onOpen, onVoid, onPay, onApplyCredit }: { data: DataSet; search: string; onOpen: (id: number) => void; onVoid: (id: number) => void; onPay: (bill: Row) => void; onApplyCredit: (bill: Row) => void }) {
  const rows = data.bills.filter((row) => `${row.bill_number} ${vendorName(data.vendors, row.vendor_id)} ${row.status}`.toLowerCase().includes(search.toLowerCase()));
  return <><div className="summary-strip"><span><strong>{data.bills.length}</strong> bills</span><span><strong>{data.bills.filter((row) => row.status === "DRAFT").length}</strong> drafts</span><span><strong>{rows.filter((row) => Number(row.balance_due) > 0 && !["DRAFT", "VOID"].includes(activeStatus(row.status))).length}</strong> with balance due</span><span className="strip-note">Open a bill to post payable entries</span></div>
    <section className="panel table-panel"><PanelTitle title="Vendor bills" detail="Open bills, review balances, and settle with payment or credits" count={rows.length} /><Table columns={["Bill", "Vendor", "Bill date", "Due date", "Total", "Balance due", "Status", "Actions"]} empty={rows.length === 0 ? "No bills recorded yet." : undefined}>
      {rows.map((row) => <tr key={row.id}><td><strong className="table-primary">{value(row, "bill_number")}</strong><small className="table-secondary">PO #{text(row.purchase_order_id)}</small></td><td>{vendorName(data.vendors, row.vendor_id)}</td><td>{dateLabel(row.bill_date)}</td><td>{dateLabel(row.due_date)}</td><td className="amount-cell">{money(row.total)}</td><td className="amount-cell balance-cell">{money(row.balance_due)}</td><td><Status status={row.status} /></td><td><RowActions>{row.status === "DRAFT" && <button onClick={() => onOpen(Number(row.id))}>Open bill</button>}{["OPEN", "PARTIALLY_PAID"].includes(activeStatus(row.status)) && <button onClick={() => onPay(row)}>Record payment</button>}{["OPEN", "PARTIALLY_PAID"].includes(activeStatus(row.status)) && data.credits.some((credit) => Number(credit.vendor_id) === Number(row.vendor_id) && activeStatus(credit.status) === "OPEN" && Number(credit.credits_remaining) > 0) && <button onClick={() => onApplyCredit(row)}>Apply credit</button>}{!["VOID", "DRAFT"].includes(activeStatus(row.status)) && !hasPaidPayment(row) && <button className="danger-action" onClick={() => onVoid(Number(row.id))}>Void bill</button>}</RowActions></td></tr>)}
    </Table></section></>;
}

function PaymentsPage({ data, search, onVoid, onPost }: { data: DataSet; search: string; onVoid: (id: number) => void; onPost: (id: number) => void }) {
  const rows = data.payments.filter((row) => `${row.payment_number} ${row.reference_number ?? ""} ${row.status}`.toLowerCase().includes(search.toLowerCase()));
  return <><div className="summary-strip"><span><strong>{data.payments.length}</strong> payment records</span><span><strong>{data.payments.filter((row) => row.status === "DRAFT").length}</strong> drafts to post</span><span className="strip-note">Payments always settle a specific bill</span></div>
    <section className="panel table-panel"><PanelTitle title="Payments made" detail="Outgoing payments and their bill references" count={rows.length} /><Table columns={["Payment", "Bill", "Vendor", "Date", "Method", "Amount", "Status", "Actions"]} empty={rows.length === 0 ? "No payments recorded yet." : undefined}>
      {rows.map((row) => <tr key={row.id}><td><strong className="table-primary">{value(row, "payment_number")}</strong><small className="table-secondary">{value(row, "reference_number")}</small></td><td className="mono">#{text(row.bill_id)}</td><td>{vendorName(data.vendors, row.vendor_id)}</td><td>{dateLabel(row.payment_date)}</td><td>{value(row, "payment_mode")}</td><td className="amount-cell">{money(row.payment_amount)}</td><td><Status status={row.status} /></td><td><RowActions>{row.status === "DRAFT" && <button onClick={() => onPost(Number(row.id))}>Mark paid</button>}{row.status === "PAID" && <button className="danger-action" onClick={() => onVoid(Number(row.id))}>Void payment</button>}</RowActions></td></tr>)}
    </Table></section></>;
}

function hasPaidPayment(bill: Row) {
  return Array.isArray(bill.payments) && bill.payments.some((payment) => activeStatus((payment as Row).status) === "PAID");
}

function CreditsPage({ data, search, onOpen, onVoid }: { data: DataSet; search: string; onOpen: (id: number) => void; onVoid: (id: number) => void }) {
  const rows = data.credits.filter((row) => `${row.credit_note_number} ${vendorName(data.vendors, row.vendor_id)} ${row.status}`.toLowerCase().includes(search.toLowerCase()));
  return <><div className="summary-strip"><span><strong>{data.credits.length}</strong> vendor credits</span><span><strong>{money(data.credits.reduce((sum, row) => sum + Number(row.credits_remaining ?? 0), 0))}</strong> available balance</span><span className="strip-note">Apply credits during bill settlement</span></div>
    <section className="panel table-panel"><PanelTitle title="Vendor credits" detail="Credit notes and the balances available to settle bills" count={rows.length} /><Table columns={["Credit note", "Vendor", "Credit date", "Total", "Available", "Status", "Actions"]} empty={rows.length === 0 ? "No vendor credits yet." : undefined}>
      {rows.map((row) => <tr key={row.id}><td><strong className="table-primary">{value(row, "credit_note_number")}</strong><small className="table-secondary">{value(row, "subject")}</small></td><td>{vendorName(data.vendors, row.vendor_id)}</td><td>{dateLabel(row.credit_date)}</td><td className="amount-cell">{money(row.total)}</td><td className="amount-cell balance-cell">{money(row.credits_remaining)}</td><td><Status status={row.status} /></td><td><RowActions>{row.status === "DRAFT" && <button onClick={() => onOpen(Number(row.id))}>Open credit</button>}{row.status === "OPEN" && <button className="danger-action" onClick={() => onVoid(Number(row.id))}>Void credit</button>}</RowActions></td></tr>)}
    </Table></section></>;
}

function DirectoryPage({ data, search, onAddress }: { data: DataSet; search: string; onAddress: (kind?: ModalKind) => void }) {
  const vendors = data.vendors.filter((row) => `${row.name} ${row.email ?? ""} ${row.phone ?? ""}`.toLowerCase().includes(search.toLowerCase()));
  return <><div className="directory-grid">
    <section className="panel directory-card"><PanelTitle title="Vendors" detail="Suppliers connected to this shop" count={vendors.length} /><div className="directory-list">{vendors.length === 0 ? <EmptyInline title="No vendors yet" detail="Add vendors to start creating purchase orders." /> : vendors.map((vendor) => <div key={vendor.id} className="directory-row"><span className="vendor-avatar">{value(vendor, "name", "V").slice(0, 1).toUpperCase()}</span><div className="directory-main"><strong>{value(vendor, "name")}</strong><small>{value(vendor, "email", value(vendor, "phone", "No contact details"))}</small></div><span className="terms-chip">{value(vendor, "payment_terms", "DUE_ON_RECEIPT").replaceAll("_", " ")}</span></div>)}</div></section>
    <section className="panel directory-card"><div className="panel-heading"><div><h3>Delivery addresses</h3><p>Shop addresses used on purchase documents</p></div><button className="button button-quiet button-small" onClick={() => onAddress()}><Icon name="plus" size={15} /> Add address</button></div>
      <div className="directory-list">{data.addresses.filter((address) => address.owner_type === "SHOP").length === 0 ? <EmptyInline title="Add your shop address" detail="Purchase orders and bills need a delivery address." /> : data.addresses.filter((address) => address.owner_type === "SHOP").map((address) => <div key={address.id} className="address-row"><span className="address-pin"><Icon name="receive" size={16} /></span><div className="directory-main"><strong>{value(address, "label")}{Boolean(address.is_default) && <span className="default-chip">DEFAULT</span>}</strong><small>{value(address, "line1")}, {value(address, "city")}, {value(address, "state")} {value(address, "postal_code")}</small></div></div>)}</div></section>
  </div>
  <section className="panel master-overview"><div className="panel-heading"><div><h3>Catalog organization</h3><p>Supporting records used across your shop</p></div><span className="small-label">MASTER DATA</span></div><div className="master-counts">{([["Categories", data.categories.length], ["Brands", data.brands.length], ["Manufacturers", data.manufacturers.length], ["Units", data.units.length], ["Accounts", data.accounts.length]] as [string, number][]).map(([label, count]) => <div key={label}><strong>{count}</strong><span>{label}</span></div>)}</div><p className="master-note">These records are shop-specific and are used to keep item, tax, and accounting data consistent.</p><div className="master-actions"><button onClick={() => onAddress("master-category")}>Add category</button><button onClick={() => onAddress("master-brand")}>Add brand</button><button onClick={() => onAddress("master-manufacturer")}>Add manufacturer</button><button onClick={() => onAddress("master-unit")}>Add unit</button><button onClick={() => onAddress("master-account")}>Add account</button><button onClick={() => onAddress("master-tax")}>Add tax code</button></div></section>
  </>;
}

function PanelTitle({ title, detail, count }: { title: string; detail: string; count: number }) {
  return <div className="table-title"><div><h3>{title}</h3><p>{detail}</p></div><span className="result-count">{count} {count === 1 ? "record" : "records"}</span></div>;
}

function Table({ columns, children, empty }: { columns: string[]; children: ReactNode; empty?: string }) {
  return <div className="table-scroll"><table><thead><tr>{columns.map((column, index) => <th key={`${column}-${index}`}>{column}</th>)}</tr></thead><tbody>{empty ? <tr><td colSpan={columns.length}><div className="table-empty"><span className="empty-mark"><Icon name="spark" size={18} /></span><strong>{empty}</strong></div></td></tr> : children}</tbody></table></div>;
}

function RowActions({ children }: { children: ReactNode }) {
  return <div className="row-actions">{children}</div>;
}

function Modal({ title, subtitle, onClose, children }: { title: string; subtitle: string; onClose: () => void; children: ReactNode }) {
  return <div className="modal-backdrop" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose(); }}><section className="modal-card" role="dialog" aria-modal="true" aria-labelledby="modal-title"><header className="modal-header"><div><span className="eyebrow">WORKSPACE</span><h2 id="modal-title">{title}</h2><p>{subtitle}</p></div><button className="icon-btn modal-close" onClick={onClose} aria-label="Close"><Icon name="close" /></button></header>{children}</section></div>;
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

function WorkspaceForm({ kind, data, shopId, busy, initialBill, onRefresh, onSubmit }: { kind: FormKind; data: DataSet; shopId: number; busy: boolean; initialBill: Row | null; onRefresh: () => Promise<void>; onSubmit: (label: string, action: () => Promise<unknown>) => void }) {
  const base = shopPath(shopId);
  const [vendorId, setVendorId] = useState("");
  const [orderId, setOrderId] = useState("");
  const [billId, setBillId] = useState(initialBill ? String(initialBill.id) : "");
  const [addressId, setAddressId] = useState("");
  const [inlineMaster, setInlineMaster] = useState<"category" | "brand" | "manufacturer" | "unit" | null>(null);
  const [inlineMasterName, setInlineMasterName] = useState("");
  const [inlineMasterAbbreviation, setInlineMasterAbbreviation] = useState("");
  const [inlineMasterError, setInlineMasterError] = useState("");
  const [inlineMasterBusy, setInlineMasterBusy] = useState(false);
  const [itemImages, setItemImages] = useState<{ front: File | null; rear: File | null; other: File[] }>({ front: null, rear: null, other: [] });
  const [imageError, setImageError] = useState("");
  const [lines, setLines] = useState<{ item_id: string; account_id: string; quantity: string; rate: string; discount_percent: string; tax_code_id: string; tds_tax_id: string }[]>([{ item_id: "", account_id: "", quantity: "1", rate: "0", discount_percent: "0", tax_code_id: "", tds_tax_id: "" }]);
  const [openBillNow, setOpenBillNow] = useState(false);
  const [fields, setFields] = useState<Record<string, string>>({
    name: "", sku: "", category_id: "", brand_id: "", brand_new_name: "", manufacturer_id: "", manufacturer_new_name: "", unit_id: "", unit_name: "", unit_abbreviation: "",
    item_type: "SINGLE_ITEM", identifiers: "", length_cm: "", width_cm: "", height_cm: "", weight_kg: "",
    cost_price: "", selling_price: "", sales_info_enabled: "false", sales_account_id: "", sales_description: "", purchase_description: "", is_returnable: "true", description: "", email: "", phone: "", tax_registration_id: "",
    order_date: today(), delivery_date: "", bill_date: today(), due_date: "", received_date: today(), credit_date: today(),
    order_number: "", reference_number: "", adjustment: "0", discount_scope: "NONE", order_discount: "0", tax_level: "TRANSACTION",
    transaction_tax_id: "", tcs_tax_id: "", discount_amount: "0",
    initial_payment: "", initial_credit_id: "", initial_credit_amount: "",
    abbreviation: "", code: "", account_type: "EXPENSE", tax_type: "GST", rate_percent: "", account_id: "",
    payment_terms: "DUE_ON_RECEIPT", quantity: "1", amount: "", payment_mode: "BANK_TRANSFER",
    tracking_number: "", tracking_url: "", subject: "", notes: "", line1: "", line2: "", city: "", state: "", postal_code: "", label: "",
  });
  const set = (key: string, val: string) => setFields((previous) => ({ ...previous, [key]: val }));
  const vendorAddresses = data.addresses.filter((address) => address.owner_type === "SHOP");
  const defaultAddress = vendorAddresses.find((address) => address.is_default) ?? vendorAddresses[0];
  const purchaseAccount = accountByKey(data.accounts, "PURCHASES") ?? data.accounts.find((account) => account.account_type === "EXPENSE");
  const inventoryAccount = accountByKey(data.accounts, "INVENTORY") ?? data.accounts.find((account) => account.account_type === "ASSET");
  const cashAccount = accountByKey(data.accounts, "CASH") ?? data.accounts.find((account) => account.account_type === "ASSET");
  const bankAccount = accountByKey(data.accounts, "BANK") ?? data.accounts.find((account) => account.account_type === "ASSET");
  const selectedOrder = data.orders.find((order) => Number(order.id) === Number(orderId));
  const orderLines = Array.isArray(selectedOrder?.lines) ? selectedOrder.lines as Row[] : [];
  const selectedBill = initialBill ?? data.bills.find((bill) => Number(bill.id) === Number(billId));
  const billVendorId = Number(selectedOrder?.vendor_id ?? selectedBill?.vendor_id ?? vendorId);
  const eligibleCredits = data.credits.filter((credit) =>
    Number(credit.vendor_id) === billVendorId &&
    ["OPEN", "PARTIALLY_APPLIED"].includes(activeStatus(credit.status)) &&
    Number(credit.credits_remaining) > 0
  );

  useEffect(() => {
    if (!addressId && defaultAddress) setAddressId(String(defaultAddress.id));
  }, [addressId, defaultAddress]);
  useEffect(() => {
    if (kind === "bill" && orderId && orderLines.length > 0) {
      setLines(orderLines.map((line) => ({
        item_id: String(line.item_id),
        account_id: String(line.account_id),
        quantity: String(Math.max(0, Number(line.quantity) - Number(line.billed_qty ?? 0))),
        rate: String(line.rate),
        discount_percent: String(line.discount_percent ?? 0),
        tax_code_id: "",
        tds_tax_id: String(line.tds_tax_id ?? ""),
      })));
    }
  }, [kind, orderId]);

  const addLine = () => setLines((previous) => [...previous, { item_id: "", account_id: "", quantity: "1", rate: "0", discount_percent: "0", tax_code_id: "", tds_tax_id: "" }]);
  const updateLine = (index: number, key: string, val: string) => setLines((previous) => previous.map((line, at) => at === index ? { ...line, [key]: val } : line));
  const removeLine = (index: number) => setLines((previous) => previous.length === 1 ? previous : previous.filter((_line, at) => at !== index));
  const lineTotal = lines.reduce((sum, line) => sum + (Number(line.quantity) || 0) * (Number(line.rate) || 0) * (1 - (Number(line.discount_percent) || 0) / 100), 0);
  const cleanLines = () => lines.map((line) => ({
    item_id: Number(line.item_id),
    account_id: Number(line.account_id || purchaseAccount?.id || inventoryAccount?.id),
    quantity: Number(line.quantity),
    rate: Number(line.rate),
    discount_percent: Number(line.discount_percent || 0),
    tax_code_id: fields.tax_level === "ITEM" ? optionalNumber(line.tax_code_id) : null,
    tds_tax_id: optionalNumber(line.tds_tax_id),
  }));
  const ensureLines = () => {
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
    const paths: Record<string, string> = { category: "categories", brand: "brands", manufacturer: "manufacturers", unit: "units", account: "accounts", tax: "tax-codes" };
    const createMaster = () => {
      if (master === "unit") return api(`${base}/masters/units`, json("POST", { name: fields.name, abbreviation: fields.abbreviation }));
      if (master === "account") return api(`${base}/masters/accounts`, json("POST", { code: fields.code, name: fields.name, account_type: fields.account_type, description: optional(fields.notes) }));
      if (master === "tax") return api(`${base}/masters/tax-codes`, json("POST", { code: fields.code, name: fields.name, tax_type: fields.tax_type, rate_percent: Number(fields.rate_percent), account_id: optionalNumber(fields.account_id), is_active: true }));
      return api(`${base}/masters/${paths[master]}`, json("POST", { name: fields.name }));
    };
    return <form className="form-body" onSubmit={(event) => submitForm(event, createMaster, `${masterLabel(master)} added`)}>
      <div className="form-grid"><Field label="Name" required><input required value={fields.name} onChange={(event) => set("name", event.target.value)} placeholder={`${masterLabel(master)} name`} /></Field>
        {master === "unit" && <Field label="Abbreviation" required><input required value={fields.abbreviation} onChange={(event) => set("abbreviation", event.target.value)} placeholder="e.g. kg" /></Field>}
        {master === "account" && <><Field label="Account code" required><input required value={fields.code} onChange={(event) => set("code", event.target.value)} /></Field><Field label="Account type" required><select value={fields.account_type} onChange={(event) => set("account_type", event.target.value)}><option value="ASSET">Asset</option><option value="LIABILITY">Liability</option><option value="EQUITY">Equity</option><option value="INCOME">Income</option><option value="EXPENSE">Expense</option></select></Field><Field label="Description"><input value={fields.notes} onChange={(event) => set("notes", event.target.value)} /></Field></>}
        {master === "tax" && <><Field label="Tax code" required><input required value={fields.code} onChange={(event) => set("code", event.target.value)} placeholder="e.g. GST-5" /></Field><Field label="Tax type" required><select value={fields.tax_type} onChange={(event) => set("tax_type", event.target.value)}><option value="GST">GST</option><option value="TDS">TDS</option><option value="TCS">TCS</option></select></Field><Field label="Rate (%)" required><input required type="number" min="0" max="100" step="0.0001" value={fields.rate_percent} onChange={(event) => set("rate_percent", event.target.value)} /></Field><Field label="Posting account"><select value={fields.account_id} onChange={(event) => set("account_id", event.target.value)}><option value="">Default system account</option>{data.accounts.map((account) => <option key={account.id} value={account.id}>{value(account, "name")}</option>)}</select></Field></>}
      </div><FormFooter busy={busy} submit={`Add ${masterLabel(master).toLowerCase()}`} />
    </form>;
  }

  if (kind === "vendor") return <form className="form-body" onSubmit={(event) => submitForm(event, () => api(`${base}/masters/vendors`, json("POST", {
    name: fields.name, email: optional(fields.email), phone: optional(fields.phone), tax_registration_id: optional(fields.tax_registration_id),
    payment_terms: fields.payment_terms, notes: optional(fields.notes),
  })), "Vendor added")}>
    <div className="form-grid"><Field label="Vendor / supplier name" required><input required value={fields.name} onChange={(event) => set("name", event.target.value)} placeholder="Business or person" /></Field><Field label="GSTIN"><input value={fields.tax_registration_id} onChange={(event) => set("tax_registration_id", event.target.value)} placeholder="Optional" /></Field><Field label="Email"><input type="email" value={fields.email} onChange={(event) => set("email", event.target.value)} placeholder="accounts@supplier.in" /></Field><Field label="Phone"><input value={fields.phone} onChange={(event) => set("phone", event.target.value)} placeholder="+91" /></Field><Field label="Payment terms"><PaymentTermsSelect value={fields.payment_terms} onChange={(val) => set("payment_terms", val)} /></Field><Field label="Internal notes" wide><textarea value={fields.notes} onChange={(event) => set("notes", event.target.value)} placeholder="Optional details for your team" /></Field></div><FormFooter busy={busy} submit="Add vendor" />
  </form>;

  if (kind === "address") return <form className="form-body" onSubmit={(event) => submitForm(event, () => api(`${base}/addresses`, json("POST", {
    label: fields.label, owner_type: "SHOP", owner_id: shopId, line1: fields.line1, line2: optional(fields.line2),
    city: fields.city, state: fields.state, postal_code: fields.postal_code, country: "IN", is_default: !defaultAddress,
  })), "Delivery address added")}>
    <div className="form-grid"><Field label="Address label" required><input required value={fields.label} onChange={(event) => set("label", event.target.value)} placeholder="Main shop / warehouse" /></Field><Field label="Address line 1" required><input required value={fields.line1} onChange={(event) => set("line1", event.target.value)} /></Field><Field label="Address line 2"><input value={fields.line2} onChange={(event) => set("line2", event.target.value)} /></Field><Field label="City" required><input required value={fields.city} onChange={(event) => set("city", event.target.value)} /></Field><Field label="State" required><input required value={fields.state} onChange={(event) => set("state", event.target.value)} /></Field><Field label="PIN code" required><input required value={fields.postal_code} onChange={(event) => set("postal_code", event.target.value)} /></Field></div>
    {!defaultAddress && <div className="form-note"><Icon name="spark" size={15} /> This will be set as your default shop address.</div>}<FormFooter busy={busy} submit="Save address" />
  </form>;

  if (kind === "item") return <>
    <form className="form-body" onSubmit={(event) => submitForm(event, async () => {
    if (!fields.unit_id) throw new Error("Select a unit or create one before continuing.");
    if (fields.sales_info_enabled === "true" && (!fields.selling_price || !fields.sales_account_id)) throw new Error("Sales information requires a selling price and sales account.");
    const files = [itemImages.front, itemImages.rear, ...itemImages.other].filter((file): file is File => file !== null);
    if (files.length > 15) throw new Error("Choose no more than 15 images in total.");
    if (files.some((file) => file.size > 5 * 1024 * 1024)) throw new Error("Each image must be 5 MB or smaller.");
    const payload = {
      name: fields.name, category_id: optionalNumber(fields.category_id),
      brand_id: optionalNumber(fields.brand_id),
      manufacturer_id: optionalNumber(fields.manufacturer_id),
      length_cm: optionalDecimal(fields.length_cm), width_cm: optionalDecimal(fields.width_cm),
      height_cm: optionalDecimal(fields.height_cm), weight_kg: optionalDecimal(fields.weight_kg),
      item_type: fields.item_type, unit_id: optionalNumber(fields.unit_id),
      sku: optional(fields.sku), identifiers: fields.identifiers.split(",").map((identifier) => identifier.trim()).filter(Boolean),
      description: optional(fields.description), sales_info_enabled: fields.sales_info_enabled === "true",
      selling_price: fields.sales_info_enabled === "true" ? Number(fields.selling_price) : null,
      sales_account_id: fields.sales_info_enabled === "true" ? Number(fields.sales_account_id) : null,
      sales_description: optional(fields.sales_description),
      purchase_info_enabled: fields.cost_price !== "", cost_price: fields.cost_price === "" ? null : Number(fields.cost_price),
      purchase_account_id: fields.cost_price === "" ? null : Number(fields.purchase_account_id || purchaseAccount?.id),
      purchase_description: optional(fields.purchase_description),
      preferred_vendor_id: optionalNumber(fields.preferred_vendor_id), is_returnable: fields.is_returnable === "true",
    };
    if (payload.purchase_info_enabled && !payload.purchase_account_id) throw new Error("A purchase expense account is required.");
    const item = await api<Row>(`${base}/items`, json("POST", payload));
    const upload = async (role: string, file: File) => {
      const body = new FormData();
      body.append("file", file);
      await api(`${base}/items/${item.id}/images?role=${role}`, { method: "POST", body });
    };
    if (itemImages.front) await upload("front", itemImages.front);
    if (itemImages.rear) await upload("rear", itemImages.rear);
    for (const file of itemImages.other) await upload("other", file);
  }, "Item added")}>
    <div className="form-grid">
      <Field label="Item name" required><input required value={fields.name} onChange={(event) => set("name", event.target.value)} placeholder="e.g. Basmati rice 5 kg" /></Field>
      <Field label="SKU"><input value={fields.sku} onChange={(event) => set("sku", event.target.value)} placeholder="Optional unique code" /></Field>
      <InlineMasterPicker label="Category" value={fields.category_id} onChange={(val) => set("category_id", val)} options={data.categories.map((row) => ({ id: row.id, label: value(row, "name") }))} placeholder="Choose category" onCreate={() => { setInlineMaster("category"); setInlineMasterName(""); setInlineMasterError(""); }} />
      <InlineMasterPicker label="Brand" value={fields.brand_id} onChange={(val) => set("brand_id", val)} options={data.brands.map((row) => ({ id: row.id, label: value(row, "name") }))} placeholder="Choose brand" onCreate={() => { setInlineMaster("brand"); setInlineMasterName(""); setInlineMasterError(""); }} />
      <InlineMasterPicker label="Manufacturer" value={fields.manufacturer_id} onChange={(val) => set("manufacturer_id", val)} options={data.manufacturers.map((row) => ({ id: row.id, label: value(row, "name") }))} placeholder="Choose manufacturer" onCreate={() => { setInlineMaster("manufacturer"); setInlineMasterName(""); setInlineMasterError(""); }} />
      <Field label="Item type"><select value={fields.item_type} onChange={(event) => set("item_type", event.target.value)}><option value="SINGLE_ITEM">Single item</option><option value="CONTAINS_VARIANTS">Contains variants</option></select></Field>
      <InlineMasterPicker label="Unit" required value={fields.unit_id} onChange={(val) => set("unit_id", val)} options={data.units.map((row) => ({ id: row.id, label: `${value(row, "name")} (${value(row, "abbreviation")})` }))} placeholder="Choose unit" onCreate={() => { setInlineMaster("unit"); setInlineMasterName(""); setInlineMasterAbbreviation(""); setInlineMasterError(""); }} />
      <Field label="Length (cm)"><input type="number" min="0" step="0.001" value={fields.length_cm} onChange={(event) => set("length_cm", event.target.value)} /></Field>
      <Field label="Width (cm)"><input type="number" min="0" step="0.001" value={fields.width_cm} onChange={(event) => set("width_cm", event.target.value)} /></Field>
      <Field label="Height (cm)"><input type="number" min="0" step="0.001" value={fields.height_cm} onChange={(event) => set("height_cm", event.target.value)} /></Field>
      <Field label="Weight (kg)"><input type="number" min="0" step="0.0001" value={fields.weight_kg} onChange={(event) => set("weight_kg", event.target.value)} /></Field>
      <Field label="Identifiers (comma-separated)" wide><input value={fields.identifiers} onChange={(event) => set("identifiers", event.target.value)} placeholder="Barcodes or alternate identifiers" /></Field>
      <Field label="Purchase cost (INR)"><input type="number" min="0" step="0.01" value={fields.cost_price} onChange={(event) => set("cost_price", event.target.value)} placeholder="Optional" /></Field>
      <Field label="Purchase account"><select value={fields.purchase_account_id || String(purchaseAccount?.id ?? "")} onChange={(event) => set("purchase_account_id", event.target.value)}><option value="">Default purchases account</option>{data.accounts.filter((account) => account.account_type === "EXPENSE").map((account) => <option key={account.id} value={account.id}>{value(account, "name")}</option>)}</select></Field>
      <Field label="Preferred vendor"><select value={fields.preferred_vendor_id ?? ""} onChange={(event) => set("preferred_vendor_id", event.target.value)}><option value="">No preference</option>{data.vendors.map((vendor) => <option key={vendor.id} value={vendor.id}>{value(vendor, "name")}</option>)}</select></Field>
      <Field label="Returnable"><select value={fields.is_returnable} onChange={(event) => set("is_returnable", event.target.value)}><option value="true">Yes</option><option value="false">No</option></select></Field>
      <Field label="Sales information"><select value={fields.sales_info_enabled} onChange={(event) => set("sales_info_enabled", event.target.value)}><option value="false">Disabled</option><option value="true">Enabled</option></select></Field>
      {fields.sales_info_enabled === "true" && <>
        <Field label="Selling price (INR)" required><input required type="number" min="0" step="0.01" value={fields.selling_price} onChange={(event) => set("selling_price", event.target.value)} /></Field>
        <Field label="Sales account" required><select required value={fields.sales_account_id || String(accountByKey(data.accounts, "SALES")?.id ?? "")} onChange={(event) => set("sales_account_id", event.target.value)}><option value="">Choose sales account</option>{data.accounts.filter((account) => account.account_type === "INCOME").map((account) => <option key={account.id} value={account.id}>{value(account, "name")}</option>)}</select></Field>
        <Field label="Sales description" wide><input value={fields.sales_description} onChange={(event) => set("sales_description", event.target.value)} /></Field>
      </>}
      <Field label="Purchase description" wide><input value={fields.purchase_description} onChange={(event) => set("purchase_description", event.target.value)} /></Field>
      <Field label="Description" wide><textarea value={fields.description} onChange={(event) => set("description", event.target.value)} placeholder="Optional item details" /></Field>
    </div>
    <div className="image-upload-grid"><Field label="Front image"><input type="file" accept="image/png,image/jpeg,image/webp" onChange={(event) => { setImageError(""); setItemImages((current) => ({ ...current, front: event.target.files?.[0] ?? null })); }} /></Field><Field label="Rear image"><input type="file" accept="image/png,image/jpeg,image/webp" onChange={(event) => { setImageError(""); setItemImages((current) => ({ ...current, rear: event.target.files?.[0] ?? null })); }} /></Field><Field label="Other images"><input type="file" accept="image/png,image/jpeg,image/webp" multiple onChange={(event) => { const selected = Array.from(event.target.files ?? []); setImageError(selected.length + Number(Boolean(itemImages.front)) + Number(Boolean(itemImages.rear)) > 15 ? "The item cannot have more than 15 images total." : ""); setItemImages((current) => ({ ...current, other: selected })); }} /></Field></div>{imageError && <p className="inline-form-error">{imageError}</p>}
    <div className="form-note"><Icon name="box" size={15} /> Goods item · Stock is tracked from posted purchase receipts. Images must be PNG, JPEG, or WebP, up to 5 MB each.</div><FormFooter busy={busy} submit="Add item" />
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
    ensureLines();
    if (fields.discount_scope !== "ITEM" && lines.some((line) => Number(line.discount_percent) > 0)) throw new Error("Choose per-line discount scope to use line discounts.");
    const payload = {
      vendor_id: Number(vendorId), delivery_address_id: Number(addressId),
      reference_number: optional(fields.reference_number), order_date: fields.order_date,
      delivery_date: optional(fields.delivery_date), payment_terms: fields.payment_terms,
      tax_level: fields.tax_level, transaction_tax_id: fields.tax_level === "TRANSACTION" ? optionalNumber(fields.transaction_tax_id) : null,
      tcs_tax_id: optionalNumber(fields.tcs_tax_id), discount_scope: fields.discount_scope,
      order_discount: Number(fields.order_discount || 0), adjustment: Number(fields.adjustment || 0), notes: optional(fields.notes),
      lines: cleanLines(), client_total: null,
    };
    await api(`${base}/purchase-orders`, json("POST", payload));
  }, "Purchase order created")}>
    <div className="form-grid"><Field label="Vendor" required><VendorSelect value={vendorId} vendors={data.vendors} onChange={(id) => setVendorId(id)} /></Field><Field label="Deliver to" required><AddressSelect value={addressId} addresses={vendorAddresses} onChange={setAddressId} /></Field><Field label="Order date" required><input type="date" required value={fields.order_date} onChange={(event) => set("order_date", event.target.value)} /></Field><Field label="Expected delivery"><input type="date" min={fields.order_date} value={fields.delivery_date} onChange={(event) => set("delivery_date", event.target.value)} /></Field><Field label="Reference number"><input value={fields.reference_number} onChange={(event) => set("reference_number", event.target.value)} placeholder="Optional" /></Field><Field label="Payment terms"><PaymentTermsSelect value={fields.payment_terms} onChange={(val) => set("payment_terms", val)} /></Field><Field label="Tax calculation"><select value={fields.tax_level} onChange={(event) => set("tax_level", event.target.value)}><option value="TRANSACTION">Transaction level</option><option value="ITEM">Item level</option></select></Field><Field label="Discount scope"><select value={fields.discount_scope} onChange={(event) => set("discount_scope", event.target.value)}><option value="NONE">No discount</option><option value="ITEM">Per line</option><option value="ORDER">Whole order</option></select></Field>{fields.discount_scope === "ORDER" && <Field label="Order discount (INR)"><input type="number" min="0" step="0.01" value={fields.order_discount} onChange={(event) => set("order_discount", event.target.value)} /></Field>}<Field label="Adjustment (+/-)"><input type="number" step="0.01" value={fields.adjustment} onChange={(event) => set("adjustment", event.target.value)} /></Field></div>
    {fields.tax_level === "TRANSACTION" && <div className="form-grid"><Field label="Transaction GST"><TaxCodeSelect value={fields.transaction_tax_id} onChange={(val) => set("transaction_tax_id", val)} taxCodes={data.taxCodes} taxType="GST" /></Field><Field label="TCS"><TaxCodeSelect value={fields.tcs_tax_id} onChange={(val) => set("tcs_tax_id", val)} taxCodes={data.taxCodes} taxType="TCS" /></Field></div>}
    {fields.tax_level === "ITEM" && <div className="form-grid"><Field label="TCS"><TaxCodeSelect value={fields.tcs_tax_id} onChange={(val) => set("tcs_tax_id", val)} taxCodes={data.taxCodes} taxType="TCS" /></Field></div>}
    <LineEditor lines={lines} items={data.items} accounts={data.accounts} taxCodes={data.taxCodes} taxLevel={fields.tax_level} purchaseAccount={purchaseAccount} inventoryAccount={inventoryAccount} updateLine={updateLine} removeLine={removeLine} addLine={addLine} />
    <TotalsPreview subtotal={lineTotal} adjustment={Number(fields.adjustment || 0)} />
    <Field label="Internal notes"><textarea value={fields.notes} onChange={(event) => set("notes", event.target.value)} placeholder="Optional notes for your team" /></Field>
    <FormFooter busy={busy} submit="Create draft order" />
  </form>;

  if (kind === "receive") return <form className="form-body" onSubmit={(event) => submitForm(event, async () => {
    if (!orderId) throw new Error("Select a sent purchase order.");
    const selected = orderLines.map((line) => ({
      purchase_order_item_id: Number(line.id),
      quantity_to_receive: Number(fields[`receive_${line.id}`] ?? 0),
    })).filter((line) => line.quantity_to_receive > 0);
    if (selected.length === 0) throw new Error("Enter a quantity to receive for at least one line.");
    const receive = await api<Row>(`${base}/purchase-receives`, json("POST", {
      purchase_order_id: Number(orderId), received_date: fields.received_date,
      tracking_number: optional(fields.tracking_number), tracking_url: optional(fields.tracking_url),
      internal_notes: optional(fields.notes), lines: selected,
    }));
    await api(`${base}/purchase-receives/${receive.id}/receive`, { method: "POST" });
  }, "Stock receipt posted")}>
    <div className="form-grid"><Field label="Purchase order" required wide><select required value={orderId} onChange={(event) => setOrderId(event.target.value)}><option value="">Choose an open purchase order</option>{data.orders.filter((order) => ["SENT", "PARTIALLY_RECEIVED"].includes(activeStatus(order.status))).map((order) => <option key={order.id} value={order.id}>{value(order, "po_number")} · {vendorName(data.vendors, order.vendor_id)}</option>)}</select></Field><Field label="Date received" required><input type="date" required value={fields.received_date} onChange={(event) => set("received_date", event.target.value)} /></Field><Field label="Tracking number"><input value={fields.tracking_number} onChange={(event) => set("tracking_number", event.target.value)} /></Field><Field label="Tracking URL"><input type="url" value={fields.tracking_url} onChange={(event) => set("tracking_url", event.target.value)} placeholder="https://" /></Field></div>
    {orderId && <div className="receive-lines"><div className="line-heading"><strong>Quantities received</strong><span>Enter this delivery only</span></div>{orderLines.map((line) => { const remaining = Math.max(0, Number(line.quantity) - Number(line.received_qty ?? 0)); return <div key={line.id} className="receive-line"><div><strong>{itemName(data.items, line.item_id)}</strong><small>{remaining} remaining of {text(line.quantity)}</small></div><input aria-label={`Quantity received for ${itemName(data.items, line.item_id)}`} type="number" min="0" max={remaining} step="0.0001" value={fields[`receive_${line.id}`] ?? ""} onChange={(event) => set(`receive_${line.id}`, event.target.value)} placeholder="0" /></div>; })}</div>}
    <div className="form-note"><Icon name="spark" size={15} /> This action posts the receipt immediately and updates on-hand stock.</div><FormFooter busy={busy} submit="Post stock receipt" />
  </form>;

  if (kind === "bill") return <form className="form-body form-body-wide" onSubmit={(event) => submitForm(event, async () => {
    ensureLines();
    if (fields.discount_scope !== "ITEM" && lines.some((line) => Number(line.discount_percent) > 0)) throw new Error("Choose per-line discount scope to use line discounts.");
    const order = data.orders.find((candidate) => Number(candidate.id) === Number(orderId));
    if (!order || !addressId) throw new Error("A purchase order and shop delivery address are required.");
    const creditAmount = Number(fields.initial_credit_amount || 0);
    if (openBillNow && creditAmount > 0) {
      const selectedCredit = eligibleCredits.find((credit) => Number(credit.id) === Number(fields.initial_credit_id));
      if (!selectedCredit) throw new Error("Choose an available vendor credit before applying an amount.");
      if (creditAmount > Number(selectedCredit.credits_remaining)) throw new Error("The requested amount exceeds the selected credit balance.");
    }
    const bill = await api<Row>(`${base}/bills`, json("POST", {
      vendor_id: Number(order.vendor_id), purchase_order_id: Number(orderId), delivery_address_id: Number(addressId),
      order_number: optional(fields.order_number), bill_date: fields.bill_date, due_date: optional(fields.due_date),
      payment_terms: fields.payment_terms, subject: optional(fields.subject), tax_level: fields.tax_level,
      transaction_tax_id: fields.tax_level === "TRANSACTION" ? optionalNumber(fields.transaction_tax_id) : null,
      tcs_tax_id: optionalNumber(fields.tcs_tax_id),
      discount_scope: fields.discount_scope, order_discount: Number(fields.order_discount || 0), adjustment: Number(fields.adjustment || 0),
      notes: optional(fields.notes), lines: cleanLines().map(({ discount_percent, ...line }) => ({ ...line, discount_percent })),
      client_total: null,
    }));
    if (openBillNow) {
      const paymentAmount = Number(fields.initial_payment || 0);
      const payments = paymentAmount > 0 ? [{
        vendor_id: Number(order.vendor_id), bill_id: Number(bill.id), payment_amount: paymentAmount,
        payment_date: fields.bill_date, payment_mode: fields.payment_mode,
        paid_through_account_id: Number(fields.paid_through_account_id || bankAccount?.id || cashAccount?.id),
        reference_number: optional(fields.reference_number),
      }] : [];
      const credit_allocations = creditAmount > 0 ? [{
        vendor_credit_id: Number(fields.initial_credit_id), amount: creditAmount,
      }] : [];
      await api(`${base}/bills/${bill.id}/open`, json("POST", { payments, credit_allocations }));
    }
  }, openBillNow ? "Bill opened" : "Bill draft created")}>
    <div className="form-grid"><Field label="Purchase order" required wide><select required value={orderId} onChange={(event) => { setOrderId(event.target.value); const order = data.orders.find((row) => Number(row.id) === Number(event.target.value)); if (order) setVendorId(String(order.vendor_id)); }}><option value="">Choose a sent or received purchase order</option>{data.orders.filter((order) => ["SENT", "PARTIALLY_RECEIVED", "RECEIVED"].includes(activeStatus(order.status))).map((order) => <option key={order.id} value={order.id}>{value(order, "po_number")} · {vendorName(data.vendors, order.vendor_id)}</option>)}</select></Field><Field label="Bill date" required><input type="date" required value={fields.bill_date} onChange={(event) => set("bill_date", event.target.value)} /></Field><Field label="Due date"><input type="date" min={fields.bill_date} value={fields.due_date} onChange={(event) => set("due_date", event.target.value)} /></Field><Field label="Order / invoice number"><input value={fields.order_number} onChange={(event) => set("order_number", event.target.value)} placeholder="Vendor's invoice reference" /></Field><Field label="Payment terms"><PaymentTermsSelect value={fields.payment_terms} onChange={(val) => set("payment_terms", val)} /></Field><Field label="Subject"><input value={fields.subject} onChange={(event) => set("subject", event.target.value)} maxLength={250} placeholder="Optional subject" /></Field><Field label="Tax calculation"><select value={fields.tax_level} onChange={(event) => set("tax_level", event.target.value)}><option value="TRANSACTION">Transaction level</option><option value="ITEM">Item level</option></select></Field><Field label="Discount scope"><select value={fields.discount_scope} onChange={(event) => set("discount_scope", event.target.value)}><option value="NONE">No discount</option><option value="ITEM">Per line</option><option value="ORDER">Whole bill</option></select></Field>{fields.discount_scope === "ORDER" && <Field label="Order discount (INR)"><input type="number" min="0" step="0.01" value={fields.order_discount} onChange={(event) => set("order_discount", event.target.value)} /></Field>}<Field label="Adjustment (+/-)"><input type="number" step="0.01" value={fields.adjustment} onChange={(event) => set("adjustment", event.target.value)} /></Field></div>
    {fields.tax_level === "TRANSACTION" && <div className="form-grid"><Field label="Transaction GST"><TaxCodeSelect value={fields.transaction_tax_id} onChange={(val) => set("transaction_tax_id", val)} taxCodes={data.taxCodes} taxType="GST" /></Field><Field label="TCS"><TaxCodeSelect value={fields.tcs_tax_id} onChange={(val) => set("tcs_tax_id", val)} taxCodes={data.taxCodes} taxType="TCS" /></Field></div>}
    {fields.tax_level === "ITEM" && <div className="form-grid"><Field label="TCS"><TaxCodeSelect value={fields.tcs_tax_id} onChange={(val) => set("tcs_tax_id", val)} taxCodes={data.taxCodes} taxType="TCS" /></Field></div>}
    {orderId && <div className="form-note"><Icon name="spark" size={15} /> Lines are prefilled from the purchase order; adjust quantity and rate to match this invoice.</div>}
    <LineEditor lines={lines} items={data.items} accounts={data.accounts} taxCodes={data.taxCodes} taxLevel={fields.tax_level} purchaseAccount={purchaseAccount} inventoryAccount={inventoryAccount} updateLine={updateLine} removeLine={removeLine} addLine={addLine} />
    {!orderId && <div className="form-note">Choose a purchase order to load its lines before creating this bill.</div>}
    <TotalsPreview subtotal={lineTotal} adjustment={Number(fields.adjustment || 0)} />
    <Field label="Internal notes"><textarea value={fields.notes} onChange={(event) => set("notes", event.target.value)} /></Field>
    <div className="settlement-box"><label className="toggle-row"><input type="checkbox" checked={openBillNow} onChange={(event) => setOpenBillNow(event.target.checked)} /><span><strong>Open bill now</strong><small>Post payable entries and optionally settle part of the balance.</small></span></label>
      {openBillNow && <div className="form-grid settlement-fields"><Field label="Direct payment (INR)"><input type="number" min="0" step="0.01" value={fields.initial_payment} onChange={(event) => set("initial_payment", event.target.value)} placeholder="0.00" /></Field><Field label="Payment method"><select value={fields.payment_mode} onChange={(event) => set("payment_mode", event.target.value)}><option>BANK_TRANSFER</option><option>CASH</option><option>UPI</option><option>CHEQUE</option><option>CARD</option><option>OTHER</option></select></Field><Field label="Paid through account"><select value={fields.paid_through_account_id || String(bankAccount?.id ?? cashAccount?.id ?? "")} onChange={(event) => set("paid_through_account_id", event.target.value)}><option value="">Default bank account</option>{data.accounts.filter((account) => account.account_type === "ASSET").map((account) => <option key={account.id} value={account.id}>{value(account, "name")}</option>)}</select></Field><Field label="Vendor credit"><select value={fields.initial_credit_id} onChange={(event) => set("initial_credit_id", event.target.value)}><option value="">No vendor credit</option>{eligibleCredits.map((credit) => <option key={credit.id} value={credit.id}>{value(credit, "credit_note_number")} · {money(credit.credits_remaining)} available</option>)}</select></Field>{fields.initial_credit_id && <Field label="Credit to apply (INR)"><input type="number" min="0" step="0.01" max={numericValue(eligibleCredits.find((credit) => Number(credit.id) === Number(fields.initial_credit_id)), "credits_remaining")} value={fields.initial_credit_amount} onChange={(event) => set("initial_credit_amount", event.target.value)} placeholder="0.00" /></Field>}</div>}
    </div>
    <FormFooter busy={busy} submit={openBillNow ? "Create & open bill" : "Create bill draft"} />
  </form>;

  if (kind === "payment") return <form className="form-body" onSubmit={(event) => submitForm(event, async () => {
    const bill = data.bills.find((row) => Number(row.id) === Number(billId));
    if (!bill) throw new Error("Choose an open bill.");
    const payment = await api<Row>(`${base}/payments-made`, json("POST", {
      vendor_id: Number(bill.vendor_id), bill_id: Number(bill.id), payment_amount: Number(fields.amount),
      payment_date: fields.received_date || today(), payment_mode: fields.payment_mode,
      paid_through_account_id: Number(fields.paid_through_account_id || bankAccount?.id || cashAccount?.id),
      reference_number: optional(fields.reference_number), internal_notes: optional(fields.notes),
    }));
    await api(`${base}/payments-made/${payment.id}/paid`, { method: "POST" });
  }, "Payment posted")}>
    <div className="form-grid"><Field label="Bill" required wide><select required value={billId} onChange={(event) => setBillId(event.target.value)}><option value="">Choose a bill with a balance</option>{data.bills.filter((bill) => ["OPEN", "PARTIALLY_PAID"].includes(activeStatus(bill.status)) && Number(bill.balance_due) > 0).map((bill) => <option key={bill.id} value={bill.id}>{value(bill, "bill_number")} · {vendorName(data.vendors, bill.vendor_id)} · {money(bill.balance_due)} due</option>)}</select></Field>{selectedBill && <div className="balance-callout"><span>REMAINING BALANCE</span><strong>{money(selectedBill.balance_due)}</strong></div>}<Field label="Payment amount (INR)" required><input required type="number" min="0.01" max={selectedBill?.balance_due ? Number(selectedBill.balance_due) : undefined} step="0.01" value={fields.amount} onChange={(event) => set("amount", event.target.value)} placeholder="0.00" /></Field><Field label="Payment date" required><input required type="date" value={fields.received_date} onChange={(event) => set("received_date", event.target.value)} /></Field><Field label="Payment method" required><select value={fields.payment_mode} onChange={(event) => set("payment_mode", event.target.value)}><option>BANK_TRANSFER</option><option>CASH</option><option>UPI</option><option>CHEQUE</option><option>CARD</option><option>OTHER</option></select></Field><Field label="Paid through account" required><select required value={fields.paid_through_account_id || String(bankAccount?.id ?? cashAccount?.id ?? "")} onChange={(event) => set("paid_through_account_id", event.target.value)}><option value="">Choose account</option>{data.accounts.filter((account) => account.account_type === "ASSET").map((account) => <option key={account.id} value={account.id}>{value(account, "name")} · {value(account, "code")}</option>)}</select></Field><Field label="Reference number"><input value={fields.reference_number} onChange={(event) => set("reference_number", event.target.value)} placeholder="Transaction / cheque reference" /></Field><Field label="Internal notes" wide><textarea value={fields.notes} onChange={(event) => set("notes", event.target.value)} /></Field></div>
    <div className="form-note"><Icon name="credit" size={15} /> The payment will be posted against the selected bill immediately.</div><FormFooter busy={busy} submit="Record payment" />
  </form>;

  if (kind === "apply-credit") return <form className="form-body" onSubmit={(event) => submitForm(event, async () => {
    if (!selectedBill || !fields.initial_credit_id || Number(fields.amount) <= 0) throw new Error("Choose an available vendor credit and enter an amount.");
    await api(`${base}/bills/${selectedBill.id}/settlements`, json("POST", {
      credit_allocation: { vendor_credit_id: Number(fields.initial_credit_id), amount: Number(fields.amount) },
    }));
  }, "Vendor credit applied")}>
    <div className="form-grid"><div className="balance-callout"><span>BILL BALANCE DUE</span><strong>{money(selectedBill?.balance_due)}</strong></div><Field label="Vendor credit" required wide><select required value={fields.initial_credit_id} onChange={(event) => set("initial_credit_id", event.target.value)}><option value="">Choose available credit</option>{eligibleCredits.map((credit) => <option key={credit.id} value={credit.id}>{value(credit, "credit_note_number")} · {money(credit.credits_remaining)} available</option>)}</select></Field><Field label="Amount to apply (INR)" required><input required type="number" min="0.01" step="0.01" max={numericValue(eligibleCredits.find((credit) => Number(credit.id) === Number(fields.initial_credit_id)), "credits_remaining")} value={fields.amount} onChange={(event) => set("amount", event.target.value)} /></Field></div>
    <div className="form-note"><Icon name="rotate" size={15} /> The API checks both the bill balance and remaining credit before applying.</div><FormFooter busy={busy} submit="Apply credit" />
  </form>;

  if (kind === "credit") return <form className="form-body form-body-wide" onSubmit={(event) => submitForm(event, async () => {
    ensureLines();
    if (!vendorId || !addressId) throw new Error("Choose a vendor and add a shop delivery address first.");
    const credit = await api<Row>(`${base}/vendor-credits`, json("POST", {
      vendor_id: Number(vendorId), delivery_address_id: Number(addressId), order_number: optional(fields.order_number),
      credit_date: fields.credit_date, subject: optional(fields.subject), tax_level: fields.tax_level,
      transaction_tax_id: fields.tax_level === "TRANSACTION" ? optionalNumber(fields.transaction_tax_id) : null,
      tcs_tax_id: optionalNumber(fields.tcs_tax_id), discount_amount: Number(fields.discount_amount || 0),
      adjustment: Number(fields.adjustment || 0), notes: optional(fields.notes),
      lines: cleanLines().map(({ discount_percent: _discount, ...line }) => line), client_total: null,
    }));
    await api(`${base}/vendor-credits/${credit.id}/open`, { method: "POST" });
  }, "Vendor credit opened")}>
    <div className="form-grid"><Field label="Vendor" required><VendorSelect value={vendorId} vendors={data.vendors} onChange={setVendorId} /></Field><Field label="Credit date" required><input type="date" required value={fields.credit_date} onChange={(event) => set("credit_date", event.target.value)} /></Field><Field label="Order number"><input value={fields.order_number} onChange={(event) => set("order_number", event.target.value)} /></Field><Field label="Subject"><input value={fields.subject} onChange={(event) => set("subject", event.target.value)} maxLength={250} /></Field><Field label="Tax calculation"><select value={fields.tax_level} onChange={(event) => set("tax_level", event.target.value)}><option value="TRANSACTION">Transaction level</option><option value="ITEM">Item level</option></select></Field><Field label="Discount (INR)"><input type="number" min="0" step="0.01" value={fields.discount_amount} onChange={(event) => set("discount_amount", event.target.value)} /></Field><Field label="Adjustment (+/-)"><input type="number" step="0.01" value={fields.adjustment} onChange={(event) => set("adjustment", event.target.value)} /></Field></div>
    {fields.tax_level === "TRANSACTION" && <div className="form-grid"><Field label="Transaction GST"><TaxCodeSelect value={fields.transaction_tax_id} onChange={(val) => set("transaction_tax_id", val)} taxCodes={data.taxCodes} taxType="GST" /></Field><Field label="TCS"><TaxCodeSelect value={fields.tcs_tax_id} onChange={(val) => set("tcs_tax_id", val)} taxCodes={data.taxCodes} taxType="TCS" /></Field></div>}
    {fields.tax_level === "ITEM" && <div className="form-grid"><Field label="TCS"><TaxCodeSelect value={fields.tcs_tax_id} onChange={(val) => set("tcs_tax_id", val)} taxCodes={data.taxCodes} taxType="TCS" /></Field></div>}
    <LineEditor lines={lines} items={data.items} accounts={data.accounts} taxCodes={data.taxCodes} taxLevel={fields.tax_level} purchaseAccount={purchaseAccount} inventoryAccount={inventoryAccount} updateLine={updateLine} removeLine={removeLine} addLine={addLine} showDiscount={false} />
    <TotalsPreview subtotal={lineTotal} adjustment={Number(fields.adjustment || 0)} /><Field label="Internal notes"><textarea value={fields.notes} onChange={(event) => set("notes", event.target.value)} /></Field><FormFooter busy={busy} submit="Create and open credit" />
  </form>;

  return <div />;
}

function LineEditor({ lines, items, accounts, taxCodes, taxLevel, purchaseAccount, inventoryAccount, updateLine, removeLine, addLine, showDiscount = true }: {
  lines: { item_id: string; account_id: string; quantity: string; rate: string; discount_percent: string; tax_code_id: string; tds_tax_id: string }[];
  items: Row[]; accounts: Row[]; taxCodes: Row[]; taxLevel: string; purchaseAccount?: Row; inventoryAccount?: Row; showDiscount?: boolean;
  updateLine: (index: number, key: string, val: string) => void; removeLine: (index: number) => void; addLine: () => void;
}) {
  return <div className="line-editor"><div className="line-heading"><div><strong>Line items</strong><small>Amounts are calculated by the server</small></div><button type="button" className="text-button" onClick={addLine}><Icon name="plus" size={14} /> Add line</button></div>
    {lines.map((line, index) => { const item = items.find((row) => Number(row.id) === Number(line.item_id)); return <div className="line-entry" key={index}><div className="line-entry-main"><Field label="Item"><select value={line.item_id} onChange={(event) => { updateLine(index, "item_id", event.target.value); const selected = items.find((row) => Number(row.id) === Number(event.target.value)); updateLine(index, "rate", String(selected?.cost_price ?? "0")); updateLine(index, "account_id", String(selected?.purchase_account_id ?? purchaseAccount?.id ?? inventoryAccount?.id ?? "")); }}><option value="">Choose item</option>{items.map((row) => <option key={row.id} value={row.id}>{value(row, "name")}{row.sku ? ` · ${row.sku}` : ""}</option>)}</select></Field><Field label="Account"><select value={line.account_id || String(item?.purchase_account_id ?? purchaseAccount?.id ?? inventoryAccount?.id ?? "")} onChange={(event) => updateLine(index, "account_id", event.target.value)}><option value="">Choose account</option>{accounts.map((account) => <option key={account.id} value={account.id}>{value(account, "name")}</option>)}</select></Field><Field label="Qty"><input type="number" min="0.0001" step="0.0001" value={line.quantity} onChange={(event) => updateLine(index, "quantity", event.target.value)} /></Field><Field label="Rate (INR)"><input type="number" min="0" step="0.01" value={line.rate} onChange={(event) => updateLine(index, "rate", event.target.value)} /></Field>{showDiscount && <Field label="Discount %"><input type="number" min="0" max="100" step="0.01" value={line.discount_percent} onChange={(event) => updateLine(index, "discount_percent", event.target.value)} /></Field>}{taxLevel === "ITEM" && <Field label="GST"><TaxCodeSelect value={line.tax_code_id} onChange={(val) => updateLine(index, "tax_code_id", val)} taxCodes={taxCodes} taxType="GST" /></Field>}<Field label="TDS"><TaxCodeSelect value={line.tds_tax_id} onChange={(val) => updateLine(index, "tds_tax_id", val)} taxCodes={taxCodes} taxType="TDS" /></Field></div><button type="button" className="remove-line" aria-label="Remove line" onClick={() => removeLine(index)}><Icon name="close" size={16} /></button></div>; })}
  </div>;
}

function TaxCodeSelect({ value: selectedValue, onChange, taxCodes, taxType }: {
  value: string; onChange: (value: string) => void; taxCodes: Row[]; taxType: "GST" | "TDS" | "TCS";
}) {
  return <select value={selectedValue} onChange={(event) => onChange(event.target.value)}>
    <option value="">No {taxType} code</option>
    {taxCodes.filter((taxCode) => taxCode.tax_type === taxType && taxCode.is_active !== false).map((taxCode) => <option key={taxCode.id} value={taxCode.id}>{value(taxCode, "code")} · {value(taxCode, "rate_percent")}%</option>)}
  </select>;
}

function TotalsPreview({ subtotal, adjustment }: { subtotal: number; adjustment: number }) {
  return <div className="totals-preview"><span>Subtotal <strong>{money(subtotal)}</strong></span>{adjustment !== 0 && <span>Adjustment <strong>{money(adjustment)}</strong></span>}<span className="totals-estimate">Estimated before tax <strong>{money(Math.max(0, subtotal + adjustment))}</strong></span><small>Final tax and total are computed by the API.</small></div>;
}

function Field({ label, required, wide, children }: { label: string; required?: boolean; wide?: boolean; children: ReactNode }) {
  return <label className={`form-field ${wide ? "field-wide" : ""}`}><span>{label}{required && <i>*</i>}</span>{children}</label>;
}

function FormFooter({ busy, submit }: { busy: boolean; submit: string }) {
  return <div className="form-footer"><span>Required fields are marked with <i>*</i></span><button className="button button-primary" type="submit" disabled={busy}>{busy && <span className="button-loader" />}{busy ? "Saving…" : submit}<Icon name="arrow" size={15} /></button></div>;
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
    unit: "Unit", account: "Account", tax: "Tax code",
  };
  return labels[master] ?? "Record";
}

function modalTitle(kind: Exclude<ModalKind, null>) {
  const titles: Record<Exclude<ModalKind, null>, string> = {
    shop: "Create your shop", item: "Add a goods item", vendor: "Add a vendor",
    order: "New purchase order", receive: "Receive stock", bill: "Create a vendor bill",
    payment: "Record a payment", "apply-credit": "Apply vendor credit",
    credit: "Create vendor credit", address: "Add delivery address",
    "master-category": "Add category", "master-brand": "Add brand",
    "master-manufacturer": "Add manufacturer", "master-unit": "Add unit",
    "master-account": "Add account", "master-tax": "Add tax code",
  };
  return titles[kind];
}

function modalSubtitle(kind: Exclude<ModalKind, null>) {
  const subtitles: Record<Exclude<ModalKind, null>, string> = {
    shop: "Set up a shop to begin your inventory workflow.", item: "Add the goods you purchase and track in stock.",
    vendor: "Keep supplier details ready for your next order.", order: "Start a draft. You can send it when it's ready.",
    receive: "Log the quantities that arrived in this delivery.", bill: "Create a draft invoice from a purchase order.",
    payment: "Apply a payment to a vendor bill.", "apply-credit": "Reduce a bill balance using an available credit.",
    credit: "Create and open a credit for this vendor.", address: "Save a reusable shop delivery location.",
    "master-category": "Organize goods with shop-specific categories.", "master-brand": "Add a brand to your shop's item directory.",
    "master-manufacturer": "Add a manufacturer to your item directory.", "master-unit": "Create a reusable item unit.",
    "master-account": "Add a chart-of-accounts entry for this shop.", "master-tax": "Configure a GST, TDS, or TCS tax code.",
  };
  return subtitles[kind];
}

export default App;
