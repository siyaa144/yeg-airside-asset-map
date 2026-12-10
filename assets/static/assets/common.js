// Shared map helpers.

// YEG centre, used when nothing else sets the view.
const YEG_CENTER = [53.3097, -113.5800];

function baseLayer() {
  return L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 19,
    referrerPolicy: "strict-origin-when-cross-origin", // OSM tile policy needs a Referer
    attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
  });
}

// One colour per asset type, grouped so related things look related:
// pavements = greys/blues, buildings = browns, field points = bright.
const TYPE_COLORS = {
  runway: "#343a40",
  taxiway: "#e0a800",
  stopway: "#868e96",
  apron: "#74c0fc",
  aircraft_stand: "#4dabf7",
  holding_position: "#f03e3e",
  terminal: "#7048e8",
  gate: "#ae3ec9",
  hangar: "#8d6e63",
  tower: "#212529",
  navaid: "#0ca678",
  windsock: "#fd7e14",
  building: "#a1887f",
  parking_lot: "#adb5bd",
  light_pole: "#fab005",
  sign: "#1c7ed6",
  other: "#495057",
};

function colorFor(type) {
  return TYPE_COLORS[type] || TYPE_COLORS.other;
}

// Build DOM nodes instead of HTML strings so names from source data can't inject markup.
function el(tag, attrs, ...children) {
  const node = document.createElement(tag);
  Object.entries(attrs || {}).forEach(([k, v]) => {
    if (k === "className") node.className = v;
    else node.setAttribute(k, v);
  });
  children.flat().forEach((child) => {
    if (child === null || child === undefined) return;
    node.append(child instanceof Node ? child : String(child));
  });
  return node;
}
