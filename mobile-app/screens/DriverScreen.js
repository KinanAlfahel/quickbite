import { useState } from "react";
import { ScrollView, View, Text, TextInput, Pressable, ActivityIndicator, StyleSheet } from "react-native";
import useRestaurants from "../useRestaurants";
import { acceptNextOrder, acceptOrder, getAvailableOrders, getDriver, setDriverRestaurants } from "../api";

// The API may return a list, or an object containing lists — turn it into one simple list
function toOrderList(data) {
  if (Array.isArray(data)) return data;
  if (data && Array.isArray(data.orders)) return data.orders;
  if (data && typeof data === "object") {
    return Object.values(data).flat().filter((x) => x && typeof x === "object" && !Array.isArray(x));
  }
  return [];
}

export default function DriverScreen() {
  const [driverId, setDriverId] = useState("");
  const [selected, setSelected] = useState([]);
  const [orders, setOrders] = useState(null);
  const [accepted, setAccepted] = useState(null);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState("");

  const id = driverId.trim().toLowerCase();
    const { restaurants, reload: reloadRestaurants } = useRestaurants();

  function restaurantLabel(restaurantId) {
    const r = restaurants.find((x) => x.id === restaurantId);
    return r ? `${r.emoji} ${r.name}` : restaurantId;
  }

  // Runs an API action with a loading spinner and error handling
  async function run(name, action) {
    if (!id) {
      setError("Please enter your driver name first.");
      return;
    }
    setError("");
    setMessage("");
    setBusy(name);
    try {
      await action();
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy("");
    }
  }

  function toggleRestaurant(restaurantId) {
    setSelected((current) =>
      current.includes(restaurantId) ? current.filter((r) => r !== restaurantId) : [...current, restaurantId]
    );
  }

    const loadDriver = () =>
    run("load", async () => {
      reloadRestaurants();
      setAccepted(null);
      try {
        const driver = await getDriver(id);
        setSelected(driver.restaurants || []);
        // Show this driver's waiting orders right away (no Refresh needed)
        const waiting = toOrderList(await getAvailableOrders(id));
        setOrders(waiting);
        setMessage(`Welcome back, ${id}! ${waiting.length} order(s) waiting at your restaurants.`);
      } catch (e) {
        if (e.status === 404) {
          setSelected([]);
          setOrders(null);
          setMessage(`New driver "${id}" — choose your restaurants and tap Save.`);
        } else {
          throw e;
        }
      }
    });

   const saveRestaurants = () =>
    run("save", async () => {
      if (selected.length === 0) throw new Error("Choose at least one restaurant.");
      await setDriverRestaurants(id, selected);
      // The restaurants changed, so show the orders for the new selection right away
      const waiting = toOrderList(await getAvailableOrders(id));
      setOrders(waiting);
      setMessage(`✅ Restaurants saved. ${waiting.length} order(s) waiting.`);
    });

  const refreshOrders = () =>
    run("refresh", async () => {
      const data = await getAvailableOrders(id);
      setOrders(toOrderList(data));
    });

  const acceptNext = () =>
    run("accept", async () => {
      try {
        const order = await acceptNextOrder(id);
        setAccepted(order);
        setOrders(toOrderList(await getAvailableOrders(id)));
      } catch (e) {
        if (e.status === 404) {
          setAccepted(null);
          setMessage(e.message); // "No orders are waiting..."
        } else {
          throw e;
        }
      }
    });

    
  const acceptThis = (order) =>
    run(`accept-${order.order_id}`, async () => {
      try {
        const accepted = await acceptOrder(id, order.restaurant, order.order_id);
        setAccepted(accepted);
        setMessage("");
      } catch (e) {
        if (e.status === 409) {
          setAccepted(null);
          setMessage("⏱️ Too late — another driver took that order.");
        } else {
          throw e;
        }
      }
      setOrders(toOrderList(await getAvailableOrders(id))); // show the list as it is now
    });

  const Button = ({ name, label, onPress, color }) => (
    <Pressable
      onPress={onPress}
      disabled={!!busy}
      style={[styles.button, color && { backgroundColor: color }, busy && styles.buttonDisabled]}
    >
      {busy === name ? <ActivityIndicator color="#fff" /> : <Text style={styles.buttonText}>{label}</Text>}
    </Pressable>
  );

  return (
    <ScrollView contentContainerStyle={styles.container} keyboardShouldPersistTaps="handled">
      <Text style={styles.heading}>1. Who are you?</Text>
      <View style={styles.inlineRow}>
        <TextInput
          style={[styles.input, { flex: 1 }]}
          placeholder="Driver name (e.g. omar)"
          autoCapitalize="none"
          value={driverId}
          onChangeText={setDriverId}
        />
        <Button name="load" label="Load" onPress={loadDriver} color="#495057" />
      </View>

      <Text style={styles.heading}>2. Restaurants you deliver for</Text>
      <View style={styles.row}>
        {restaurants.map((r) => {
                      const on = selected.includes(r.id);
          return (
            <Pressable key={r.id} onPress={() => toggleRestaurant(r.id)} style={[styles.chip, on && styles.chipActive]}>
              <Text style={[styles.chipText, on && styles.chipTextActive]}>
                {on ? "✓ " : ""}{r.emoji} {r.name}
              </Text>
            </Pressable>
          );
        })}
      </View>
      <Button name="save" label="Save restaurants" onPress={saveRestaurants} />

      {message ? <Text style={styles.message}>{message}</Text> : null}
      {error ? <Text style={styles.error}>⚠️ {error}</Text> : null}

      <Text style={styles.heading}>3. Orders waiting for you</Text>
      <View style={styles.inlineRow}>
        <View style={{ flex: 1 }}>
          <Button name="refresh" label="🔄 Refresh" onPress={refreshOrders} color="#495057" />
        </View>
        <View style={{ flex: 1 }}>
          <Button name="accept" label="🛵 Accept next" onPress={acceptNext} color="#2B8A3E" />
        </View>
      </View>

      {orders && orders.length === 0 ? <Text style={styles.empty}>No orders waiting right now.</Text> : null}
      {(orders || []).map((o, index) => (
        <View key={o.order_id || index} style={styles.orderCard}>
          <Text style={styles.orderTitle}>{restaurantLabel(o.restaurant)}</Text>
          <Text>👤 {o.customer_name}</Text>
          <Text>📍 {o.delivery_address}</Text>
          <Text>🧾 {(o.items || []).map((i) => `${i.quantity} × ${i.name}`).join(", ")}</Text>
          <Button name={`accept-${o.order_id}`} label="✅ Accept this order" onPress={() => acceptThis(o)} color="#2B8A3E" />
        </View>
      ))}

      {accepted ? (
        <View style={styles.acceptedCard}>
          <Text style={styles.orderTitle}>✅ You got it! Order accepted</Text>
          <Text>{restaurantLabel(accepted.restaurant)}</Text>
          <Text>👤 {accepted.customer_name}</Text>
          <Text>📍 {accepted.delivery_address}</Text>
          <Text>Status: {accepted.status} · Driver: {accepted.driver_id}</Text>
          <Text selectable style={styles.small}>Order ID: {accepted.order_id}</Text>
        </View>
      ) : null}
    </ScrollView>
  );
}

