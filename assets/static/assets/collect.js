(function () {
  const form = document.getElementById("collect-form");
  const status = document.getElementById("location-status");
  const field = (name) => form.querySelector(`[name=${name}]`);

  const map = L.map("collect-map").setView(YEG_CENTER, 14);
  baseLayer().addTo(map);
  let marker = null;
  let accuracyCircle = null;

  function setPoint(lat, lng, accuracy, method) {
    field("latitude").value = lat.toFixed(7);
    field("longitude").value = lng.toFixed(7);
    field("accuracy_m").value = accuracy == null ? "" : accuracy.toFixed(1);
    field("method").value = method;

    if (marker) marker.remove();
    if (accuracyCircle) accuracyCircle.remove();
    marker = L.marker([lat, lng]).addTo(map);
    if (accuracy != null) {
      accuracyCircle = L.circle([lat, lng], { radius: accuracy, weight: 1 }).addTo(map);
    }
    map.setView([lat, lng], Math.max(map.getZoom(), 17));

    status.textContent =
      method === "gnss"
        ? `GPS: ${lat.toFixed(6)}, ${lng.toFixed(6)} (±${accuracy.toFixed(1)} m)`
        : `Placed on map: ${lat.toFixed(6)}, ${lng.toFixed(6)} (no GPS accuracy)`;
    status.className = method === "gnss" && accuracy > 10 ? "warn" : "";
  }

  // Click the map = digitize the point by hand.
  map.on("click", (e) => setPoint(e.latlng.lat, e.latlng.lng, null, "map"));

  // Device GPS. Browsers only allow this on HTTPS or localhost.
  document.getElementById("locate").addEventListener("click", () => {
    if (!navigator.geolocation) {
      status.textContent = "This browser has no geolocation support – click the map instead.";
      return;
    }
    status.textContent = "Getting location…";
    navigator.geolocation.getCurrentPosition(
      (pos) => setPoint(pos.coords.latitude, pos.coords.longitude, pos.coords.accuracy, "gnss"),
      (err) => (status.textContent = `Location failed (${err.message}) – click the map instead.`),
      { enableHighAccuracy: true, timeout: 20000, maximumAge: 0 },
    );
  });

  // Restore the point after a validation error re-renders the form.
  if (field("latitude").value && field("longitude").value) {
    const acc = field("accuracy_m").value;
    setPoint(+field("latitude").value, +field("longitude").value, acc ? +acc : null, field("method").value || "map");
  }
})();
