// 👉 Change this to YOUR PC's Wi-Fi IPv4 address (from `ipconfig`)
export const PC_IP = "192.168.8.81";

export const ORDER_API = `http://${PC_IP}:8000`;
export const DRIVER_API = `http://${PC_IP}:8001`;

export const MANAGEMENT_API = `http://${PC_IP}:8002`;


// Admin sign-in for the Manage tab: "entra" (Microsoft), "pin" (local demo) or "both"
export const AUTH_MODE = "both";
export const ENTRA_TENANT_ID = "da415791-9678-4cda-9618-c2521bdb1f35";
export const ENTRA_MOBILE_CLIENT_ID = "98f372f2-05c5-4933-8ea0-d60a7ea6993c";
export const ENTRA_API_CLIENT_ID = "807f738f-26b2-48f7-9316-a589050f09e4";