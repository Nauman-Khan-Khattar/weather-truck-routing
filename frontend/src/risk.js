// Risk levels as the API numbers them: 0 Low ... 4 No Travel.
export const LEVELS = [
  { name: 'Low', color: '#2e9e5b' },
  { name: 'Moderate', color: '#e0b100' },
  { name: 'High', color: '#f07d1a' },
  { name: 'Severe', color: '#d7263d' },
  { name: 'No Travel', color: '#6a1b9a' },
];

export const ROUTE_COLORS = ['#1f6feb', '#8250df', '#0a7f7f'];

export function formatDuration(hours) {
  const h = Math.floor(hours);
  const m = Math.round((hours - h) * 60);
  return `${h} h ${String(m).padStart(2, '0')} min`;
}

const timeFormat = new Intl.DateTimeFormat(undefined, {
  weekday: 'short', hour: 'numeric', minute: '2-digit',
});

export function formatTime(iso) {
  return timeFormat.format(new Date(iso));
}
