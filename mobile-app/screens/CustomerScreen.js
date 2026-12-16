import { useState } from "react";
import { ScrollView, View, Text, TextInput, Pressable, ActivityIndicator, StyleSheet } from "react-native";
import { RESTAURANTS } from "../config";
import { placeOrder } from "../api";

export default function CustomerScreen() {
  const [restaurantId, setRestaurantId] = useState(RESTAURANTS[0].id);
  const [quantities, setQuantities] = useState({});
  const [customerName, setCustomerName] = useState("");
  const [address, setAddress] = useState("");
  const [loading, setLoading] = useState(false);
  const [result, setResult] = useState(null);
  const [error, setError] = useState("");

  const restaurant = RESTAURANTS.find((r) => r.id === restaurantId);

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
    .map(([name, quantity]) => ({ name, quantity }));

  async function submit() {
    setError("");
    setResult(null);
    if (!customerName.trim() || !address.trim()) {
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
        restaurant: restaurantId,
        customer_name: customerName.trim(),
        delivery_address: address.trim(),
        items,
      });
      setResult(order);
      setQuantities({});
    } catch (e) {
      setError(e.message);
    } finally {
      setLoading(false);
    }
  }

  return (
    <ScrollView contentContainerStyle={styles.container} keyboardShouldPersistTaps="handled">
      <Text style={styles.heading}>1. Choose a restaurant</Text>
      <View style={styles.row}>
        {RESTAURANTS.map((r) => (
          <Pressable
            key={r.id}
            onPress={() => chooseRestaurant(r.id)}
            style={[styles.chip, r.id === restaurantId && styles.chipActive]}
          >
            <Text style={[styles.chipText, r.id === restaurantId && styles.chipTextActive]}>
              {r.emoji} {r.name}
            </Text>
          </Pressable>
        ))}
      </View>

      <Text style={styles.heading}>2. Add items</Text>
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

      <Text style={styles.heading}>3. Your details</Text>
      <TextInput style={styles.input} placeholder="Your name" value={customerName} onChangeText={setCustomerName} />
      <TextInput style={styles.input} placeholder="Delivery address" value={address} onChangeText={setAddress} />

      <Pressable onPress={submit} disabled={loading} style={[styles.button, loading && styles.buttonDisabled]}>
        {loading ? <ActivityIndicator color="#fff" /> : <Text style={styles.buttonText}>Place order</Text>}
      </Pressable>

      {error ? <Text style={styles.error}>⚠️ {error}</Text> : null}

      {result ? (
        <View style={styles.card}>
          <Text style={styles.cardTitle}>✅ Order placed!</Text>
          <Text>Restaurant: {result.restaurant}</Text>
          <Text>Status: {result.status}</Text>
          <Text selectable>Order ID: {result.order_id}</Text>
          <Text style={styles.cardNote}>Sent to Service Bus — waiting for a driver 🛵</Text>
        </View>
      ) : null}
    </ScrollView>
  );
}

const ORANGE = "#E8590C";

const styles = StyleSheet.create({
  container: { padding: 16, paddingBottom: 40 },
  heading: { fontSize: 16, fontWeight: "bold", marginTop: 16, marginBottom: 8 },
  row: { flexDirection: "row", flexWrap: "wrap", gap: 8 },
  chip: { paddingVertical: 8, paddingHorizontal: 12, borderRadius: 20, borderWidth: 1, borderColor: ORANGE },
  chipActive: { backgroundColor: ORANGE },
  chipText: { color: ORANGE },
  chipTextActive: { color: "#fff", fontWeight: "bold" },
  menuRow: { flexDirection: "row", justifyContent: "space-between", alignItems: "center", paddingVertical: 8, borderBottomWidth: 1, borderBottomColor: "#eee" },
  menuItem: { fontSize: 15 },
  stepper: { flexDirection: "row", alignItems: "center" },
  stepButton: { width: 34, height: 34, borderRadius: 17, backgroundColor: "#f1f1f1", alignItems: "center", justifyContent: "center" },
  stepText: { fontSize: 20 },
  quantity: { width: 32, textAlign: "center", fontSize: 16 },
  input: { borderWidth: 1, borderColor: "#ccc", borderRadius: 8, padding: 10, marginBottom: 10, backgroundColor: "#fff" },
  button: { backgroundColor: ORANGE, padding: 14, borderRadius: 8, alignItems: "center", marginTop: 8 },
  buttonDisabled: { opacity: 0.6 },
  buttonText: { color: "#fff", fontWeight: "bold", fontSize: 16 },
  error: { color: "#c92a2a", marginTop: 12 },
  card: { marginTop: 16, padding: 14, borderRadius: 8, backgroundColor: "#ebfbee", gap: 4 },
  cardTitle: { fontWeight: "bold", fontSize: 16, marginBottom: 4 },
  cardNote: { marginTop: 6, color: "#555" },
});