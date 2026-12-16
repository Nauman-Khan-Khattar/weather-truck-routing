import { useCallback, useRef, useState } from 'react';
import { planTrip } from './api.js';
import TripForm from './components/TripForm.jsx';
import RouteCards from './components/RouteCards.jsx';
import HeatControls from './components/HeatControls.jsx';
import MapView from './components/MapView.jsx';

export default function App() {
  const [plan, setPlan] = useState(null);
  const [selectedId, setSelectedId] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [hour, setHour] = useState(0);
  const [heatVisible, setHeatVisible] = useState(true);
  const [playing, setPlaying] = useState(false);
  const pending = useRef(null);

  const submit = useCallback(async (body) => {
    // A newer search replaces one that is still running.
    if (pending.current) pending.current.abort();
    const controller = new AbortController();
    pending.current = controller;
    setLoading(true);
    setError('');
    try {
      const result = await planTrip(body, controller.signal);
      setPlan(result);
      setSelectedId(result.recommendation.route_id);
      setHour(0);
      setPlaying(false);
    } catch (problem) {
      if (problem.name !== 'AbortError') setError(problem.message);
    } finally {
      if (pending.current === controller) setLoading(false);
    }
  }, []);

  return (
    <div className="layout">
      <aside className="panel">
        <header>
          <h1>Weather-Aware Truck Routing</h1>
          <p>Compare three routes by the weather your truck will meet at each point, at the time it gets there.</p>
        </header>
        <TripForm onSubmit={submit} loading={loading} />
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
        {plan && <RouteCards plan={plan} selectedId={selectedId} onSelect={setSelectedId} />}
      </aside>
      <main className="map-area">
        <MapView plan={plan} selectedId={selectedId} onSelect={setSelectedId} hour={hour} heatVisible={heatVisible} />
        {plan && (
          <HeatControls
            heatmap={plan.heatmap}
            hour={hour}
            onHour={setHour}
            visible={heatVisible}
            onVisible={setHeatVisible}
            playing={playing}
            onPlaying={setPlaying}
          />
        )}
        {loading && <div className="busy">Checking routes and weather…</div>}
      </main>
    </div>
  );
}
