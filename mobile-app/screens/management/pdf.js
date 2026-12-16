import * as Print from "expo-print";
import * as Sharing from "expo-sharing";

// Escape text before putting it into HTML
const esc = (value) =>
  String(value ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

export const formatTime = (iso) => (iso ? new Date(iso).toLocaleString() : "—");
export const itemsText = (items) => (items || []).map((i) => `${i.quantity} × ${i.name}`).join(", ");

function page(title, body) {
  return `<!DOCTYPE html><html><head><meta charset="utf-8"><style>
    body { font-family: Roboto, Arial, sans-serif; padding: 24px; color: #222; }
    h1 { color: #355E3B; margin: 0 0 4px; }
    h2 { color: #355E3B; font-size: 16px; margin-top: 22px; }
    .muted { color: #777; font-size: 12px; margin-bottom: 14px; }
    table { width: 100%; border-collapse: collapse; font-size: 12px; }
    th { background: #355E3B; color: #fff; text-align: left; padding: 6px; }
    td { border-bottom: 1px solid #ddd; padding: 6px; vertical-align: top; }
    .tiles { display: flex; flex-wrap: wrap; gap: 8px; }
    .tile { border: 1px solid #ddd; border-radius: 8px; padding: 8px 12px; min-width: 100px; }
    .tile b { display: block; font-size: 20px; color: #355E3B; }
  </style></head><body>
    <h1>🍔 QuickBite — ${esc(title)}</h1>
    <div class="muted">Generated ${esc(new Date().toLocaleString())}</div>
    ${body}
  </body></html>`;
}

export function ordersHtml(orders, filterText) {
  const rows = orders
    .map(
      (o) => `<tr>
        <td>${esc(formatTime(o.created_at))}</td>
        <td>${esc(o.restaurant)}</td>
        <td>${esc(o.customer_name)}<br>${esc(o.delivery_address)}</td>
        <td>${esc(itemsText(o.items))}</td>
        <td>${esc(o.status)}</td>
        <td>${esc(o.driver_id || "—")}</td>
      </tr>`
    )
    .join("");
  return page(
    "Orders",
    `<div class="muted">${esc(filterText)} · ${orders.length} order(s)</div>
     <table><tr><th>Placed</th><th>Restaurant</th><th>Customer</th><th>Items</th><th>Status</th><th>Driver</th></tr>${rows}</table>`
  );
}

export function receiptHtml(o) {
  const rows = (o.items || []).map((i) => `<tr><td>${esc(i.name)}</td><td>${esc(i.quantity)}</td></tr>`).join("");
  return page(
    "Order receipt",
    `<p>
      <b>Order:</b> ${esc(o.order_id)}<br>
      <b>Restaurant:</b> ${esc(o.restaurant)}<br>
      <b>Customer:</b> ${esc(o.customer_name)}<br>
      <b>Address:</b> ${esc(o.delivery_address)}<br>
      <b>Placed:</b> ${esc(formatTime(o.created_at))}<br>
      <b>Status:</b> ${esc(o.status)}${o.driver_id ? `<br><b>Driver:</b> ${esc(o.driver_id)}` : ""}
    </p>
    <table><tr><th>Item</th><th>Qty</th></tr>${rows}</table>`
  );
}

export function reportHtml(r) {
  const tile = (label, value) => `<div class="tile">${esc(label)}<b>${esc(value)}</b></div>`;
  const restaurants = r.by_restaurant
    .map((x) => `<tr><td>${esc(x.name)}</td><td>${x.total}</td><td>${x.waiting}</td><td>${x.accepted}</td><td>${x.expired}</td></tr>`)
    .join("");
  const drivers = r.by_driver.map((d) => `<tr><td>${esc(d.driver_id)}</td><td>${d.accepted}</td></tr>`).join("");
  const items = r.top_items.map((i) => `<tr><td>${esc(i.name)}</td><td>${i.quantity}</td></tr>`).join("");
  return page(
    "Summary report",
    `<div class="tiles">
      ${tile("Total orders", r.total_orders)}
      ${tile("Waiting", r.by_status.waiting)}
      ${tile("Accepted", r.by_status.accepted)}
      ${tile("Expired", r.by_status.expired)}
      ${tile("Acceptance rate", `${r.acceptance_rate_percent}%`)}
      ${tile("Avg. time to accept", r.avg_minutes_to_accept == null ? "—" : `${r.avg_minutes_to_accept} min`)}
    </div>
    <h2>By restaurant</h2>
    <table><tr><th>Restaurant</th><th>Total</th><th>Waiting</th><th>Accepted</th><th>Expired</th></tr>${restaurants}</table>
    <h2>Drivers</h2>
    <table><tr><th>Driver</th><th>Accepted orders</th></tr>${drivers || "<tr><td colspan='2'>No accepted orders yet</td></tr>"}</table>
    <h2>Top items</h2>
    <table><tr><th>Item</th><th>Quantity</th></tr>${items}</table>`
  );
}

// Opens the phone's print dialog (you can also choose "Save as PDF" there)
export async function printHtml(html) {
  await Print.printAsync({ html });
}

// Creates a PDF file and opens the share sheet (WhatsApp, email, Drive...)
export async function sharePdf(html) {
  const { uri } = await Print.printToFileAsync({ html });
  if (await Sharing.isAvailableAsync()) {
    await Sharing.shareAsync(uri, { mimeType: "application/pdf", UTI: "com.adobe.pdf", dialogTitle: "Share PDF" });
  } else {
    await Print.printAsync({ uri });
  }
}