const THEME = "#355E3B";

const styles = StyleSheet.create({
  container: { padding: 16, paddingBottom: 40 },
  heading: { fontSize: 16, fontWeight: "bold", marginTop: 16, marginBottom: 8 },
  inlineRow: { flexDirection: "row", gap: 8, alignItems: "center" },
  row: { flexDirection: "row", flexWrap: "wrap", gap: 8, marginBottom: 4 },
  chip: { paddingVertical: 8, paddingHorizontal: 12, borderRadius: 20, borderWidth: 1, borderColor: THEME },
  chipActive: { backgroundColor: THEME },
  chipText: { color: THEME },
  chipTextActive: { color: "#fff", fontWeight: "bold" },
  input: { borderWidth: 1, borderColor: "#ccc", borderRadius: 8, padding: 10, backgroundColor: "#fff" },
  button: { backgroundColor: THEME, padding: 12, borderRadius: 8, alignItems: "center", marginTop: 8 },
  buttonDisabled: { opacity: 0.6 },
  buttonText: { color: "#fff", fontWeight: "bold" },
  message: { marginTop: 12, color: "#1c7ed6" },
  error: { marginTop: 12, color: "#c92a2a" },
  empty: { marginTop: 12, color: "#888", textAlign: "center" },
  orderCard: { marginTop: 10, padding: 12, borderRadius: 8, backgroundColor: "#fff", borderWidth: 1, borderColor: "#eee", gap: 2 },
  acceptedCard: { marginTop: 16, padding: 14, borderRadius: 8, backgroundColor: "#ebfbee", gap: 2 },
  orderTitle: { fontWeight: "bold", fontSize: 15, marginBottom: 4 },
  small: { fontSize: 12, color: "#666", marginTop: 4 },
});