export type Product = {
  id: number;
  name: string;
  barcode: string | null;
  unit_type: string;
  units: ProductUnit[];
  is_loose_item: boolean;
  is_perishable: boolean;
  needs_review: boolean;
  is_active: boolean;
  gst_percent: string;
  low_stock_threshold: string;
  quantity_available: string;
};

export type ProductUnit = {
  id: number;
  name: string;
  conversion_factor_to_base: string;
  selling_price: string;
  default_discount_percent: string;
  is_base: boolean;
};

export type Supplier = { id: number; name: string; phone: string | null };
export type Customer = { id: number; name: string; phone: string | null };
export type HeldBill = {
  id: number;
  invoice_number: string;
  status: "ON_HOLD" | "COMPLETED";
  customer_id: number | null;
  total: string;
  items: Array<{
    product_id: number;
    product_name: string;
    quantity: string;
    unit_name: string;
    unit_factor_to_base: string;
    discount_percent: string;
    unit_price: string;
    gst_percent: string;
    line_total: string;
    cgst: string;
    sgst: string;
  }>;
  payments: Array<{ method: string; amount: string }>;
};
export type Invoice = HeldBill & {
  subtotal: string;
  discount_total: string;
  cgst_total: string;
  sgst_total: string;
  created_at: string;
  completed_at: string | null;
};

const request = async <T,>(path: string, init?: RequestInit): Promise<T> => {
  const response = await fetch(`/api/v1${path}`, {
    ...init,
    headers: { "Content-Type": "application/json", ...init?.headers },
  });
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw new Error(body?.detail ?? `Request failed (${response.status})`);
  }
  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
};

export const api = {
  products: (q = "") =>
    request<Product[]>(`/products${q ? `?q=${encodeURIComponent(q)}` : ""}`),
  createProduct: (body: Record<string, unknown>) =>
    request<Product>("/products", { method: "POST", body: JSON.stringify(body) }),
  updateProduct: (id: number, body: Record<string, unknown>) =>
    request<Product>(`/products/${id}`, { method: "PATCH", body: JSON.stringify(body) }),
  archiveProduct: (id: number) =>
    request<void>(`/products/${id}`, { method: "DELETE" }),
  suppliers: () => request<Supplier[]>("/suppliers"),
  createSupplier: (body: { name: string; phone: string }) =>
    request<Supplier>("/suppliers", { method: "POST", body: JSON.stringify(body) }),
  customers: () => request<Customer[]>("/customers"),
  createCustomer: (body: { name: string; phone: string | null }) =>
    request<Customer>("/customers", { method: "POST", body: JSON.stringify(body) }),
  customerHistory: (id: number) => request<Invoice[]>(`/customers/${id}/history`),
  addBatch: (productId: number, body: Record<string, unknown>) =>
    request(`/products/${productId}/batches`, {
      method: "POST",
      body: JSON.stringify(body),
    }),
  batches: (productId: number) =>
    request<Array<{ id: number; quantity_available: string }>>(
      `/products/${productId}/batches`,
    ),
  adjustStock: (body: Record<string, unknown>) =>
    request("/stock/adjustments", { method: "POST", body: JSON.stringify(body) }),
  lowStock: () => request<Array<Record<string, unknown>>>("/alerts/low-stock"),
  expiring: () => request<Array<Record<string, unknown>>>("/alerts/expiring"),
  checkout: (body: Record<string, unknown>) =>
    request<Invoice>("/pos/checkout", { method: "POST", body: JSON.stringify(body) }),
  heldBills: () => request<HeldBill[]>("/pos/held"),
  barcode: (id: number) =>
    request<{ barcode: string; svg: string }>(`/products/${id}/barcode`, {
      method: "POST",
    }),
};
