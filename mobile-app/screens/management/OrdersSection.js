import { useCallback, useEffect, useState } from "react";
import { ScrollView, View, Text, RefreshControl } from "react-native";
import { adminListOrders, adminListRestaurants } from "../../api";
import { Button, Chip, THEME, ui } from "./ui";
import { formatTime, itemsText, ordersHtml, receiptHtml, printHtml, sharePdf } from "./pdf";

const STATUSES = ["waiting", "accepted", "expired", "cancelled"];
export const STATUS_COLORS = { waiting: "#f08c00", accepted: THEME, expired: "#868e96", cancelled: "#c92a2a" };

export default function OrdersSection({ pin }) {
  const [orders, setOrders] = useState([]);
  const [restaurants, setRestaurants] = useState([]);
  const [restaurant, setRestaurant] = useState(null); // null = all
  const [status, setStatus] = useState(null); // null = all
  const [loading, setLoading] = useState(true);
  const [working, setWorking] = useState("");
  const [error, setError] = useState("");

  // Reloads whenever a filter changes
  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const [orderList, restaurantList] = await Promise.all([
        adminListOrders(pin, { restaurant, status }),
        adminListRestaurants(pin),
      ]);
      setOrders(orderList);
      setRestaurants(restaurantList);
    } catch (e) {
      setError(e.message);
    } finally {
      setLoading(false);
    }
  }, [pin, restaurant, status]);

  useEffect(() => {
    load();
  }, [load]);

  function label(restaurantId) {
    const r = restaurants.find((x) => x.id === restaurantId);
    return r ? `${r.emoji} ${r.name}` : restaurantId;
  }

  const filterText = `Restaurant: ${restaurant ? label(restaurant) : "All"} · Status: ${status || "All"}`;

  async function run(key, action) {
    setWorking(key);
    setError("");
    try {
      await action();
    } catch (e) {
      setError(e.message);
    } finally {
      setWorking("");
    }
  }

  return (
    <ScrollView
      contentContainerStyle={ui.container}
      refreshControl={<RefreshControl refreshing={loading} onRefresh={load} colors={[THEME]} />}
    >
      <Text style={ui.heading}>Filters</Text>
      <Text style={ui.hint}>Restaurant</Text>
      <View style={ui.row}>
        <Chip label="All" active={!restaurant} onPress={() => setRestaurant(null)} />
        {restaurants.map((r) => (
          <Chip key={r.id} label={`${r.emoji} ${r.name}`} active={restaurant === r.id} onPress={() => setRestaurant(r.id)} />
        ))}
      </View>
      <Text style={ui.hint}>Status</Text>
      <View style={ui.row}>
        <Chip label="All" active={!status} onPress={() => setStatus(null)} />
        {STATUSES.map((s) => (
          <Chip key={s} label={s} active={status === s} onPress={() => setStatus(s)} />
        ))}
      </View>

      <View style={ui.row}>
        <View style={{ flex: 1 }}>
          <Button
            label="🖨️ Print list"
            busy={working === "print"}
            disabled={orders.length === 0}
            onPress={() => run("print", () => printHtml(ordersHtml(orders, filterText)))}
          />
        </View>
        <View style={{ flex: 1 }}>
          <Button
            label="📄 Share PDF"
            color="#495057"
            busy={working === "share"}
            disabled={orders.length === 0}
            onPress={() => run("share", () => sharePdf(ordersHtml(orders, filterText)))}
          />
        </View>
      </View>
      {error ? <Text style={ui.error}>⚠️ {error}</Text> : null}

      <Text style={ui.heading}>Orders ({orders.length})</Text>
      <Text style={ui.hint}>Newest first. Pull down to refresh.</Text>
      {!loading && orders.length === 0 ? <Text style={ui.hint}>No orders match these filters.</Text> : null}

      {orders.map((o) => (
        <View key={o.order_id || o.id} style={ui.card}>
          <Text style={ui.cardTitle}>{label(o.restaurant)}</Text>
          <Text style={[ui.badge, { backgroundColor: STATUS_COLORS[o.status] || "#868e96" }]}>{o.status}</Text>
          <Text>👤 {o.customer_name}</Text>
          <Text>📍 {o.delivery_address}</Text>
          <Text>🧾 {itemsText(o.items)}</Text>
          <Text style={ui.small}>🕒 {formatTime(o.created_at)}</Text>
          {o.driver_id ? <Text style={ui.small}>🛵 {o.driver_id} · accepted {formatTime(o.accepted_at)}</Text> : null}
          {o.status === "cancelled" ? (
            <Text style={ui.small}>🚫 {o.cancel_reason || "cancelled"} · {formatTime(o.cancelled_at)}</Text>
          ) : null}

          <Button
            label="🖨️ Print receipt"
            color="#495057"
            small
            busy={working === o.order_id}
            onPress={() => run(o.order_id, () => printHtml(receiptHtml(o)))}
          />
        </View>
      ))}
    </ScrollView>
  );
}