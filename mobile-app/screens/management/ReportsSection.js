import { useCallback, useEffect, useState } from "react";
import { ScrollView, View, Text, RefreshControl, StyleSheet } from "react-native";
import { adminReport } from "../../api";
import { Button, THEME, ui } from "./ui";
import { formatTime, reportHtml, printHtml, sharePdf } from "./pdf";
import { STATUS_COLORS } from "./OrdersSection";

export default function ReportsSection({ pin }) {
  const [report, setReport] = useState(null);
  const [loading, setLoading] = useState(true);
  const [working, setWorking] = useState("");
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      setReport(await adminReport(pin));
    } catch (e) {
      setError(e.message);
    } finally {
      setLoading(false);
    }
  }, [pin]);

  useEffect(() => {
    load();
  }, [load]);

  async function run(key, action) {
    setWorking(key);
    setError("");
    try {
      await action();
    } catch (e) {
      setError(e.message);
    } finally {
      setWorking("");
    }
  }

  const refresh = <RefreshControl refreshing={loading} onRefresh={load} colors={[THEME]} />;

  if (!report) {
    return (
      <ScrollView contentContainerStyle={ui.container} refreshControl={refresh}>
        {error ? <Text style={ui.error}>⚠️ {error}</Text> : <Text style={ui.hint}>Loading report…</Text>}
      </ScrollView>
    );
  }

  const tiles = [
    ["Total orders", report.total_orders],
    ["Waiting", report.by_status.waiting],
    ["Accepted", report.by_status.accepted],
    ["Expired", report.by_status.expired],
    ["Cancelled", report.by_status.cancelled ?? 0],
    ["Acceptance", `${report.acceptance_rate_percent}%`],
    ["Avg. accept", report.avg_minutes_to_accept == null ? "—" : `${report.avg_minutes_to_accept} min`],
  ];
  const maxTotal = Math.max(1, ...report.by_restaurant.map((r) => r.total));

  return (
    <ScrollView contentContainerStyle={ui.container} refreshControl={refresh}>
      <Text style={ui.hint}>Generated {formatTime(report.generated_at)} · pull down to refresh</Text>

      <View style={styles.tiles}>
        {tiles.map(([label, value]) => (
          <View key={label} style={styles.tile}>
            <Text style={styles.tileValue}>{value}</Text>
            <Text style={styles.tileLabel}>{label}</Text>
          </View>
        ))}
      </View>

      <Text style={ui.heading}>Orders by restaurant</Text>
      <View style={styles.legend}>
      {["accepted", "waiting", "expired", "cancelled"].map((s) => (
            <Text key={s} style={styles.legendItem}>
            <Text style={{ color: STATUS_COLORS[s] }}>■</Text> {s}
          </Text>
        ))}
      </View>
      {report.by_restaurant.map((r) => (
        <View key={r.restaurant} style={styles.barRow}>
          <Text style={styles.barLabel}>
            {r.name} · {r.total}
          </Text>
          <View style={[styles.bar, { width: `${(r.total / maxTotal) * 100}%` }]}>
            <View style={{ flex: r.accepted, backgroundColor: STATUS_COLORS.accepted }} />
            <View style={{ flex: r.waiting, backgroundColor: STATUS_COLORS.waiting }} />
            <View style={{ flex: r.expired, backgroundColor: STATUS_COLORS.expired }} />
            <View style={{ flex: r.cancelled || 0, backgroundColor: STATUS_COLORS.cancelled }} />
          </View>
        </View>
      ))}

      <Text style={ui.heading}>Drivers</Text>
      {report.by_driver.length === 0 ? <Text style={ui.hint}>No accepted orders yet.</Text> : null}
      {report.by_driver.map((d, index) => (
        <Text key={d.driver_id} style={styles.listItem}>
          {index + 1}. 🛵 {d.driver_id} — {d.accepted} accepted
        </Text>
      ))}

      <Text style={ui.heading}>Top items</Text>
      {report.top_items.map((item, index) => (
        <Text key={item.name} style={styles.listItem}>
          {index + 1}. {item.name} × {item.quantity}
        </Text>
      ))}

      <View style={ui.row}>
        <View style={{ flex: 1 }}>
          <Button label="🖨️ Print report" busy={working === "print"} onPress={() => run("print", () => printHtml(reportHtml(report)))} />
        </View>
        <View style={{ flex: 1 }}>
          <Button label="📄 Share PDF" color="#495057" busy={working === "share"} onPress={() => run("share", () => sharePdf(reportHtml(report)))} />
        </View>
      </View>
      {error ? <Text style={ui.error}>⚠️ {error}</Text> : null}
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  tiles: { flexDirection: "row", flexWrap: "wrap", gap: 8, marginTop: 8 },
  tile: { width: "31%", padding: 10, borderRadius: 8, backgroundColor: "#fff", borderWidth: 1, borderColor: "#eee" },
  tileValue: { fontSize: 20, fontWeight: "bold", color: THEME },
  tileLabel: { fontSize: 12, color: "#666" },
  legend: { flexDirection: "row", gap: 12, marginBottom: 6 },
  legendItem: { fontSize: 12, color: "#666" },
  barRow: { marginBottom: 10 },
  barLabel: { fontSize: 13, marginBottom: 3 },
  bar: { flexDirection: "row", height: 14, borderRadius: 7, overflow: "hidden", backgroundColor: "#eee", minWidth: 8 },
  listItem: { paddingVertical: 4, fontSize: 14 },
});