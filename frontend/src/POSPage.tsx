import { useEffect, useMemo, useState, type KeyboardEvent } from "react";
import { api, json, limitDecimalPlaces, money, stepNumberInput, type Row } from "./api";
   import { formatLocalDate } from "./date";

type POSItem = {
  id: number;
  item_id: number;
  name: string;
  sku?: string;
  selling_price: number;
  gst_rate_percent: number;
  unit_abbreviation?: string;
  available: number;
  quantity: number;
};

type POSSale = Row & {
  lines?: Row[];
  payments?: Row[];
  returns?: Row[];
};

type ReturnDraft = { quantity: string; reason: string; otherReason: string; restock: boolean };
type UnlinkedReturnItem = POSItem & { reason: string; otherReason: string; restock: boolean };
type POSPageProps = {
  shopId: number;
  sales: Row[];
  returns: Row[];
  onRefresh: () => Promise<void>;
};

const today = () => formatLocalDate();
const roundMoney = (amount: number) => Math.round((amount + Number.EPSILON) * 100) / 100;
const asNumber = (value: unknown) => {
  const number = Number(value ?? 0);
  return Number.isFinite(number) ? number : 0;
};
const asSale = (row: Row): POSSale => row as POSSale;
const searchItems = (shopId: number, query: string) =>
  api<Row[]>(`/shops/${shopId}/pos/items?limit=30${query.trim() ? `&q=${encodeURIComponent(query.trim())}` : ""}`);

