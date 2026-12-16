async function readJson(response) {
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    // DRF sends either {detail: "..."} or {field: ["..."]}.
    const message =
      data.detail ||
      Object.entries(data)
        .map(([field, errors]) => (field === 'non_field_errors' ? errors : `${field}: ${[].concat(errors).join(' ')}`))
        .join(' ') ||
      `Request failed (${response.status})`;
    throw new Error(message);
  }
  return data;
}

export function planTrip(body, signal) {
  return fetch('/api/plan/', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
    signal,
  }).then(readJson);
}

export function searchCities(query, signal) {
  return fetch(`/api/cities/?q=${encodeURIComponent(query)}`, { signal })
    .then(readJson)
    .then((data) => data.results);
}
