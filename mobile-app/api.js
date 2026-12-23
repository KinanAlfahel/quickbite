import { ORDER_API, DRIVER_API, MANAGEMENT_API } from "./config";

// One helper for every API call: sends JSON, reads JSON, turns errors into messages
async function request(url, options = {}) {
  let response;
  try {
    response = await fetch(url, {
      ...options,
      headers: { "Content-Type": "application/json", ...(options.headers || {}) },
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


// ---- Management API (port 8002) ----
export function getRestaurants() {
  return request(`${MANAGEMENT_API}/restaurants`);
}


// ---- Management API: admin (needs the PIN) ----
// auth = { token } when signed in with Microsoft Entra ID, or { pin } in PIN mode
const adminHeaders = (auth) => (auth.token ? { Authorization: `Bearer ${auth.token}` } : { "X-Admin-Pin": auth.pin });

export function adminLogin(pin) {
  return request(`${MANAGEMENT_API}/admin/login`, { method: "POST", headers: adminHeaders(pin) });
}

export function adminListDrivers(pin) {
  return request(`${MANAGEMENT_API}/admin/drivers`, { headers: adminHeaders(pin) });
}

export function adminCreateDriver(pin, driver) {
  return request(`${MANAGEMENT_API}/admin/drivers`, {
    method: "POST",
    headers: adminHeaders(pin),
    body: JSON.stringify(driver),
  });
}

export function adminListRestaurants(pin) {
  return request(`${MANAGEMENT_API}/admin/restaurants`, { headers: adminHeaders(pin) });
}

export function adminCreateRestaurant(pin, restaurant) {
  return request(`${MANAGEMENT_API}/admin/restaurants`, {
    method: "POST",
    headers: adminHeaders(pin),
    body: JSON.stringify(restaurant),
  });
}

export function adminUpdateMenu(pin, restaurantId, menu) {
  return request(`${MANAGEMENT_API}/admin/restaurants/${encodeURIComponent(restaurantId)}/menu`, {
    method: "PUT",
    headers: adminHeaders(pin),
    body: JSON.stringify({ menu }),
  });
}

export function adminListOrders(pin, filters = {}) {
  const query = Object.entries(filters)
    .filter(([, value]) => value)
    .map(([key, value]) => `${key}=${encodeURIComponent(value)}`)
    .join("&");
  return request(`${MANAGEMENT_API}/admin/orders${query ? `?${query}` : ""}`, { headers: adminHeaders(pin) });
}

export function adminReport(pin) {
  return request(`${MANAGEMENT_API}/admin/reports/summary`, { headers: adminHeaders(pin) });
}


export function adminMe(auth) {
  return request(`${MANAGEMENT_API}/admin/me`, { headers: adminHeaders(auth) });
}


export function getOrderNotifications(orderId) {
  return request(`${ORDER_API}/orders/${encodeURIComponent(orderId)}/notifications`);
}


export function getCustomerOrders(customerName) {
  return request(`${ORDER_API}/customers/${encodeURIComponent(customerName)}/orders`);
}

export function adminUpdateDriver(auth, driverId, restaurants) {
  return request(`${MANAGEMENT_API}/admin/drivers/${encodeURIComponent(driverId)}`, {
    method: "PUT",
    headers: adminHeaders(auth),
    body: JSON.stringify({ restaurants }),
  });
}

export function adminUpdateRestaurant(auth, restaurantId, restaurant) {
  return request(`${MANAGEMENT_API}/admin/restaurants/${encodeURIComponent(restaurantId)}`, {
    method: "PUT",
    headers: adminHeaders(auth),
    body: JSON.stringify(restaurant),
  });
}


export function adminListDeadLetters(auth) {
  return request(`${MANAGEMENT_API}/admin/dead-letters`, { headers: adminHeaders(auth) });
}

export function adminResubmitDeadLetter(auth, restaurantId, sequenceNumber) {
  return request(
    `${MANAGEMENT_API}/admin/dead-letters/${encodeURIComponent(restaurantId)}/${sequenceNumber}/resubmit`,
    { method: "POST", headers: adminHeaders(auth) }
  );
}


export function adminCancelDeadLetter(auth, restaurantId, sequenceNumber) {
  return request(
    `${MANAGEMENT_API}/admin/dead-letters/${encodeURIComponent(restaurantId)}/${sequenceNumber}/cancel`,
    { method: "POST", headers: adminHeaders(auth) }
  );
}


export function acceptOrder(driverId, restaurant, orderId) {
  return request(
    `${DRIVER_API}/drivers/${encodeURIComponent(driverId)}/accept/${encodeURIComponent(restaurant)}/${encodeURIComponent(orderId)}`,
    { method: "POST" }
  );
}