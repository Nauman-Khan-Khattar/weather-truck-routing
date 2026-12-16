import { LEVELS, ROUTE_COLORS, formatDuration, formatTime } from '../risk.js';

function RiskBar({ route }) {
  return (
    <div className="risk-bar" role="img" aria-label={LEVELS.map((l) => `${l.name} ${route.miles_by_level[l.name]} miles`).join(', ')}>
      {LEVELS.map((level) => {
        const miles = route.miles_by_level[level.name];
        if (!miles) return null;
        return (
          <span
            key={level.name}
            title={`${level.name}: ${miles} mi`}
            style={{ flexGrow: miles, background: level.color }}
          />
        );
      })}
    </div>
  );
}

export default function RouteCards({ plan, selectedId, onSelect }) {
  const routes = [...plan.routes].sort((a, b) => a.rank - b.rank);
  return (
    <div className="cards">
      {routes.map((route) => (
        <button
          type="button"
          key={route.id}
          className={`card ${route.id === selectedId ? 'selected' : ''}`}
          onClick={() => onSelect(route.id)}
          aria-pressed={route.id === selectedId}
        >
          <div className="card-head">
            <span className="swatch" style={{ background: ROUTE_COLORS[route.id] }} />
            <strong>{route.name}</strong>
            {route.recommended && <span className="badge">Recommended</span>}
          </div>
          <div className="card-facts">
            <span>{route.distance_miles.toLocaleString()} mi</span>
            <span>{formatDuration(route.duration_hours)}</span>
            <span>Arrive {formatTime(route.arrival)}</span>
          </div>
          <RiskBar route={route} />
          <div className="card-risk">
            <span>
              Worst: <b style={{ color: LEVELS[route.max_level].color }}>{route.max_label}</b>
            </span>
            <span>Severe or worse {Math.round((route.severe_miles + route.no_travel_miles) * 10) / 10} mi</span>
            <span>High {route.high_miles} mi</span>
            <span>Avg risk {route.average_risk.toFixed(2)}</span>
          </div>
        </button>
      ))}
      <div className="why">
        <strong>Why {plan.recommendation.name}?</strong>
        <ul>
          {plan.recommendation.reasons.map((reason) => (
            <li key={reason}>{reason}</li>
          ))}
        </ul>
        {plan.recommendation.warning && <p className="warning">{plan.recommendation.warning}</p>}
      </div>
    </div>
  );
}
