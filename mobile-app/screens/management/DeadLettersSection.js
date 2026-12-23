import { useCallback, useEffect, useState } from "react";
import { Alert, ScrollView, View, Text, RefreshControl } from "react-native";
import { adminCancelDeadLetter, adminListDeadLetters, adminResubmitDeadLetter } from "../../api";
import { Button, THEME, ui } from "./ui";
import { formatTime, itemsText } from "./pdf";

export default function DeadLettersSection({ pin }) {
  const [letters, setLetters] = useState([]);
  const [loading, setLoading] = useState(true);
  const [working, setWorking] = useState(null); // sequence number being resubmitted
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      setLetters(await adminListDeadLetters(pin));
    } catch (e) {
      setError(e.message);
    } finally {
      setLoading(false);
    }
  }, [pin]);

  useEffect(() => {
    load();
  }, [load]);

  async function resubmit(letter) {
    setWorking(letter.sequence_number);
    setMessage("");
    setError("");
    try {
      await adminResubmitDeadLetter(pin, letter.restaurant, letter.sequence_number);
      setMessage(`🔁 Order for ${letter.order.customer_name || "customer"} is back with the drivers.`);
      await load();
    } catch (e) {
      setError(e.message);
    } finally {
      setWorking(null);
    }
  }

  
  function confirmCancel(letter) {
    Alert.alert(
      "Cancel this order?",
      `${letter.order.customer_name || "The customer"} will be told the order was cancelled. This can't be undone.`,
      [
        { text: "Keep it", style: "cancel" },
        { text: "Cancel order", style: "destructive", onPress: () => cancel(letter) },
      ]
    );
  }

  async function cancel(letter) {
    setWorking(letter.sequence_number);
    setMessage("");
    setError("");
    try {
      await adminCancelDeadLetter(pin, letter.restaurant, letter.sequence_number);
      setMessage(`🚫 Order for ${letter.order.customer_name || "customer"} cancelled. The customer was notified.`);
      await load();
    } catch (e) {
      setError(e.message);
    } finally {
      setWorking(null);
    }
  }

  return (
    <ScrollView
      contentContainerStyle={ui.container}
      refreshControl={<RefreshControl refreshing={loading} onRefresh={load} colors={[THEME]} />}
    >
      <Text style={ui.heading}>☠️ Dead-letter queue ({letters.length})</Text>
      <Text style={ui.hint}>
        Orders Service Bus set aside: nobody took them within 1 hour, or processing failed 5 times. Resubmit sends
        the order back to the drivers. Pull down to refresh.
      </Text>
      {message ? <Text style={ui.message}>{message}</Text> : null}
      {error ? <Text style={ui.error}>⚠️ {error}</Text> : null}

      {!loading && letters.length === 0 ? (
        <Text style={[ui.hint, { marginTop: 16 }]}>✅ No dead-lettered orders. Everything is flowing.</Text>
      ) : null}

      {letters.map((letter) => (
        <View key={`${letter.restaurant}-${letter.sequence_number}`} style={ui.card}>
          <Text style={ui.cardTitle}>
            {letter.restaurant} · {letter.order.customer_name || "Unknown customer"}
          </Text>
          <Text style={[ui.badge, { backgroundColor: "#c92a2a" }]}>{letter.reason_text || "Dead-lettered"}</Text>
          <Text>🧾 {itemsText(letter.order.items)}</Text>
          {letter.order.delivery_address ? <Text>📍 {letter.order.delivery_address}</Text> : null}
          <Text style={ui.small}>Placed {formatTime(letter.order.created_at)}</Text>
          <Text style={ui.small}>
            Sequence #{letter.sequence_number} · reason code: {letter.reason || "?"}
          </Text>
                    <View style={ui.row}>
            <View style={{ flex: 1 }}>
              <Button
                label="🔁 Resubmit"
                onPress={() => resubmit(letter)}
                busy={working === letter.sequence_number}
                disabled={working !== null}
                small
              />
            </View>
            <View style={{ flex: 1 }}>
              <Button
                label="🚫 Cancel order"
                onPress={() => confirmCancel(letter)}
                disabled={working !== null}
                color="#c92a2a"
                small
              />
            </View>
          </View>
        </View>
      ))}
    </ScrollView>
  );
}