"use strict";
(() => {
  const css = getComputedStyle(document.documentElement);
  const color = (name) => css.getPropertyValue(name).trim();
  const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
  Chart.defaults.color = color("--muted");
  Chart.defaults.font.family = "Inter, system-ui, sans-serif";
  Chart.defaults.borderColor = color("--line");
  Chart.defaults.maintainAspectRatio = false;
  Chart.defaults.plugins.legend.display = false;
  if (calm) Chart.defaults.animation = false;
  const accent = color("--accent");
  const whole = { beginAtZero: true, ticks: { precision: 0 }, border: { display: false } };
  const plain = { grid: { display: false }, border: { display: false } };
  const days = { ...plain, ticks: { maxRotation: 0, autoSkipPadding: 16 } };
  const short = (text) => text.length > 24 ? `${text.slice(0, 22)}...` : text;
  const bars = (id, labels, values, name, colors = accent) => new Chart(document.getElementById(id), {
    type: "bar", data: { labels: labels.map(short), datasets: [{ label: name, data: values, backgroundColor: colors, borderRadius: 4, maxBarThickness: 26 }] },
    options: { indexAxis: "y", scales: { x: whole, y: plain }, plugins: { tooltip: { callbacks: { title: (items) => labels[items[0].dataIndex] } } } } });

  const source = document.getElementById("analytics-data");
  if (source) {
    const data = JSON.parse(source.textContent);
    new Chart(document.getElementById("questions"), { type: "bar", data: { labels: data.days, datasets: [{ label: "Questions", data: data.questions, backgroundColor: accent, borderRadius: 4, maxBarThickness: 26 }] }, options: { scales: { x: days, y: whole } } });
    new Chart(document.getElementById("seconds"), { type: "line", data: { labels: data.days, datasets: [{ label: "Seconds", data: data.seconds, borderColor: color("--accent-text"), backgroundColor: color("--accent-text"), borderWidth: 2, pointRadius: 4, spanGaps: true }] }, options: { scales: { x: days, y: { ...whole, ticks: {} } } } });
    const tone = { answered: "--good", partial: "--warn", conflict: "--warn", clarify: "--accent-text", refused: "--muted", error: "--bad" };
    bars("statuses", data.statuses.map((s) => s.name), data.statuses.map((s) => s.count), "Questions", data.statuses.map((s) => color(tone[s.key])));
    if (data.usage.length) bars("usage", data.usage.map((d) => d.filename), data.usage.map((d) => d.answers), "Answers");
  }
  const types = document.getElementById("types-data");
  if (types) {
    const data = JSON.parse(types.textContent);
    const names = Object.keys(data);
    new Chart(document.getElementById("types"), { type: "bar", data: { labels: names.map((n) => n[0].toUpperCase() + n.slice(1)), datasets: [
      { label: "Correct", data: names.map((n) => data[n].correct), backgroundColor: color("--good"), borderRadius: 4, maxBarThickness: 22 },
      { label: "Wrong", data: names.map((n) => data[n].questions - data[n].correct), backgroundColor: color("--bad"), borderRadius: 4, maxBarThickness: 22 }] },
      options: { indexAxis: "y", scales: { x: { ...whole, stacked: true }, y: { ...plain, stacked: true } }, plugins: { legend: { display: true, position: "bottom", labels: { boxWidth: 10, boxHeight: 10 } } } } });
  }
})();
