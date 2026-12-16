import { useCallback, useEffect, useState } from "react";
import { getRestaurants } from "./api";

// Loads the restaurant list from the Management API (Cosmos DB), with a reload function
export default function useRestaurants() {
  const [restaurants, setRestaurants] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const reload = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      setRestaurants(await getRestaurants());
    } catch (e) {
      setError(e.message);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    reload();
  }, [reload]);

  return { restaurants, loading, error, reload };
}