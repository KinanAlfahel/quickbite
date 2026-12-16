import { useCallback, useEffect, useState } from "react";
import { ScrollView, View, Text, TextInput, RefreshControl } from "react-native";
import { adminListDrivers, adminCreateDriver, adminListRestaurants } from "../../api";
import { Button, Chip, THEME, ui } from "./ui";

export default function DriversSection({ pin }) {
  const [drivers, setDrivers] = useState([]);
  const [restaurants, setRestaurants] = useState([]);
  const [loading, setLoading] = useState(true);
  const [newId, setNewId] = useState("");
  const [selected, setSelected] = useState([]);
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const [driverList, restaurantList] = await Promise.all([adminListDrivers(pin), adminListRestaurants(pin)]);
      setDrivers(driverList);
      setRestaurants(restaurantList);
    } catch (e) {
      setError(e.message);
    } finally {
      setLoading(false);
    }
  }, [pin]);

  useEffect(() => {
    load();
  }, [load]);

  function label(restaurantId) {
    const r = restaurants.find((x) => x.id === restaurantId);
    return r ? `${r.emoji} ${r.name}` : restaurantId;
  }

  function toggle(restaurantId) {
    setSelected((current) =>
      current.includes(restaurantId) ? current.filter((x) => x !== restaurantId) : [...current, restaurantId]
    );
  }

  async function addDriver() {
    setMessage("");
    setError("");
    const id = newId.trim().toLowerCase();
    if (!/^[a-z0-9-]{2,30}$/.test(id)) {
      setError("Driver name: 2–30 lowercase letters, numbers or dashes.");
      return;
    }
    if (selected.length === 0) {
      setError("Choose at least one restaurant.");
      return;
    }
    setSaving(true);
    try {
      await adminCreateDriver(pin, { id, restaurants: selected });
      setMessage(`✅ Driver "${id}" added.`);
      setNewId("");
      setSelected([]);
      await load();
    } catch (e) {
      setError(e.message);
    } finally {
      setSaving(false);
    }
  }

  return (
    <ScrollView
      contentContainerStyle={ui.container}
      keyboardShouldPersistTaps="handled"
      refreshControl={<RefreshControl refreshing={loading} onRefresh={load} colors={[THEME]} />}
    >
      <Text style={ui.heading}>Add a driver</Text>
      <TextInput
        style={ui.input}
        placeholder="Driver name (e.g. fahad)"
        autoCapitalize="none"
        value={newId}
        onChangeText={setNewId}
      />
      <View style={ui.row}>
        {restaurants.map((r) => (
          <Chip
            key={r.id}
            label={`${selected.includes(r.id) ? "✓ " : ""}${r.emoji} ${r.name}`}
            active={selected.includes(r.id)}
            onPress={() => toggle(r.id)}
          />
        ))}
      </View>
      <Button label="Add driver" onPress={addDriver} busy={saving} />
      {message ? <Text style={ui.message}>{message}</Text> : null}
      {error ? <Text style={ui.error}>⚠️ {error}</Text> : null}

      <Text style={ui.heading}>All drivers ({drivers.length})</Text>
      <Text style={ui.hint}>Pull down to refresh.</Text>
      {drivers.map((d) => (
        <View key={d.id} style={ui.card}>
          <Text style={ui.cardTitle}>🛵 {d.id}</Text>
          <Text>{(d.restaurants || []).map(label).join("  ·  ")}</Text>
        </View>
      ))}
    </ScrollView>
  );
}