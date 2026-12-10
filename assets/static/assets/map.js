(function () {
  const mapEl = document.getElementById("map");
  const filters = document.getElementById("filters");
  const shownEl = document.getElementById("shown");
  const exportLinks = {
    "export-geojson": document.getElementById("export-geojson"),
    "export-csv": document.getElementById("export-csv"),
    "export-shp": document.getElementById("export-shp"),
  };
  const exportBase = {};
  Object.entries(exportLinks).forEach(([id, a]) => (exportBase[id] = a.getAttribute("href")));

  const map = L.map(mapEl).setView(YEG_CENTER, 14);
  baseLayer().addTo(map);

  // Airport boundary as a dashed outline.
  fetch(mapEl.dataset.boundaryUrl)
    .then((r) => r.json())
    .then((data) => {
      const boundary = L.geoJSON(data, {
        style: { color: "#1864ab", weight: 2, dashArray: "6 6", fill: false },
        interactive: false,
      }).addTo(map);
      if (boundary.getBounds().isValid()) map.fitBounds(boundary.getBounds());
    });

  let assetLayer = null;

  function popupFor(props) {
    const rows = [
      ["Type", props.type_label],
      ["Condition", props.condition + (props.simulated ? " (simulated)" : "")],
      ["Last inspected", props.last_inspected || "Never"],
      ["Surface", props.surface || "—"],
      ["Source", props.source],
    ];
    const body = el("div", { className: "popup" },
      el("strong", {}, props.asset_id + (props.name ? " · " + props.name : "")),
      el("table", {}, rows.map(([k, v]) => el("tr", {}, el("th", {}, k), el("td", {}, v)))),
    );
    if (props.issues.length) {
      body.append(el("ul", { className: "popup-issues" }, props.issues.map((i) => el("li", {}, i))));
    }
    body.append(el("a", { href: "/assets/" + encodeURIComponent(props.asset_id) + "/" }, "Open / edit →"));
    return body;
  }

  function style(feature) {
    const p = feature.properties;
    const isArea = feature.geometry.type.includes("Polygon");
    return {
      color: p.worst === "error" || p.worst === "warning" ? "#e03131" : colorFor(p.asset_type),
      weight: p.asset_type === "runway" ? 6 : isArea ? 1.5 : 3,
      fillColor: colorFor(p.asset_type),
      fillOpacity: 0.45,
    };
  }

  function load() {
    const params = new URLSearchParams(new FormData(filters));
    // Drop empty values so URLs stay clean.
    [...params.keys()].forEach((k) => { if (!params.get(k)) params.delete(k); });
    const query = params.toString();

    Object.entries(exportLinks).forEach(([id, a]) => {
      a.href = exportBase[id] + (query ? "?" + query : "");
    });

    shownEl.textContent = "…";
    fetch(mapEl.dataset.assetsUrl + (query ? "?" + query : ""))
      .then((r) => r.json())
      .then((data) => {
        if (assetLayer) assetLayer.remove();
        assetLayer = L.geoJSON(data, {
          style,
          pointToLayer: (feature, latlng) =>
            L.circleMarker(latlng, { radius: 6, ...style(feature), fillOpacity: 0.9 }),
          onEachFeature: (feature, layer) => layer.bindPopup(() => popupFor(feature.properties)),
        }).addTo(map);
        shownEl.textContent = data.features.length;
      });
  }

  // Legend
  const legend = document.getElementById("legend");
  const typeSelect = filters.querySelector("select[name=type]");
  [...typeSelect.options].slice(1).forEach((opt) => {
    legend.append(el("li", {}, el("span", { className: "swatch", style: "background:" + colorFor(opt.value) }), opt.text));
  });

  filters.addEventListener("change", load);
  load();
})();
