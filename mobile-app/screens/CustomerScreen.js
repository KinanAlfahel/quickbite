import { useCallback, useEffect, useState } from "react";
import {
  ScrollView, View, Text, TextInput, Pressable, ActivityIndicator, RefreshControl, StyleSheet,
} from "react-native";
import useRestaurants from "../useRestaurants";
import { getCustomerOrders, placeOrder } from "../api";

const STATUS_TEXT = {
  waiting: "⏳ Waiting for a driver…",
  expired: "❌ No driver took this order in time (expired)",
  cancelled: "🚫 Cancelled",

};


export default function CustomerScreen() {
  const { restaurants, loading: loadingRestaurants, error: restaurantsError, reload } = useRestaurants();
  const [restaurantId, setRestaurantId] = useState(null);
  const [quantities, setQuantities] = useState({});
  const [customerName, setCustomerName] = useState("");
  const [address, setAddress] = useState("");
  const [loading, setLoading] = useState(false);
  const [result, setResult] = useState(null);
  const [error, setError] = useState("");
  const [myOrders, setMyOrders] = useState([]); // orders of the customer named in "Your name"
  const [loadingOrders, setLoadingOrders] = useState(false);

  const name = customerName.trim();

  // Until the customer picks one, use the first restaurant in the list
  const restaurant = restaurants.find((r) => r.id === restaurantId) || restaurants[0];

  const loadMyOrders = useCallback(async (forName) => {
    if (!forName) {
      setMyOrders([]);
      return;
    }
    setLoadingOrders(true);
    try {
      setMyOrders(await getCustomerOrders(forName));
    } catch (e) {
      setError(e.message);
    } finally {
      setLoadingOrders(false);
    }
  }, []);

  // A different customer name = that customer's own orders (waits until typing pauses)
  useEffect(() => {
    setResult(null);
    const timer = setTimeout(() => loadMyOrders(name), 600);
    return () => clearTimeout(timer);
  }, [name, loadMyOrders]);

  function chooseRestaurant(id) {
    setRestaurantId(id);
    setQuantities({}); // new menu, so empty the basket
    setResult(null);
    setError("");
  }

  function changeQuantity(item, delta) {
    setQuantities((current) => {
      const next = Math.min(20, Math.max(0, (current[item] || 0) + delta));
      return { ...current, [item]: next };
    });
  }

  const items = Object.entries(quantities)
    .filter(([, quantity]) => quantity > 0)
    .map(([itemName, quantity]) => ({ name: itemName, quantity }));

  async function submit() {
    setError("");
    setResult(null);
    if (!restaurant) {
      setError("No restaurants available yet.");
      return;
    }
    if (!name || !address.trim()) {
      setError("Please enter your name and delivery address.");
      return;
    }
    if (items.length === 0) {
      setError("Please add at least one item.");
      return;
    }
    setLoading(true);
    try {
      const order = await placeOrder({
        restaurant: restaurant.id,
        customer_name: name,
        delivery_address: address.trim(),
        items,
      });
      setResult(order);
      setQuantities({});
      // The archive Function saves the order to Cosmos DB within a moment, then it shows in "My orders"
      setTimeout(() => loadMyOrders(name), 2000);
    } catch (e) {
      setError(e.message);
    } finally {
      setLoading(false);
    }
  }

  return (
    <ScrollView
      contentContainerStyle={styles.container}
      keyboardShouldPersistTaps="handled"
      refreshControl={<RefreshControl refreshing={loadingRestaurants} onRefresh={reload} colors={[THEME]} />}
    >
      <Text style={styles.heading}>1. Your details</Text>
      <TextInput style={styles.input} placeholder="Your name" value={customerName} onChangeText={setCustomerName} />
      <TextInput style={styles.input} placeholder="Delivery address" value={address} onChangeText={setAddress} />

      <Text style={styles.heading}>2. Choose a restaurant</Text>
      <Text style={styles.hint}>Pull down to refresh the restaurant list.</Text>
      {restaurantsError ? <Text style={styles.error}>⚠️ {restaurantsError}</Text> : null}
      {!loadingRestaurants && !restaurantsError && restaurants.length === 0 ? (
        <Text style={styles.hint}>No restaurants yet.</Text>
      ) : null}
      <View style={styles.row}>
        {restaurants.map((r) => {
          const active = restaurant && r.id === restaurant.id;
          return (
            <Pressable key={r.id} onPress={() => chooseRestaurant(r.id)} style={[styles.chip, active && styles.chipActive]}>
              <Text style={[styles.chipText, active && styles.chipTextActive]}>
                {r.emoji} {r.name}
              </Text>
            </Pressable>
          );
        })}
      </View>

      {restaurant ? (
        <>
          <Text style={styles.heading}>3. Add items</Text>
          {restaurant.menu.map((item) => (
            <View key={item} style={styles.menuRow}>
              <Text style={styles.menuItem}>{item}</Text>
              <View style={styles.stepper}>
                <Pressable onPress={() => changeQuantity(item, -1)} style={styles.stepButton}>
                  <Text style={styles.stepText}>−</Text>
                </Pressable>
                <Text style={styles.quantity}>{quantities[item] || 0}</Text>
                <Pressable onPress={() => changeQuantity(item, 1)} style={styles.stepButton}>
                  <Text style={styles.stepText}>+</Text>
                </Pressable>
              </View>
            </View>
          ))}
        </>
      ) : null}

      <Pressable onPress={submit} disabled={loading} style={[styles.button, loading && styles.buttonDisabled]}>
        {loading ? <ActivityIndicator color="#fff" /> : <Text style={styles.buttonText}>Place order</Text>}
      </Pressable>

      {error ? <Text style={styles.error}>⚠️ {error}</Text> : null}

      {result ? (
        <View style={styles.card}>
          <Text style={styles.cardTitle}>✅ Order placed!</Text>
          <Text>Restaurant: {result.restaurant}</Text>
          <Text selectable>Order ID: {result.order_id}</Text>
          <Text style={styles.cardNote}>Sent to Service Bus — waiting for a driver 🛵</Text>
        </View>
      ) : null}

      <Text style={styles.heading}>4. My orders{name ? ` (${name})` : ""}</Text>
      {!name ? (
        <Text style={styles.hint}>Type your name above to see your orders.</Text>
      ) : (
        <>
          <Pressable
            onPress={() => loadMyOrders(name)}
            disabled={loadingOrders}
            style={[styles.button, styles.buttonSecondary, loadingOrders && styles.buttonDisabled]}
          >
            {loadingOrders ? <ActivityIndicator color="#fff" /> : <Text style={styles.buttonText}>🔄 Check for updates</Text>}
          </Pressable>
          {!loadingOrders && myOrders.length === 0 ? (
            <Text style={styles.hint}>No orders yet for {name}.</Text>
          ) : null}
          {myOrders.map((o) => (
            <View key={o.order_id} style={styles.orderCard}>
              <Text style={styles.cardTitle}>
                {o.restaurant} · {o.items.map((i) => `${i.quantity} × ${i.name}`).join(", ")}
              </Text>
              <Text style={styles.small}>{o.created_at ? new Date(o.created_at).toLocaleString() : ""}</Text>
              {o.status === "accepted" ? (
                <Text style={styles.update}>🛵 Accepted by {o.driver_id}</Text>
              ) : (
                <Text style={styles.hint}>{STATUS_TEXT[o.status] || o.status}</Text>
              )}
              {(o.notifications || []).map((n) => (
                <Text key={`${n.created_at}-${n.type}`} style={styles.update}>🔔 {n.message}</Text>
              ))}
            </View>
          ))}
        </>
      )}
    </ScrollView>
  );
}

