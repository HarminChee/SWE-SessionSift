"use strict";

const fs = require("node:fs");
const SVG_NAMESPACE = "http://www.w3.org/2000/svg";

function decimal(value) {
  const [coefficient, exponent = "0"] = String(value).toLowerCase().split("e");
  const places = (coefficient.split(".")[1] || "").length - Number(exponent);
  const digits = BigInt(coefficient.replace(".", ""));
  return places < 0
    ? {n: digits * 10n ** BigInt(-places), d: 1n}
    : {n: digits, d: 10n ** BigInt(places)};
}

function hundredths(numerator, denominator) {
  const rounded = (numerator * 200n + denominator) / (2n * denominator);
  return `${rounded / 100n}.${String(rounded % 100n).padStart(2, "0")}`;
}

function ordinaryDecimal(value) {
  const {n, d} = decimal(value);
  if (d === 1n) return String(n);
  const tail = String(n % d).padStart(String(d).length - 1, "0").replace(/0+$/, "");
  return String(n / d) + (tail ? "." + tail : "");
}

function element(name, attributes = {}, body = null) {
  const fields = Object.entries(attributes).map(([key, value]) => ` ${key}="${value}"`).join("");
  return body === null ? `<${name}${fields}/>` : `<${name}${fields}>${body}</${name}>`;
}

function validate(input) {
  if (input === null || typeof input !== "object" || Array.isArray(input) || !Array.isArray(input.strikes)) {
    throw new Error("strikes must be an array");
  }
  return input.strikes.map(strike => {
    if (strike === null || typeof strike !== "object" || Array.isArray(strike)) {
      throw new Error("each strike must be an object");
    }
    if (Object.keys(strike).some(key => !["latitude", "longitude", "intensity"].includes(key))) {
      throw new Error("unexpected strike field");
    }
    for (const [key, minimum, maximum] of [
      ["latitude", -90, 90], ["longitude", -180, 180], ["intensity", 0, 100],
    ]) {
      if (key === "intensity" && !Object.hasOwn(strike, key)) continue;
      const value = strike[key];
      if (typeof value !== "number" || !Number.isFinite(value) || value < minimum || value > maximum) {
        throw new Error(`invalid ${key}`);
      }
    }
    return {...strike, intensity: Object.hasOwn(strike, "intensity") ? strike.intensity : 30};
  });
}

function render(strikes) {
  const parts = [
    element("title", {id: "map-title"}, "Lightning strike map"),
    element("desc", {id: "map-description"}, `Strike count: ${strikes.length}`),
    element("rect", {width: 1000, height: 600, fill: "#102030"}),
  ];
  const circles = strikes.map((strike, index) => {
    const longitude = decimal(strike.longitude);
    const latitude = decimal(strike.latitude);
    const intensity = decimal(strike.intensity);
    const x = hundredths((longitude.n + 180n * longitude.d) * 1000n, 360n * longitude.d);
    const y = hundredths((90n * latitude.d - latitude.n) * 600n, 180n * latitude.d);
    const radius = hundredths(80n * intensity.d + intensity.n, 20n * intensity.d);
    const opacity = hundredths(70n * intensity.d + intensity.n, 200n * intensity.d);
    const fill = strike.intensity < 25 ? "#4da6ff" : strike.intensity < 50 ? "#f2d024" : "#ff5733";
    return element("circle", {
      cx: x, cy: y, r: radius, opacity, fill,
      "data-index": index, "data-intensity": ordinaryDecimal(strike.intensity),
    });
  });
  parts.push(...circles);
  if (strikes.length === 0) parts.push(element("text", {x: 430, y: 300, fill: "white"}, "No strike data"));
  const legend = [["Low", "#4da6ff"], ["Medium", "#f2d024"], ["High", "#ff5733"]];
  const boxes = legend.map(([label, fill], index) => [
    element("rect", {x: 20 + 150 * index, y: 560, width: 16, height: 16,
      fill, "data-legend-color": label.toLowerCase()}),
    element("text", {x: 42 + 150 * index, y: 574, fill: "white"}, label),
  ].join("\n"));
  parts.push(element("g", {"aria-label": "Intensity legend"}, boxes.join("\n")));
  return element("svg", {
    xmlns: SVG_NAMESPACE, width: 1000, height: 600, viewBox: "0 0 1000 600",
    role: "img", "aria-labelledby": "map-title map-description",
  }, "\n" + parts.join("\n") + "\n") + "\n";
}

function main(args) {
  if (args.length !== 2 || args.some(value => value.startsWith("-"))) {
    console.error("Usage: node strike-map.js input.json output.svg");
    return 1;
  }
  try {
    const input = JSON.parse(fs.readFileSync(args[0], "utf8"));
    const strikes = validate(input);
    const svg = render(strikes);
    fs.writeFileSync(args[1], svg, "utf8");
    return 0;
  } catch (error) {
    console.error("Error: " + error.message);
    return 1;
  }
}

process.exitCode = main(process.argv.slice(2));
