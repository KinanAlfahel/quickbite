import { ORDER_API, DRIVER_API } from "./config";

// One helper for every API call: sends JSON, reads JSON, turns errors into messages
async function request(url, options = {}) {
  let response;
  try {
    response = await fetch(url, {
      ...options,
      headers: { "Content-Type": "application/json" },
    });
  } catch {
    throw new Error("Cannot reach the server. Is Docker running and is PC_IP correct in config.js?");
  }

  const text = await response.text();
  let data = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    data = text;
  }

  if (!response.ok) {
    const detail = data && data.detail;
    const message = typeof detail === "string" ? detail : JSON.stringify(detail || data);
    const error = new Error(message || `Request failed (${response.status})`);
    error.status = response.status;
    throw error;
  }
  return data;
}

// ---- Order API (port 8000) ----
export function placeOrder(order) {
  return request(`${ORDER_API}/orders`, { method: "POST", body: JSON.stringify(order) });
}

// ---- Driver API (port 8001) ----
export function setDriverRestaurants(driverId, restaurants) {
  return request(`${DRIVER_API}/drivers/${encodeURIComponent(driverId)}/restaurants`, {
    method: "PUT",
    body: JSON.stringify({ restaurants }),
  });
}

export function getDriver(driverId) {
  return request(`${DRIVER_API}/drivers/${encodeURIComponent(driverId)}`);
}

export function getAvailableOrders(driverId) {
  return request(`${DRIVER_API}/drivers/${encodeURIComponent(driverId)}/available-orders`);
}

export function acceptNextOrder(driverId) {
  return request(`${DRIVER_API}/drivers/${encodeURIComponent(driverId)}/accept-next`, { method: "POST" });
}