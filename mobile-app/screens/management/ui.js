import { Pressable, Text, ActivityIndicator, StyleSheet } from "react-native";

export const THEME = "#355E3B";

// Shared button used by all management sections
export function Button({ label, onPress, busy, disabled, color, small }) {
  return (
    <Pressable
      onPress={onPress}
      disabled={busy || disabled}
      style={[ui.button, small && ui.buttonSmall, color && { backgroundColor: color }, (busy || disabled) && ui.buttonDisabled]}
    >
      {busy ? <ActivityIndicator color="#fff" /> : <Text style={ui.buttonText}>{label}</Text>}
    </Pressable>
  );
}

// Shared selectable chip
export function Chip({ label, active, onPress }) {
  return (
    <Pressable onPress={onPress} style={[ui.chip, active && ui.chipActive]}>
      <Text style={[ui.chipText, active && ui.chipTextActive]}>{label}</Text>
    </Pressable>
  );
}

export const ui = StyleSheet.create({
  container: { padding: 16, paddingBottom: 40 },
  heading: { fontSize: 16, fontWeight: "bold", marginTop: 16, marginBottom: 8 },
  hint: { color: "#888", fontSize: 12, marginBottom: 6 },
  row: { flexDirection: "row", flexWrap: "wrap", gap: 8, marginBottom: 4 },
  input: { borderWidth: 1, borderColor: "#ccc", borderRadius: 8, padding: 10, marginBottom: 10, backgroundColor: "#fff" },
  inputMultiline: { minHeight: 90, textAlignVertical: "top" },
  button: { backgroundColor: THEME, padding: 12, borderRadius: 8, alignItems: "center", marginTop: 8 },
  buttonSmall: { padding: 8, marginTop: 6 },
  buttonDisabled: { opacity: 0.6 },
  buttonText: { color: "#fff", fontWeight: "bold" },
  chip: { paddingVertical: 8, paddingHorizontal: 12, borderRadius: 20, borderWidth: 1, borderColor: THEME },
  chipActive: { backgroundColor: THEME },
  chipText: { color: THEME },
  chipTextActive: { color: "#fff", fontWeight: "bold" },
  card: { marginTop: 10, padding: 12, borderRadius: 8, backgroundColor: "#fff", borderWidth: 1, borderColor: "#eee", gap: 3 },
  cardTitle: { fontWeight: "bold", fontSize: 15 },
  small: { fontSize: 12, color: "#666" },
  badge: { alignSelf: "flex-start", paddingHorizontal: 8, paddingVertical: 2, borderRadius: 10, overflow: "hidden", fontSize: 12, color: "#fff" },
  message: { marginTop: 10, color: "#1c7ed6" },
  error: { marginTop: 10, color: "#c92a2a" },
});