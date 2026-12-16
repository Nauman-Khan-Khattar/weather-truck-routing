import { useEffect, useRef } from 'react';
import { LEVELS, formatTime } from '../risk.js';

// Slider for the forecast hour, with a play button and the risk legend.
export default function HeatControls({ heatmap, hour, onHour, visible, onVisible, playing, onPlaying }) {
  const hourRef = useRef(hour);
  hourRef.current = hour;

  useEffect(() => {
    if (!playing) return undefined;
    const timer = window.setInterval(() => {
      onHour((hourRef.current + 1) % heatmap.hours);
    }, 450);
    return () => window.clearInterval(timer);
  }, [playing, heatmap.hours, onHour]);

  const at = new Date(new Date(heatmap.start).getTime() + hour * 3600 * 1000);

  return (
    <div className="heat-controls">
      <div className="heat-top">
        <label className="check">
          <input type="checkbox" checked={visible} onChange={(e) => onVisible(e.target.checked)} />
          Weather heatmap
        </label>
        <button type="button" className="small" onClick={() => onPlaying(!playing)} disabled={!visible}>
          {playing ? 'Pause' : 'Play'}
        </button>
        <span className="heat-time">
          +{hour} h · {formatTime(at.toISOString())}
        </span>
      </div>
      <input
        type="range"
        min="0"
        max={heatmap.hours - 1}
        step="1"
        value={hour}
        disabled={!visible}
        aria-label="Forecast hour, 0 to 48 hours after departure"
        onChange={(e) => onHour(Number(e.target.value))}
      />
      <div className="legend">
        {LEVELS.map((level) => (
          <span key={level.name}>
            <i style={{ background: level.color }} />
            {level.name}
          </span>
        ))}
      </div>
    </div>
  );
}
