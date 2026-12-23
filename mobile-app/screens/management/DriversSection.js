import { useCallback, useEffect, useState } from "react";
import { ScrollView, View, Text, TextInput, RefreshControl } from "react-native";
import { adminCreateDriver, adminListDrivers, adminListRestaurants, adminUpdateDriver } from "../../api";
import { Button, Chip, THEME, ui } from "./ui";

export default function DriversSection({ pin }) {
  const [drivers, setDrivers] = useState([]);
  const [restaurants, setRestaurants] = useState([]);
  const [loading, setLoading] = useState(true);
  const [newId, setNewId] = useState("");
  const [selected, setSelected] = useState([]);
  const [editingId, setEditingId] = useState(null);
  const [editSelected, setEditSelected] = useState([]);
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

  // Add or remove a restaurant id from a list (used by "add" and "edit")
  function toggleIn(setList, restaurantId) {
    setList((current) =>
      current.includes(restaurantId) ? current.filter((x) => x !== restaurantId) : [...current, restaurantId]
    );
  }

  function restaurantChips(list, setList) {
    return (
      <View style={ui.row}>
        {restaurants.map((r) => (
          <Chip
            key={r.id}
            label={`${list.includes(r.id) ? "✓ " : ""}${r.emoji} ${r.name}`}
            active={list.includes(r.id)}
            onPress={() => toggleIn(setList, r.id)}
          />
        ))}
      </View>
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

  function startEdit(driver) {
    setMessage("");
    setError("");
    setEditingId(driver.id);
    setEditSelected(driver.restaurants || []);
  }

  async function saveDriver() {
    if (editSelected.length === 0) {
      setError("Choose at least one restaurant.");
      return;
    }
    setSaving(true);
    setError("");
    try {
      await adminUpdateDriver(pin, editingId, editSelected);
      setMessage(`✅ Driver "${editingId}" updated.`);
      setEditingId(null);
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
      {restaurantChips(selected, setSelected)}
      <Button label="Add driver" onPress={addDriver} busy={saving && !editingId} />
      {message ? <Text style={ui.message}>{message}</Text> : null}
      {error ? <Text style={ui.error}>⚠️ {error}</Text> : null}

      <Text style={ui.heading}>All drivers ({drivers.length})</Text>
      <Text style={ui.hint}>Pull down to refresh. Tap ✏️ Edit to change a driver's restaurants.</Text>
      {drivers.map((d) => (
        <View key={d.id} style={ui.card}>
          <Text style={ui.cardTitle}>🛵 {d.id}</Text>
          {editingId === d.id ? (
            <>
              <Text style={ui.hint}>Restaurants this driver delivers for:</Text>
              {restaurantChips(editSelected, setEditSelected)}
              <View style={ui.row}>
                <View style={{ flex: 1 }}>
                  <Button label="Save" onPress={saveDriver} busy={saving} small />
                </View>
                <View style={{ flex: 1 }}>
                  <Button label="Cancel" onPress={() => setEditingId(null)} color="#868e96" small />
                </View>
              </View>
            </>
          ) : (
            <>
              <Text>{(d.restaurants || []).map(label).join("  ·  ")}</Text>
              <Button label="✏️ Edit" onPress={() => startEdit(d)} color="#495057" small />
            </>
          )}
        </View>
      ))}
    </ScrollView>
  );
}