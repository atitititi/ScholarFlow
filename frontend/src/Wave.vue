<script setup lang="ts">
// Four sampled elevation profiles on the same survey grid.
const ridges = ["#aad5c5", "#79b6a7", "#39897d", "#125f59"].map((fill, k) => {
  const points = Array.from({ length: 301 }, (_, i) => {
    const x = i * 2;
    const y =
      103 +
      30 * k +
      25 * Math.sin(x / 87 + k * 1.4) +
      12 * Math.cos(x / 30 + k * 3) -
      x * 0.066 +
      4 * Math.sin(x / 9 + 2 * k) +
      1.6 * Math.cos(x / 3) +
      Math.sin(i * 97);
    return x + "," + y.toFixed(1);
  });
  return { fill, path: "M" + points.join(" ") };
});
</script>
<template>
  <svg
    class="wave"
    viewBox="0 0 600 200"
    preserveAspectRatio="xMidYMid slice"
    aria-hidden="true"
  >
    <defs>
      <pattern id="map" width="35" height="35" patternUnits="userSpaceOnUse">
        <path d="M35 0H0V35" stroke="#48776c" fill="none" opacity=".26" />
      </pattern>
    </defs>
    <rect width="600" height="200" fill="url(#map)" />
    <circle cx="400" cy="64" r="38" fill="#ffa85c" />
    <path
      d="M400 10V118M346 64H454"
      stroke="#855334"
      opacity=".5"
      stroke-width=".7"
      stroke-dasharray="2 3"
    />
    <g v-for="r in ridges" :key="r.fill">
      <path :d="r.path + 'L600 220H0Z'" :fill="r.fill" />
      <path
        v-for="i in 9"
        :d="r.path"
        fill="none"
        stroke="#fff"
        stroke-width=".54"
        opacity=".36"
        :transform="'translate(0 ' + i * 5 + ')'"
      />
    </g>
  </svg>
</template>
