import { useState } from "react";
import { View, Text, TextInput, Pressable, StyleSheet } from "react-native";
import { adminLogin } from "../api";
import { Button, Chip, ui } from "./management/ui";
import DriversSection from "./management/DriversSection";
import RestaurantsSection from "./management/RestaurantsSection";
import OrdersSection from "./management/OrdersSection";
import ReportsSection from "./management/ReportsSection";

const SECTIONS = [
    { key: "drivers", label: "🛵 Drivers" },
    { key: "restaurants", label: "🍽️ Restaurants" },
    { key: "orders", label: "🧾 Orders" },
    { key: "reports", label: "📊 Reports" },
];

export default function ManagementScreen() {
    const [pin, setPin] = useState(null);
    const [pinInput, setPinInput] = useState("");
    const [section, setSection] = useState("drivers");
    const [busy, setBusy] = useState(false);
    const [error, setError] = useState("");

    async function unlock() {
        setError("");
        setBusy(true);
        try {
            await adminLogin(pinInput);
            setPin(pinInput);
            setPinInput("");
        } catch (e) {
            setError(e.status === 401 ? "Wrong PIN. Try again." : e.message);
        } finally {
            setBusy(false);
        }
    }

    // ---- Locked: show the PIN screen ----
    if (!pin) {
        return (
            <View style={styles.lockScreen}>
                <Text style={styles.lockIcon}>🔒</Text>
                <Text style={styles.lockTitle}>Management</Text>
                <Text style={ui.hint}>Enter the admin PIN to continue</Text>
                <TextInput
                    style={[ui.input, styles.pinInput]}
                    value={pinInput}
                    onChangeText={setPinInput}
                    placeholder="••••"
                    keyboardType="number-pad"
                    secureTextEntry
                    maxLength={8}
                    onSubmitEditing={unlock}
                />
                <Button label="Unlock" onPress={unlock} busy={busy} />
                {error ? <Text style={ui.error}>⚠️ {error}</Text> : null}
            </View>
        );
    }

    // ---- Unlocked: section buttons + the chosen section ----
    return (
        <View style={{ flex: 1 }}>
            <View style={styles.sectionBar}>
                {SECTIONS.map((s) => (
                    <Chip key={s.key} label={s.label} active={section === s.key} onPress={() => setSection(s.key)} />
                ))}
                <Pressable onPress={() => setPin(null)} style={styles.lockButton}>
                    <Text>🔒 Lock</Text>
                </Pressable>
            </View>

            <View style={{ flex: 1 }}>
                {section === "drivers" && <DriversSection pin={pin} />}
                {section === "restaurants" && <RestaurantsSection pin={pin} />}
                {section === "orders" && <OrdersSection pin={pin} />}
                {section === "reports" && <ReportsSection pin={pin} />}
            </View>
        </View>
    );
}

const styles = StyleSheet.create({
    lockScreen: { flex: 1, padding: 32, justifyContent: "center" },
    lockIcon: { fontSize: 48, textAlign: "center" },
    lockTitle: { fontSize: 22, fontWeight: "bold", textAlign: "center", marginVertical: 8 },
    pinInput: { fontSize: 24, textAlign: "center", letterSpacing: 8 },
    sectionBar: {
        flexDirection: "row", flexWrap: "wrap", gap: 6, padding: 10,
        backgroundColor: "#fff", borderBottomWidth: 1, borderBottomColor: "#eee",
    },
    lockButton: { paddingVertical: 8, paddingHorizontal: 10 },
    soon: { textAlign: "center", marginTop: 40, color: "#888" },
});