const THEME = "#355E3B";

const styles = StyleSheet.create({
  container: { padding: 16, paddingBottom: 40 },
  heading: { fontSize: 16, fontWeight: "bold", marginTop: 16, marginBottom: 8 },
  hint: { color: "#888", fontSize: 12, marginBottom: 8 },
  small: { color: "#888", fontSize: 11 },
  row: { flexDirection: "row", flexWrap: "wrap", gap: 8 },
  chip: { paddingVertical: 8, paddingHorizontal: 12, borderRadius: 20, borderWidth: 1, borderColor: THEME },
  chipActive: { backgroundColor: THEME },
  chipText: { color: THEME },
  chipTextActive: { color: "#fff", fontWeight: "bold" },
  menuRow: { flexDirection: "row", justifyContent: "space-between", alignItems: "center", paddingVertical: 8, borderBottomWidth: 1, borderBottomColor: "#eee" },
  menuItem: { fontSize: 15 },
  stepper: { flexDirection: "row", alignItems: "center" },
  stepButton: { width: 34, height: 34, borderRadius: 17, backgroundColor: "#f1f1f1", alignItems: "center", justifyContent: "center" },
  stepText: { fontSize: 20 },
  quantity: { width: 32, textAlign: "center", fontSize: 16 },
  input: { borderWidth: 1, borderColor: "#ccc", borderRadius: 8, padding: 10, marginBottom: 10, backgroundColor: "#fff" },
  button: { backgroundColor: THEME, padding: 14, borderRadius: 8, alignItems: "center", marginTop: 12 },
  buttonSecondary: { backgroundColor: "#495057", marginTop: 0, marginBottom: 6 },
  buttonDisabled: { opacity: 0.6 },
  buttonText: { color: "#fff", fontWeight: "bold", fontSize: 16 },
  error: { color: "#c92a2a", marginTop: 12 },
  card: { marginTop: 16, padding: 14, borderRadius: 8, backgroundColor: "#ebfbee", gap: 4 },
  cardTitle: { fontWeight: "bold", fontSize: 15, marginBottom: 2 },
  cardNote: { marginTop: 6, color: "#555" },
  orderCard: { marginTop: 10, padding: 12, borderRadius: 8, backgroundColor: "#fff", borderWidth: 1, borderColor: "#eee", gap: 4 },
  update: { color: THEME, fontWeight: "bold" },
});