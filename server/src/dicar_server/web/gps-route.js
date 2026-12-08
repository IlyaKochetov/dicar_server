export function* gpsDateWindows(startDay, endDay) {
  const start = new Date(`${startDay}T00:00:00`);
  const end = new Date(`${endDay}T00:00:00`);
  if (!(start <= end)) throw new RangeError("Choose a start date on or before the end date.");
  end.setDate(end.getDate() + 1);
  end.setHours(0, 0, 0, 0);
  const dayMs = 24 * 60 * 60 * 1000;
  for (let cursor = start.getTime(); cursor < end.getTime(); cursor += dayMs) {
    yield {
      start: new Date(cursor).toISOString(),
      end: new Date(Math.min(cursor + dayMs, end.getTime())).toISOString(),
    };
  }
}

export function todayForDateInput(now = new Date()) {
  const month = String(now.getMonth() + 1).padStart(2, "0");
  const day = String(now.getDate()).padStart(2, "0");
  return `${now.getFullYear()}-${month}-${day}`;
}

export function projectRoute(points) {
  const first = points[0];
  const longitudeScale = Math.cos(first.latitude_deg * Math.PI / 180);
  let longitude = 0;
  let previous = first;
  let west = 0, east = 0, north = 0, south = 0;
  const path = points.map((point) => {
    longitude += (point.longitude_deg - previous.longitude_deg + 540) % 360 - 180;
    const gap = Date.parse(point.observed_at) - Date.parse(previous.observed_at) > 120000;
    previous = point;
    const x = longitude * longitudeScale;
    const y = first.latitude_deg - point.latitude_deg;
    west = Math.min(west, x);
    east = Math.max(east, x);
    north = Math.min(north, y);
    south = Math.max(south, y);
    return { x, y, gap };
  });
  return { path, west, east, north, south };
}

export function drawRoute(canvas, route, selected) {
  const { width, height } = canvas.getBoundingClientRect();
  if (!width || !height) return;
  const ratio = window.devicePixelRatio || 1;
  canvas.width = Math.round(width * ratio);
  canvas.height = Math.round(height * ratio);
  const context = canvas.getContext("2d");
  context.scale(ratio, ratio);
  const palette = getComputedStyle(canvas);
  const color = palette.getPropertyValue("--bs-primary-text-emphasis");
  const path = fitRoute(route, width, height);
  strokeRoute(context, path, path.length - 1, palette.getPropertyValue("--bs-secondary-color"), 2);
  strokeRoute(context, path, selected, color, 3);
  const point = path[selected];
  context.beginPath();
  context.arc(point.x, point.y, 6, 0, Math.PI * 2);
  context.fillStyle = color;
  context.fill();
  context.strokeStyle = palette.getPropertyValue("--bs-body-bg");
  context.lineWidth = 2;
  context.stroke();
}

function fitRoute({ path, west, east, north, south }, width, height) {
  const scale = Math.min((width - 40) / Math.max(east - west, 0.00005),
    (height - 40) / Math.max(south - north, 0.00005));
  return path.map(({ x, y, gap }) => ({
    x: width / 2 + (x - (west + east) / 2) * scale,
    y: height / 2 + (y - (north + south) / 2) * scale,
    gap,
  }));
}

function strokeRoute(context, path, end, color, width) {
  context.beginPath();
  context.moveTo(path[0].x, path[0].y);
  for (let index = 1; index <= end; index++) {
    const { x, y, gap } = path[index];
    if (gap) context.moveTo(x, y);
    else context.lineTo(x, y);
  }
  context.strokeStyle = color;
  context.lineWidth = width;
  context.lineCap = "round";
  context.lineJoin = "round";
  context.stroke();
}