export default function POSPage({ shopId, sales, returns, onRefresh }: POSPageProps) {
  const [activeTab, setActiveTab] = useState<"checkout" | "saved" | "sales">("checkout");
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<Row[]>([]);
  const [cart, setCart] = useState<POSItem[]>([]);
  const [customerName, setCustomerName] = useState("");
  const [customerPhone, setCustomerPhone] = useState("");
  const [cashAmount, setCashAmount] = useState("");
  const [onlineAmount, setOnlineAmount] = useState("");
  const [editingSaleId, setEditingSaleId] = useState<number | null>(null);
  const [working, setWorking] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [returnSale, setReturnSale] = useState<POSSale | null>(null);
  const [returnDraft, setReturnDraft] = useState<Record<number, ReturnDraft>>({});
  const [showNoBillReturn, setShowNoBillReturn] = useState(false);
  const [noBillQuery, setNoBillQuery] = useState("");
  const [noBillResults, setNoBillResults] = useState<Row[]>([]);
  const [noBillCart, setNoBillCart] = useState<UnlinkedReturnItem[]>([]);
  const [paymentSale, setPaymentSale] = useState<POSSale | null>(null);
  const [paymentMethod, setPaymentMethod] = useState<"CASH" | "ONLINE">("CASH");
  const [paymentAmount, setPaymentAmount] = useState("");
  const [paymentReference, setPaymentReference] = useState("");

  const savedSales = useMemo(
    () => sales.map(asSale).filter((sale) => sale.status === "DRAFT"),
    [sales],
  );
  const completedSales = useMemo(
    () => sales.map(asSale).filter((sale) => sale.status === "COMPLETED"),
    [sales],
  );
  const lineSubtotal = (item: POSItem) => roundMoney(item.quantity * item.selling_price);
  const lineTax = (item: POSItem) => roundMoney(lineSubtotal(item) * item.gst_rate_percent / 100);
  const subtotal = cart.reduce((sum, item) => sum + lineSubtotal(item), 0);
  const tax = cart.reduce((sum, item) => sum + lineTax(item), 0);
  const total = roundMoney(subtotal + tax);
  const paid = roundMoney(asNumber(cashAmount) + asNumber(onlineAmount));
  const remaining = roundMoney(total - paid);

  useEffect(() => {
    let current = true;
    const timer = window.setTimeout(() => {
      void searchItems(shopId, query)
        .then((rows) => {
          if (current) setResults(rows);
        })
        .catch((caught: unknown) => {
          if (current) setError(caught instanceof Error ? caught.message : "Could not search items");
        });
    }, query ? 180 : 0);
    return () => {
      current = false;
      window.clearTimeout(timer);
    };
  }, [query, shopId]);

  useEffect(() => {
    if (!showNoBillReturn) return;
    let current = true;
    const timer = window.setTimeout(() => {
      void searchItems(shopId, noBillQuery)
        .then((rows) => {
          if (current) setNoBillResults(rows.filter((row) => row.is_returnable === true));
        })
        .catch((caught: unknown) => {
          if (current) setError(caught instanceof Error ? caught.message : "Could not search return items");
        });
    }, noBillQuery ? 180 : 0);
    return () => {
      current = false;
      window.clearTimeout(timer);
    };
  }, [noBillQuery, shopId, showNoBillReturn]);

  const clearBasket = () => {
    setCart([]);
    setCustomerName("");
    setCustomerPhone("");
    setCashAmount("");
    setOnlineAmount("");
    setEditingSaleId(null);
  };

  const addItem = (row: Row) => {
    setError("");
    const id = Number(row.item_id ?? row.id);
    const available = asNumber(row.available);
    setCart((previous) => {
      const existing = previous.find((item) => item.item_id === id);
      if (existing) {
        if (existing.quantity + 1 > available) {
          setError(`Only ${available} ${row.unit_abbreviation ?? ""} available for ${row.name}.`.trim());
          return previous;
        }
        return previous.map((item) =>
          item.item_id === id ? { ...item, quantity: item.quantity + 1, available } : item,
        );
      }
      if (available <= 0) {
        setError(`${row.name} is out of stock.`);
        return previous;
      }
      return [
        ...previous,
        {
          id,
          item_id: id,
          name: String(row.name ?? "Item"),
          sku: row.sku ? String(row.sku) : undefined,
          selling_price: asNumber(row.selling_price),
          gst_rate_percent: asNumber(row.gst_rate_percent),
          unit_abbreviation: row.unit_abbreviation ? String(row.unit_abbreviation) : undefined,
          available,
          quantity: 1,
        },
      ];
    });
    setQuery("");
    setActiveTab("checkout");
  };

  const searchKeyDown = (event: KeyboardEvent<HTMLInputElement>) => {
    if (event.key !== "Enter") return;
    event.preventDefault();
    const scannedValue = query.trim();
    if (!scannedValue) return;
    setError("");
    void searchItems(shopId, scannedValue)
      .then((rows) => {
        setResults(rows);
        if (rows.length) addItem(rows[0]);
        else setError("No product matches this barcode or search.");
      })
      .catch((caught: unknown) => {
        setError(caught instanceof Error ? caught.message : "Could not search items");
      });
  };

  const setQuantity = (itemId: number, nextQuantity: number) => {
    setCart((previous) => previous.map((item) =>
      item.item_id === itemId ? { ...item, quantity: nextQuantity } : item,
    ));
  };

  const salePayload = () => ({
    sale_date: today(),
    customer_name: customerName.trim() || null,
    customer_phone: customerPhone.trim() || null,
    lines: cart.map((item) => ({ item_id: item.item_id, quantity: item.quantity })),
  });

  const saveOrder = async () => {
    if (!cart.length) return;
    setWorking(true);
    setError("");
    setMessage("");
    try {
      const path = `/shops/${shopId}/pos/sales${editingSaleId ? `/${editingSaleId}` : ""}`;
      await api<Row>(path, json(editingSaleId ? "PUT" : "POST", salePayload()));
      await onRefresh();
      clearBasket();
      setActiveTab("checkout");
      setMessage("Order saved. You can serve the next customer.");
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Could not save this order");
    } finally {
      setWorking(false);
    }
  };

  const completeSale = async () => {
    if (!cart.length || paid > total) return;
    setWorking(true);
    setError("");
    setMessage("");
    let saleId = editingSaleId;
    const salesPath = `/shops/${shopId}/pos/sales`;
    const finishCompletedSale = async (saleNumber: unknown) => {
      clearBasket();
      setMessage(`Sale ${String(saleNumber ?? "")} completed.`);
      try {
        await onRefresh();
      } catch (caught) {
        setError(caught instanceof Error
          ? `Sale completed, but the workspace could not refresh: ${caught.message}`
          : "Sale completed, but the workspace could not refresh.");
      }
    };
    try {
      if (saleId) {
        const existing = await api<POSSale>(`${salesPath}/${saleId}`);
        if (existing.status === "COMPLETED") {
          await finishCompletedSale(existing.sale_number);
          return;
        }
      }

      const saved = await api<POSSale>(
        `${salesPath}${saleId ? `/${saleId}` : ""}`,
        json(saleId ? "PUT" : "POST", salePayload()),
      );
      saleId = Number(saved.id);
      setEditingSaleId(saleId);
      const payments = [
        ...(asNumber(cashAmount) > 0 ? [{ method: "CASH", amount: asNumber(cashAmount) }] : []),
        ...(asNumber(onlineAmount) > 0 ? [{ method: "ONLINE", amount: asNumber(onlineAmount) }] : []),
      ];
      const completed = await api<POSSale>(
        `${salesPath}/${saleId}/complete`,
        json("POST", { payments }),
      );
      await finishCompletedSale(completed.sale_number);
    } catch (caught) {
      const message = caught instanceof Error ? caught.message : "Could not complete this sale";
      if (saleId) {
        try {
          const current = await api<POSSale>(`${salesPath}/${saleId}`);
          if (current.status === "COMPLETED") {
            await finishCompletedSale(current.sale_number);
            return;
          }
        } catch (verificationError) {
          const detail = verificationError instanceof Error
            ? verificationError.message
            : "unknown error";
          setError(`${message}. Could not verify whether the sale completed: ${detail}`);
          return;
        }
      }
      setError(message);
    } finally {
      setWorking(false);
    }
  };

  const resumeSale = (sale: POSSale) => {
    setError("");
    setMessage("");
    setEditingSaleId(Number(sale.id));
    setCustomerName(String(sale.customer_name ?? ""));
    setCustomerPhone(String(sale.customer_phone ?? ""));
    setCashAmount("");
    setOnlineAmount("");
    setCart((sale.lines ?? []).map((line) => ({
      id: Number(line.item_id),
      item_id: Number(line.item_id),
      name: String(line.name ?? "Item"),
      sku: line.sku ? String(line.sku) : undefined,
      selling_price: asNumber(line.rate),
      gst_rate_percent: asNumber(line.gst_rate_percent),
      unit_abbreviation: line.unit_abbreviation ? String(line.unit_abbreviation) : undefined,
      available: asNumber(line.available),
      quantity: asNumber(line.quantity),
    })));
    setActiveTab("checkout");
  };

  const openReturn = (sale: POSSale) => {
    setReturnSale(sale);
    setReturnDraft(Object.fromEntries((sale.lines ?? []).map((line) => [
      Number(line.id),
      { quantity: "", reason: "", otherReason: "", restock: true },
    ])));
    setError("");
    setMessage("");
  };

  const saveReturn = async () => {
    if (!returnSale) return;
    const lines = (returnSale.lines ?? []).flatMap((line) => {
      const draft = returnDraft[Number(line.id)];
      const quantity = asNumber(draft?.quantity);
      if (quantity <= 0) return [];
      return [{
        sale_item_id: Number(line.id),
        quantity,
        reason: draft.reason === "Other" ? draft.otherReason.trim() : draft.reason,
        restock: draft.restock,
      }];
    });
    if (!lines.length || lines.some((line) => !line.reason)) {
      setError("Choose at least one item and enter a reason for each return.");
      return;
    }
    setWorking(true);
    setError("");
    try {
      const result = await api<Row>(
        `/shops/${shopId}/pos/sales/${returnSale.id}/returns`,
        json("POST", { return_date: today(), lines }),
      );
      setReturnSale(null);
      await onRefresh();
      setMessage(
        asNumber(result.refund_amount) > 0
          ? `Return recorded. Refund ${money(result.refund_amount)} in cash.`
          : `Return recorded. ${money(result.balance_adjusted)} removed from the amount due.`,
      );
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Could not record this return");
    } finally {
      setWorking(false);
    }
  };

  const openNoBillReturn = () => {
    setNoBillCart([]);
    setNoBillQuery("");
    setNoBillResults([]);
    setShowNoBillReturn(true);
    setError("");
    setMessage("");
  };

  const addNoBillItem = (row: Row) => {
    const itemId = Number(row.item_id ?? row.id);
    setNoBillCart((previous) => {
      const existing = previous.find((item) => item.item_id === itemId);
      if (existing) {
        return previous.map((item) =>
          item.item_id === itemId ? { ...item, quantity: item.quantity + 1 } : item,
        );
      }
      return [
        ...previous,
        {
          id: itemId,
          item_id: itemId,
          name: String(row.name ?? "Item"),
          sku: row.sku ? String(row.sku) : undefined,
          selling_price: asNumber(row.selling_price),
          gst_rate_percent: asNumber(row.gst_rate_percent),
          unit_abbreviation: row.unit_abbreviation ? String(row.unit_abbreviation) : undefined,
          available: asNumber(row.available),
          quantity: 1,
          reason: "",
          otherReason: "",
          restock: true,
        },
      ];
    });
    setNoBillQuery("");
  };

  const saveNoBillReturn = async () => {
    if (!noBillCart.length || noBillCart.some((item) =>
      !item.reason || (item.reason === "Other" && !item.otherReason.trim())
    )) {
      setError("Choose a reason for each returned item.");
      return;
    }
    setWorking(true);
    setError("");
    try {
      const result = await api<Row>(
        `/shops/${shopId}/pos/returns`,
        json("POST", {
          return_date: today(),
          lines: noBillCart.map((item) => ({
            item_id: item.item_id,
            quantity: item.quantity,
            reason: item.reason === "Other" ? item.otherReason.trim() : item.reason,
            restock: item.restock,
          })),
        }),
      );
      setShowNoBillReturn(false);
      await onRefresh();
      setMessage(`No-bill return recorded. Cash refund: ${money(result.refund_amount)}.`);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Could not record this return");
    } finally {
      setWorking(false);
    }
  };

  const openPayment = (sale: POSSale) => {
    setPaymentSale(sale);
    setPaymentAmount(String(sale.balance_due ?? ""));
    setPaymentMethod("CASH");
    setPaymentReference("");
    setError("");
  };

  const collectPayment = async () => {
    if (!paymentSale || asNumber(paymentAmount) <= 0) return;
    setWorking(true);
    setError("");
    try {
      await api(
        `/shops/${shopId}/pos/sales/${paymentSale.id}/payments`,
        json("POST", {
          method: paymentMethod,
          amount: asNumber(paymentAmount),
          reference_number: paymentReference.trim() || null,
        }),
      );
      setPaymentSale(null);
      await onRefresh();
      setMessage("Payment recorded.");
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Could not record payment");
    } finally {
      setWorking(false);
    }
  };

  return (
    <section className="pos-page">
      <div className="pos-tabs" role="tablist" aria-label="Point of sale">
        <button type="button" role="tab" aria-selected={activeTab === "checkout"} className={activeTab === "checkout" ? "pos-tab pos-tab-active" : "pos-tab"} onClick={() => setActiveTab("checkout")}>New sale</button>
        <button type="button" role="tab" aria-selected={activeTab === "saved"} className={activeTab === "saved" ? "pos-tab pos-tab-active" : "pos-tab"} onClick={() => setActiveTab("saved")}>Saved orders <span>{savedSales.length}</span></button>
        <button type="button" role="tab" aria-selected={activeTab === "sales"} className={activeTab === "sales" ? "pos-tab pos-tab-active" : "pos-tab"} onClick={() => setActiveTab("sales")}>Sales &amp; returns</button>
      </div>

      {(error || message) && <div className={error ? "pos-message pos-message-error" : "pos-message"} role="status">
        <span>{error || message}</span>
        <button type="button" onClick={() => { setError(""); setMessage(""); }} aria-label="Dismiss message">×</button>
      </div>}

      {activeTab === "checkout" && (
        <div className="pos-checkout">
          <div className="pos-products panel">
            <div className="pos-panel-heading">
              <div><h2>Find products</h2><p>Scan a barcode or search by product name or barcode digits.</p></div>
            </div>
            <label className="pos-search">
              <span aria-hidden="true">⌕</span>
              <input autoFocus value={query} onChange={(event) => setQuery(event.target.value)} onKeyDown={searchKeyDown} placeholder="Scan barcode or type a product name…" aria-label="Scan barcode or search products" />
              <kbd>ENTER</kbd>
            </label>
            <div className="pos-product-list">
              {results.map((item) => (
                <button type="button" className="pos-product" key={item.id} onClick={() => addItem(item)} disabled={asNumber(item.available) <= 0}>
                  <span className="pos-product-icon">＋</span>
                  <span className="pos-product-name"><strong>{String(item.name)}</strong><small>{String(item.sku ?? "No barcode")} · {asNumber(item.available)} {String(item.unit_abbreviation ?? "in stock")}</small></span>
                  <span className="pos-product-price">{money(item.selling_price)}</span>
                </button>
              ))}
              {!results.length && <div className="pos-empty">No matching products. Try the full barcode or a shorter name.</div>}
            </div>
          </div>

          <div className="pos-cart panel">
            <div className="pos-panel-heading pos-cart-heading">
              <div><h2>Current order</h2><p>{cart.length} {cart.length === 1 ? "product" : "products"}</p></div>
              {editingSaleId && <span className="pos-editing-label">Saved order</span>}
              <button type="button" className="pos-new-sale" onClick={() => {
                const prompt = editingSaleId
                  ? "Leave this saved order and start a new sale? Your saved order will remain unchanged."
                  : "Start a new sale and clear this unsaved order?";
                if (cart.length && !window.confirm(prompt)) return;
                clearBasket();
              }}>{editingSaleId ? "Next customer" : "Clear order"}</button>
            </div>
            <div className="pos-customer-fields">
              <label><span>Customer name <small>Optional</small></span><input value={customerName} onChange={(event) => setCustomerName(event.target.value)} placeholder="Name" /></label>
              <label><span>Phone number <small>Optional</small></span><input value={customerPhone} onChange={(event) => setCustomerPhone(event.target.value)} placeholder="Phone number" inputMode="tel" /></label>
            </div>
            <div className="pos-cart-lines">
              {cart.map((item) => (
                <div className="pos-cart-line" key={item.item_id}>
                  <div className="pos-cart-item"><strong>{item.name}</strong><small>{money(item.selling_price)} / {item.unit_abbreviation ?? "unit"}</small></div>
                  <div className="pos-quantity">
                    <button type="button" onClick={() => {
                      if (item.quantity <= 1) setCart((previous) => previous.filter((row) => row.item_id !== item.item_id));
                      else setQuantity(item.item_id, item.quantity - 1);
                    }} aria-label={`Remove one ${item.name}`}>−</button>
                    <input aria-label={`${item.name} quantity`} value={item.quantity} onChange={(event) => {
                      const normalized = limitDecimalPlaces(event.target.value);
                      const quantity = asNumber(normalized);
                      if (!normalized || quantity === 0) setQuantity(item.item_id, 0);
                      else if (quantity > 0 && quantity <= item.available) setQuantity(item.item_id, quantity);
                      else setError(quantity <= 0 ? "Quantity must be greater than zero." : `Only ${item.available} units available.`);
                    }} onBlur={() => {
                      if (item.quantity <= 0) setCart((previous) => previous.filter((row) => row.item_id !== item.item_id));
                    }} inputMode="decimal" />
                    <button type="button" onClick={() => {
                      if (item.quantity < item.available) setQuantity(item.item_id, item.quantity + 1);
                      else setError(`Only ${item.available} units available.`);
                    }} aria-label={`Add one ${item.name}`}>＋</button>
                  </div>
                  <strong className="pos-line-total">{money(lineSubtotal(item) + lineTax(item))}</strong>
                </div>
              ))}
              {!cart.length && <div className="pos-cart-empty"><span>＋</span><strong>Your order is empty</strong><p>Scan a barcode or choose a product to begin.</p></div>}
            </div>
            <div className="pos-totals">
              <div><span>Subtotal</span><strong>{money(subtotal)}</strong></div>
              <div><span>GST</span><strong>{money(tax)}</strong></div>
              <div className="pos-total"><span>Total to pay</span><strong>{money(total)}</strong></div>
            </div>
            <div className="pos-payment-fields">
              <div className="pos-section-label"><strong>Payment</strong><span>Split between cash and online if needed</span></div>
              <label><span>Cash</span><span className="pos-money-input"><b>₹</b><input aria-label="Cash payment amount" type="number" min="0" step="any" value={cashAmount} onKeyDown={(event) => stepNumberInput(event, cashAmount, setCashAmount)} onChange={(event) => setCashAmount(limitDecimalPlaces(event.target.value))} placeholder="0.00" /></span></label>
              <label><span>Online</span><span className="pos-money-input"><b>₹</b><input aria-label="Online payment amount" type="number" min="0" step="any" value={onlineAmount} onKeyDown={(event) => stepNumberInput(event, onlineAmount, setOnlineAmount)} onChange={(event) => setOnlineAmount(limitDecimalPlaces(event.target.value))} placeholder="0.00" /></span></label>
              <button className="pos-exact-cash" type="button" onClick={() => { setCashAmount(total.toFixed(2)); setOnlineAmount("0"); }}>Pay exact amount in cash</button>
              {paid > total && <p className="pos-overpayment">Payment is greater than the sale total.</p>}
              <div className="pos-balance"><span>{remaining >= 0 ? "Remaining balance" : "Overpaid"}</span><strong>{money(Math.abs(remaining))}</strong></div>
            </div>
            <div className="pos-actions">
              <button type="button" className="button button-quiet" onClick={() => void saveOrder()} disabled={!cart.length || cart.some((item) => item.quantity <= 0) || working}>Save order</button>
              <button type="button" className="button button-primary pos-complete" onClick={() => void completeSale()} disabled={!cart.length || cart.some((item) => item.quantity <= 0) || paid > total || working}>{working ? "Please wait…" : "Complete sale"}</button>
            </div>
          </div>
        </div>
      )}

      {activeTab === "saved" && (
        <section className="panel pos-list-panel">
          <div className="pos-panel-heading"><div><h2>Saved orders</h2><p>Orders on hold. Resume one when the customer is ready.</p></div></div>
          {savedSales.length ? <div className="pos-sale-list">{savedSales.map((sale) => (
            <div className="pos-sale-row" key={sale.id}>
              <div><strong>{String(sale.sale_number)}</strong><small>{String(sale.customer_name || "Walk-in customer")} · {(sale.lines ?? []).length} items</small></div>
              <strong>{money(sale.total)}</strong>
              <button type="button" className="button button-primary button-small" onClick={() => resumeSale(sale)}>Resume order</button>
            </div>
          ))}</div> : <div className="pos-empty pos-empty-large">No saved orders. Save an order from checkout to serve another customer.</div>}
        </section>
      )}

      {activeTab === "sales" && (
        <section className="panel pos-list-panel">
          <div className="pos-panel-heading"><div><h2>Completed sales</h2><p>Use the original sale when available, or accept a return without it.</p></div><button type="button" className="button button-primary button-small" onClick={openNoBillReturn}>Return without bill</button></div>
          {completedSales.length ? <div className="pos-sale-list">{completedSales.map((sale) => (
            <div className="pos-sale-row" key={sale.id}>
              <div><strong>{String(sale.sale_number)}</strong><small>{String(sale.customer_name || "Walk-in customer")} · {String(sale.sale_date)}</small></div>
              <strong>{money(sale.total)}</strong>
              <span className={asNumber(sale.balance_due) > 0 ? "pos-due" : "pos-paid"}>{asNumber(sale.balance_due) > 0 ? `${money(sale.balance_due)} due` : "Paid"}</span>
              <div className="pos-row-actions">
                {asNumber(sale.balance_due) > 0 && <button type="button" className="button button-quiet button-small" onClick={() => openPayment(sale)}>Collect due</button>}
                {(sale.lines ?? []).some((line) => Boolean(line.is_returnable) && asNumber(line.returned_quantity) < asNumber(line.quantity)) && <button type="button" className="button button-quiet button-small" onClick={() => openReturn(sale)}>Return items</button>}
              </div>
            </div>
          ))}</div> : <div className="pos-empty pos-empty-large">Completed sales will appear here.</div>}
          <div className="pos-standalone-history">
            <div className="pos-section-label"><strong>Returns without a bill</strong><span>{returns.length} recorded</span></div>
            {returns.length ? <div className="pos-sale-list">{returns.map((record) => (
              <div className="pos-sale-row pos-return-history-row" key={record.id}>
                <div><strong>{String(record.return_number)}</strong><small>{String(record.return_date)} · {(record.lines as Row[] | undefined)?.map((line) => String(line.name)).join(", ") || "Items returned"}</small></div>
                <strong>{money(record.refund_amount)}</strong>
                <span className="pos-due">Cash refunded</span>
              </div>
            ))}</div> : <div className="pos-empty">No no-bill returns yet.</div>}
          </div>
        </section>
      )}

      {returnSale && (
        <div className="pos-dialog-backdrop" role="presentation">
          <section className="pos-dialog panel" role="dialog" aria-modal="true" aria-labelledby="pos-return-title">
            <div className="pos-panel-heading"><div><h2 id="pos-return-title">Return items · {String(returnSale.sale_number)}</h2><p>Choose the quantity, reason, and whether each item can be sold again.</p></div><button type="button" className="pos-dialog-close" onClick={() => setReturnSale(null)} aria-label="Close return">×</button></div>
            <div className="pos-return-lines">{(returnSale.lines ?? []).map((line) => {
              const remainingQuantity = Math.max(0, asNumber(line.quantity) - asNumber(line.returned_quantity));
              if (remainingQuantity <= 0 || !line.is_returnable) return null;
              const draft = returnDraft[Number(line.id)] ?? { quantity: "", reason: "", otherReason: "", restock: true };
              return <div className="pos-return-line" key={line.id}>
                <div className="pos-return-item"><strong>{String(line.name)}</strong><small>{remainingQuantity.toFixed(2)} {String(line.unit_abbreviation ?? "units")} can be returned · {money(line.rate)} each</small></div>
                <label><span>Qty</span><input type="number" min="0" max={remainingQuantity} step="any" value={draft.quantity} onKeyDown={(event) => stepNumberInput(event, draft.quantity, (quantity) => setReturnDraft((prev) => ({ ...prev, [Number(line.id)]: { ...draft, quantity } })))} onChange={(event) => setReturnDraft((prev) => ({ ...prev, [Number(line.id)]: { ...draft, quantity: limitDecimalPlaces(event.target.value) } }))} /></label>
                <label><span>Reason</span><select value={draft.reason} onChange={(event) => {
                  const reason = event.target.value;
                  setReturnDraft((prev) => ({ ...prev, [Number(line.id)]: { ...draft, reason, restock: reason === "Expired" || reason === "Damaged" ? false : true } }));
                }}>
                  <option value="">Choose reason</option>
                  {["Customer changed mind", "Wrong item", "Expired", "Damaged", "Other"].map((reason) => <option key={reason}>{reason}</option>)}
                </select></label>
                {draft.reason === "Other" && <label className="pos-return-other"><span>Reason details</span><input value={draft.otherReason} onChange={(event) => setReturnDraft((prev) => ({ ...prev, [Number(line.id)]: { ...draft, otherReason: event.target.value } }))} placeholder="Enter reason" /></label>}
                <label className="pos-restock-toggle"><input type="checkbox" checked={draft.restock} onChange={(event) => setReturnDraft((prev) => ({ ...prev, [Number(line.id)]: { ...draft, restock: event.target.checked } }))} /><span>Can be sold again</span></label>
              </div>;
            })}</div>
            <div className="pos-dialog-note">Refunds are paid in cash. Returns reduce any unpaid balance first.</div>
            <div className="pos-dialog-actions"><button type="button" className="button button-quiet" onClick={() => setReturnSale(null)}>Cancel</button><button type="button" className="button button-primary" disabled={working} onClick={() => void saveReturn()}>{working ? "Recording…" : "Record return"}</button></div>
          </section>
        </div>
      )}

      {showNoBillReturn && (
        <div className="pos-dialog-backdrop" role="presentation">
          <section className="pos-dialog pos-no-bill-dialog panel" role="dialog" aria-modal="true" aria-labelledby="pos-no-bill-title">
            <div className="pos-panel-heading"><div><h2 id="pos-no-bill-title">Return without a bill</h2><p>Search for the product, then record the quantity and condition.</p></div><button type="button" className="pos-dialog-close" onClick={() => setShowNoBillReturn(false)} aria-label="Close return">×</button></div>
            <label className="pos-search pos-return-search"><span aria-hidden="true">⌕</span><input autoFocus value={noBillQuery} onChange={(event) => setNoBillQuery(event.target.value)} placeholder="Search by product name or barcode…" aria-label="Search product to return" /></label>
            <div className="pos-return-search-results">
              {noBillResults.map((item) => <button type="button" key={item.id} onClick={() => addNoBillItem(item)}>
                <span><strong>{String(item.name)}</strong><small>{String(item.sku ?? "No barcode")}</small></span><b>{money(item.selling_price)}</b>
              </button>)}
              {!noBillResults.length && <div className="pos-empty">Search for an active, returnable item.</div>}
            </div>
            {noBillCart.length > 0 && <div className="pos-no-bill-lines">
              {noBillCart.map((item) => <div className="pos-no-bill-line" key={item.item_id}>
                <div className="pos-return-item"><strong>{item.name}</strong><small>{money(item.selling_price)} each · GST {item.gst_rate_percent}%</small></div>
                <label><span>Qty</span><input type="number" min="0.01" step="any" value={item.quantity} onKeyDown={(event) => stepNumberInput(event, String(item.quantity), (value) => {
                  const quantity = asNumber(value);
                  setNoBillCart((previous) => previous.map((entry) => entry.item_id === item.item_id ? { ...entry, quantity } : entry).filter((entry) => entry.quantity > 0));
                })} onChange={(event) => {
                  const quantity = asNumber(limitDecimalPlaces(event.target.value));
                  setNoBillCart((previous) => previous.map((entry) => entry.item_id === item.item_id ? { ...entry, quantity } : entry).filter((entry) => entry.quantity > 0));
                }} /></label>
                <label><span>Reason</span><select value={item.reason} onChange={(event) => {
                  const reason = event.target.value;
                  setNoBillCart((previous) => previous.map((entry) => entry.item_id === item.item_id
                    ? { ...entry, reason, restock: reason === "Expired" || reason === "Damaged" ? false : true }
                    : entry));
                }}>
                  <option value="">Choose reason</option>
                  {["Customer changed mind", "Wrong item", "Expired", "Damaged", "Other"].map((reason) => <option key={reason}>{reason}</option>)}
                </select></label>
                {item.reason === "Other" && <label className="pos-no-bill-other"><span>Reason details</span><input value={item.otherReason} onChange={(event) => setNoBillCart((previous) => previous.map((entry) => entry.item_id === item.item_id ? { ...entry, otherReason: event.target.value } : entry))} placeholder="Enter reason" /></label>}
                <label className="pos-restock-toggle"><input type="checkbox" checked={item.restock} onChange={(event) => setNoBillCart((previous) => previous.map((entry) => entry.item_id === item.item_id ? { ...entry, restock: event.target.checked } : entry))} /><span>Can be sold again</span></label>
                <strong className="pos-no-bill-line-total">{money(lineSubtotal(item) + lineTax(item))}</strong>
              </div>)}
              <div className="pos-no-bill-refund"><span>Cash refund · current price + GST</span><strong>{money(noBillCart.reduce((sum, item) => sum + lineSubtotal(item) + lineTax(item), 0))}</strong></div>
            </div>}
            <div className="pos-dialog-note">No original sale is needed. The refund uses today’s item price and GST and is paid in cash. Items not marked sellable are not added back to stock.</div>
            <div className="pos-dialog-actions"><button type="button" className="button button-quiet" onClick={() => setShowNoBillReturn(false)}>Cancel</button><button type="button" className="button button-primary" disabled={!noBillCart.length || working} onClick={() => void saveNoBillReturn()}>{working ? "Recording…" : "Record return"}</button></div>
          </section>
        </div>
      )}

      {paymentSale && (
        <div className="pos-dialog-backdrop" role="presentation">
          <section className="pos-dialog pos-payment-dialog panel" role="dialog" aria-modal="true" aria-labelledby="pos-payment-title">
            <div className="pos-panel-heading"><div><h2 id="pos-payment-title">Collect balance · {String(paymentSale.sale_number)}</h2><p>{money(paymentSale.balance_due)} remaining</p></div><button type="button" className="pos-dialog-close" onClick={() => setPaymentSale(null)} aria-label="Close payment">×</button></div>
            <label className="pos-dialog-field"><span>Amount</span><input type="number" min="0.01" max={asNumber(paymentSale.balance_due)} step="any" value={paymentAmount} onKeyDown={(event) => stepNumberInput(event, paymentAmount, setPaymentAmount)} onChange={(event) => setPaymentAmount(limitDecimalPlaces(event.target.value))} /></label>
            <label className="pos-dialog-field"><span>Payment method</span><select value={paymentMethod} onChange={(event) => setPaymentMethod(event.target.value as "CASH" | "ONLINE")}><option value="CASH">Cash</option><option value="ONLINE">Online</option></select></label>
            {paymentMethod === "ONLINE" && <label className="pos-dialog-field"><span>Reference number <small>Optional</small></span><input value={paymentReference} onChange={(event) => setPaymentReference(event.target.value)} placeholder="Transaction ID" /></label>}
            <div className="pos-dialog-actions"><button type="button" className="button button-quiet" onClick={() => setPaymentSale(null)}>Cancel</button><button type="button" className="button button-primary" disabled={working || asNumber(paymentAmount) <= 0 || asNumber(paymentAmount) > asNumber(paymentSale.balance_due)} onClick={() => void collectPayment()}>{working ? "Recording…" : "Record payment"}</button></div>
          </section>
        </div>
      )}
    </section>
  );
}
