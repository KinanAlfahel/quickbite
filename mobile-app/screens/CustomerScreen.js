import { useState } from "react";
import { ScrollView, View, Text, TextInput, Pressable, StyleSheet } from "react-native";
import * as WebBrowser from "expo-web-browser";
import { exchangeCodeAsync, makeRedirectUri, useAuthRequest, useAutoDiscovery } from "expo-auth-session";
import { adminMe } from "../api";
import { AUTH_MODE, ENTRA_API_CLIENT_ID, ENTRA_MOBILE_CLIENT_ID, ENTRA_TENANT_ID } from "../config";
import { Button, Chip, ui } from "./management/ui";
import DriversSection from "./management/DriversSection";
import RestaurantsSection from "./management/RestaurantsSection";
import OrdersSection from "./management/OrdersSection";
import ReportsSection from "./management/ReportsSection";

WebBrowser.maybeCompleteAuthSession(); // closes the sign-in browser tab when Microsoft redirects back

const redirectUri = makeRedirectUri({ path: "auth" });
const SCOPES = [`api://${ENTRA_API_CLIENT_ID}/Manage`, "openid", "profile", "offline_access"];
const USE_ENTRA = AUTH_MODE === "entra" || AUTH_MODE === "both";
const USE_PIN = AUTH_MODE === "pin" || AUTH_MODE === "both";

const SECTIONS = [
  { key: "drivers", label: "🛵 Drivers" },
  { key: "restaurants", label: "🍽️ Restaurants" },
  { key: "orders", label: "🧾 Orders" },
  { key: "reports", label: "📊 Reports" },
];

// ---------- Option 1: Sign in with Microsoft (Entra ID, authorization code + PKCE) ----------
function EntraLogin({ onSignedIn }) {
  const discovery = useAutoDiscovery(`https://login.microsoftonline.com/${ENTRA_TENANT_ID}/v2.0`);
  const [request, , promptAsync] = useAuthRequest(
    { clientId: ENTRA_MOBILE_CLIENT_ID, scopes: SCOPES, redirectUri, extraParams: { prompt: "select_account" } },
    discovery
  );
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function signIn() {
    setError("");
    setBusy(true);
    try {
      const result = await promptAsync();
      if (result.type !== "success") {
        if (result.type === "error") setError(result.params?.error_description || "Sign-in failed.");
        return; // cancelled or closed
      }
      const tokens = await exchangeCodeAsync(
        {
          clientId: ENTRA_MOBILE_CLIENT_ID,
          code: result.params.code,
          redirectUri,
          extraParams: { code_verifier: request.codeVerifier },
        },
        discovery
      );
      await onSignedIn({ token: tokens.accessToken });
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <View>
      <Text style={[ui.hint, styles.center]}>Managers: sign in with your Microsoft account</Text>
      <Button label="Sign in with Microsoft" onPress={signIn} busy={busy} disabled={!request} />
      {error ? <Text style={ui.error}>⚠️ {error}</Text> : null}
      <Text selectable style={[ui.small, styles.redirect]}>Redirect URI: {redirectUri}</Text>
    </View>
  );
}

// ---------- Option 2: admin PIN ----------
function PinLogin({ onSignedIn }) {
  const [pinInput, setPinInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function unlock() {
    setError("");
    setBusy(true);
    try {
      await onSignedIn({ pin: pinInput });
      setPinInput("");
    } catch (e) {
      setError(e.status === 401 ? "Wrong PIN. Try again." : e.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <View>
      <Text style={[ui.hint, styles.center]}>Enter the admin PIN</Text>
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
      <Button label="Unlock with PIN" onPress={unlock} busy={busy} color="#495057" />
      {error ? <Text style={ui.error}>⚠️ {error}</Text> : null}
    </View>
  );
}

// ---------- The Manage tab ----------
export default function ManagementScreen() {
  const [auth, setAuth] = useState(null); // { token } or { pin }
  const [user, setUser] = useState(null);
  const [section, setSection] = useState("drivers");

  // Ask the API "who am I?": this also checks the token/PIN and the Manager role (403 if missing)
  async function onSignedIn(credential) {
    const me = await adminMe(credential);
    setUser(me);
    setAuth(credential);
  }

  function signOut() {
    setAuth(null);
    setUser(null);
  }

  if (!auth) {
    return (
      <ScrollView contentContainerStyle={styles.lockScreen} keyboardShouldPersistTaps="handled">
        <Text style={styles.lockIcon}>🔐</Text>
        <Text style={styles.lockTitle}>Management</Text>
        {USE_ENTRA && <EntraLogin onSignedIn={onSignedIn} />}
        {USE_ENTRA && USE_PIN && <Text style={styles.or}>— or —</Text>}
        {USE_PIN && <PinLogin onSignedIn={onSignedIn} />}
      </ScrollView>
    );
  }

  return (
    <View style={{ flex: 1 }}>
      <View style={styles.userBar}>
        <Text style={styles.userText}>👤 {user?.name || "Manager"}</Text>
        <Pressable onPress={signOut}>
          <Text style={styles.signOut}>{auth.token ? "Sign out" : "🔒 Lock"}</Text>
        </Pressable>
      </View>
      <View style={styles.sectionBar}>
        {SECTIONS.map((s) => (
          <Chip key={s.key} label={s.label} active={section === s.key} onPress={() => setSection(s.key)} />
        ))}
      </View>

      {/* "pin" prop = the sign-in (token or PIN); the sections just pass it on to api.js */}
      <View style={{ flex: 1 }}>
        {section === "drivers" && <DriversSection pin={auth} />}
        {section === "restaurants" && <RestaurantsSection pin={auth} />}
        {section === "orders" && <OrdersSection pin={auth} />}
        {section === "reports" && <ReportsSection pin={auth} />}
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  lockScreen: { flexGrow: 1, padding: 32, justifyContent: "center" },
  lockIcon: { fontSize: 48, textAlign: "center" },
  lockTitle: { fontSize: 22, fontWeight: "bold", textAlign: "center", marginVertical: 8 },
  center: { textAlign: "center" },
  or: { textAlign: "center", color: "#888", marginVertical: 20 },
  pinInput: { fontSize: 24, textAlign: "center", letterSpacing: 8 },
  redirect: { marginTop: 10, textAlign: "center" },
  userBar: {
    flexDirection: "row", justifyContent: "space-between", alignItems: "center",
    paddingHorizontal: 12, paddingVertical: 8, backgroundColor: "#f1f3f5",
  },
  userText: { fontWeight: "bold" },
  signOut: { color: "#c92a2a", fontWeight: "bold" },
  sectionBar: {
    flexDirection: "row", flexWrap: "wrap", gap: 6, padding: 10,
    backgroundColor: "#fff", borderBottomWidth: 1, borderBottomColor: "#eee",
  },
});