/// <reference types="vite/client" />
import type { KeyboardEvent } from "react";

const API_BASE = import.meta.env.VITE_API_BASE_URL ?? "/api/v1";

export type Row = Record<string, unknown> & { id: number };

export async function api<T = Row>(
  path: string,
  options: RequestInit = {},
): Promise<T> {
  const headers = new Headers(options.headers);
  if (options.body && !(options.body instanceof FormData)) {
    headers.set("Content-Type", "application/json");
  }
  const response = await fetch(`${API_BASE}${path}`, { ...options, headers });
  if (!response.ok) {
    let message = `Request failed (${response.status})`;
    try {
      const body = await response.json();
      message = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail ?? body);
    } catch {
      message = response.statusText || message;
    }
    throw new Error(message);
  }
  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}

export const json = (method: string, value?: unknown): RequestInit => ({
  method,
  ...(value === undefined ? {} : { body: JSON.stringify(value) }),
});

export const shopPath = (shopId: number) => `/shops/${shopId}`;

export function text(value: unknown, fallback = "—"): string {
  return value === null || value === undefined || value === "" ? fallback : String(value);
}

export function limitDecimalPlaces(value: string): string {
  const match = value.match(/^([+-]?)(\d*)(?:\.(\d*))?(?:e([+-]?\d+))?$/i);
  if (!match || !value) return value;

  if (match[4] !== undefined) {
    const number = Number(value);
    if (!Number.isFinite(number)) return value;
    const rounded = Math.sign(number) * Math.round((Math.abs(number) + Number.EPSILON) * 100) / 100;
    return rounded.toFixed(2).replace(/0+$/, "").replace(/\.$/, "");
  }

  const sign = match[1] === "-" ? "-" : "";
  let whole = match[2] || "0";
  const fraction = match[3] ?? "";
  if (fraction.length <= 2) return value;

  const incrementDigits = (digits: string) => {
    const result = digits.split("");
    for (let index = result.length - 1; index >= 0; index -= 1) {
      if (result[index] === "9") result[index] = "0";
      else {
        result[index] = String(Number(result[index]) + 1);
        return result.join("");
      }
    }
    return `1${result.join("")}`;
  };

  const cents = (fraction.slice(0, 2) + "00").slice(0, 2).split("");
  if (fraction[2] >= "5") {
    let carry = true;
    for (let index = cents.length - 1; index >= 0 && carry; index -= 1) {
      if (cents[index] === "9") cents[index] = "0";
      else {
        cents[index] = String(Number(cents[index]) + 1);
        carry = false;
      }
    }
    if (carry) whole = incrementDigits(whole);
  }

  whole = whole.replace(/^0+(?=\d)/, "");
  const roundedCents = cents.join("");
  return sign && (whole !== "0" || roundedCents !== "00")
    ? `${sign}${whole}.${roundedCents}`
    : `${whole}.${roundedCents}`;
}

export function stepNumberInput(
  event: KeyboardEvent<HTMLInputElement>,
  value: string,
  onChange: (value: string) => void,
): void {
  if (event.key !== "ArrowUp" && event.key !== "ArrowDown") return;
  event.preventDefault();

  const input = event.currentTarget;
  let next = (Number(value) || 0) + (event.key === "ArrowUp" ? 1 : -1);
  if (input.min !== "") next = Math.max(Number(input.min), next);
  if (input.max !== "") next = Math.min(Number(input.max), next);
  onChange(limitDecimalPlaces(next.toFixed(2)));
}

export function money(value: unknown): string {
  const amount = Number(value ?? 0);
  return new Intl.NumberFormat("en-IN", {
    style: "currency",
    currency: "INR",
    maximumFractionDigits: 2,
  }).format(Number.isFinite(amount) ? amount : 0);
}

export function dateLabel(value: unknown): string {
  if (!value) return "—";
  const parsed = new Date(String(value));
  return Number.isNaN(parsed.getTime())
    ? String(value)
    : new Intl.DateTimeFormat("en-IN", { day: "2-digit", month: "short", year: "numeric" }).format(parsed);
}
