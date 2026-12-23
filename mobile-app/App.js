import { useState } from "react";
import { StatusBar } from "expo-status-bar";
import { View, Text, Pressable, StyleSheet } from "react-native";
import CustomerScreen from "./screens/CustomerScreen";
import DriverScreen from "./screens/DriverScreen";
import ManagementScreen from "./screens/ManagementScreen";

const TABS = [
  { key: "customer", label: "👤 Customer" },
  { key: "driver", label: "🛵 Driver" },
  { key: "admin", label: "🛠️ Manage" },
];

export default function App() {
  const [tab, setTab] = useState("customer");

  return (
    <View style={styles.container}>
      <StatusBar style="light" />
      <View style={styles.header}>
        <Text style={styles.title}>🍔 QuickBite</Text>
      </View>

      <View style={styles.tabs}>
        {TABS.map((t) => (
          <Pressable key={t.key} onPress={() => setTab(t.key)} style={[styles.tab, tab === t.key && styles.tabActive]}>
            <Text style={[styles.tabText, tab === t.key && styles.tabTextActive]}>{t.label}</Text>
          </Pressable>
        ))}
      </View>

      <View style={styles.body}>
        {/* All screens stay alive; only the active one is shown, so nothing is forgotten when switching tabs */}
        <View style={[styles.screen, tab !== "customer" && styles.hidden]}>
          <CustomerScreen />
        </View>
        <View style={[styles.screen, tab !== "driver" && styles.hidden]}>
          <DriverScreen />
        </View>
        <View style={[styles.screen, tab !== "admin" && styles.hidden]}>
          <ManagementScreen />
        </View>
      </View>
    </View>
  );
}

const THEME = "#355E3B";

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: "#fafafa" },
  header: { backgroundColor: THEME, paddingTop: 50, paddingBottom: 14, alignItems: "center" },
  title: { color: "#fff", fontSize: 22, fontWeight: "bold" },
  tabs: { flexDirection: "row", backgroundColor: "#fff", borderBottomWidth: 1, borderBottomColor: "#eee" },
  tab: { flex: 1, paddingVertical: 12, alignItems: "center" },
  tabActive: { borderBottomWidth: 3, borderBottomColor: THEME },
  tabText: { fontSize: 15, color: "#666" },
  tabTextActive: { color: THEME, fontWeight: "bold" },
  body: { flex: 1 },
  screen: { flex: 1 },
  hidden: { display: "none" },
});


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