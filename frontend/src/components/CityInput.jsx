import { useEffect, useId, useState } from 'react';
import { searchCities } from '../api.js';

// A text box with city suggestions from the API.
export default function CityInput({ label, value, onChange, placeholder }) {
  const listId = useId();
  const [options, setOptions] = useState([]);

  useEffect(() => {
    if (value.trim().length < 2) {
      setOptions([]);
      return undefined;
    }
    const controller = new AbortController();
    // Wait until the user pauses typing before asking the server.
    const timer = setTimeout(() => {
      searchCities(value, controller.signal).then(setOptions).catch(() => {});
    }, 180);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [value]);

  return (
    <label className="field">
      <span>{label}</span>
      <input
        type="text"
        list={listId}
        value={value}
        placeholder={placeholder}
        autoComplete="off"
        required
        onChange={(event) => onChange(event.target.value)}
      />
      <datalist id={listId}>
        {options.map((option) => (
          <option key={option} value={option} />
        ))}
      </datalist>
    </label>
  );
}
