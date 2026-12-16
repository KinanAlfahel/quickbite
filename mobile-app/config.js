// 👉 Change this to YOUR PC's Wi-Fi IPv4 address (from `ipconfig`)
export const PC_IP = "192.168.8.81";

export const ORDER_API = `http://${PC_IP}:8000`;
export const DRIVER_API = `http://${PC_IP}:8001`;

// Same 3 restaurants as the Service Bus topics
export const RESTAURANTS = [
  { id: "pizza-palace", name: "Pizza Palace", emoji: "🍕", menu: ["Margherita", "Pepperoni", "Veggie Supreme"] },
  { id: "burger-barn", name: "Burger Barn", emoji: "🍔", menu: ["Classic Burger", "Double Burger", "Fries"] },
  { id: "sushi-spot", name: "Sushi Spot", emoji: "🍣", menu: ["Salmon Roll", "Tuna Nigiri", "Miso Soup"] },
];