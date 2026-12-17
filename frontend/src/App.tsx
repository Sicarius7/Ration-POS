import { FormEvent, useCallback, useEffect, useMemo, useState } from "react";

import {
  api,
  type Customer,
  type HeldBill,
  type Invoice,
  type Product,
  type ProductUnit,
  type Supplier,
} from "./api";
import { useBarcodeScanner } from "./useBarcodeScanner";

type View = "pos" | "product-add" | "stock-in" | "product-list" | "customers" | "alerts";
type CartLine = {
  product: Product;
  unit: ProductUnit;
  quantity: number;
  discount: number;
};
type Alert = Record<string, string | number | null>;

const UNIT_OPTIONS = ["piece", "packet", "box", "bag", "dozen", "g", "kg", "ml", "l", "bottle"];
const isFractionalUnit = (unit: string) => ["g", "kg", "ml", "l"].includes(unit.toLowerCase());
const cartKey = (line: Pick<CartLine, "product" | "unit">) =>
  `${line.product.id}-${line.unit.id}`;
const VIEW_PATHS: Record<View, string> = {
  pos: "/pos",
  "product-add": "/inventory/add",
  "stock-in": "/inventory/stock-in",
  "product-list": "/inventory",
  customers: "/customers",
  alerts: "/alerts",
};
const currentView = (): View => {
  const view = (Object.entries(VIEW_PATHS) as Array<[View, string]>).find(
    ([, path]) => path === window.location.pathname,
  )?.[0];
  return view ?? "pos";
};

const money = (value: number | string) =>
  new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR" }).format(
    Number(value) || 0,
  );

