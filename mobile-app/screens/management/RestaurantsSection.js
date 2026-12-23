import { useCallback, useEffect, useState } from "react";
import { ScrollView, View, Text, TextInput, RefreshControl } from "react-native";
import { adminCreateRestaurant, adminListRestaurants, adminUpdateRestaurant } from "../../api";
import { Button, THEME, ui } from "./ui";

// "Margherita\nPepperoni" -> ["Margherita", "Pepperoni"]
const toMenu = (text) => text.split("\n").map((s) => s.trim()).filter(Boolean);

export default function RestaurantsSection({ pin }) {
  const [restaurants, setRestaurants] = useState([]);
  const [loading, setLoading] = useState(true);
  const [name, setName] = useState("");
  const [emoji, setEmoji] = useState("");
  const [menuText, setMenuText] = useState("");
  const [editingId, setEditingId] = useState(null);
  const [editName, setEditName] = useState("");
  const [editEmoji, setEditEmoji] = useState("");
  const [editMenu, setEditMenu] = useState("");
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      setRestaurants(await adminListRestaurants(pin));
    } catch (e) {
      setError(e.message);
    } finally {
      setLoading(false);
    }
  }, [pin]);

  useEffect(() => {
    load();
  }, [load]);

  async function addRestaurant() {
    setMessage("");
    setError("");
    const menu = toMenu(menuText);
    if (name.trim().length < 2) {
      setError("Please enter a restaurant name.");
      return;
    }
    if (menu.length === 0) {
      setError("Please add at least one menu item (one per line).");
      return;
    }
    setSaving(true);
    try {
      const created = await adminCreateRestaurant(pin, { name: name.trim(), emoji: emoji.trim() || "🍽️", menu });
      setMessage(
        created.status === "active"
          ? `✅ "${created.name}" added and active.`
          : `✅ "${created.name}" saved.\nRestart Service Bus to activate it:\ndocker compose restart servicebus`
      );
      setName("");
      setEmoji("");
      setMenuText("");
      await load();
    } catch (e) {
      setError(e.message);
    } finally {
      setSaving(false);
    }
  }

  function startEdit(restaurant) {
    setMessage("");
    setError("");
    setEditingId(restaurant.id);
    setEditName(restaurant.name);
    setEditEmoji(restaurant.emoji || "");
    setEditMenu(restaurant.menu.join("\n"));
  }

  async function saveRestaurant() {
    const menu = toMenu(editMenu);
    if (editName.trim().length < 2) {
      setError("Please enter a restaurant name.");
      return;
    }
    if (menu.length === 0) {
      setError("The menu needs at least one item.");
      return;
    }
    setSaving(true);
    setError("");
    try {
      await adminUpdateRestaurant(pin, editingId, { name: editName.trim(), emoji: editEmoji.trim() || "🍽️", menu });
      setMessage("✅ Restaurant updated.");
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
      <Text style={ui.heading}>Add a restaurant</Text>
      <TextInput style={ui.input} placeholder="Name (e.g. Kabsa Corner)" value={name} onChangeText={setName} />
      <TextInput style={ui.input} placeholder="Emoji (e.g. 🍛)" value={emoji} onChangeText={setEmoji} />
      <TextInput
        style={[ui.input, ui.inputMultiline]}
        placeholder={"Menu, one item per line:\nChicken Kabsa\nLamb Mandi"}
        multiline
        value={menuText}
        onChangeText={setMenuText}
      />
      <Button label="Add restaurant" onPress={addRestaurant} busy={saving && !editingId} />
      {message ? <Text style={ui.message}>{message}</Text> : null}
      {error ? <Text style={ui.error}>⚠️ {error}</Text> : null}

      <Text style={ui.heading}>All restaurants ({restaurants.length})</Text>
      <Text style={ui.hint}>Pull down to refresh. New restaurants turn active after a Service Bus restart.</Text>
      {restaurants.map((r) => (
        <View key={r.id} style={ui.card}>
          {editingId === r.id ? (
            <>
              <Text style={ui.hint}>Name</Text>
              <TextInput style={ui.input} value={editName} onChangeText={setEditName} />
              <Text style={ui.hint}>Emoji</Text>
              <TextInput style={ui.input} value={editEmoji} onChangeText={setEditEmoji} />
              <Text style={ui.hint}>Menu (one item per line)</Text>
              <TextInput style={[ui.input, ui.inputMultiline]} multiline value={editMenu} onChangeText={setEditMenu} />
              <Text style={ui.small}>Topic {r.id} stays the same.</Text>
              <View style={ui.row}>
                <View style={{ flex: 1 }}>
                  <Button label="Save" onPress={saveRestaurant} busy={saving} small />
                </View>
                <View style={{ flex: 1 }}>
                  <Button label="Cancel" onPress={() => setEditingId(null)} color="#868e96" small />
                </View>
              </View>
            </>
          ) : (
            <>
              <Text style={ui.cardTitle}>
                {r.emoji} {r.name}
              </Text>
              <Text style={[ui.badge, { backgroundColor: r.status === "active" ? THEME : "#f08c00" }]}>
                {r.status === "active" ? "✅ active" : "⏳ waiting for restart"}
              </Text>
              <Text style={ui.small}>Topic: {r.id}</Text>
              <Text>{r.menu.join("  ·  ")}</Text>
              <Button label="✏️ Edit" onPress={() => startEdit(r)} color="#495057" small />
            </>
          )}
        </View>
      ))}
    </ScrollView>
  );
}