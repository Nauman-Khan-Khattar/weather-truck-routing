import { useState } from 'react';
import CityInput from './CityInput.jsx';

function defaultDeparture() {
  // One hour from now, rounded to the hour, in the format datetime-local expects.
  const d = new Date(Date.now() + 60 * 60 * 1000);
  d.setMinutes(0, 0, 0);
  const pad = (n) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

export default function TripForm({ onSubmit, loading }) {
  const [origin, setOrigin] = useState('Denver, CO');
  const [destination, setDestination] = useState('Kansas City, MO');
  const [departure, setDeparture] = useState(defaultDeparture);
  const [load, setLoad] = useState(42000);
  const [every, setEvery] = useState(25);

  function submit(event) {
    event.preventDefault();
    onSubmit({
      origin,
      destination,
      departure: new Date(departure).toISOString(),
      load_lbs: Number(load),
      interval_miles: Number(every),
    });
  }

  return (
    <form className="trip-form" onSubmit={submit}>
      <CityInput label="Origin" value={origin} onChange={setOrigin} placeholder="City, ST" />
      <CityInput label="Destination" value={destination} onChange={setDestination} placeholder="City, ST" />
      <label className="field">
        <span>Departure</span>
        <input type="datetime-local" value={departure} required onChange={(e) => setDeparture(e.target.value)} />
      </label>
      <div className="row">
        <label className="field">
          <span>Load weight (lb)</span>
          <input type="number" min="0" max="200000" step="500" value={load} required onChange={(e) => setLoad(e.target.value)} />
        </label>
        <label className="field">
          <span>Check weather every</span>
          <select value={every} onChange={(e) => setEvery(e.target.value)}>
            <option value="10">10 miles</option>
            <option value="25">25 miles</option>
            <option value="50">50 miles</option>
          </select>
        </label>
      </div>
      <button type="submit" className="primary" disabled={loading}>
        {loading ? 'Checking routes and weather…' : 'Find the safest route'}
      </button>
    </form>
  );
}