export default function App() {
  const [view, setView] = useState<View>(currentView);
  const [products, setProducts] = useState<Product[]>([]);
  const [suppliers, setSuppliers] = useState<Supplier[]>([]);
  const [customers, setCustomers] = useState<Customer[]>([]);
  const [cart, setCart] = useState<CartLine[]>([]);
  const [search, setSearch] = useState("");
  const [matches, setMatches] = useState<Product[]>([]);
  const [heldBills, setHeldBills] = useState<HeldBill[]>([]);
  const [invoiceId, setInvoiceId] = useState<number | null>(null);
  const [customerId, setCustomerId] = useState<number | null>(null);
  const [historyCustomerId, setHistoryCustomerId] = useState<number | null>(null);
  const [customerHistory, setCustomerHistory] = useState<Invoice[] | null>(null);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [modal, setModal] = useState<"quick-add" | "payment" | "stock" | null>(null);
  const [editingProduct, setEditingProduct] = useState<Product | null>(null);
  const [lastInvoice, setLastInvoice] = useState<Invoice | null>(null);
  const [cash, setCash] = useState("0");
  const [upi, setUpi] = useState("0");
  const [card, setCard] = useState("0");
  const [lowAlerts, setLowAlerts] = useState<Alert[]>([]);
  const [expiryAlerts, setExpiryAlerts] = useState<Alert[]>([]);
  const [selectedProduct, setSelectedProduct] = useState<number | null>(null);
  const [stockMrp, setStockMrp] = useState("");
  const [perUnitDiscountPercent, setPerUnitDiscountPercent] = useState("0");
  const [productBarcode, setProductBarcode] = useState("");
  const [baseUnit, setBaseUnit] = useState("piece");

  const navigate = useCallback((next: View) => {
    if (window.location.pathname !== VIEW_PATHS[next]) {
      window.history.pushState({}, "", VIEW_PATHS[next]);
    }
    setView(next);
    setError("");
    setMessage("");
  }, []);

  useEffect(() => {
    const onPopState = () => setView(currentView());
    window.addEventListener("popstate", onPopState);
    return () => window.removeEventListener("popstate", onPopState);
  }, []);

  const loadProducts = useCallback(async () => {
    const result = await api.products();
    setProducts(result);
  }, []);

  const loadHeld = useCallback(async () => {
    setHeldBills(await api.heldBills());
  }, []);

  useEffect(() => {
    Promise.all([
      loadProducts(),
      api.suppliers().then(setSuppliers),
      api.customers().then(setCustomers),
    ]).catch((reason: Error) => setError(reason.message));
  }, [loadProducts]);

  useEffect(() => {
    if (historyCustomerId === null) {
      setCustomerHistory(null);
      return;
    }
    let cancelled = false;
    setCustomerHistory(null);
    api.customerHistory(historyCustomerId)
      .then((history) => {
        if (!cancelled) setCustomerHistory(history);
      })
      .catch((reason: Error) => {
        if (!cancelled) setError(reason.message);
      });
    return () => {
      cancelled = true;
    };
  }, [historyCustomerId]);

  useEffect(() => {
    if (!search.trim()) {
      setMatches([]);
      return;
    }
    const timer = window.setTimeout(() => {
      api.products(search)
        .then(setMatches)
        .catch((reason: Error) => setError(reason.message));
    }, 140);
    return () => window.clearTimeout(timer);
  }, [search]);

  useEffect(() => {
    if (view === "pos") loadHeld().catch((reason: Error) => setError(reason.message));
    if (view === "alerts") {
      Promise.all([api.lowStock(), api.expiring()])
        .then(([low, expiry]) => {
          setLowAlerts(low as Alert[]);
          setExpiryAlerts(expiry as Alert[]);
        })
        .catch((reason: Error) => setError(reason.message));
    }
  }, [view, loadHeld]);

  const total = useMemo(
    () =>
      cart.reduce((sum, line) => {
        const gross = Number(line.unit.selling_price) * line.quantity;
        return sum + gross * (1 - line.discount / 100);
      }, 0),
    [cart],
  );

  const addProduct = useCallback((product: Product, unit?: ProductUnit) => {
    const selectedUnit = unit ?? product.units.find((candidate) => candidate.is_base);
    if (!selectedUnit) {
      setError(`${product.name} has no sale unit configured`);
      return;
    }
    setCart((current) => {
      const key = `${product.id}-${selectedUnit.id}`;
      const existing = current.find((line) => cartKey(line) === key);
      if (existing) {
        return current.map((line) =>
          cartKey(line) === key ? { ...line, quantity: line.quantity + 1 } : line,
        );
      }
      return [
        ...current,
        {
          product,
          unit: selectedUnit,
          quantity: 1,
          discount: Number(selectedUnit.default_discount_percent) || 0,
        },
      ];
    });
    setSearch("");
    setMatches([]);
  }, []);

  const scanBarcode = useCallback(
    async (barcode: string) => {
      try {
        const exact = products.find((product) => product.barcode === barcode);
        const found = exact ?? (await api.products(barcode)).find((product) => product.barcode === barcode);
        if (!found) {
          setError(`No product found for barcode ${barcode}`);
          setSearch("");
          return;
        }
        addProduct(found);
        setError("");
      } catch (reason) {
        setError((reason as Error).message);
      }
    },
    [addProduct, products],
  );
  useBarcodeScanner(scanBarcode, view === "pos" && modal === null);

  useEffect(() => {
    const onShortcut = (event: KeyboardEvent) => {
      if (event.key === "F2") {
        event.preventDefault();
        document.getElementById("pos-search")?.focus();
      }
      if (event.key === "F4" && view === "pos" && cart.length) {
        event.preventDefault();
        void holdBill();
      }
      if (event.key === "F6" && view === "pos") {
        event.preventDefault();
        setModal("quick-add");
      }
      if (event.key === "F10" && view === "pos" && cart.length) {
        event.preventDefault();
        setCash(total.toFixed(2));
        setUpi("0");
        setCard("0");
        setModal("payment");
      }
    };
    window.addEventListener("keydown", onShortcut);
    return () => window.removeEventListener("keydown", onShortcut);
  });

  const holdBill = async () => {
    if (!cart.length) return;
    try {
      const result = await api.checkout({
        invoice_id: invoiceId,
        customer_id: customerId,
        status: "ON_HOLD",
        items: cart.map((line) => ({
          product_id: line.product.id,
          unit_id: line.unit.id,
          quantity: line.quantity,
          discount_percent: line.discount,
        })),
        payments: [],
      });
      setCart([]);
      setInvoiceId(null);
      setCustomerId(null);
      setMessage(`Bill ${result.invoice_number} held`);
      await loadHeld();
    } catch (reason) {
      setError((reason as Error).message);
    }
  };

  const resumeBill = (bill: HeldBill) => {
    setCart(
      bill.items.map((item) => {
        const product = products.find((candidate) => candidate.id === item.product_id);
        const unit = product?.units.find((candidate) => candidate.name === item.unit_name);
        return {
          product:
            product ??
            ({
              id: item.product_id,
              name: item.product_name,
              barcode: null,
              unit_type: "piece",
              is_loose_item: false,
              is_perishable: false,
              needs_review: false,
              is_active: true,
              gst_percent: "0",
              low_stock_threshold: "0",
              quantity_available: "0",
              units: [{
                id: -item.product_id,
                name: item.unit_name,
                conversion_factor_to_base: item.unit_factor_to_base,
                selling_price: item.unit_price,
                default_discount_percent: item.discount_percent,
                is_base: true,
              }],
            } satisfies Product),
          unit:
            unit ??
            product?.units[0] ?? {
              id: -item.product_id,
              name: item.unit_name,
              conversion_factor_to_base: item.unit_factor_to_base,
              selling_price: item.unit_price,
              default_discount_percent: item.discount_percent,
              is_base: true,
            },
          quantity: isFractionalUnit(unit?.name ?? item.unit_name)
            ? Number(item.quantity)
            : Math.max(1, Math.round(Number(item.quantity))),
          discount: Number(item.discount_percent),
        };
      }),
    );
    setInvoiceId(bill.id);
    setCustomerId(bill.customer_id);
    navigate("pos");
  };

  const completeSale = async (event?: FormEvent) => {
    event?.preventDefault();
    try {
      const payments = [
        { method: "CASH", amount: Number(cash) || 0 },
        { method: "UPI", amount: Number(upi) || 0 },
        { method: "CARD", amount: Number(card) || 0 },
      ]
        .filter((payment) => payment.amount > 0)
        .map((payment) => ({ ...payment, amount: payment.amount.toFixed(2) }));
      const result = await api.checkout({
        invoice_id: invoiceId,
        customer_id: customerId,
        status: "COMPLETED",
        items: cart.map((line) => ({
          product_id: line.product.id,
          unit_id: line.unit.id,
          quantity: line.quantity,
          discount_percent: line.discount,
        })),
        payments,
      });
      setLastInvoice(result);
      setCart([]);
      setInvoiceId(null);
      setCustomerId(null);
      setModal(null);
      setMessage(`Invoice ${result.invoice_number} completed`);
      await Promise.all([loadProducts(), loadHeld()]);
      window.setTimeout(() => window.print(), 100);
    } catch (reason) {
      setError((reason as Error).message);
    }
  };

  const quickAdd = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    try {
      const product = await api.createProduct({
        name: String(data.get("name")),
        base_unit: "piece",
        base_selling_price: Number(data.get("price")) || 0,
        units: [],
        gst_percent: Number(data.get("gst")) || 0,
        is_loose_item: data.get("loose") === "on",
        is_perishable: data.get("perishable") === "on",
        needs_review: true,
      });
      setProducts((current) => [...current, product]);
      addProduct(product);
      setModal(null);
      setMessage("Quick-add item created; review its stock details later");
    } catch (reason) {
      setError((reason as Error).message);
    }
  };

  const saveProduct = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const form = event.currentTarget;
    const data = new FormData(form);
    try {
      const product = await api.createProduct({
        name: String(data.get("name")),
        barcode: String(data.get("barcode") || "").trim() || null,
        base_unit: String(data.get("base_unit")),
        gst_percent: Number(data.get("gst")) || 0,
        low_stock_threshold: Number(data.get("threshold")) || 0,
        is_loose_item: data.get("loose") === "on",
        is_perishable: data.get("perishable") === "on",
      });
      setProducts((current) => [...current, product].sort((a, b) => a.name.localeCompare(b.name)));
      form.reset();
      setProductBarcode("");
      setBaseUnit("piece");
      setMessage("Product saved");
    } catch (reason) {
      setError((reason as Error).message);
    }
  };

  const saveProductDetails = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!editingProduct) return;
    const data = new FormData(event.currentTarget);
    try {
      const updatedProduct = await api.updateProduct(editingProduct.id, {
        name: String(data.get("name")),
        barcode: String(data.get("barcode") || "").trim() || null,
        gst_percent: Number(data.get("gst")) || 0,
        low_stock_threshold: Number(data.get("threshold")) || 0,
        is_loose_item: data.get("loose") === "on",
        is_perishable: data.get("perishable") === "on",
        needs_review: data.get("needs_review") === "on",
      });
      setProducts((current) =>
        current.map((product) => product.id === updatedProduct.id ? updatedProduct : product),
      );
      setEditingProduct(null);
      setMessage("Product details updated");
    } catch (reason) {
      setError((reason as Error).message);
    }
  };

  const saveBatch = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!selectedProduct) return;
    const form = event.currentTarget;
    const data = new FormData(form);
    try {
      await api.addBatch(selectedProduct, {
        supplier_id: data.get("supplier") ? Number(data.get("supplier")) : null,
        batch_number: String(data.get("batch") || "") || null,
        expiry_date: String(data.get("expiry") || "") || null,
        mrp: Number(data.get("mrp")) || 0,
        per_unit_discount_percent: Number(data.get("per_unit_discount_percent")) || 0,
        purchase_price: Number(data.get("purchase")) || 0,
        quantity: Number(data.get("quantity")) || 0,
      });
      form.reset();
      setStockMrp("");
      setPerUnitDiscountPercent("0");
      await loadProducts();
      setMessage("Stock batch added");
    } catch (reason) {
      setError((reason as Error).message);
    }
  };

  const adjustStock = async (product: Product) => {
    try {
      const batches = await api.batches(product.id);
      const quantityDelta = window.prompt(`Quantity change for ${product.name} (negative to remove):`);
      if (quantityDelta === null) return;
      const amount = Number(quantityDelta);
      if (!Number.isFinite(amount) || amount === 0 || !batches.length) {
        throw new Error("Enter a non-zero quantity and make sure the product has a stock batch");
      }
      const reason = window.prompt("Reason for adjustment:")?.trim();
      if (!reason) return;
      await api.adjustStock({
        batch_id: batches[0].id,
        quantity_delta: amount,
        reason,
      });
      await loadProducts();
      setMessage("Stock adjusted");
    } catch (reason) {
      setError((reason as Error).message);
    }
  };

  const makeBarcode = async (product: Product) => {
    try {
      const result = await api.barcode(product.id);
      await loadProducts();
      const printWindow = window.open("", "_blank", "width=420,height=300");
      if (!printWindow) throw new Error("Allow pop-ups to print the barcode label");
      printWindow.document.title = "Barcode label";
      const style = printWindow.document.createElement("style");
      style.textContent = "body{font-family:Arial;text-align:center;padding:24px}";
      printWindow.document.head.append(style);
      const svgDocument = new DOMParser().parseFromString(result.svg, "image/svg+xml");
      printWindow.document.body.append(
        printWindow.document.importNode(svgDocument.documentElement, true),
      );
      const name = printWindow.document.createElement("div");
      name.textContent = product.name;
      printWindow.document.body.append(name);
      printWindow.focus();
      printWindow.print();
    } catch (reason) {
      setError((reason as Error).message);
    }
  };

  const createSupplier = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const form = event.currentTarget;
    const data = new FormData(form);
    try {
      const supplier = await api.createSupplier({
        name: String(data.get("name")),
        phone: String(data.get("phone") || ""),
      });
      setSuppliers((current) => [...current, supplier]);
      form.reset();
      setMessage("Supplier saved");
    } catch (reason) {
      setError((reason as Error).message);
    }
  };

  const createCustomer = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const form = event.currentTarget;
    const data = new FormData(form);
    try {
      const customer = await api.createCustomer({
        name: String(data.get("name")),
        phone: String(data.get("phone") || "").trim() || null,
      });
      setCustomers((current) =>
        [...current, customer].sort((a, b) => a.name.localeCompare(b.name)),
      );
      form.reset();
      setHistoryCustomerId(customer.id);
      setMessage("Customer saved");
    } catch (reason) {
      setError((reason as Error).message);
    }
  };

  const addLooseByAmount = (line: CartLine) => {
    const amount = window.prompt(`Enter rupee amount for ${line.product.name}:`);
    if (!amount) return;
    const value = Number(amount);
    const price = Number(line.unit.selling_price);
    if (!Number.isFinite(value) || value <= 0 || price <= 0) {
      setError("Enter a valid amount and ensure the item has a selling price");
      return;
    }
    setCart((current) =>
      current.map((item) =>
        cartKey(item) === cartKey(line)
          ? { ...item, quantity: Math.round((value / price) * 1000) / 1000 }
          : item,
      ),
    );
  };

  const calculatedRetailPrice =
    stockMrp === ""
      ? ""
      : (Number(stockMrp) * (1 - Number(perUnitDiscountPercent) / 100)).toFixed(2);
  const historyCustomer = customers.find((customer) => customer.id === historyCustomerId) ?? null;

  return (
    <>
      <div className="app-shell">
        <aside className="sidebar">
          <div className="brand">Daily Basket</div>
          {([
            ["pos", "Billing"],
            ["product-add", "Add product"],
            ["stock-in", "Stock in"],
            ["product-list", "Products"],
            ["customers", "Customers"],
            ["alerts", "Alerts"],
          ] as const).map(([item, label]) => (
            <button
              className={`nav-item ${view === item ? "active" : ""}`}
              key={item}
              onClick={() => navigate(item)}
            >
              {label}
            </button>
          ))}
        </aside>
        <main className="main">
          <header className="topline">
            <div>
              <h1>
                {{
                  pos: "Counter billing",
                  "product-add": "Add product",
                  "stock-in": "Stock in",
                  "product-list": "Product list",
                  customers: "Customers & history",
                  alerts: "Stock alerts",
                }[view]}
              </h1>
              <div className="muted">
                {view === "pos"
                  ? "Scan, search, or add an item · F2 search · F4 hold · F6 quick add · F10 pay"
                  : view === "product-add"
                    ? "Create product details and its base inventory unit"
                    : view === "stock-in"
                      ? "Record incoming stock by its base inventory unit"
                      : view === "product-list"
                        ? "Browse products, available stock, and sale prices"
                        : view === "customers"
                          ? "Manage customer records and review completed purchases"
                          : "Review low inventory and supplier-linked upcoming expiry"}
              </div>
            </div>
            <span className="badge">Local POS</span>
          </header>
          {error && <div className="notice error">{error}</div>}
          {message && <div className="notice">{message}</div>}

          {view === "pos" && (
            <div className="grid">
              <section className="panel">
                <div className="row">
                  <input
                    id="pos-search"
                    className="search"
                    placeholder="Scan barcode or search item name"
                    value={search}
                    onChange={(event) => setSearch(event.target.value)}
                    onKeyDown={(event) => {
                      if (event.key === "Enter" && matches.length === 1) {
                        event.preventDefault();
                        addProduct(matches[0]);
                      }
                    }}
                    autoFocus
                  />
                  <button className="button secondary" onClick={() => setModal("quick-add")}>
                    Quick add
                  </button>
                </div>
                {!!matches.length && (
                  <div className="suggestions">
                    {matches.slice(0, 6).map((product) => (
                      <button className="suggestion" key={product.id} onClick={() => addProduct(product)}>
                        <span>{product.name}</span>
                        <span>{money(product.units.find((unit) => unit.is_base)?.selling_price ?? 0)}</span>
                      </button>
                    ))}
                  </div>
                )}
                <label className="field">Customer (optional)
                  <select
                    value={customerId ?? ""}
                    onChange={(event) => setCustomerId(Number(event.target.value) || null)}
                  >
                    <option value="">Walk-in customer</option>
                    {customers.map((customer) => (
                      <option key={customer.id} value={customer.id}>
                        {customer.name}{customer.phone ? ` · ${customer.phone}` : ""}
                      </option>
                    ))}
                  </select>
                </label>
                <h2>Current bill {invoiceId ? <span className="badge">Resumed</span> : null}</h2>
                {cart.length === 0 ? (
                  <p className="muted">No items yet. Scan a product barcode or use search.</p>
                ) : (
                  cart.map((line) => (
                    <div className="cart-line" key={cartKey(line)}>
                      <div>
                        <strong>{line.product.name}</strong>
                        <div className="muted">
                          {money(line.unit.selling_price)} / {line.unit.name}
                        </div>
                        {line.product.is_loose_item && isFractionalUnit(line.unit.name) && (
                          <button
                            className="button secondary"
                            onClick={() => addLooseByAmount(line)}
                            style={{ marginTop: 6, padding: "5px 8px" }}
                          >
                            Enter ₹ amount
                          </button>
                        )}
                      </div>
                      <select
                        aria-label={`Sale unit for ${line.product.name}`}
                        value={line.unit.id}
                        onChange={(event) => {
                          const nextUnit = line.product.units.find(
                            (unit) => unit.id === Number(event.target.value),
                          );
                          if (!nextUnit) return;
                          const nextQuantity = isFractionalUnit(nextUnit.name)
                            ? line.quantity
                            : Math.max(1, Math.round(line.quantity));
                          setCart((current) => {
                            const nextKey = `${line.product.id}-${nextUnit.id}`;
                            const existing = current.find((item) => cartKey(item) === nextKey);
                            if (existing && nextKey !== cartKey(line)) {
                              return current
                                .map((item) =>
                                  cartKey(item) === nextKey
                                    ? { ...item, quantity: item.quantity + nextQuantity }
                                    : item,
                                )
                                .filter((item) => cartKey(item) !== cartKey(line));
                            }
                            return current.map((item) =>
                              cartKey(item) === cartKey(line)
                                ? { ...item, unit: nextUnit, quantity: nextQuantity }
                                : item,
                            );
                          });
                        }}
                      >
                        {line.product.units.map((unit) => (
                          <option key={unit.id} value={unit.id}>{unit.name}</option>
                        ))}
                      </select>
                      <label className="cart-input">
                        <span>Quantity ({line.unit.name})</span>
                        <input
                          type="number"
                          aria-label={`Quantity for ${line.product.name}`}
                          min={isFractionalUnit(line.unit.name) ? "0.001" : "1"}
                          step={isFractionalUnit(line.unit.name) ? "0.001" : "1"}
                          value={line.quantity}
                          onChange={(event) => {
                            const quantity = Number(event.target.value) || 0;
                            setCart((current) =>
                              current.map((item) =>
                                cartKey(item) === cartKey(line)
                                  ? {
                                      ...item,
                                      quantity: isFractionalUnit(line.unit.name)
                                        ? quantity
                                        : Math.round(quantity),
                                    }
                                  : item,
                              ),
                            );
                          }}
                        />
                      </label>
                      <label className="cart-input">
                        <span>Discount (%)</span>
                        <input
                          type="number"
                          aria-label={`Discount for ${line.product.name}`}
                          min="0"
                          max="100"
                          step="0.1"
                          value={line.discount}
                          onChange={(event) =>
                            setCart((current) =>
                              current.map((item) =>
                                cartKey(item) === cartKey(line)
                                  ? { ...item, discount: Number(event.target.value) || 0 }
                                  : item,
                              ),
                            )
                          }
                        />
                      </label>
                      <button
                        className="button danger"
                        aria-label={`Remove ${line.product.name}`}
                        onClick={() => setCart((current) => current.filter((item) => cartKey(item) !== cartKey(line)))}
                      >
                        ×
                      </button>
                    </div>
                  ))
                )}
              </section>
              <section className="panel">
                <h2>Bill summary</h2>
                <div className="total-row"><span>Items</span><strong>{cart.length}</strong></div>
                <div className="total-row grand-total"><span>Total</span><strong>{money(total)}</strong></div>
                <div className="row" style={{ marginTop: 18 }}>
                  <button className="button secondary" disabled={!cart.length} onClick={() => void holdBill()}>
                    Hold bill
                  </button>
                  <button
                    className="button"
                    disabled={!cart.length}
                    onClick={() => {
                      setCash(total.toFixed(2));
                      setUpi("0");
                      setCard("0");
                      setModal("payment");
                    }}
                  >
                    Pay & print
                  </button>
                </div>
                <h3 style={{ marginTop: 28 }}>Held bills</h3>
                {!heldBills.length && <p className="muted">No held bills</p>}
                {heldBills.map((bill) => (
                  <div className="alert-card" key={bill.id}>
                    <div className="row" style={{ justifyContent: "space-between" }}>
                      <div><strong>{bill.invoice_number}</strong><div className="muted">{bill.items.length} lines</div></div>
                      <button className="button secondary" onClick={() => resumeBill(bill)}>Resume</button>
                    </div>
                  </div>
                ))}
              </section>
            </div>
          )}

          {view === "product-add" && (
            <section className="panel">
              <form onSubmit={saveProduct}>
                <h2>Product details</h2>
                <label className="field">Product name (must be unique)
                  <input name="name" required maxLength={200} />
                </label>
                <label className="field">Barcode (optional; focus this field and scan, or type the code)
                  <div className="row">
                    <input
                      name="barcode"
                      maxLength={80}
                      autoComplete="off"
                      value={productBarcode}
                      onChange={(event) => setProductBarcode(event.target.value)}
                    />
                    <button
                      type="button"
                      className="button secondary"
                      onClick={() => {
                        const bytes = crypto.getRandomValues(new Uint8Array(6));
                        const code = Array.from(bytes, (byte) =>
                          byte.toString(16).padStart(2, "0"),
                        ).join("").toUpperCase();
                        setProductBarcode(`R${code}`);
                      }}
                    >
                      Generate Barcode
                    </button>
                  </div>
                </label>
                <label className="field">Base inventory unit
                  <select name="base_unit" value={baseUnit} onChange={(event) => setBaseUnit(event.target.value)}>
                    {UNIT_OPTIONS.map((unit) => <option key={unit}>{unit}</option>)}
                  </select>
                </label>
                <div className="row">
                  <label className="field">GST %<input name="gst" type="number" min="0" max="100" step="0.01" defaultValue="0" /></label>
                  <label className="field">Low-stock threshold ({baseUnit})<input name="threshold" type="number" min="0" step="0.001" defaultValue="0" /></label>
                </div>
                <label className="checkbox-row"><input type="checkbox" name="loose" /> Sold loose (allow entering a rupee amount at checkout)</label>
                <label className="checkbox-row"><input type="checkbox" name="perishable" /> Perishable (expiry date required on stock-in)</label>
                <button className="button">Save product</button>
              </form>
            </section>
          )}

          {view === "stock-in" && (
            <div className="grid">
              <section className="panel">
                <h2>Receive stock</h2>
                <p className="muted">Retail price is calculated from MRP and the per-unit discount percentage, then saved to the product. Stock quantity and purchase cost are recorded per base unit.</p>
                <form onSubmit={saveBatch}>
                  <label className="field">Product
                    <select
                      required
                      value={selectedProduct ?? ""}
                      onChange={(event) => {
                        setSelectedProduct(Number(event.target.value) || null);
                        setStockMrp("");
                        setPerUnitDiscountPercent("0");
                      }}
                    >
                      <option value="">Select product</option>
                      {products.map((product) => <option key={product.id} value={product.id}>{product.name} ({product.unit_type})</option>)}
                    </select>
                  </label>
                  <div className="row">
                    <label className="field">Quantity ({products.find((product) => product.id === selectedProduct)?.unit_type ?? "base unit"})
                      <input name="quantity" type="number" min="0.001" step="0.001" required />
                    </label>
                    <label className="field">Purchase cost per base unit (₹)
                      <input name="purchase" type="number" min="0" step="0.01" defaultValue="0" />
                    </label>
                  </div>
                  <div className="row">
                    <label className="field">MRP per base unit (₹)
                      <input
                        name="mrp"
                        type="number"
                        min="0.01"
                        step="0.01"
                        value={stockMrp}
                        onChange={(event) => setStockMrp(event.target.value)}
                        required
                      />
                    </label>
                    <label className="field">Product / per-unit discount (%)
                      <input
                        name="per_unit_discount_percent"
                        type="number"
                        min="0"
                        max="100"
                        step="0.01"
                        value={perUnitDiscountPercent}
                        onChange={(event) => setPerUnitDiscountPercent(event.target.value)}
                      />
                    </label>
                    <label className="field">Retail price (MRP − discount)
                      <input type="number" value={calculatedRetailPrice} disabled />
                    </label>
                    <label className="field">Batch # (optional)<input name="batch" /></label>
                  </div>
                  <div className="row">
                    <label className="field">Expiry (required for perishables)<input name="expiry" type="date" /></label>
                    <label className="field">Supplier (optional)
                      <select name="supplier">
                        <option value="">No supplier</option>
                        {suppliers.map((supplier) => <option key={supplier.id} value={supplier.id}>{supplier.name}</option>)}
                      </select>
                    </label>
                  </div>
                  <button className="button">Add stock batch</button>
                </form>
              </section>
              <section className="panel">
                <h2>Add supplier</h2>
                <form onSubmit={createSupplier}>
                  <label className="field">Supplier name<input name="name" required /></label>
                  <label className="field">Phone<input name="phone" type="tel" /></label>
                  <button className="button secondary">Save supplier</button>
                </form>
                <h3>Suppliers</h3>
                {suppliers.map((supplier) => (
                  <div className="alert-card" key={supplier.id}>
                    {supplier.name}<div className="muted">{supplier.phone || "No phone"}</div>
                  </div>
                ))}
              </section>
            </div>
          )}

          {view === "product-list" && (
            <section className="panel">
              <div className="row" style={{ justifyContent: "space-between" }}>
                <div><h2>Products</h2><p className="muted">Edit product details here; stock-in sets the base-unit retail price and records incoming stock.</p></div>
                <button className="button" onClick={() => navigate("product-add")}>Add product</button>
              </div>
              <div className="table-wrap">
                <table>
                  <thead><tr><th>Product</th><th>Barcode</th><th>Available</th><th>Sale units / retail price</th><th>GST</th><th>Actions</th></tr></thead>
                  <tbody>{products.map((product) => (
                    <tr key={product.id}>
                      <td>{product.name}{product.needs_review && <span className="badge" style={{ marginLeft: 6 }}>Review</span>}</td>
                      <td>{product.barcode || "—"}</td>
                      <td>{product.quantity_available} {product.unit_type}</td>
                      <td>{product.units.map((unit) => `${unit.name}: ${money(unit.selling_price)}`).join(" · ")}</td>
                      <td>{product.gst_percent}%</td>
                      <td><div className="row">
                        <button className="button secondary" onClick={() => setEditingProduct(product)}>Edit details</button>
                        <button className="button secondary" onClick={() => {
                          setSelectedProduct(product.id);
                          setStockMrp("");
                          setPerUnitDiscountPercent("0");
                          navigate("stock-in");
                        }}>Stock in</button>
                        <button className="button secondary" onClick={() => void adjustStock(product)}>Adjust</button>
                        {!product.barcode && <button className="button secondary" onClick={() => void makeBarcode(product)}>Generate Barcode</button>}
                        <button className="button danger" onClick={() => {
                          if (window.confirm(`Archive ${product.name}?`)) {
                            api.archiveProduct(product.id).then(loadProducts).catch((reason: Error) => setError(reason.message));
                          }
                        }}>Archive</button>
                      </div></td>
                    </tr>
                  ))}</tbody>
                </table>
              </div>
            </section>
          )}

          {view === "customers" && (
            <div className="grid">
              <section className="panel">
                <h2>Add customer</h2>
                <form onSubmit={createCustomer}>
                  <label className="field">Customer name
                    <input name="name" required maxLength={160} />
                  </label>
                  <label className="field">Phone (optional)
                    <input name="phone" type="tel" maxLength={20} />
                  </label>
                  <button className="button">Save customer</button>
                </form>
                <h2>Customers</h2>
                {!customers.length && <p className="muted">No customers saved yet.</p>}
                {customers.map((customer) => (
                  <div className="alert-card" key={customer.id}>
                    <div className="row" style={{ justifyContent: "space-between" }}>
                      <div>
                        <strong>{customer.name}</strong>
                        <div className="muted">{customer.phone || "No phone recorded"}</div>
                      </div>
                      <button
                        className="button secondary"
                        onClick={() => setHistoryCustomerId(customer.id)}
                      >
                        Purchase history
                      </button>
                    </div>
                  </div>
                ))}
              </section>
              <section className="panel">
                <h2>{historyCustomer ? `Purchase history: ${historyCustomer.name}` : "Purchase history"}</h2>
                {!historyCustomer && <p className="muted">Select a customer to review completed purchases.</p>}
                {historyCustomer && customerHistory === null && <p className="muted">Loading history…</p>}
                {historyCustomer && customerHistory?.length === 0 && (
                  <p className="muted">No completed purchases for this customer yet.</p>
                )}
                {customerHistory?.map((invoice) => (
                  <article className="alert-card" key={invoice.id}>
                    <div className="row" style={{ justifyContent: "space-between" }}>
                      <strong>{invoice.invoice_number}</strong>
                      <strong>{money(invoice.total)}</strong>
                    </div>
                    <div className="muted">
                      {new Date(invoice.completed_at ?? invoice.created_at).toLocaleString("en-IN")}
                    </div>
                    {invoice.items.map((item, index) => (
                      <div className="row" style={{ justifyContent: "space-between" }} key={`${invoice.id}-${index}`}>
                        <span>{item.product_name} × {item.quantity} {item.unit_name}</span>
                        <span>{money(item.line_total)}</span>
                      </div>
                    ))}
                  </article>
                ))}
              </section>
            </div>
          )}

          {view === "alerts" && (
            <div className="grid">
              <section className="panel">
                <h2>Low stock</h2>
                {!lowAlerts.length && <p className="muted">No low-stock products</p>}
                {lowAlerts.map((alert) => (
                  <div className="alert-card" key={String(alert.product_id)}>
                    <strong>{alert.product_name}</strong>
                    <div className="muted">Available: {alert.quantity_available} {alert.unit_type} · Alert at: {alert.threshold}</div>
                  </div>
                ))}
              </section>
              <section className="panel">
                <h2>Expiring soon</h2>
                {!expiryAlerts.length && <p className="muted">No upcoming expiries</p>}
                {expiryAlerts.map((alert) => (
                  <div className="alert-card" key={String(alert.batch_id)}>
                    <strong>{alert.product_name}</strong>
                    <div className="muted">Expiry: {alert.expiry_date} · Qty: {alert.quantity_available} {alert.unit_type}</div>
                    <div>{alert.supplier_name || "Supplier not recorded"} {alert.supplier_phone ? `· ${alert.supplier_phone}` : ""}</div>
                  </div>
                ))}
              </section>
            </div>
          )}
        </main>
      </div>

      {modal === "quick-add" && (
        <div className="modal-backdrop" onMouseDown={(event) => event.target === event.currentTarget && setModal(null)}>
          <div className="modal">
            <h2>Quick-add item</h2>
            <p className="muted">Create a temporary product and keep checkout moving. It will be marked for review.</p>
            <form onSubmit={quickAdd}>
              <label className="field">Name<input name="name" required autoFocus /></label>
              <label className="field">Selling price (₹)<input name="price" type="number" min="0" step="0.01" required /></label>
              <label className="field">GST %<input name="gst" type="number" min="0" max="100" step="0.01" defaultValue="0" /></label>
              <label className="field">Unit<input name="unit" defaultValue="piece" /></label>
              <label className="checkbox-row"><input type="checkbox" name="loose" /> Loose item</label>
              <label className="checkbox-row"><input type="checkbox" name="perishable" /> Perishable</label>
              <div className="row"><button className="button">Add to bill</button><button type="button" className="button secondary" onClick={() => setModal(null)}>Cancel</button></div>
            </form>
          </div>
        </div>
      )}

      {editingProduct && (
        <div className="modal-backdrop" onMouseDown={(event) => event.target === event.currentTarget && setEditingProduct(null)}>
          <div className="modal">
            <h2>Edit product details</h2>
            <form onSubmit={saveProductDetails}>
              <label className="field">Product name
                <input name="name" defaultValue={editingProduct.name} required maxLength={200} />
              </label>
              <label className="field">Barcode (optional)
                <input name="barcode" defaultValue={editingProduct.barcode ?? ""} maxLength={80} autoComplete="off" />
              </label>
              <div className="row">
                <label className="field">GST %
                  <input name="gst" type="number" min="0" max="100" step="0.01" defaultValue={editingProduct.gst_percent} />
                </label>
                <label className="field">Low-stock threshold ({editingProduct.unit_type})
                  <input name="threshold" type="number" min="0" step="0.001" defaultValue={editingProduct.low_stock_threshold} />
                </label>
              </div>
              <label className="checkbox-row"><input type="checkbox" name="loose" defaultChecked={editingProduct.is_loose_item} /> Sold loose</label>
              <label className="checkbox-row"><input type="checkbox" name="perishable" defaultChecked={editingProduct.is_perishable} /> Perishable</label>
              <label className="checkbox-row"><input type="checkbox" name="needs_review" defaultChecked={editingProduct.needs_review} /> Needs review</label>
              <div className="row">
                <button className="button">Save changes</button>
                <button type="button" className="button secondary" onClick={() => setEditingProduct(null)}>Cancel</button>
              </div>
            </form>
          </div>
        </div>
      )}

      {modal === "payment" && (
        <div className="modal-backdrop">
          <div className="modal">
            <h2>Split payment</h2>
            <p className="grand-total">Total: {money(total)}</p>
            <form onSubmit={(event) => void completeSale(event)}>
              <label className="field">Cash (₹)<input type="number" min="0" step="0.01" value={cash} onChange={(event) => setCash(event.target.value)} /></label>
              <label className="field">UPI (₹)<input type="number" min="0" step="0.01" value={upi} onChange={(event) => setUpi(event.target.value)} /></label>
              <label className="field">Card (₹)<input type="number" min="0" step="0.01" value={card} onChange={(event) => setCard(event.target.value)} /></label>
              <div className="row"><button className="button">Complete & print</button><button type="button" className="button secondary" onClick={() => setModal(null)}>Cancel</button></div>
            </form>
          </div>
        </div>
      )}

      {lastInvoice && (
        <div className="print-only">
          <h2>Daily Basket</h2>
          <p>Invoice {lastInvoice.invoice_number}</p>
          <p>{new Date(lastInvoice.created_at).toLocaleString("en-IN")}</p>
          <hr />
          {lastInvoice.items.map((item, index) => (
            <div className="receipt-line" key={`${item.product_id}-${index}`}>
              <span>{item.product_name} × {item.quantity} {item.unit_name}</span><span>{money(Number(item.line_total))}</span>
            </div>
          ))}
          <hr />
          <div className="receipt-line"><strong>Total</strong><strong>{money(lastInvoice.total)}</strong></div>
          <p>Thank you. Visit again!</p>
        </div>
      )}
    </>
  );
}
